import pytest
import sqlite3
import app.db
from pydantic import ValidationError
from app.schemas import StudentCreate

@pytest.fixture
def mock_db(db_path, monkeypatch):
    def mock_get_conn():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
    monkeypatch.setattr(app.db, "get_db_connection", mock_get_conn)

def test_save_student_insert(mock_db):
    student = StudentCreate(
        student_id="2024-00001", last_name="Doe", first_name="Jane",
        program_code="IT", program_name="BSIT", year_level=2, email="jane@example.com",
        status="ENROLLED", academic_term="2026-2027"
    )
    success, msg = app.db.save_student(student)
    assert success is True
    assert msg == "Saved"

def test_save_student_update(mock_db):
    student = StudentCreate(
        student_id="2024-00001", last_name="Doe", first_name="Jane",
        program_code="IT", program_name="BSIT", year_level=2, email="jane@example.com",
        status="ENROLLED", academic_term="2026-2027"
    )
    app.db.save_student(student)  # First save (insert)
    success, msg = app.db.save_student(student)  # Second save (update)
    assert success is True
    assert msg == "Updated"

def test_save_student_bad_id(mock_db):
    # The schema now rejects a malformed ID before it ever reaches the database.
    with pytest.raises(ValidationError):
        StudentCreate(
            student_id="bad", last_name="X", first_name="Y",
            program_code="IT", program_name="BSIT", year_level=2, email="x@example.com",
            status="ENROLLED", academic_term="2026-2027"
        )