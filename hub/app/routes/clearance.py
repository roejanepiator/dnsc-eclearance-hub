from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from ..clearance import clearance_summary, current_term, evaluate_clearance, get_clearance
from ..db import get_db
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.roles import can_set_office_status, can_view_student_clearance
from ..security.slips import revoke_slips_for_student
from ..security.validators import (ValidationError, validate_academic_term, validate_office_code,
                                   validate_program_code, validate_reason, validate_status,
                                   validate_student_id)

router = APIRouter(prefix="/api/v1/clearance", tags=["Clearance"])


class ClearanceEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_id: str
    office_code: str
    status: str
    reason: Optional[str] = None
    academic_term: Optional[str] = None


class OfficeDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str
    reason: Optional[str] = None
    academic_term: Optional[str] = None


class ClearanceSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    program: Optional[str] = None


def _set_office_status(student_id, office_code, status, reason, academic_term, request, user):
    try:
        validate_student_id(student_id)
        validate_status(status)
        reason = validate_reason(reason, required=(status == "HOLD"))
        term = validate_academic_term(academic_term) if academic_term else None
        validate_office_code(office_code)
    except ValidationError as exc:
        raise HTTPException(400, f"{exc.field}: {exc.message}") from None

    if not can_set_office_status(user, office_code):
        with get_db() as conn:
            add_audit_event(conn, "ACCESS_DENIED", user["user_id"], user["role"], "student",
                            student_id, client_ip(request), f"office {office_code}")
        raise HTTPException(403, "Staff can only change their own office")

    with get_db() as conn:
        row = conn.execute("SELECT status FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Student not found")
        active = current_term(conn)
        if term is not None and term != active:
            # A decision saved under another term would be stored but never read: refuse it loudly.
            raise HTTPException(400, f"academic_term must be the active term ({active})")
        if row[0] == "LOA":
            raise HTTPException(409, "LOA students remain on HOLD at all offices with reason ON_LOA")
        result = evaluate_clearance(
            conn=conn, student_id=student_id, office_code=office_code, status=status,
            reason=reason, source="MANUAL", updated_by=user["user_id"], academic_term=term,
        )
        add_audit_event(
            conn, "SIGN_OFF" if status == "CLEARED" else "SET_HOLD",
            user["user_id"], user["role"], "student", student_id, client_ip(request),
            f"office={office_code}" + (f" reason={reason}" if reason else ""),
        )
        if status == "HOLD":
            revoke_slips_for_student(conn, student_id)
        return {
            "ok": True, "message": f"{office_code} status set to {status}",
            "student_id": student_id, "office_code": office_code, "status": status,
            "overall_status": result["overall_status"], "academic_term": result["academic_term"],
        }


@router.post("")
def post_clearance(data: ClearanceEvaluateRequest, request: Request,
                   user=Depends(require_roles("staff", "admin"))):
    return _set_office_status(data.student_id, data.office_code, data.status, data.reason,
                              data.academic_term, request, user)


@router.put("/{student_id}/offices/{office_code}")
def update_office_clearance(student_id: str, office_code: str, data: OfficeDecisionRequest,
                            request: Request, user=Depends(require_roles("staff", "admin"))):
    return _set_office_status(student_id, office_code.upper(), data.status, data.reason,
                              data.academic_term, request, user)


@router.get("/summary")
def get_clearance_summary(program: Optional[str] = None,
                          user=Depends(require_roles("staff", "admin"))):
    if program:
        try:
            program = validate_program_code(program)
        except ValidationError as exc:
            raise HTTPException(400, f"{exc.field}: {exc.message}") from None
    with get_db() as conn:
        return clearance_summary(conn, program=program)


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
            "ok": True, "program": program, "total": counts["total"],
            "cleared": counts["cleared"], "hold": counts["hold"],
            "no_record": counts["no_record"], "by_office": counts["by_office"],
        }


@router.get("/{student_id}")
def get_student_clearance(student_id: str, request: Request,
                          user=Depends(require_roles("student", "staff", "admin"))):
    try:
        validate_student_id(student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    if not can_view_student_clearance(user, student_id):
        raise HTTPException(403, "You can only view your own clearance")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone():
            raise HTTPException(404, "Student not found")
        if user["role"] in ("staff", "admin"):       # office staff looking up a student leave a trace (R16)
            add_audit_event(conn, "VIEW_CLEARANCE", user["user_id"], user["role"], "student",
                            student_id, client_ip(request))
        return get_clearance(conn, student_id)
