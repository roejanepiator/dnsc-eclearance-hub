import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any

from .schemas import StudentCreate

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "hub_db.sqlite"
SCHEMA_PATH = BASE_DIR / "db" / "schema.sql"


def _connect():
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def get_db():
    """Open a transaction-scoped connection with foreign keys enabled."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db_connection():
    """Return a standalone connection; callers are responsible for closing it."""
    return _connect()



def _migrate_staff_offices():
    """Separate staff account offices from the three clearance-signing offices.

    Older starter-kit databases pointed users.office_code at `offices`, which represents
    only the three offices with clearance decisions. The Registrar may export reports but
    must not increase the clearance office count, so users now reference staff_offices.
    """
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS staff_offices ("
            "code TEXT PRIMARY KEY CHECK (code IN ("
            "'LIBRARY','ACCOUNTING','STUDENT_AFFAIRS','REGISTRAR')), "
            "name TEXT NOT NULL);"
            "INSERT OR IGNORE INTO staff_offices(code, name) VALUES "
            "('LIBRARY','Library'), ('ACCOUNTING','Accounting'), "
            "('STUDENT_AFFAIRS','Student Affairs'), ('REGISTRAR','Registrar');"
        )
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        users_sql = (row[0] or "").upper() if row else ""
        if "REFERENCES OFFICES(CODE)" in users_sql:
            conn.executescript(
                "BEGIN IMMEDIATE;"
                "CREATE TABLE users_migration ("
                "user_id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "username TEXT NOT NULL UNIQUE, "
                "password_hash TEXT NOT NULL, "
                "role TEXT NOT NULL CHECK (role IN ('student','staff','admin')), "
                "office_code TEXT REFERENCES staff_offices(code), "
                "student_id TEXT REFERENCES students(student_id), "
                "is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)), "
                "failed_attempts INTEGER NOT NULL DEFAULT 0, "
                "locked_until TEXT, "
                "created_at TEXT NOT NULL, "
                "CHECK (role <> 'staff' OR office_code IS NOT NULL), "
                "CHECK (role <> 'student' OR student_id IS NOT NULL));"
                "INSERT INTO users_migration SELECT * FROM users;"
                "DROP TABLE users;"
                "ALTER TABLE users_migration RENAME TO users;"
                "COMMIT;"
            )
        conn.execute("PRAGMA foreign_keys = ON")
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Staff-office migration caused foreign-key issues: {violations[:5]}")
    except Exception:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()

def init_db(force: bool = False):
    """Initialize a new database and apply safe, additive migrations to existing databases."""
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"schema.sql not found at {SCHEMA_PATH}")

    if not DB_PATH.exists():
        conn = sqlite3.connect(str(DB_PATH))
        try:
            conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            print(f"✅ Database initialized from db/schema.sql at {DB_PATH}")
        finally:
            conn.close()
    elif force:
        raise RuntimeError("Refusing to overwrite an existing database. Back it up and migrate explicitly.")
    else:
        print(f"✅ Database already exists at {DB_PATH}")

    _migrate_staff_offices()

    # Enforce the team's one-Library-record-per-student rule on databases created
    # before the UNIQUE constraint was added to schema.sql. Never delete duplicates
    # automatically; report them for manual reconciliation instead.
    conn = _connect()
    try:
        duplicates = conn.execute(
            "SELECT student_id, COUNT(*) AS n FROM library_records "
            "GROUP BY student_id HAVING COUNT(*) > 1 LIMIT 10"
        ).fetchall()
        if duplicates:
            ids = ", ".join(f"{r['student_id']} ({r['n']})" for r in duplicates)
            raise RuntimeError(
                "Cannot apply the one-Library-record-per-student constraint; "
                f"resolve these existing duplicates first: {ids}"
            )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_library_records_student "
            "ON library_records(student_id)"
        )
        conn.commit()
    finally:
        conn.close()


def _student_values(student: Dict[str, Any], synced_at: str):
    required = ("student_id", "last_name", "first_name", "program_code", "status")
    missing = [field for field in required if not student.get(field)]
    if missing:
        raise ValueError(f"student record is missing required field(s): {', '.join(missing)}")
    sid = str(student["student_id"]).strip()
    if len(sid) != 10 or sid[4] != "-" or not sid[:4].isdigit() or not sid[5:].isdigit():
        raise ValueError(f"invalid Registrar student_id: {sid}")
    if student["status"] not in ("ENROLLED", "LOA"):
        raise ValueError(f"invalid status for {sid}: {student['status']!r}")
    year_level = student.get("year_level")
    if year_level is not None and (not isinstance(year_level, int) or not 1 <= year_level <= 6):
        raise ValueError(f"invalid year_level for {sid}")
    return {
        "student_id": sid,
        "last_name": str(student["last_name"]).strip(),
        "first_name": str(student["first_name"]).strip(),
        "middle_initial": student.get("middle_initial") or None,
        "program_code": str(student["program_code"]).strip(),
        "program_name": student.get("program_name"),
        "year_level": year_level,
        "email": student.get("email") or None,
        "status": student["status"],
        "synced_at": student.get("synced_at") or synced_at,
    }


def sync_students(conn, students_data: List[Dict[str, Any]], synced_at: Optional[str] = None):
    """Atomically upsert a complete Registrar batch; detect duplicate IDs within the batch.

    Existing master records are updated with the latest Registrar values using ON CONFLICT,
    never INSERT OR REPLACE (which could delete a row referenced by users).
    """
    timestamp = synced_at or datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    prepared = [_student_values(s, timestamp) for s in students_data]
    ids = [s["student_id"] for s in prepared]
    if len(ids) != len(set(ids)):
        raise ValueError("Registrar batch contains duplicate student IDs; batch was not imported")

    stats = {"inserted": 0, "updated": 0, "unchanged": 0,
             "status_changed": set(), "inserted_ids": set(), "changed_ids": set()}
    columns = ("last_name", "first_name", "middle_initial", "program_code", "program_name",
               "year_level", "email", "status")
    for student in prepared:
        old = conn.execute(
            "SELECT last_name, first_name, middle_initial, program_code, program_name, "
            "year_level, email, status FROM students WHERE student_id = ?",
            (student["student_id"],),
        ).fetchone()
        values = tuple(student[c] for c in columns)
        if old is None:
            stats["inserted"] += 1
            stats["inserted_ids"].add(student["student_id"])
        elif tuple(old) == values:
            stats["unchanged"] += 1
        else:
            stats["updated"] += 1
            stats["changed_ids"].add(student["student_id"])
            if old[7] != student["status"]:
                stats["status_changed"].add(student["student_id"])

        conn.execute(
            """INSERT INTO students (
                   student_id, last_name, first_name, middle_initial, program_code,
                   program_name, year_level, email, status, synced_at
               ) VALUES (
                   :student_id, :last_name, :first_name, :middle_initial, :program_code,
                   :program_name, :year_level, :email, :status, :synced_at
               )
               ON CONFLICT(student_id) DO UPDATE SET
                   last_name = excluded.last_name,
                   first_name = excluded.first_name,
                   middle_initial = excluded.middle_initial,
                   program_code = excluded.program_code,
                   program_name = excluded.program_name,
                   year_level = excluded.year_level,
                   email = excluded.email,
                   status = excluded.status,
                   synced_at = excluded.synced_at""",
            student,
        )
    return stats


def seed_students(students_data: List[Dict[str, Any]]):
    """Compatibility wrapper for bulk Registrar synchronization."""
    with get_db() as db:
        stats = sync_students(db, students_data)
    print(
        "✅ Registrar students synchronized: "
        f"inserted={stats['inserted']} updated={stats['updated']} unchanged={stats['unchanged']}"
    )
    return stats


def get_all_students(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    with get_db() as db:
        if limit is not None:
            cursor = db.execute(
                "SELECT * FROM students ORDER BY last_name, first_name LIMIT ?", (limit,)
            )
        else:
            cursor = db.execute("SELECT * FROM students ORDER BY last_name, first_name")
        return [dict(row) for row in cursor.fetchall()]


def get_student(student_id: str) -> Optional[Dict[str, Any]]:
    with get_db() as db:
        row = db.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        return dict(row) if row else None


def save_student(student: StudentCreate) -> tuple[bool, str]:
    """Save one validated student without deleting/recreating a referenced master row."""
    conn = get_db_connection()
    try:
        now = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
        existing = conn.execute(
            "SELECT 1 FROM students WHERE student_id = ?", (student.student_id,)
        ).fetchone()
        payload = student.model_dump(exclude={"academic_term"})
        payload["synced_at"] = now
        conn.execute(
            """INSERT INTO students (
                   student_id, last_name, first_name, middle_initial, program_code,
                   program_name, year_level, email, status, synced_at
               ) VALUES (
                   :student_id, :last_name, :first_name, :middle_initial, :program_code,
                   :program_name, :year_level, :email, :status, :synced_at
               )
               ON CONFLICT(student_id) DO UPDATE SET
                   last_name = excluded.last_name,
                   first_name = excluded.first_name,
                   middle_initial = excluded.middle_initial,
                   program_code = excluded.program_code,
                   program_name = excluded.program_name,
                   year_level = excluded.year_level,
                   email = excluded.email,
                   status = excluded.status,
                   synced_at = excluded.synced_at""",
            payload,
        )
        conn.commit()
        return True, "Updated" if existing else "Saved"
    except Exception as exc:
        conn.rollback()
        return False, str(exc)
    finally:
        conn.close()
