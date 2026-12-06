from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

from ..db import get_db
from ..clearance import evaluate_clearance, clearance_summary, get_clearance
from ..holidays_client import fetch_and_save_holidays, compute_deadline_for_period

router = APIRouter(prefix="/api/v1/clearance", tags=["Clearance"])

# Models
class ClearanceEvaluateRequest(BaseModel):
    student_id: str
    office_code: str
    status: str
    reason: Optional[str] = None
    source: str = "AUTO"
    academic_term: Optional[str] = None

class OfficeUpdateRequest(BaseModel):
    status: str
    reason: Optional[str] = None

# 1. GET /summary (Changed from POST to match frontend)
@router.get("/summary")
def get_clearance_summary(program: Optional[str] = None):
    with get_db() as conn:
        counts = clearance_summary(conn, program=program)
        return {
            "total_students": counts["total"],
            "cleared": counts["cleared"],
            "hold": counts["hold"]
        }

# 2. POST /clearance (Keep as is)
@router.post("")
def post_clearance(data: ClearanceEvaluateRequest):
    with get_db() as conn:
        if data.office_code.upper() == "OVERALL":
            raise HTTPException(status_code=400, detail="office_code OVERALL is server-computed")
        if data.status not in ("CLEARED", "HOLD"):
            raise HTTPException(status_code=400, detail="status must be CLEARED or HOLD")

        try:
            result = evaluate_clearance(
                conn=conn, student_id=data.student_id, office_code=data.office_code,
                status=data.status, reason=data.reason, source=data.source,
                academic_term=data.academic_term,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        return result

# 3. PUT /clearance/{student_id}/offices/{office} (Added to match frontend)
@router.put("/{student_id}/offices/{office_code}")
def update_office_status(student_id: str, office_code: str, data: OfficeUpdateRequest):
    with get_db() as conn:
        try:
            result = evaluate_clearance(
                conn=conn, student_id=student_id, office_code=office_code,
                status=data.status, reason=data.reason, source="MANUAL"
            )
            return result
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

# 4. GET /clearance/{student_id} (Match frontend expected response)
@router.get("/{student_id}")
def get_student_clearance(student_id: str):
    with get_db() as conn:
        student = conn.execute("SELECT student_id FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not student:
            raise HTTPException(status_code=404, detail="Student not found")
        
        result = get_clearance(conn, student_id)
        if not result:
            raise HTTPException(status_code=500, detail="Could not compute clearance")
            
        # Frontend expects the data directly, not wrapped in {ok: true, data: ...}
        return result

# 5. POST /sync-holidays and /compute-deadline
@router.post("/sync-holidays")
def sync_holidays(year: int = datetime.now().year):
    success = fetch_and_save_holidays(year)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to fetch holidays")
    return {"ok": True, "message": f"Successfully synced holidays for {year}"}

@router.post("/compute-deadline")
def compute_deadline():
    with get_db() as conn:
        period = conn.execute("SELECT period_id, term, nominal_deadline FROM clearance_periods ORDER BY period_id DESC LIMIT 1").fetchone()
        if not period:
            raise HTTPException(status_code=404, detail="No clearance period found")
        final_deadline = compute_deadline_for_period(conn, period["period_id"])
        return {"ok": True, "term": period["term"], "final_deadline": final_deadline}