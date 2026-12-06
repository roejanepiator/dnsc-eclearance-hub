import pytest
from app.clearance import get_clearance, evaluate_clearance

@pytest.fixture
def student_id():
    return "2024-00001"

def test_new_student_no_records(db_conn, student_id):
    db_conn.execute(
        "INSERT INTO students (student_id,last_name,first_name,program_code,status,synced_at) "
        "VALUES (?, 'Doe', 'Jane', 'IT', 'ENROLLED', datetime('now'))", (student_id,)
    )
    db_conn.commit()
    
    data = get_clearance(db_conn, student_id)
    assert data["overall_status"] == "HOLD"
    assert any(o["reason"] == "NO_ACCOUNTING_RECORD" for o in data["offices"] if o["office"] == "ACCOUNTING")

def test_partial_clearance(db_conn, student_id):
    db_conn.execute("INSERT INTO students (student_id,last_name,first_name,program_code,status,synced_at) VALUES (?, 'Doe', 'Jane', 'IT', 'ENROLLED', datetime('now'))", (student_id,))
    
    # Create a dummy user for the foreign key
    db_conn.execute("INSERT INTO users (username, password_hash, role, office_code, created_at) VALUES ('staff', 'hash', 'staff', 'STUDENT_AFFAIRS', datetime('now'))")
    
    # Force Student Affairs to be HOLD by adding an outstanding record
    db_conn.execute("INSERT INTO affairs_records (student_id, record_type, description, outstanding, entered_by, entered_at) VALUES (?, 'ORG_MEMBERSHIP', 'Test', 1, 1, datetime('now'))", (student_id,))
    db_conn.commit()

    # 1 of 3
    evaluate_clearance(db_conn, student_id, "LIBRARY", "CLEARED")
    assert get_clearance(db_conn, student_id)["overall_status"] == "HOLD"

    # 2 of 3
    evaluate_clearance(db_conn, student_id, "ACCOUNTING", "CLEARED")
    assert get_clearance(db_conn, student_id)["overall_status"] == "HOLD"

def test_full_clearance(db_conn, student_id):
    db_conn.execute("INSERT INTO students (student_id,last_name,first_name,program_code,status,synced_at) VALUES (?, 'Doe', 'Jane', 'IT', 'ENROLLED', datetime('now'))", (student_id,))
    db_conn.commit()

    evaluate_clearance(db_conn, student_id, "LIBRARY", "CLEARED")
    evaluate_clearance(db_conn, student_id, "ACCOUNTING", "CLEARED")
    evaluate_clearance(db_conn, student_id, "STUDENT_AFFAIRS", "CLEARED")
    
    assert get_clearance(db_conn, student_id)["overall_status"] == "CLEARED"

def test_set_back_to_hold(db_conn, student_id):
    db_conn.execute("INSERT INTO students (student_id,last_name,first_name,program_code,status,synced_at) VALUES (?, 'Doe', 'Jane', 'IT', 'ENROLLED', datetime('now'))", (student_id,))
    db_conn.commit()

    evaluate_clearance(db_conn, student_id, "LIBRARY", "CLEARED")
    evaluate_clearance(db_conn, student_id, "ACCOUNTING", "CLEARED")
    evaluate_clearance(db_conn, student_id, "STUDENT_AFFAIRS", "CLEARED")
    
    # Set one back to HOLD
    evaluate_clearance(db_conn, student_id, "LIBRARY", "HOLD")
    assert get_clearance(db_conn, student_id)["overall_status"] == "HOLD"

def test_reject_overall(db_conn, student_id):
    db_conn.execute("INSERT INTO students (student_id,last_name,first_name,program_code,status,synced_at) VALUES (?, 'Doe', 'Jane', 'IT', 'ENROLLED', datetime('now'))", (student_id,))
    db_conn.commit()

    with pytest.raises(ValueError, match="OVERALL"):
        evaluate_clearance(db_conn, student_id, "OVERALL", "CLEARED")