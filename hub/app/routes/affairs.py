"""Student Affairs records: staff for Student Affairs and admins only."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..clearance import recompute_with_audit
from ..db import get_db
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.roles import can_set_office_status
from ..security.validators import ValidationError, validate_student_id

router = APIRouter(prefix="/api/v1/affairs", tags=["Affairs"])


class AffairsRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: str
    record_type: str
    description: str = Field(..., min_length=1, max_length=200)
    outstanding: bool = True


@router.post("/records", status_code=201)
def add_affairs_record(data: AffairsRecordRequest, request: Request,
                      user=Depends(require_roles("staff", "admin"))):
    if not can_set_office_status(user, "STUDENT_AFFAIRS"):
        raise HTTPException(403, "Only Student Affairs staff or an admin may manage these records")
    try:
        validate_student_id(data.student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    if data.record_type not in ("ORG_MEMBERSHIP", "EQUIPMENT"):
        raise HTTPException(400, "record_type must be ORG_MEMBERSHIP or EQUIPMENT")
    if not data.description.strip():
        raise HTTPException(400, "description is required")

    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM students WHERE student_id = ?", (data.student_id,)).fetchone():
            raise HTTPException(404, "Student not found")
        cur = conn.execute(
            "INSERT INTO affairs_records "
            "(student_id, record_type, description, outstanding, entered_by, entered_at) "
            "VALUES (?, ?, ?, ?, ?, datetime('now'))",
            (data.student_id, data.record_type, data.description.strip(),
             1 if data.outstanding else 0, user["user_id"]),
        )
        recompute_with_audit(conn, student_ids={data.student_id},
                             changed={"STUDENT_AFFAIRS": {data.student_id}})
        add_audit_event(conn, "AFFAIRS_RECORD_ADDED", user["user_id"], user["role"], "student",
                        data.student_id, client_ip(request),
                        f"record_type={data.record_type} outstanding={int(data.outstanding)}")
        return {"ok": True, "record_id": cur.lastrowid, "student_id": data.student_id}
