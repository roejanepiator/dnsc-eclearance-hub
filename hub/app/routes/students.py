from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..clearance import get_clearance, recompute_with_audit
from ..db import get_db, sync_students
from ..schemas import StudentCreate, ImportResult
from ..security.audit import add_audit_event
from ..security.deps import allow_query, client_ip, require_roles
from ..security.masking import mask_student_id as mask_id
from ..security.validators import ValidationError, validate_program_code, validate_student_id

router = APIRouter()


@router.get("", dependencies=[Depends(require_roles("staff", "admin")),
                               Depends(allow_query("page", "size", "overall", "program", "status"))])
def list_students(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
    overall: Optional[str] = None,
    program: Optional[str] = None,
    status: Optional[str] = None,
):
    if overall is not None and overall not in ("CLEARED", "HOLD"):
        raise HTTPException(400, "overall must be CLEARED or HOLD")
    if status is not None and status not in ("ENROLLED", "LOA"):
        raise HTTPException(400, "status must be ENROLLED or LOA")
    if program is not None:
        try:
            validate_program_code(program)
        except ValidationError as exc:
            raise HTTPException(400, exc.message) from None

    conditions, params = [], []
    if overall:
        conditions.append("COALESCE(c.overall_status, 'HOLD') = ?")
        params.append(overall)
    if program:
        conditions.append("s.program_code = ?")
        params.append(program)
    if status:
        conditions.append("s.status = ?")
        params.append(status)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""

    with get_db() as conn:
        base = (
            " FROM students s LEFT JOIN clearance_overall c ON s.student_id = c.student_id" + where
        )
        total = conn.execute("SELECT COUNT(*)" + base, tuple(params)).fetchone()[0]
        rows = conn.execute(
            "SELECT s.student_id, s.last_name, s.first_name, s.middle_initial, s.program_code, "
            "s.program_name, s.year_level, s.status, s.synced_at, "
            "COALESCE(c.overall_status, 'HOLD') AS overall" + base +
            " ORDER BY s.last_name, s.first_name, s.student_id LIMIT ? OFFSET ?",
            tuple(params) + (size, (page - 1) * size),
        ).fetchall()
    data = []
    for row in rows:
        item = dict(row)
        item["student_id"] = mask_id(item["student_id"])
        item["name"] = f"{item.pop('last_name').upper()}, {item.pop('first_name')}" + (
            f" {item.pop('middle_initial')}." if item.get("middle_initial") else ""
        )
        # Ensure the optional middle_initial key is not leaked as a separate field.
        item.pop("middle_initial", None)
        data.append(item)
    return {"page": page, "size": size, "total": total,
            "has_next": page * size < total, "data": data}


@router.get("/{student_id}")
def get_one_student(student_id: str, request: Request,
                    user=Depends(require_roles("staff", "admin"))):
    try:
        validate_student_id(student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    with get_db() as conn:
        local = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if local is None:
            raise HTTPException(status_code=404, detail="student not found")
        add_audit_event(conn, "VIEW_STUDENT", user["user_id"], user["role"], "student",
                        student_id, client_ip(request))
        result = dict(local)
        result["clearance"] = get_clearance(conn, student_id)
        return result


@router.post("", status_code=201, response_model=ImportResult)
def import_students(students: List[StudentCreate], user=Depends(require_roles("admin"))):
    """Administrative bulk upsert. Normal scheduled sync uses scripts/sync_registrar.py."""
    try:
        payload = [student.model_dump(exclude={"academic_term"}) for student in students]
        with get_db() as conn:
            stats = sync_students(conn, payload)
            recompute_with_audit(conn, student_ids=stats["inserted_ids"] | stats["status_changed"])
        saved = stats["inserted"] + stats["updated"] + stats["unchanged"]
        return ImportResult(
            total_received=len(students), saved_count=saved, rejected_count=0,
            cleared_count=0, hold_count=0, errors=[], clearance_results=[],
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
