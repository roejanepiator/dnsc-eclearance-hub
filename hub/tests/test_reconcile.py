"""Stage 4 tests (Data engineer, R9/R17): the import count re-check, reject logging and clearance summary.

Each test builds a throw-away in-memory database, so the real Hub database is never touched.
"""
import json
import re
import sqlite3

import pytest
import tempfile

from app.clearance import clearance_summary
from app.importers.reconcile import format_report, reconcile
from app.importers.service import import_file

from test_automation_exports import ACC, DAY, LIB, Workspace, put
from test_import_clearance import STARTER_KEY, TAMPERED, make_db, starter_db

RAW_ID = re.compile(r"\d{4}-\d{5}")


def status_of(report, name_start):
    return next(c["status"] for c in report["checks"] if c["check"].startswith(name_start))


# ------------------------------------------------------------------ the known answers
def test_starter_import_counts_are_the_known_ones():
    conn = starter_db()
    rows = conn.execute("SELECT source, record_count, accepted_rows, rejected_rows FROM import_files ORDER BY import_id").fetchall()
    assert rows == [("LIBRARY", 29, 25, 4), ("ACCOUNTING", 42, 37, 5)]
    assert conn.execute("SELECT COUNT(*) FROM import_rejects").fetchone()[0] == 9


def test_clean_database_passes_every_check():
    report = reconcile(starter_db())
    assert report["ok"] and report["problems"] == 0 and report["warnings"] == 0
    assert all(c["status"] == "PASS" for c in report["checks"])
    assert "COUNTS OK" in format_report(report)


def test_a_rejected_tampered_file_does_not_break_the_counts():
    conn = starter_db()
    assert import_file(conn, TAMPERED, "ACCOUNTING", STARTER_KEY)["status"] == "REJECTED"
    assert reconcile(conn)["ok"]


# ------------------------------------------------------------------ each check really catches its problem
def test_rows_that_do_not_add_up_are_found():
    conn = starter_db()
    conn.execute("UPDATE import_files SET accepted_rows = accepted_rows + 1 WHERE source = 'LIBRARY'")
    report = reconcile(conn)
    assert not report["ok"] and status_of(report, "rows add up") == "FAIL"


def test_a_missing_reject_log_row_is_found():
    conn = starter_db()
    conn.execute("DELETE FROM import_rejects WHERE row_ref = 'LIB-0027'")
    assert status_of(reconcile(conn), "every rejected row is logged") == "FAIL"


def test_a_lost_record_is_found():
    conn = starter_db()
    conn.execute("DELETE FROM library_records WHERE student_id = '2026-19950'")
    assert status_of(reconcile(conn), "newest import of each source") == "FAIL"


def test_a_rejected_file_that_left_data_behind_is_found():
    conn = starter_db()
    conn.execute("INSERT INTO import_files (source, filename, sha256, nonce, manifest_created, record_count, "
                 "accepted_rows, rejected_rows, status, reject_reason, imported_at) VALUES ('LIBRARY', 'x.xml', 'a', "
                 "'rejected:z', '2026-11-20T22:00:00+08:00', 0, 5, 0, 'REJECTED', 'REPLAY', '2026-11-21T00:00:00+08:00')")
    assert status_of(reconcile(conn), "rejected files saved nothing") == "FAIL"


def test_orphan_record_is_found():
    conn = starter_db()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("INSERT INTO accounting_records (student_id, term, assessed, paid, balance, last_payment_date, import_id) "
                 "VALUES ('2099-00000', '1S 2026-2027', 100, 0, 100, NULL, 2)")
    assert status_of(reconcile(conn), "all records belong") == "FAIL"


def test_database_rejects_two_library_records_for_one_student():
    conn = starter_db()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO library_records (card_no, student_id, unreturned_books, unpaid_fines, last_borrowed, import_id) "
                     "VALUES ('LIB-DUP', '2026-19950', 0, 0, NULL, 1)")
    assert status_of(reconcile(conn), "one Library record per student") == "PASS"


def test_a_missing_office_status_is_found():
    conn = starter_db()
    conn.execute("DELETE FROM clearance_status WHERE student_id = '2026-29417' AND office_code = 'LIBRARY'")
    assert status_of(reconcile(conn), "every student has a status") == "FAIL"


def test_a_hold_without_a_reason_is_found():
    conn = starter_db()
    conn.execute("UPDATE clearance_status SET reason = NULL WHERE student_id = '2026-19950' AND office_code = 'LIBRARY'")
    assert status_of(reconcile(conn), "every HOLD has a reason") == "FAIL"


