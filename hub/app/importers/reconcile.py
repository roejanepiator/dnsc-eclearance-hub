"""Count re-check (Data engineer, Stage 4): does the database agree with the signed files and with itself?

reconcile(conn) only READS. It returns a report; it never changes any table.
Details never contain student IDs (only counts, import numbers and file names), so they are safe to log.
"""
import hashlib
from datetime import date
from pathlib import Path

from ..clearance import OFFICES, compute_student_offices, current_term, load_conflicts
from .accounting_csv import parse_accounting_csv
from .common import AdapterError
from .library_xml import parse_library_xml

RECORD_TABLE = {"LIBRARY": "library_records", "ACCOUNTING": "accounting_records"}


def _names(items):
    return ", ".join(str(i) for i in items)


def reconcile(conn, archive_dir=None, ignore_run_id=None):
    """Run every count check. Returns {"ok", "problems", "warnings", "checks": [{check, status, detail}]}.

    archive_dir    if given, the archived files are also compared with what was imported
    ignore_run_id  a job_runs row that is allowed to still be RUNNING (the run that is calling us)
    status is PASS, FAIL (a real mismatch) or WARN (worth a look, not a mismatch).
    """
    checks = []

    def add(name, bad, ok_detail, bad_detail, level="FAIL"):
        checks.append({"check": name, "status": level if bad else "PASS", "detail": bad_detail if bad else ok_detail})

    imports = conn.execute(
        "SELECT import_id, source, filename, sha256, record_count, accepted_rows, rejected_rows, status, "
        "manifest_created FROM import_files ORDER BY import_id").fetchall()
    accepted = [i for i in imports if i[7] == "ACCEPTED"]
    rejected = [i for i in imports if i[7] == "REJECTED"]

    # 1. Every row of a signed file ends up saved or rejected: accepted + rejected = signed record_count.
    bad = [i[0] for i in accepted if i[5] + i[6] != i[4]]
    add("rows add up (accepted + rejected = signed record count)", bad,
        f"{len(accepted)} accepted import(s) checked", f"import(s) {_names(bad)} do not add up")

    # 2. Every rejected row is logged in import_rejects.
    bad = [i[0] for i in accepted
           if conn.execute("SELECT COUNT(*) FROM import_rejects WHERE import_id = ?", (i[0],)).fetchone()[0] != i[6]]
    add("every rejected row is logged with a reason", bad,
        f"{len(accepted)} accepted import(s) checked", f"import(s) {_names(bad)}: logged rejects differ from rejected_rows")

    # 3. The newest accepted import of each source: its rows are really in the table.
    bad, parts = [], []
    for source, table in RECORD_TABLE.items():
        latest = conn.execute("SELECT MAX(import_id) FROM import_files WHERE source = ? AND status = 'ACCEPTED'",
                              (source,)).fetchone()[0]
        if latest is None:
            continue
        expected = conn.execute("SELECT accepted_rows FROM import_files WHERE import_id = ?", (latest,)).fetchone()[0]
        found = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE import_id = ?", (latest,)).fetchone()[0]
        parts.append(f"{source} import {latest}: {found} of {expected}")
        if found != expected:
            bad.append(f"{source} import {latest} has {found} saved row(s), expected {expected}")
    add("newest import of each source is fully saved", bad, "; ".join(parts) or "no imports yet", "; ".join(bad))

    # 4. A rejected file saved nothing and logged no rows.
    bad = []
    for i in rejected:
        rows = i[5] + i[6]
        rows += conn.execute("SELECT COUNT(*) FROM import_rejects WHERE import_id = ?", (i[0],)).fetchone()[0]
        for table in RECORD_TABLE.values():
            rows += conn.execute(f"SELECT COUNT(*) FROM {table} WHERE import_id = ?", (i[0],)).fetchone()[0]
        if rows:
            bad.append(i[0])
    add("rejected files saved nothing", bad, f"{len(rejected)} rejected file(s) checked", f"import(s) {_names(bad)} left data behind")

    # 5. No record points to a student the Registrar list does not have.
    orphans = 0
    for table in ("library_records", "accounting_records", "clearance_status"):
        orphans += conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE student_id NOT IN (SELECT student_id FROM students)").fetchone()[0]
    add("all records belong to a known student", orphans, "no orphan records", f"{orphans} record(s) point to unknown students")

    # 6. One Library record per student (decision 5).
    many = conn.execute("SELECT COUNT(*) FROM (SELECT student_id FROM library_records GROUP BY student_id "
                        "HAVING COUNT(*) > 1)").fetchone()[0]
    add("one Library record per student", many, "no duplicates", f"{many} student(s) have more than one Library record")

    # 7. Every student has one clearance row per office, and every HOLD has a reason.
    wrong = conn.execute(
        "SELECT COUNT(*) FROM students s WHERE (SELECT COUNT(*) FROM clearance_status c "
        "WHERE c.student_id = s.student_id) <> ?", (len(OFFICES),)).fetchone()[0]
    add("every student has a status for every office", wrong, f"{len(OFFICES)} offices per student",
        f"{wrong} student(s) are missing an office status (run the import or recompute)")
    no_reason = conn.execute(
        "SELECT COUNT(*) FROM clearance_status WHERE status = 'HOLD' AND (reason IS NULL OR reason = '')").fetchone()[0]
    add("every HOLD has a reason", no_reason, "all HOLD rows have a reason", f"{no_reason} HOLD row(s) have no reason")

    # 8. Saved AUTO statuses equal what the rules give now (MANUAL staff decisions are left alone).
    term, conflicts = current_term(conn), load_conflicts(conn)
    saved = {(r[0], r[1]): (r[2], r[3], r[4]) for r in conn.execute(
        "SELECT student_id, office_code, status, reason, source FROM clearance_status")}
    stale = 0
    for student_id, status in conn.execute("SELECT student_id, status FROM students").fetchall():
        for office, (new_status, new_reason) in compute_student_offices(conn, student_id, status, term, conflicts).items():
            row = saved.get((student_id, office))
            if row and row[2] == "AUTO" and (row[0], row[1]) != (new_status, new_reason):
                stale += 1
    add("saved AUTO statuses match the rules", stale, "no stale statuses", f"{stale} AUTO status(es) are out of date (recompute)")

    # 9. No job stuck in RUNNING.
    stuck = [r[0] for r in conn.execute("SELECT run_id FROM job_runs WHERE status = 'RUNNING'") if r[0] != ignore_run_id]
    add("no job stuck in RUNNING", stuck, "no stuck jobs", f"run(s) {_names(stuck)} never finished", level="WARN")

    # 10. Archived files: same bytes as imported, and the same number of rows as the signed count.
    if archive_dir is not None:
        archive = Path(archive_dir)
        problems, missing, ids = [], [], {r[0] for r in conn.execute("SELECT student_id FROM students")}
        for i in accepted:
            found = [p for p in archive.rglob(i[2]) if "rejected" not in p.parts] if archive.exists() else []
            match = [p for p in found if hashlib.sha256(p.read_bytes()).hexdigest() == i[3]]
            if not found:
                missing.append(i[0])
            elif not match:
                problems.append(f"import {i[0]}: archived {i[2]} differs from the imported file")
            else:
                data = match[0].read_bytes()
                try:
                    if i[1] == "LIBRARY":
                        rows = parse_library_xml(data, ids).total_rows
                    else:
                        rows = parse_accounting_csv(data, ids, date.fromisoformat(i[8][:10])).total_rows
                except AdapterError:
                    rows = -1
                if rows != i[4]:
                    problems.append(f"import {i[0]}: archived file has {rows} row(s), signed count is {i[4]}")
        add("archived files match what was imported", problems, f"{len(accepted) - len(missing)} archived file(s) re-checked",
            "; ".join(problems))
        add("archived files can be found", missing, "all accepted files are in the archive",
            f"import(s) {_names(missing)}: file not found in the archive folder", level="WARN")

    problems = sum(1 for c in checks if c["status"] == "FAIL")
    warnings = sum(1 for c in checks if c["status"] == "WARN")
    return {"ok": problems == 0, "problems": problems, "warnings": warnings, "checks": checks}


def format_report(report):
    """Plain text for the terminal."""
    lines = [f"{c['status']:<4}  {c['check']}  ->  {c['detail']}" for c in report["checks"]]
    verdict = "COUNTS OK" if report["ok"] else "COUNTS DO NOT MATCH"
    lines.append(f"\n{verdict}: {report['problems']} problem(s), {report['warnings']} warning(s)")
    return "\n".join(lines)