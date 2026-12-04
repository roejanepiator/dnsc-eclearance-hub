import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

from .schemas import StudentCreate, ClearanceResult


# ─────────────────────────────────────────────
# 📁 PATHS — aligned with team agreement
# ─────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent  # hub/ folder
DB_PATH = BASE_DIR / "hub_db.sqlite"               # DB file at project root
SCHEMA_PATH = BASE_DIR / "db" / "schema.sql"      # ✅ Correct schema location


# ─────────────────────────────────────────────
# 🔌 CONNECTION HELPER
# ─────────────────────────────────────────────
@contextmanager
def get_db():
    """Get a database connection — use with 'with' statement"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row  # Rows act like dicts
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db_connection():
    """Standalone connection — for quick direct access"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


# ─────────────────────────────────────────────
# 🗄️ DATABASE INIT — uses db/schema.sql
# ─────────────────────────────────────────────
def init_db(force: bool = False):
    """Create tables from the team schema — run once at startup"""
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"schema.sql not found at {SCHEMA_PATH}")
    
    # Skip if DB already exists unless forced
    if DB_PATH.exists() and not force:
        print(f"✅ Database already exists at {DB_PATH}")
        return
    
    # Read and execute the full schema
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema = f.read()
    
    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.executescript(schema)
        print(f"✅ Database initialized from db/schema.sql at {DB_PATH}")
    finally:
        conn.close()


# ─────────────────────────────────────────────
# 📋 STUDENT OPERATIONS
# ─────────────────────────────────────────────
def seed_students(students_data: List[Dict[str, Any]]):
    """Bulk insert student data from Registrar"""
    with get_db() as db:
        for s in students_data:
            db.execute("""
                INSERT OR REPLACE INTO students 
                (student_id, program_code, year_level, status, first_name, last_name)
                VALUES (:student_id, :program_code, :year_level, :status, :first_name, :last_name)
            """, s)
    print(f"✅ Seeded {len(students_data)} students")


def get_all_students(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Fetch all students from local DB"""
    with get_db() as db:
        cursor = db.execute("SELECT * FROM students ORDER BY last_name, first_name")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]


def get_student(student_id: str) -> Optional[Dict[str, Any]]:
    """Fetch one student by ID"""
    with get_db() as db:
        cursor = db.execute("SELECT * FROM students WHERE student_id = ?", (student_id,))
        row = cursor.fetchone()
        return dict(row) if row else None


def save_student(student: StudentCreate) -> tuple[bool, str]:
    """Save student — returns (success, message)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    
    try:
        cursor.execute('''
            INSERT INTO students 
            (student_id, last_name, first_name, middle_initial, program_code,
             program_name, year_level, email, academic_term, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            student.student_id,
            student.last_name,
            student.first_name,
            student.middle_initial,
            student.program_code,
            student.program_name,
            student.year_level,
            student.email,
            student.academic_term,
            student.status,
            now,
            now
        ))
        conn.commit()
        return True, "Saved"
    except sqlite3.IntegrityError:
        # Duplicate — update instead
        try:
            cursor.execute('''
                UPDATE students SET
                    last_name=?, first_name=?, middle_initial=?, program_code=?,
                    program_name=?, year_level=?, email=?, academic_term=?,
                    status=?, updated_at=?
                WHERE student_id=?
            ''', (
                student.last_name, student.first_name, student.middle_initial,
                student.program_code, student.program_name, student.year_level,
                student.email, student.academic_term, student.status,
                now, student.student_id
            ))
            conn.commit()
            return True, "Updated"
        except Exception as e:
            return False, str(e)
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


# ─────────────────────────────────────────────
# ✅ CLEARANCE OPERATIONS
# ─────────────────────────────────────────────
def save_clearance_result(result: ClearanceResult, academic_term: str):
    """Save clearance check result — includes academic_term per schema"""
    conn = get_db_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    try:
        cursor.execute('''
            INSERT OR REPLACE INTO clearance_status
            (student_id, office_code, academic_term, status, reason, source,
             updated_by, created_at, updated_at)
            VALUES (?, 'OVERALL', ?, ?, NULL, 'AUTO', NULL,
                    COALESCE(
                        (SELECT created_at FROM clearance_status
                         WHERE student_id = ? AND office_code = 'OVERALL' AND academic_term = ?),
                        ?
                    ),
                    ?)
        ''', (result.student_id, academic_term, result.status,
              result.student_id, academic_term, now, now))
        conn.commit()
    except Exception as e:
        print(f"Warning: could not save to clearance_status - {e}")
    finally:
        conn.close()