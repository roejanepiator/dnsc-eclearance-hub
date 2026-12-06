from pydantic import BaseModel, Field, EmailStr
from typing import List, Literal, Optional
from datetime import date


class StudentCreate(BaseModel):
    """Data coming from Elena's importers"""
    student_id: str = Field(..., pattern=r"^[0-9]{4}-[0-9]{5}$", description="e.g. 2023-59928")
    last_name: str = Field(..., min_length=1, max_length=100)
    first_name: str = Field(..., min_length=1, max_length=100)
    middle_initial: Optional[str] = Field(None, max_length=5)
    program_code: str = Field(..., pattern=r"^[A-Z]{2,12}$")
    program_name: str = Field(..., max_length=150)
    year_level: int = Field(ge=1, le=6)
    email: EmailStr
    academic_term: str = Field(..., max_length=20, description="e.g. 2026-1")
    status: Literal["ENROLLED", "LOA"] = "ENROLLED"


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
