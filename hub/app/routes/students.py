from fastapi import APIRouter, Depends, HTTPException, Query, Request
from typing import List, Optional

from ..schemas import StudentCreate, ImportResult
from ..db import get_db, save_student
from ..registrar_client import registrar, RegistrarError
from ..security.audit import add_audit_event
from ..security.deps import allow_query, client_ip, require_roles
from ..security.masking import mask_student_id as mask_id
from ..security.validators import ValidationError, validate_student_id

router = APIRouter()

# ✅ GET /students — reads from LOCAL database (with clearance status)
# Added "overall" to the allow_query list so the frontend can filter by status
@router.get("", dependencies=[Depends(require_roles("staff", "admin")),
                               Depends(allow_query("page", "size", "overall"))])
def list_students(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=50), overall: Optional[str] = None):
    with get_db() as conn:
        base_query = """
            SELECT s.student_id, s.last_name, s.first_name, s.program_code,
                   s.program_name, s.year_level, s.status, s.synced_at,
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

        masked = []
        for s in students:
            s_dict = dict(s)
            s_dict["student_id"] = mask_id(s_dict["student_id"])
            masked.append(s_dict)

        # We need the total count for pagination
        count_query = "SELECT COUNT(*) as count FROM students s LEFT JOIN clearance_overall c ON s.student_id = c.student_id"
        count_params = []
        if overall:
            count_query += " WHERE COALESCE(c.overall_status, 'HOLD') = ?"
            count_params.append(overall)
        
        total = conn.execute(count_query, tuple(count_params)).fetchone()["count"]

        return {
            "page": page,
            "size": size,
            "total": total,
            "has_next": (offset + size) < total,
            "data": masked,
        }

# ✅ GET /students/{id} — checks LOCAL first, Registrar only as backup
@router.get("/{student_id}")
def get_one_student(student_id: str, request: Request,
                    user=Depends(require_roles("staff", "admin"))):
    try:
        validate_student_id(student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    with get_db() as conn:
        add_audit_event(conn, "VIEW_STUDENT", user["user_id"], user["role"], "student",
                        student_id, client_ip(request))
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

# ✅ POST /students — bulk import from Registrar sync.
@router.post("", status_code=201, response_model=ImportResult)
def import_students(students: List[StudentCreate], user=Depends(require_roles("admin"))):
    saved_count = 0
    errors: List[str] = []

    for student in students:
        success, msg = save_student(student)
        if not success:
            errors.append(f"{student.student_id}: {msg}")
            continue
        saved_count += 1

    return ImportResult(
        total_received=len(students),
        saved_count=saved_count,
        rejected_count=len(students) - saved_count,
        cleared_count=0,
        hold_count=0,
        errors=errors,
        clearance_results=[],
    )