"""Drop-folder runner (Data engineer, R1/R2): the code behind scripts/run_imports.py AND the
API's POST /imports/run, so both do exactly the same thing.

One run = find files -> import each (manifest check first) -> move to archive/ -> write a timestamped
log -> recompute clearance -> write the HOLD summary files -> save one row in job_runs.
"""
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..clearance import OFFICES, recompute_with_audit
from ..security.audit import add_audit_event
from ..exports import write_hold_summaries
from .reconcile import reconcile
from .service import ImportBlocked, import_file

MANILA = timezone(timedelta(hours=8))
FILE_PATTERNS = (("LIBRARY", "library_export_*.xml"), ("ACCOUNTING", "accounting_balances_*.csv"))


class RunLog:
    """Tiny timestamped log: one line per event, written to a file (and echoed if asked)."""

    def __init__(self, path, echo=False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.echo = echo

    def write(self, level, message):
        line = f"{datetime.now(MANILA).isoformat(timespec='seconds')} | {level:<5} | {message}"
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        if self.echo:
            print(line)

    def info(self, message):
        self.write("INFO", message)

    def error(self, message):
        self.write("ERROR", message)


def find_files(drop_dir):
    """[(source, path)] for the data files in the drop folder, oldest name first."""
    found = []
    for source, pattern in FILE_PATTERNS:
        found += [(source, p) for p in Path(drop_dir).glob(pattern) if p.is_file()]
    return sorted(found, key=lambda item: item[1].name)


def _unique(folder, name):
    """folder/name, or folder/name.2, .3 ... if that name is already taken."""
    target = Path(folder) / name
    counter = 2
    while target.exists():
        target = Path(folder) / f"{name}.{counter}"
        counter += 1
    return target


def _archive(path, folder, log):
    """Move a data file and its manifest into folder. A failed move is logged, never fatal."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for item in (path, path.with_name(path.name + ".manifest.json")):
        if item.exists():
            try:
                shutil.move(str(item), str(_unique(folder, item.name)))
            except OSError as exc:
                log.error(f"could not archive {item.name}: {exc}")


def _count_holds(conn):
    holds = {office: conn.execute(
        "SELECT COUNT(*) FROM clearance_status WHERE office_code = ? AND status = 'HOLD'",
        (office,)).fetchone()[0] for office in OFFICES}
    overall = {"CLEARED": 0, "HOLD": 0}
    for status, count in conn.execute("SELECT overall_status, COUNT(*) FROM clearance_overall GROUP BY 1"):
        overall[status] = count
    return holds, overall


def run_drop_folder(conn, drop_dir, archive_dir, log_dir, reports_dir, key,
                    now=None, job_name="nightly_import", echo=False, existing_run_id=None):
    """Process everything in the drop folder once. Returns the summary dict (also saved in job_runs)."""
    now = now or datetime.now(MANILA)
    stamp, day = now.strftime("%Y%m%d_%H%M%S"), now.strftime("%Y-%m-%d")
    log = RunLog(Path(log_dir) / f"import_{stamp}.log", echo)
    started = now.isoformat(timespec="seconds")

    with conn:
        if existing_run_id is None:
            run_id = conn.execute(
                "INSERT INTO job_runs (job_name, started_at, status) VALUES (?, ?, 'RUNNING')",
                (job_name, started)).lastrowid
        else:
            run_id = existing_run_id
            conn.execute(
                "UPDATE job_runs SET job_name = ?, started_at = ?, finished_at = NULL, "
                "status = 'RUNNING', summary_json = NULL WHERE run_id = ?",
                (job_name, started, run_id))
    log.info(f"run {run_id} started ({job_name}), drop folder: {Path(drop_dir).name}")

    files, errors, blocked = [], 0, None
    for source, path in find_files(drop_dir):
        try:
            result = import_file(conn, path, source, key, now=started)
        except ImportBlocked as exc:
            blocked = str(exc)
            log.error(f"import blocked: {blocked}")
            break
        except Exception as exc:                          # one bad file must not stop the others
            errors += 1
            log.error(f"{path.name}: unexpected {type(exc).__name__}; file left in the drop folder")
            continue

        if result["status"] == "ACCEPTED":
            log.info(f"{path.name}: ACCEPTED rows accepted={result['accepted_rows']} "
                     f"rejected={result['rejected_rows']}")
            for reject in result["rejects"]:                  # every rejected row, with its reason (R9)
                log.info(f"{path.name}: reject {reject['row_ref']} {','.join(reject['reasons'])}")
            _archive(path, Path(archive_dir) / day, log)
        else:
            log.error(f"{path.name}: REJECTED reason={result['reject_reason']} (IMPORT_REJECTED)")
            with conn:
                add_audit_event(conn, "IMPORT_REJECTED", None, "system", "import", None, None,
                                f"file={path.name} reason={result['reject_reason']}", now=now)
            _archive(path, Path(archive_dir) / "rejected" / day, log)
        for replaced in result["replaced_manual"]:
            log.info(f"{path.name}: manual {replaced['office']} decision replaced by new data "
                     f"and recorded in the audit chain")
        files.append({"name": path.name, "source": source, "status": result["status"],
                      "reject_reason": result["reject_reason"], "accepted_rows": result["accepted_rows"],
                      "rejected_rows": result["rejected_rows"]})

    reports = {}
    if blocked is None:
        with conn:
            recompute_with_audit(conn, now=started)       # also picks up Affairs changes and revokes stale slips
        reports = write_hold_summaries(conn, reports_dir, day)
    holds, overall = _count_holds(conn)

    count_check = None
    if blocked is None:                                   # Stage 4: re-check the import counts
        count_check = reconcile(conn, archive_dir=archive_dir, ignore_run_id=run_id)
        for check in count_check["checks"]:
            if check["status"] == "FAIL":
                log.error(f"count check FAIL: {check['check']} - {check['detail']}")
            elif check["status"] == "WARN":
                log.info(f"count check WARN: {check['check']} - {check['detail']}")
        log.info(f"count check: {'OK' if count_check['ok'] else 'FAILED'} "
                 f"({count_check['problems']} problems, {count_check['warnings']} warnings)")

    accepted = [f for f in files if f["status"] == "ACCEPTED"]
    rejected = [f for f in files if f["status"] == "REJECTED"]
    if blocked or errors:
        status = "FAILED" if not accepted else "PARTIAL"
    elif not files or not rejected:
        status = "SUCCESS"
    else:
        status = "PARTIAL" if accepted else "FAILED"

    summary = {
        "status": status, "run_id": run_id, "files": files, "files_accepted": len(accepted),
        "files_rejected": len(rejected), "file_errors": errors, "blocked": blocked,
        "rows_accepted": sum(f["accepted_rows"] for f in files),
        "rows_rejected": sum(f["rejected_rows"] for f in files),
        "holds_by_office": holds, "overall": overall,
        "hold_summary_files": [path.name for path, _ in reports.values()], "log": log.path.name,
        "count_check": None if count_check is None else {
            "ok": count_check["ok"], "problems": count_check["problems"], "warnings": count_check["warnings"]},
    }
    with conn:
        conn.execute("UPDATE job_runs SET finished_at = ?, status = ?, summary_json = ? WHERE run_id = ?",
                     (datetime.now(MANILA).isoformat(timespec="seconds"), status,
                      json.dumps(summary), run_id))
    log.info(f"run {run_id} finished: {status} | HOLD by office {holds} | overall {overall}")
    return summary