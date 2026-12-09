"""Admin-only import history and scheduled-import trigger (R1, R2, R14)."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from ..config import settings
from ..db import DB_PATH, get_db
from ..registrar_client import RegistrarError
from ..registrar_sync import RegistrarSyncError, sync_registrar_students
from ..security.audit import add_audit_event
from ..security.deps import require_roles
from ..security.validators import ValidationError, validate_int_range
from ..importers.runner import run_drop_folder

router = APIRouter(prefix="/api/v1/imports", tags=["Imports"])
HUB_DIR = Path(__file__).resolve().parents[2]
MANILA = timezone(timedelta(hours=8))


def _run_import_job(run_id: int):
    """Background worker: refresh master records, then run the same importer as the CLI."""
    try:
        sync_registrar_students()
        conn = sqlite3.connect(str(DB_PATH), timeout=30)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            run_drop_folder(
                conn,
                HUB_DIR / "drop_folder",
                HUB_DIR / "archive",
                HUB_DIR / "logs",
                HUB_DIR / "reports",
                (settings.import_hmac_key or settings.hmac_signing_key),
                job_name="api_import",
                existing_run_id=run_id,
            )
        finally:
            conn.close()
    except Exception as exc:
        # The job row was reserved before returning 202, so a failed sync is still visible.
        with get_db() as conn:
            conn.execute(
                "UPDATE job_runs SET finished_at = ?, status = 'FAILED', summary_json = ? WHERE run_id = ?",
                (datetime.now(MANILA).isoformat(timespec="seconds"),
                 json.dumps({"status": "FAILED", "error": type(exc).__name__}), run_id),
            )
            add_audit_event(conn, "IMPORT_RUN_FAILED", None, "system", "job", str(run_id), None,
                            f"background import failed: {type(exc).__name__}")


@router.post("/run", status_code=202)
def trigger_import(background_tasks: BackgroundTasks, user=Depends(require_roles("admin"))):
    with get_db() as conn:
        started = datetime.now(MANILA).isoformat(timespec="seconds")
        run_id = conn.execute(
            "INSERT INTO job_runs (job_name, started_at, status, summary_json) "
            "VALUES ('api_import', ?, 'RUNNING', ?)",
            (started, json.dumps({"state": "QUEUED"})),
        ).lastrowid
        add_audit_event(conn, "IMPORT_RUN_STARTED", user["user_id"], user["role"], "job", str(run_id), None,
                        "Registrar sync followed by signed office imports")
    background_tasks.add_task(_run_import_job, run_id)
    return {"run_id": run_id, "status": "RUNNING"}


@router.get("")
def list_imports(
    page: int = Query(1),
    size: int = Query(20),
    include: str = Query("summary"),
    user=Depends(require_roles("admin")),
):
    try:
        page = validate_int_range(page, 1, 100000, "page")
        size = validate_int_range(size, 1, 50, "size")
        if include not in ("summary", "rejects"):
            raise ValidationError("include", "must be summary or rejects")
    except ValidationError as exc:
        raise HTTPException(400, f"{exc.field}: {exc.message}") from None

    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM import_files").fetchone()[0]
        rows = conn.execute(
            "SELECT import_id, source, filename, sha256, manifest_created, record_count, accepted_rows, "
            "rejected_rows, status, reject_reason, imported_at FROM import_files "
            "ORDER BY import_id DESC LIMIT ? OFFSET ?",
            (size, (page - 1) * size),
        ).fetchall()
        data = []
        for row in rows:
            item = dict(row)
            if include == "rejects":
                item["rejects"] = [
                    {"row_ref": reject[0], "reason_code": reject[1]}
                    for reject in conn.execute(
                        "SELECT row_ref, reason_code FROM import_rejects WHERE import_id = ? ORDER BY reject_id",
                        (item["import_id"],),
                    ).fetchall()
                ]
            data.append(item)
        latest_run = conn.execute(
            "SELECT run_id, job_name, started_at, finished_at, status, summary_json "
            "FROM job_runs ORDER BY run_id DESC LIMIT 1"
        ).fetchone()
        run = dict(latest_run) if latest_run else None
        if run and run["summary_json"]:
            try:
                run["summary"] = json.loads(run.pop("summary_json"))
            except ValueError:
                run["summary"] = None
    return {"page": page, "size": size, "total": total, "has_next": page * size < total,
            "data": data, "latest_run": run}
