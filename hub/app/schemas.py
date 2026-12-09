from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StudentCreate(BaseModel):
    """Validated Registrar student record. academic_term is accepted for legacy clients only."""
    model_config = ConfigDict(extra="forbid")
    student_id: str = Field(..., pattern=r"^[0-9]{4}-[0-9]{5}$", description="e.g. 2023-59928")
    last_name: str = Field(..., min_length=1, max_length=100)
    first_name: str = Field(..., min_length=1, max_length=100)
    middle_initial: Optional[str] = Field(None, max_length=5)
    program_code: str = Field(..., pattern=r"^[A-Z]{2,12}$")
    program_name: Optional[str] = Field(None, max_length=150)
    year_level: Optional[int] = Field(None, ge=1, le=6)
    email: Optional[EmailStr] = None
    academic_term: Optional[str] = Field(None, max_length=20)
    status: Literal["ENROLLED", "LOA"] = "ENROLLED"


class StudentResponse(StudentCreate):
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ClearanceResult(BaseModel):
    student_id: str
    status: str
    reasons: List[str] = Field(default_factory=list)


class ImportResult(BaseModel):
    total_received: int
    saved_count: int
    rejected_count: int
    cleared_count: int
    hold_count: int
    errors: List[str] = Field(default_factory=list)
    clearance_results: List[ClearanceResult] = Field(default_factory=list)
