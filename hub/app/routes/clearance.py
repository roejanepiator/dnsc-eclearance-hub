from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
from ..db import get_db
from ..clearance import get_clearance, evaluate_clearance, clearance_summary

router = APIRouter(prefix="/api/v1/clearance", tags=["Clearance"])


# ─────────────────────────────────────────────
# 📦 Request Models
# ─────────────────────────────────────────────
class ClearanceEvaluateRequest(BaseModel):
    student_id: str
    office_code: str
    status: str  # CLEARED or HOLD
    reason: Optional[str] = None
    source: str = "AUTO"


# ─────────────────────────────────────────────
# 🔹 POST /clearance — Set Office Clearance Status
# ─────────────────────────────────────────────
@router.post("")
def post_clearance(data: ClearanceEvaluateRequest):
    """
    Set clearance status for one office → automatically recalculates OVERALL.
    If ANY office = HOLD → OVERALL becomes HOLD (cannot be overridden).
    """
    with get_db() as conn:
        # Validate office code
        valid_office = conn.execute(
            "SELECT code FROM offices WHERE code = ?",
            (data.office_code,)
        ).fetchone()
        if not valid_office and data.office_code != "OVERALL":
            raise HTTPException(status_code=400, detail=f"Invalid office_code: {data.office_code}")
        
        # Validate status
        if data.status not in ("CLEARED", "HOLD"):
            raise HTTPException(status_code=400, detail="status must be CLEARED or HOLD")
        
        # Validate student exists
        student = conn.execute(
            "SELECT student_id FROM students WHERE student_id = ?",
            (data.student_id,)
        ).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail=f"Student {data.student_id} not found")
        
        result = evaluate_clearance(
            conn=conn,
            student_id=data.student_id,
            office_code=data.office_code,
            status=data.status,
            reason=data.reason,
            source=data.source
        )
        
        return {
            "ok": True,
            "message": f"{data.office_code} status set to {data.status}",
            "student_id": data.student_id,
            "office_code": data.office_code,
            "status": data.status,
            "overall_status": result["overall_status"]
        }


# ─────────────────────────────────────────────
# 🔹 POST /clearance_summary — Get Summary Report
# ─────────────────────────────────────────────
@router.post("/summary")
def post_clearance_summary(program: Optional[str] = None):
    """
    Return clearance counts: total, cleared, hold, no_record.
    Optionally filter by program code via query param.
    """
    with get_db() as conn:
        counts = clearance_summary(conn, program=program)
        return {
            "ok": True,
            "program": program,
            "total": counts["total"],
            "cleared": counts["cleared"],
            "hold": counts["hold"],
            "no_record": counts["no_record"]
        }
