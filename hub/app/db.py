import os
import sqlite3
from contextlib import contextmanager
from typing import Optional, List, Dict, Any
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional
from .schemas import StudentCreate, ClearanceResult

# Database file path — stored in project root
BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "app.db"
SCHEMA_PATH = BASE_DIR / "app" / "schema.sql"


@contextmanager
def get_db():
    """Get a database connection — use with 'with' statement"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row  # So rows act like dicts
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(force: bool = False):
    """Create tables from schema.sql — run once at startup"""
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"schema.sql not found at {SCHEMA_PATH}")
    
    # Skip if DB already exists unless forced
    if DB_PATH.exists() and not force:
        print(f"✅ Database already exists at {DB_PATH}")
        return
    
    # Read and execute schema
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema = f.read()
    
    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.executescript(schema)
        print(f"✅ Database initialized at {DB_PATH}")
    finally:
        conn.close()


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

def get_db_connection():
    conn = sqlite3.connect('app.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Create tables if they don't exist — runs on startup"""
    conn = get_db_connection()
    cursor = conn.cursor()

# Students table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS students (
            student_id TEXT PRIMARY KEY,
            last_name TEXT NOT NULL,
            first_name TEXT NOT NULL,
            middle_initial TEXT,
            program_code TEXT NOT NULL,
            program_name TEXT NOT NULL,
            year_level INTEGER NOT NULL,
            email TEXT NOT NULL,
            academic_term TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Clearance table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clearance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            academic_term TEXT NOT NULL,
            status TEXT NOT NULL,
            checked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            UNIQUE(student_id, academic_term)
        )
    ''')
    
    conn.commit()
    conn.close()

def save_student(student: StudentCreate) -> tuple[bool, str]:
    """Save student — returns (success, message)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        now = datetime.now().isoformat()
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
                datetime.now().isoformat(), student.student_id
            ))
            conn.commit()
            return True, "Updated"
        except Exception as e:
            return False, str(e)
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()

def save_clearance_result(result: ClearanceResult, academic_term: str):
    """Save clearance check result"""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT OR REPLACE INTO clearance 
            (student_id, academic_term, status)
            VALUES (?, ?, ?)
        ''', (result.student_id, academic_term, result.status))
        conn.commit()
    finally:
        conn.close()