import sqlite3

import app.db as appdb


def test_legacy_users_office_fk_migrates_without_changing_user_or_clearance_offices(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.sqlite"
    monkeypatch.setattr(appdb, "DB_PATH", db_path)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        "CREATE TABLE offices (code TEXT PRIMARY KEY CHECK (code IN "
        "('LIBRARY','ACCOUNTING','STUDENT_AFFAIRS')), name TEXT NOT NULL);"
        "INSERT INTO offices VALUES ('LIBRARY','Library');"
        "CREATE TABLE students (student_id TEXT PRIMARY KEY);"
        "CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE, "
        "password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('student','staff','admin')), "
        "office_code TEXT REFERENCES offices(code), student_id TEXT REFERENCES students(student_id), "
        "is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)), failed_attempts INTEGER NOT NULL DEFAULT 0, "
        "locked_until TEXT, created_at TEXT NOT NULL, CHECK(role <> 'staff' OR office_code IS NOT NULL), "
        "CHECK(role <> 'student' OR student_id IS NOT NULL));"
        "INSERT INTO users(username,password_hash,role,office_code,created_at) "
        "VALUES ('lib.staff','hash','staff','LIBRARY','2026-11-20T00:00:00+08:00');"
    )
    conn.commit()
    conn.close()

    appdb._migrate_staff_offices()

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    user = conn.execute("SELECT username, office_code FROM users").fetchone()
    fk_targets = {row[2] for row in conn.execute("PRAGMA foreign_key_list(users)")}
    clearance_offices = conn.execute("SELECT COUNT(*) FROM offices").fetchone()[0]
    staff_offices = {row[0] for row in conn.execute("SELECT code FROM staff_offices")}
    assert user == ("lib.staff", "LIBRARY")
    assert "staff_offices" in fk_targets
    assert clearance_offices == 1
    assert staff_offices == {"LIBRARY", "ACCOUNTING", "STUDENT_AFFAIRS", "REGISTRAR"}
    conn.execute("INSERT INTO users(username,password_hash,role,office_code,created_at) "
                 "VALUES ('registrar.staff','hash','staff','REGISTRAR','2026-11-20T00:00:00+08:00')")
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    conn.close()
