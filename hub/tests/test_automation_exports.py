"""Stage 3 tests (Data engineer, R1/R2/R10/R17): the drop-folder runner, HOLD summaries and report exports.

Every test works on temporary folders and an in-memory database, so the real drop_folder/ and the
Hub database are never touched. The runner MOVES files, so tests always copy the starter files first.
"""
import csv
import io
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pytest
from defusedxml import ElementTree as SafeET

import app.importers.runner as runner
import app.security
from app.exports import build_clearance_report, hold_summary, write_hold_summaries
from app.clearance import get_clearance
from app.importers.runner import MANILA, run_drop_folder

from test_import_clearance import ACC, HUB, LIB, STARTER_KEY, TAMPERED, make_db, starter_db

NOW = datetime(2026, 11, 28, 22, 30, 0, tzinfo=MANILA)
DAY = "2026-11-28"
RAW_ID = re.compile(r"\d{4}-\d{5}")          # an UNmasked student ID


def put(folder, source_file, name=None):
    """Copy a data file and its manifest into the folder (name lets us rename a copy)."""
    name = name or source_file.name
    shutil.copy(source_file, Path(folder) / name)
    shutil.copy(str(source_file) + ".manifest.json", Path(folder) / (name + ".manifest.json"))


class Workspace:
    """Temporary drop/archive/logs/reports folders."""

    def __init__(self, base):
        base = Path(base)
        self.drop, self.archive = base / "drop", base / "archive"
        self.logs, self.reports = base / "logs", base / "reports"
        self.drop.mkdir()

    def run(self, conn, now=NOW):
        return run_drop_folder(conn, self.drop, self.archive, self.logs, self.reports, STARTER_KEY, now=now)

    def names(self, folder):
        return sorted(p.name for p in Path(folder).glob("*")) if Path(folder).exists() else []


# ------------------------------------------------------------------ R1: the runner
def test_run_imports_files_and_moves_them_to_the_archive():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, LIB)
        put(ws.drop, ACC)
        summary = ws.run(conn)
        assert summary["status"] == "SUCCESS"
        assert (summary["rows_accepted"], summary["rows_rejected"]) == (62, 9)
        assert ws.names(ws.drop) == []                                    # nothing left to re-import
        assert ws.names(ws.archive / DAY) == sorted([
            LIB.name, LIB.name + ".manifest.json", ACC.name, ACC.name + ".manifest.json"])


def test_tampered_file_is_rejected_and_moved_to_the_rejected_folder():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, LIB)
        put(ws.drop, ACC)
        put(ws.drop, TAMPERED, "accounting_balances_2026-11-21_tampered.csv")
        summary = ws.run(conn)
        assert summary["status"] == "PARTIAL" and summary["files_rejected"] == 1
        rejected = [f for f in summary["files"] if f["status"] == "REJECTED"][0]
        assert rejected["reject_reason"] == "HASH_MISMATCH"
        assert "accounting_balances_2026-11-21_tampered.csv" in ws.names(ws.archive / "rejected" / DAY)
        assert conn.execute("SELECT COUNT(*) FROM accounting_records").fetchone()[0] == 37


def test_replayed_files_in_a_second_run_are_rejected():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, ACC)
        assert ws.run(conn)["status"] == "SUCCESS"
        put(ws.drop, ACC)                                                  # the same signed file again
        second = ws.run(conn, now=datetime(2026, 11, 29, 22, 30, tzinfo=MANILA))
        assert second["status"] == "FAILED"
        assert second["files"][0]["reject_reason"] == "REPLAY"
        assert conn.execute("SELECT COUNT(*) FROM accounting_records").fetchone()[0] == 37


def test_missing_manifest_is_rejected_and_the_file_is_archived():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        shutil.copy(ACC, ws.drop / ACC.name)                               # no manifest next to it
        summary = ws.run(conn)
        assert summary["files"][0]["reject_reason"] == "BAD_MANIFEST"
        assert ACC.name in ws.names(ws.archive / "rejected" / DAY)
        assert ws.names(ws.drop) == []


