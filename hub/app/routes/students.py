from fastapi import APIRouter, HTTPException, Query
from typing import List, Optional

from ..schemas import StudentCreate, ImportResult
from ..db import get_db, save_student
from ..registrar_client import registrar, RegistrarError

router = APIRouter()

def mask_id(sid: str) -> str:
    if not sid or len(sid) < 9:
        return sid
    return sid[:5] + "-***" + sid[-4:]

@router.get("")
def list_students(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50), overall: Optional[str] = None):
    with get_db() as conn:
        base_query = """
            SELECT s.student_id, s.last_name, s.first_name, s.program_code, 
                   COALESCE(c.overall_status, 'HOLD') as overall
            FROM students s
            LEFT JOIN clearance_overall c ON s.student_id = c.student_id
        """
        
        params = []
        if overall:
            base_query += " WHERE COALESCE(c.overall_status, 'HOLD') = ?"
            params.append(overall)
            
        base_query += " ORDER BY s.last_name, s.first_name LIMIT ? OFFSET ?"
        
        offset = (page - 1) * size
        params.extend([size, offset])
        
        students = conn.execute(base_query, tuple(params)).fetchall()
        
        data = []
        for s in students:
            data.append({
                "name": f"{s['last_name']}, {s['first_name']}",
                "student_id": mask_id(s['student_id']),
                "program_code": s['program_code'],
                "overall": s['overall']
            })
            
        total = conn.execute("SELECT COUNT(*) as count FROM students").fetchone()["count"]
        
        return {
            "page": page, "size": size, "total": total, "has_next": (offset + size) < total,
            "data": data
        }

@router.get("/{student_id}")
def get_one_student(student_id: str):
    with get_db() as conn:
        local = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if local:
            return dict(local)
    
    try:
        student = registrar.get_student(student_id)
    except RegistrarError as e:
        raise HTTPException(status_code=502, detail=str(e))
    if student is None:
        raise HTTPException(status_code=404, detail="student not found")
    return student

@router.post("", status_code=201, response_model=ImportResult)
def import_students(students: List[StudentCreate]):
    saved_count = 0
    errors: List[str] = []

    for student in students:
        success, msg = save_student(student)
        if not success:
            errors.append(f"{student.student_id}: {msg}")
            continue
        saved_count += 1

    return ImportResult(
        total_received=len(students), saved_count=saved_count, rejected_count=len(students) - saved_count,
        cleared_count=0, hold_count=0, errors=errors, clearance_results=[],
    )