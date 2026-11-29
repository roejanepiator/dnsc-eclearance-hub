from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
from datetime import date


class StudentCreate(BaseModel):
    """Data coming from Elena's importers"""
    student_id: str = Field(..., description="e.g. 2023-59928")
    last_name: str
    first_name: str
    middle_initial: Optional[str] = None
    program_code: str
    program_name: str
    year_level: int = Field(ge=1, le=6)
    email: EmailStr
    academic_term: str = Field(..., description="e.g. 2026-1")
    status: str = "ENROLLED"


class StudentResponse(StudentCreate):
    """What we return after saving"""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ClearanceResult(BaseModel):
    student_id: str
    status: str  # CLEARED or HOLD
    reasons: List[str] = []


class ImportResult(BaseModel):
    """Final summary for the importer"""
    total_received: int
    saved_count: int
    rejected_count: int
    cleared_count: int
    hold_count: int
    errors: List[str] = []
    clearance_results: List[ClearanceResult] = []