def test_empty_drop_folder_is_a_success_and_still_writes_the_summaries():
    conn = starter_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        summary = ws.run(conn)
        assert summary["status"] == "SUCCESS" and summary["files"] == []
        assert len(ws.names(ws.reports)) == 3


def test_name_clash_in_the_archive_gets_a_suffix():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, ACC)
        ws.run(conn)
        put(ws.drop, ACC)
        ws.run(conn)                                                       # replay -> rejected folder
        put(ws.drop, ACC)
        ws.run(conn)                                                       # replay again, same name
        names = ws.names(ws.archive / "rejected" / DAY)
        assert ACC.name in names and ACC.name + ".2" in names


def test_import_is_blocked_when_students_are_missing_and_files_stay_put():
    conn = make_db(load_students=False)
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, ACC)
        summary = ws.run(conn)
        assert summary["status"] == "FAILED" and "students table is empty" in summary["blocked"]
        assert ACC.name in ws.names(ws.drop)


def test_unexpected_error_leaves_the_file_for_a_retry():
    conn = make_db()
    original = runner.import_file
    runner.import_file = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        with tempfile.TemporaryDirectory() as base:
            ws = Workspace(base)
            put(ws.drop, ACC)
            summary = ws.run(conn)
            assert summary["status"] == "FAILED" and summary["file_errors"] == 1
            assert ACC.name in ws.names(ws.drop)
    finally:
        runner.import_file = original


def test_log_is_timestamped_and_has_no_student_ids():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, LIB)
        put(ws.drop, TAMPERED, "accounting_balances_2026-11-21_tampered.csv")
        summary = ws.run(conn)
        assert summary["log"] == "import_20261128_223000.log"
        text = (ws.logs / summary["log"]).read_text(encoding="utf-8")
        assert "REJECTED reason=HASH_MISMATCH" in text and "ACCEPTED" in text
        assert not RAW_ID.search(text)
        assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00 \| ", text)


def test_run_is_saved_in_job_runs():
    conn = make_db()
    with tempfile.TemporaryDirectory() as base:
        ws = Workspace(base)
        put(ws.drop, LIB)
        put(ws.drop, TAMPERED, "accounting_balances_2026-11-21_tampered.csv")
        summary = ws.run(conn)
    row = conn.execute("SELECT job_name, status, finished_at, summary_json FROM job_runs").fetchone()
    assert row[0] == "nightly_import" and row[1] == "PARTIAL" and row[2] is not None
    saved = json.loads(row[3])
    assert saved["files_accepted"] == 1 and saved["files_rejected"] == 1
    assert saved["run_id"] == summary["run_id"] and set(saved["holds_by_office"]) == {
        "LIBRARY", "ACCOUNTING", "STUDENT_AFFAIRS"}


# ------------------------------------------------------------------ R2: HOLD summary
def test_hold_summary_files_one_per_office_with_masked_ids():
    conn = starter_db()
    with tempfile.TemporaryDirectory() as base:
        written = write_hold_summaries(conn, base, DAY)
        assert sorted(written) == ["ACCOUNTING", "LIBRARY", "STUDENT_AFFAIRS"]
        for office, (path, count) in written.items():
            expected = conn.execute("SELECT COUNT(*) FROM clearance_status WHERE office_code = ? AND status = 'HOLD'",
                                    (office,)).fetchone()[0]
            rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))
            assert count == expected == len(rows) - 1
            assert not RAW_ID.search(path.read_text(encoding="utf-8"))
        assert written["STUDENT_AFFAIRS"][1] == 1                          # only the LOA student


