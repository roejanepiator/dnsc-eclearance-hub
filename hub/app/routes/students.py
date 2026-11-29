from fastapi import APIRouter, HTTPException, Query
from ..registrar_client import RegistrarClient, RegistrarError
from fastapi import APIRouter, HTTPException, Query
from typing import List
from ..schemas import StudentCreate, StudentResponse, ImportResult, ClearanceResult
from ..db import save_student, save_clearance_result
from ..clearance import evaluate_clearance
from ..registrar_client import registrar, RegistrarError

router = APIRouter()
registrar = RegistrarClient()


def mask_id(sid: str) -> str:
    if not sid or len(sid) < 8:
        return sid
    return sid[:4] + "-***" + sid[-4:]


@router.get("")
def list_students(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50)):
    try:
        all_students = registrar.get_all_students()
        
        masked_students = []
        for s in all_students:
            masked = s.copy()
            masked["student_id"] = mask_id(s["student_id"])
            masked_students.append(masked)
        
        total = len(masked_students)
        start = (page - 1) * size
        end = start + size
        paginated = masked_students[start:end]
        
        return {
            "page": page,
            "size": size,
            "total": total,
            "has_next": end < total,
            "data": paginated
        }
    except RegistrarError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/{student_id}")
def get_one_student(student_id: str):
    try:
        student = registrar.get_student(student_id)
    except RegistrarError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if student is None:
        raise HTTPException(status_code=404, detail="student not in Registrar masterlist")
    return student

@router.post("", status_code=201, response_model=ImportResult)
def import_students(students: List[StudentCreate]):
    
    results: List[ClearanceResult] = []
    errors: List[str] = []
    saved_count = 0
    cleared_count = 0
    hold_count = 0

    for student in students:
        # 1. Save student to database
        success, msg = save_student(student)
        if not success:
            errors.append(f"{student.student_id}: {msg}")
            continue
        
        saved_count += 1

        # 2. Get full student record from Registrar for clearance rules
        try:
            registrar_data = registrar.get_student(student.student_id)
        except RegistrarError:
            registrar_data = {
                "student_id": student.student_id,
                "status": student.status
            }

        # 3. Evaluate clearance
        reasons = evaluate_clearance(registrar_data)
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

        # 4. Save clearance result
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
