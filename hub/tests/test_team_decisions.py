import tempfile
from pathlib import Path

from app.clearance import get_clearance
from app.importers.service import import_file
from test_import_clearance import TEST_KEY, starter_db, write_signed


HEADER = "StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\r\n"


def test_future_payment_row_invalidates_old_accounting_record_and_causes_hold():
    conn = starter_db()
    student_id = "2023-59928"
    assert conn.execute(
        "SELECT 1 FROM accounting_records WHERE student_id = ? AND term = ?",
        (student_id, "1S 2026-2027"),
    ).fetchone()

    row = (f'{student_id},"Morales, Rhea",1S 2026-2027,1500.00,1500.00,0.00,2026-12-01\r\n')
    with tempfile.TemporaryDirectory() as folder:
        path = write_signed(
            folder, "accounting_future.csv", (HEADER + row).encode("utf-8"),
            "ACCOUNTING", 1, "team-future-date", key=TEST_KEY,
        )
        result = import_file(conn, path, "ACCOUNTING", TEST_KEY)

    assert result["accepted_rows"] == 0
    assert result["rejected_rows"] == 1
    assert result["rejects"][0]["reason_code"] == "FUTURE_DATE"
    assert conn.execute(
        "SELECT 1 FROM accounting_records WHERE student_id = ? AND term = ?",
        (student_id, "1S 2026-2027"),
    ).fetchone() is None
    clearance = get_clearance(conn, student_id)
    accounting = next(item for item in clearance["offices"] if item["office"] == "ACCOUNTING")
    assert (accounting["status"], accounting["reason"]) == ("HOLD", "NO_ACCOUNTING_RECORD")
    assert conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE action = 'ACCOUNTING_RECORD_INVALIDATED'"
    ).fetchone()[0] == 1