def test_hold_summary_lists_the_reason():
    conn = starter_db()
    reasons = {r["reason"] for r in hold_summary(conn)["LIBRARY"]}
    assert reasons <= {"UNRETURNED_BOOKS", "UNPAID_FINES", "ON_LOA", "NEEDS_REVIEW"} and "UNRETURNED_BOOKS" in reasons


# ------------------------------------------------------------------ R10: exports
def test_csv_report():
    conn = starter_db()
    content_type, text = build_clearance_report(conn, "csv")
    rows = list(csv.reader(io.StringIO(text)))
    assert content_type.startswith("text/csv")
    assert rows[0][:6] == ["student_id", "name", "program_code", "year_level", "student_status", "overall"]
    assert len(rows) == 41 and sum(1 for r in rows[1:] if r[5] == "HOLD") == 29
    assert not RAW_ID.search(text)


def test_json_report():
    conn = starter_db()
    content_type, text = build_clearance_report(conn, "json")
    body = json.loads(text)
    assert content_type.startswith("application/json")
    assert body["total"] == 40 and len(body["data"]) == 40
    assert set(body["data"][0]) == {"student_id", "name", "program_code", "year_level", "student_status",
                                    "overall", "offices"}
    assert not RAW_ID.search(text)


def test_xml_report():
    conn = starter_db()
    content_type, text = build_clearance_report(conn, "xml")
    root = SafeET.fromstring(text.encode("utf-8"))
    assert content_type.startswith("application/xml")
    assert root.tag == "clearanceReport" and root.get("total") == "40"
    students = root.findall("student")
    assert len(students) == 40 and all(len(s.find("offices").findall("office")) == 3 for s in students)
    assert not RAW_ID.search(text)


def test_overall_filter_in_all_formats():
    conn = starter_db()
    assert len(list(csv.reader(io.StringIO(build_clearance_report(conn, "csv", overall="CLEARED")[1])))) == 12
    assert json.loads(build_clearance_report(conn, "json", overall="HOLD")[1])["total"] == 29
    assert SafeET.fromstring(build_clearance_report(conn, "xml", overall="CLEARED")[1].encode()).get("total") == "11"


def test_program_filter():
    conn = starter_db()
    students = json.loads((HUB / "registrar_students.json").read_text(encoding="utf-8"))["students"]
    expected = sum(1 for s in students if s["program_code"] == "IT")
    assert json.loads(build_clearance_report(conn, "json", program="IT")[1])["total"] == expected > 0


def test_bad_report_input_is_refused():
    conn = starter_db()
    for kwargs in ({"fmt": "pdf"}, {"fmt": ""}, {"fmt": "csv", "overall": "MAYBE"},
                   {"fmt": "csv", "program": "IT'; DROP TABLE students;--"}):
        with pytest.raises(ValueError):
            build_clearance_report(conn, **kwargs)
    assert conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 40


def test_csv_cells_that_look_like_formulas_are_neutralised():
    conn = starter_db()
    conn.execute("UPDATE students SET last_name = '=HYPERLINK(1)' WHERE student_id = '2026-29417'")
    text = build_clearance_report(conn, "csv")[1]
    assert "'=HYPERLINK(1)" in text and ",=HYPERLINK" not in text


def test_report_uses_the_security_engineers_mask_when_it_exists():
    conn = starter_db()
    app.security.mask_student_id = lambda sid: "MASKED-" + sid[-2:]
    try:
        text = build_clearance_report(conn, "csv")[1]
    finally:
        del app.security.mask_student_id
    assert "MASKED-17" in text and "2026-***17" not in text


def test_report_matches_the_clearance_the_student_sees():
    conn = starter_db()
    body = json.loads(build_clearance_report(conn, "json")[1])
    row = next(r for r in body["data"] if r["name"].startswith("NAVARRO, Mark"))
    truth = get_clearance(conn, "2026-29417")
    assert row["overall"] == truth["overall"]
    assert [o["status"] for o in row["offices"]] == [o["status"] for o in truth["offices"]]