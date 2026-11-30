from fastapi import APIRouter, HTTPException
from ..db import get_db
from ..clearance import get_clearance

router = APIRouter()

@router.get("/{student_id}")
def get_clearance_by_id(student_id: str):
    """
    Get full clearance report for one student.
    Matches API Contract Section 5, Endpoint 4.
    """
    with get_db() as conn:
        result = get_clearance(conn, student_id)
    
    if result is None:
        raise HTTPException(status_code=404, detail="Student not found")
    
    return result
