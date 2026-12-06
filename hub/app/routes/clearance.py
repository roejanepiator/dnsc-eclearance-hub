from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from ..holidays_client import fetch_and_save_holidays, compute_deadline_for_period
from datetime import datetime
from ..db import get_db
from ..clearance import evaluate_clearance, clearance_summary, get_clearance # <-- Added get_clearance here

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
    academic_term: Optional[str] = None  # core logic defaults to latest period


class ClearanceSummaryRequest(BaseModel):
    program: Optional[str] = None


# ─────────────────────────────────────────────
# 🔹 POST /clearance — Set Office Clearance Status
# ─────────────────────────────────────────────
@router.post("")
def post_clearance(data: ClearanceEvaluateRequest):
    with get_db() as conn:
        # OVERALL is server-computed; clients may NOT write it directly.
        if data.office_code.upper() == "OVERALL":
            raise HTTPException(
                status_code=400,
                detail="office_code OVERALL is server-computed and cannot be set directly",
            )

        # Validate office code against signing offices
        valid_office = conn.execute(
            "SELECT code FROM offices WHERE code = ?",
            (data.office_code,),
        ).fetchone()
        if not valid_office:
            raise HTTPException(
                status_code=400, detail=f"Invalid office_code: {data.office_code}"
            )

        # Validate status
        if data.status not in ("CLEARED", "HOLD"):
            raise HTTPException(status_code=400, detail="status must be CLEARED or HOLD")

        # Validate student exists
        student = conn.execute(
            "SELECT student_id FROM students WHERE student_id = ?",
            (data.student_id,),
        ).fetchone()
        if not student:
            raise HTTPException(
                status_code=404, detail=f"Student {data.student_id} not found"
            )

        try:
            result = evaluate_clearance(
                conn=conn,
                student_id=data.student_id,
                office_code=data.office_code,
                status=data.status,
                reason=data.reason,
                source=data.source,
                academic_term=data.academic_term,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        return {
            "ok": True,
            "message": f"{data.office_code} status set to {data.status}",
            "student_id": data.student_id,
            "office_code": data.office_code,
            "status": data.status,
            "overall_status": result["overall_status"],
        }


# ─────────────────────────────────────────────
# 🔹 POST /clearance/summary — Get Summary Report
# ─────────────────────────────────────────────
@router.post("/summary")
def post_clearance_summary(data: ClearanceSummaryRequest):
    with get_db() as conn:
        counts = clearance_summary(conn, program=data.program)
        return {
            "ok": True,
            "program": data.program,
            "total": counts["total"],
            "cleared": counts["cleared"],
            "hold": counts["hold"],
            "no_record": counts["no_record"],
        }

# ─────────────────────────────────────────────
# 🔹 GET /clearance/{student_id} — Get Single Student Report
# ─────────────────────────────────────────────
@router.get("/{student_id}")
def get_student_clearance(student_id: str):
    with get_db() as conn:
        # 1. Check if student exists
        student = conn.execute(
            "SELECT student_id FROM students WHERE student_id = ?", (student_id,)
        ).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail=f"Student {student_id} not found")

        # 2. Get the computed clearance report
        result = get_clearance(conn, student_id)
        
        if not result:
            raise HTTPException(status_code=500, detail="Could not compute clearance")
            
        return {
            "ok": True,
            "data": result
        }

    # ─────────────────────────────────────────────
# 🔹 POST /clearance/sync-holidays — Fetch PH Holidays
# ─────────────────────────────────────────────
@router.post("/sync-holidays")
def sync_holidays(year: int = datetime.now().year):
    success = fetch_and_save_holidays(year)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to fetch holidays from API")
    return {"ok": True, "message": f"Successfully synced holidays for {year}"}


# ─────────────────────────────────────────────
# 🔹 POST /clearance/compute-deadline — Calculate Deadline
# ─────────────────────────────────────────────
@router.post("/compute-deadline")
def compute_deadline():
    with get_db() as conn:
        # Get the latest active clearance period
        period = conn.execute(
            "SELECT period_id, term, nominal_deadline FROM clearance_periods ORDER BY period_id DESC LIMIT 1"
        ).fetchone()
        
        if not period:
            raise HTTPException(status_code=404, detail="No clearance period found")
            
        final_deadline = compute_deadline_for_period(conn, period["period_id"])
        
        if not final_deadline:
            raise HTTPException(status_code=500, detail="Could not compute deadline")
            
        return {
            "ok": True, 
            "term": period["term"],
            "nominal_deadline": period["nominal_deadline"],
            "final_deadline": final_deadline,
            "message": "Deadline computed and saved successfully"
        }