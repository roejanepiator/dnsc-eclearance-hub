from fastapi import APIRouter, HTTPException, Query
from typing import List
from ..schemas import StudentCreate, StudentResponse, ImportResult, ClearanceResult
from ..db import get_db, save_student, save_clearance_result
from ..clearance import evaluate_clearance
from ..registrar_client import registrar, RegistrarError

router = APIRouter()


def mask_id(sid: str) -> str:
    if not sid or len(sid) < 9:
        return sid
    return sid[:5] + "-***" + sid[-4:]


# ✅ GET /students — NOW reads from LOCAL database
@router.get("")
def list_students(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50)):
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) as count FROM students").fetchone()["count"]
        offset = (page - 1) * size
        students = conn.execute("""
            SELECT student_id, last_name, first_name, program_code,
                   program_name, year_level, status, synced_at
            FROM students
            ORDER BY last_name, first_name
            LIMIT ? OFFSET ?
        """, (size, offset)).fetchall()
        
        masked = []
        for s in students:
            s_dict = dict(s)
            s_dict["student_id"] = mask_id(s_dict["student_id"])
            masked.append(s_dict)
        
        has_next = (offset + size) < total
        
        return {
            "page": page,
            "size": size,
            "total": total,
            "has_next": has_next,
            "data": masked
        }


# ✅ GET /students/{id} — checks LOCAL first, Registrar only as backup
@router.get("/{student_id}")
def get_one_student(student_id: str):
    with get_db() as conn:
        local = conn.execute(
            "SELECT * FROM students WHERE student_id = ?", (student_id,)
        ).fetchone()
        if local:
            return dict(local)
    
    try:
        student = registrar.get_student(student_id)
    except RegistrarError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if student is None:
        raise HTTPException(status_code=404, detail="student not found")
    return student


# ✅ POST /students — keeps your existing logic, just cleaner
@router.post("", status_code=201, response_model=ImportResult)
def import_students(students: List[StudentCreate]):
    results: List[ClearanceResult] = []
    errors: List[str] = []
    saved_count = 0
    cleared_count = 0
    hold_count = 0

    for student in students:
        success, msg = save_student(student)
        if not success:
            errors.append(f"{student.student_id}: {msg}")
            continue
        saved_count += 1

        reasons = evaluate_clearance(student)
        status = "CLEARED" if not reasons else "HOLD"
        if status == "CLEARED":
            cleared_count += 1
        else:
            hold_count += 1

        clearance_result = ClearanceResult(
            student_id=student.student_id,
            status=status,
            reasons=reasons
        )
        results.append(clearance_result)

        save_clearance_result(clearance_result, student.academic_term)

    return ImportResult(
        total_received=len(students),
        saved_count=saved_count,
        rejected_count=len(students) - saved_count,
        cleared_count=cleared_count,
        hold_count=hold_count,
        errors=errors,
        clearance_results=results
    )
