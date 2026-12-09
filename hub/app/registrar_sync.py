"""Registrar masterlist synchronization (R5/R9).

The application reads the official student list only through the mock/Registrar REST API.
The JSON file is the mock API's backing fixture, not a direct application import source.
"""
from pydantic import ValidationError as PydanticValidationError

from .db import get_db, sync_students
from .registrar_client import RegistrarClient, RegistrarError, registrar
from .schemas import StudentCreate
from .security.audit import add_audit_event
from .clearance import recompute_with_audit


class RegistrarSyncError(Exception):
    """The Registrar response could not be safely synchronized."""


def sync_registrar_students(client: RegistrarClient | None = None, page_size: int = 20):
    """Fetch, validate and atomically upsert the Registrar masterlist.

    Returns counts and IDs; credentials or full student records are never included in the result.
    """
    api = client or registrar
    try:
        records = api.get_all_students(size=page_size)
    except RegistrarError:
        raise
    if not isinstance(records, list) or not records:
        raise RegistrarSyncError("Registrar returned an empty or invalid student list")

    cleaned = []
    try:
        for index, raw in enumerate(records, start=1):
            if not isinstance(raw, dict):
                raise RegistrarSyncError(f"Registrar record {index} is not an object")
            model = StudentCreate.model_validate(raw)
            cleaned.append(model.model_dump(exclude={"academic_term"}))
    except PydanticValidationError as exc:
        raise RegistrarSyncError(f"Registrar data validation failed: {exc.errors()[0]['loc']}") from exc

    with get_db() as conn:
        stats = sync_students(conn, cleaned)
        # New records need initial office statuses. An enrollment-status transition must
        # also recompute all offices so LOA always wins over any previous manual decision.
        refresh_ids = stats["inserted_ids"] | stats["status_changed"]
        replaced = recompute_with_audit(conn, student_ids=refresh_ids)
        add_audit_event(
            conn, "REGISTRAR_SYNC", None, "system", "registrar", None, None,
            f"records={len(cleaned)} inserted={stats['inserted']} updated={stats['updated']} "
            f"unchanged={stats['unchanged']} manual_overrides_replaced={len(replaced)}",
        )

    return {
        "received": len(cleaned),
        "inserted": stats["inserted"],
        "updated": stats["updated"],
        "unchanged": stats["unchanged"],
        "total_in_database": _student_count(),
    }


def _student_count():
    from .db import get_db
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
