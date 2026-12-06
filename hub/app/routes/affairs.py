from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from ..db import get_db
from datetime import datetime

router = APIRouter(prefix="/api/v1/affairs", tags=["Affairs"])

class AffairsRecordRequest(BaseModel):
    student_id: str
    record_type: str
    description: str
    outstanding: bool = True

@router.post("/records")
def add_affairs_record(data: AffairsRecordRequest):
    with get_db() as conn:
        # Dummy user_id for now since auth is mocked
        conn.execute(
            """INSERT INTO affairs_records 
               (student_id, record_type, description, outstanding, entered_by, entered_at) 
               VALUES (?, ?, ?, ?, 1, datetime('now'))""",
            (data.student_id, data.record_type, data.description, 1 if data.outstanding else 0)
        )
        conn.commit()
        return {"ok": True, "message": "Record added"}