def test_a_stale_auto_status_is_found_but_a_manual_decision_is_not():
    conn = starter_db()
    conn.execute("UPDATE clearance_status SET status = 'CLEARED', reason = NULL, source = 'MANUAL' "
                 "WHERE student_id = '2026-19950' AND office_code = 'LIBRARY'")
    assert status_of(reconcile(conn), "saved AUTO statuses") == "PASS"          # staff decision is respected
    conn.execute("UPDATE clearance_status SET status = 'CLEARED', reason = NULL "
                 "WHERE student_id = '2025-93355' AND office_code = 'ACCOUNTING'")  # AUTO row made wrong
    assert status_of(reconcile(conn), "saved AUTO statuses") == "FAIL"


def test_a_stuck_job_is_a_warning_not_a_failure():
    conn = starter_db()
    conn.execute("INSERT INTO job_runs (job_name, started_at, status) VALUES ('nightly_import', '2026-11-20T22:00:00+08:00', 'RUNNING')")
    report = reconcile(conn)
    assert report["ok"] and report["warnings"] == 1 and status_of(report, "no job stuck") == "WARN"
    assert reconcile(conn, ignore_run_id=1)["warnings"] == 0


# ------------------------------------------------------------------ archived files
def archived_workspace(base):
    conn = make_db()
    ws = Workspace(base)
    put(ws.drop, LIB)
    put(ws.drop, ACC)
    summary = ws.run(conn)
    return conn, ws, summary


def test_archived_files_match_what_was_imported():
    with tempfile.TemporaryDirectory() as base:
        conn, ws, summary = archived_workspace(base)
        assert summary["count_check"] == {"ok": True, "problems": 0, "warnings": 0}
        report = reconcile(conn, archive_dir=ws.archive)
        assert report["ok"] and report["warnings"] == 0
        assert status_of(report, "archived files match") == "PASS"


def test_a_changed_archived_file_is_found():
    with tempfile.TemporaryDirectory() as base:
        conn, ws, _ = archived_workspace(base)
        (ws.archive / DAY / ACC.name).write_bytes(b"changed after import")
        assert status_of(reconcile(conn, archive_dir=ws.archive), "archived files match") == "FAIL"


def test_a_missing_archived_file_is_a_warning():
    with tempfile.TemporaryDirectory() as base:
        conn, ws, _ = archived_workspace(base)
        (ws.archive / DAY / LIB.name).unlink()
        report = reconcile(conn, archive_dir=ws.archive)
        assert report["ok"] and status_of(report, "archived files can be found") == "WARN"


# ------------------------------------------------------------------ the run log lists every rejected row
def test_run_log_lists_each_rejected_row_without_student_ids():
    with tempfile.TemporaryDirectory() as base:
        conn, ws, summary = archived_workspace(base)
        text = (ws.logs / summary["log"]).read_text(encoding="utf-8")
        assert "reject LIB-0027 BAD_STUDENT_NO" in text
        assert "reject LIB-0028 NOT_IN_REGISTRAR,UNKNOWN_PROGRAM,BAD_DATE" in text
        assert "reject line 43 BAD_AMOUNT,BAD_DATE" in text
        assert text.count(": reject ") == 9 and "count check: OK" in text
        assert not RAW_ID.search(text)


def test_a_failed_count_check_is_logged_as_an_error():
    with tempfile.TemporaryDirectory() as base:
        conn, ws, _ = archived_workspace(base)
        conn.execute("DELETE FROM library_records WHERE student_id = '2026-19950'")
        put(ws.drop, TAMPERED, "accounting_balances_2026-11-21_tampered.csv")
        second = ws.run(conn)
        assert second["count_check"]["ok"] is False
        assert "count check FAIL" in (ws.logs / second["log"]).read_text(encoding="utf-8")


# ------------------------------------------------------------------ clearance summary (contract endpoint 8)
def test_clearance_summary_matches_the_counts():
    conn = starter_db()
    summary = clearance_summary(conn, now="2026-11-29T12:00:00+08:00")
    assert (summary["total_students"], summary["cleared"], summary["hold"]) == (40, 11, 29)
    assert summary["by_office"] == {"LIBRARY": {"cleared": 25, "hold": 15},
                                    "ACCOUNTING": {"cleared": 17, "hold": 23},
                                    "STUDENT_AFFAIRS": {"cleared": 39, "hold": 1}}
    assert summary["as_of"] == "2026-11-29T12:00:00+08:00"
    assert json.dumps(summary)