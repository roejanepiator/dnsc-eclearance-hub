from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from ..clearance import clearance_summary, evaluate_clearance, get_clearance
from ..db import get_db
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.roles import can_set_office_status, can_view_student_clearance
from ..security.slips import revoke_slips_for_student
from ..security.validators import (ValidationError, validate_academic_term, validate_office_code,
                                   validate_program_code, validate_reason, validate_status,
                                   validate_student_id)

router = APIRouter(prefix="/api/v1/clearance", tags=["Clearance"])


# ─────────────────────────────────────────────
# 📦 Request Models (extra fields are rejected: allow-list, R11)
# ─────────────────────────────────────────────
class ClearanceEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: str
    office_code: str
    status: str  # CLEARED or HOLD
    reason: Optional[str] = None
    academic_term: Optional[str] = None  # core logic defaults to latest period


class ClearanceSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program: Optional[str] = None


# ─────────────────────────────────────────────
# 🔹 POST /clearance: office staff sign off or put a hold (R12, R16)
# ─────────────────────────────────────────────
@router.post("")
def post_clearance(data: ClearanceEvaluateRequest, request: Request,
                   user=Depends(require_roles("staff", "admin"))):
    try:
        validate_student_id(data.student_id)
        validate_status(data.status)
        reason = validate_reason(data.reason, required=(data.status == "HOLD"))
        term = validate_academic_term(data.academic_term) if data.academic_term else None
        if data.office_code.upper() == "OVERALL":
            raise HTTPException(
                status_code=400,
                detail="office_code OVERALL is server-computed and cannot be set directly",
            )
        validate_office_code(data.office_code)
    except ValidationError as exc:
        raise HTTPException(400, f"{exc.field}: {exc.message}") from None

    # Staff may only act for their own office; admin for any.
    if not can_set_office_status(user, data.office_code):
        with get_db() as conn:
            add_audit_event(conn, "ACCESS_DENIED", user["user_id"], user["role"], "student",
                            data.student_id, client_ip(request), f"office {data.office_code}")
        raise HTTPException(403, "Staff can only change their own office")

    with get_db() as conn:
        if not conn.execute("SELECT student_id FROM students WHERE student_id = ?",
                            (data.student_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Student not found")
        try:
            result = evaluate_clearance(
                conn=conn,
                student_id=data.student_id,
                office_code=data.office_code,
                status=data.status,
                reason=reason,
                source="MANUAL",                 # the client cannot choose the source
                updated_by=user["user_id"],
                academic_term=term,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        # Who, what, when (R16)
        add_audit_event(conn, "SIGN_OFF" if data.status == "CLEARED" else "SET_HOLD",
                        user["user_id"], user["role"], "student", data.student_id, client_ip(request),
                        f"office={data.office_code}" + (f" reason={reason}" if reason else ""))
        if data.status == "HOLD":
            revoke_slips_for_student(conn, data.student_id)   # an old slip must not outlive a new hold

        return {
            "ok": True,
            "message": f"{data.office_code} status set to {data.status}",
            "student_id": data.student_id,
            "office_code": data.office_code,
            "status": data.status,
            "overall_status": result["overall_status"],
        }


# ─────────────────────────────────────────────
# 🔹 POST /clearance/summary: staff and admin only
# ─────────────────────────────────────────────
@router.post("/summary")
def post_clearance_summary(data: ClearanceSummaryRequest,
                           user=Depends(require_roles("staff", "admin"))):
    try:
        program = validate_program_code(data.program) if data.program else None
    except ValidationError as exc:
        raise HTTPException(400, f"{exc.field}: {exc.message}") from None
    with get_db() as conn:
        counts = clearance_summary(conn, program=program)
        return {
            "ok": True,
            "program": program,
            "total": counts["total"],
            "cleared": counts["cleared"],
            "hold": counts["hold"],
            "no_record": counts["no_record"],
        }


# ─────────────────────────────────────────────
# 🔹 GET /clearance/{student_id}: students see only their own (R12)
# Declared AFTER the fixed paths above so "summary" is never read as a student ID.
# ─────────────────────────────────────────────
@router.get("/{student_id}")
def get_student_clearance(student_id: str, user=Depends(require_roles("student", "staff", "admin"))):
    try:
        validate_student_id(student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    if not can_view_student_clearance(user, student_id):
        raise HTTPException(403, "You can only view your own clearance")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone():
            raise HTTPException(404, "Student not found")
        return get_clearance(conn, student_id)
