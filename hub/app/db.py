import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

from .schemas import StudentCreate


# ─────────────────────────────────────────────
# 📁 PATHS — aligned with team agreement
# ─────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent  # hub/ folder
DB_PATH = BASE_DIR / "hub_db.sqlite"               # DB file at project root
SCHEMA_PATH = BASE_DIR / "db" / "schema.sql"


# ─────────────────────────────────────────────
# 🔌 CONNECTION HELPERS
# ─────────────────────────────────────────────
@contextmanager
def get_db():
    """Get a database connection — use with 'with' statement"""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")   # B5: enforce FKs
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
    conn.execute("PRAGMA foreign_keys = ON")   # B5
    return conn


# ─────────────────────────────────────────────
# 🗄️ DATABASE INIT
# ─────────────────────────────────────────────
def init_db(force: bool = False):
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"schema.sql not found at {SCHEMA_PATH}")

    if DB_PATH.exists() and not force:
        print(f"✅ Database already exists at {DB_PATH}")
        return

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
    """Bulk insert student data from Registrar (auto-fills synced_at)."""
    now = datetime.now().isoformat()
    with get_db() as db:
        for s in students_data:
            db.execute("""
                INSERT OR REPLACE INTO students 
                (student_id, last_name, first_name, middle_initial, program_code,
                 program_name, year_level, email, status, synced_at)
                VALUES (:student_id, :last_name, :first_name, :middle_initial, :program_code,
                        :program_name, :year_level, :email, :status, :synced_at)
            """, {**s, "synced_at": s.get("synced_at", now)})
    print(f"✅ Seeded {len(students_data)} students")


def get_all_students(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Fetch all students from local DB"""
    with get_db() as db:
        if limit is not None:
            cursor = db.execute(
                "SELECT * FROM students ORDER BY last_name, first_name LIMIT ?",
                (limit,),
            )
        else:
            cursor = db.execute("SELECT * FROM students ORDER BY last_name, first_name")
        return [dict(row) for row in cursor.fetchall()]


def get_student(student_id: str) -> Optional[Dict[str, Any]]:
    with get_db() as db:
        cursor = db.execute(
            "SELECT * FROM students WHERE student_id = ?", (student_id,)
        )
        row = cursor.fetchone()
        return dict(row) if row else None

def save_student(student: StudentCreate) -> tuple[bool, str]:
    """
    Save student — upsert against current schema.
    students has NO academic_term/created_at/updated_at columns.
    synced_at is set to now on every save.
    """
    conn = get_db_connection()
    try:
        now = datetime.now().isoformat()
        existing = conn.execute(
            "SELECT 1 FROM students WHERE student_id = ?", (student.student_id,)
        ).fetchone()

        if existing:
            conn.execute("""
                UPDATE students SET
                    last_name=?, first_name=?, middle_initial=?, program_code=?,
                    program_name=?, year_level=?, email=?, status=?, synced_at=?
                WHERE student_id=?
            """, (
                student.last_name, student.first_name, student.middle_initial,
                student.program_code, student.program_name, student.year_level,
                student.email, student.status, now,
                student.student_id,
            ))
            conn.commit()
            return True, "Updated"
        else:
            conn.execute("""
                INSERT INTO students 
                (student_id, last_name, first_name, middle_initial, program_code,
                 program_name, year_level, email, status, synced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                student.student_id, student.last_name, student.first_name,
                student.middle_initial, student.program_code, student.program_name,
                student.year_level, student.email, student.status, now,
            ))
            conn.commit()
            return True, "Saved"
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()