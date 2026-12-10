from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from ..db import get_db
from datetime import datetime
from ..security.deps import require_roles, client_ip
from ..security.audit import add_audit_event
from ..security.validators import ValidationError, validate_student_id

router = APIRouter(prefix="/api/v1/affairs", tags=["Affairs"])

class AffairsRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: str
    record_type: str
    description: str
    outstanding: bool = True

@router.post("/records")
def add_affairs_record(data: AffairsRecordRequest, request: Request, 
                       user=Depends(require_roles("staff", "admin"))):
    # Only STUDENT_AFFAIRS staff or admin can add these
    if user["role"] == "staff" and user["office"] != "STUDENT_AFFAIRS":
        raise HTTPException(403, "Only Student Affairs staff can add records")

    try:
        validate_student_id(data.student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None

    if data.record_type not in ("EQUIPMENT", "ORG_MEMBERSHIP"):
        raise HTTPException(400, "Invalid record_type")
    if not data.description or len(data.description) > 200:
        raise HTTPException(400, "Description must be 1-200 characters")

    with get_db() as conn:
        student = conn.execute("SELECT student_id FROM students WHERE student_id = ?", (data.student_id,)).fetchone()
        if not student:
            raise HTTPException(404, "Student not found")

        conn.execute(
            """INSERT INTO affairs_records 
               (student_id, record_type, description, outstanding, entered_by, entered_at) 
               VALUES (?, ?, ?, ?, ?, datetime('now'))""",
            (data.student_id, data.record_type, data.description, 1 if data.outstanding else 0, user["user_id"])
        )
        add_audit_event(conn, "ADD_AFFAIRS_RECORD", user["user_id"], user["role"], "student", 
                        data.student_id, client_ip(request), f"type={data.record_type}")
        conn.commit()
        
        return {"ok": True, "message": "Record added successfully"}