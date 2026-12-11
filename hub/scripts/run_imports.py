"""Automation script (Data engineer, R1/R2): scan drop_folder, import, log, archive, HOLD summary.

Usage (run from anywhere; paths are relative to the hub/ folder):
    python scripts/run_imports.py                 normal run on the Hub database
    python scripts/run_imports.py --demo          safe practice run in hub/demo_run/ (copies files)
    python scripts/run_imports.py --key signing   check manifests with HMAC_SIGNING_KEY instead

Exit code: 0 = every file accepted (or nothing to do), 1 = some file rejected or failed, 2 = cannot start.
Schedule it with Windows Task Scheduler (or cron); see the Stage 3 guide.
"""
import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB))

from app.importers.reconcile import format_report, reconcile   # noqa: E402
from app.importers.runner import MANILA, run_drop_folder   # noqa: E402

NEEDED_TABLES = ("students", "import_files", "import_rejects", "library_records", "accounting_records",
                 "clearance_status", "clearance_periods", "job_runs")


def open_db(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def missing_tables(conn):
    have = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return [t for t in NEEDED_TABLES if t not in have]


def print_summary(summary):
    print(f"\nRun {summary['run_id']} finished: {summary['status']}")
    for f in summary["files"]:
        reason = f" ({f['reject_reason']})" if f["reject_reason"] else ""
        print(f"  {f['status']:<8} {f['name']}{reason}  accepted={f['accepted_rows']} rejected={f['rejected_rows']}")
    if not summary["files"]:
        print("  (no files found in the drop folder)")
    holds = summary["holds_by_office"]
    print("HOLD by office: " + "  ".join(f"{k}={v}" for k, v in holds.items()))
    print(f"Overall: CLEARED={summary['overall']['CLEARED']}  HOLD={summary['overall']['HOLD']}")
    check = summary.get("count_check")
    if check is not None:
        print(f"Count check: {'OK' if check['ok'] else 'FAILED'} "
              f"({check['problems']} problems, {check['warnings']} warnings)")
    print(f"Log file: {summary['log']}   HOLD summaries: {len(summary['hold_summary_files'])} files")


def get_key(which):
    from app.config import settings                         # needs .env; imported only when used
    return settings.starter_hmac_key if which == "starter" else (settings.import_hmac_key or settings.hmac_signing_key)


SAMPLE_FILES = ("library_export_2026-11-20.xml", "accounting_balances_2026-11-20.csv")


def find_sample_dir():
    """Where the signed sample files live. A real run MOVES them out of drop_folder/ into archive/, so the
    demo also looks at the instructor's starter kit and at the newest archive folder instead of crashing."""
    candidates = [HUB / "drop_folder", HUB.parent / "starter_kit" / "drop_folder", HUB / "sample_data"]
    candidates += sorted((HUB / "archive").glob("20*-*-*"), reverse=True)
    for folder in candidates:
        if all((folder / (n + s)).exists() for n in SAMPLE_FILES for s in ("", ".manifest.json")):
            return folder
    raise SystemExit("The signed sample files were not found. Restore hub/drop_folder/ from the starter kit "
                     "(library_export_2026-11-20.xml, accounting_balances_2026-11-20.csv and their .manifest.json).")


def run_demo(key):
    """Copy the starter files to hub/demo_run/, build a fresh database there and run twice."""
       
    # A new folder for every run. We never delete the old ones: on Windows, OneDrive or an open file
    # can lock them, and a failed delete used to crash the demo with FileExistsError.
    stamp = datetime.now(MANILA).strftime("%Y%m%d_%H%M%S")
    base = HUB / "demo_run" / stamp
    counter = 2
    while base.exists():
        base = HUB / "demo_run" / f"{stamp}_{counter}"
        counter += 1
    drop = base / "drop_folder"
    drop.mkdir(parents=True)
    samples = find_sample_dir()
    for name in SAMPLE_FILES:
        for suffix in ("", ".manifest.json"):
            shutil.copy(samples / (name + suffix), drop / (name + suffix))
    tampered = "accounting_balances_2026-11-21_tampered.csv"      # a different name so it can sit beside the real one
    shutil.copy(HUB / "tamper_tests" / "accounting_balances_2026-11-20.csv", drop / tampered)
    shutil.copy(HUB / "tamper_tests" / "accounting_balances_2026-11-20.csv.manifest.json",
                drop / (tampered + ".manifest.json"))

    conn = open_db(base / "hub_demo.db")
    conn.executescript((HUB / "db" / "schema.sql").read_text(encoding="utf-8"))
    for s in json.loads((HUB / "registrar_students.json").read_text(encoding="utf-8"))["students"]:
        conn.execute("INSERT INTO students VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-11-20T22:30:00+08:00')",
                     (s["student_id"], s["last_name"], s["first_name"], s["middle_initial"], s["program_code"],
                      s["program_name"], s["year_level"], s["email"], s["status"]))
    conn.commit()

    paths = dict(archive_dir=base / "archive", log_dir=base / "logs", reports_dir=base / "reports")
    print("== Run 1: real files + one tampered file")
    first = run_drop_folder(conn, drop, key=key, echo=False, **paths)
    print_summary(first)

    print("\n== Run 2: the same signed files are dropped again (replay)")
    for name in SAMPLE_FILES:
        for suffix in ("", ".manifest.json"):
            shutil.copy(samples / (name + suffix), drop / (name + suffix))
    second = run_drop_folder(conn, drop, key=key, echo=False, **paths)
    print_summary(second)
    conn.close()
    print(f"\nLook inside {base} : archive/, logs/, reports/ and hub_demo.db")
    # The demo drops a tampered file and replays the real ones ON PURPOSE, so "as expected" is a success.
    return 0 if (first["status"], second["status"]) == ("PARTIAL", "FAILED") else 1


def main():
    parser = argparse.ArgumentParser(description="Process the Hub drop folder once.")
    parser.add_argument("--drop", type=Path, default=HUB / "drop_folder")
    parser.add_argument("--archive", type=Path, default=HUB / "archive")
    parser.add_argument("--logs", type=Path, default=HUB / "logs")
    parser.add_argument("--reports", type=Path, default=HUB / "reports")
    parser.add_argument("--db", type=Path, default=None, help="default: the Hub database (app/db.py)")
    parser.add_argument("--key", choices=("starter", "signing"), default="starter",
                        help="starter = STARTER_HMAC_KEY (instructor's sample files); signing = HMAC_SIGNING_KEY")
    parser.add_argument("--reconcile", action="store_true",
                        help="only re-check the import counts against the database (read-only)")
    parser.add_argument("--skip-registrar-sync", action="store_true",
                        help="skip the Registrar API refresh (use only when the masterlist is already current)")
    parser.add_argument("--demo", action="store_true", help="practice run in hub/demo_run/ (nothing real is moved)")
    args = parser.parse_args()

    try:
        key = get_key(args.key)
    except Exception as exc:
        print(f"Cannot read the keys from .env: {type(exc).__name__}. Copy .env.example to .env first.")
        return 2
    if args.demo:
        return run_demo(key)

    if args.db is None:
        from app.db import DB_PATH, init_db
        args.db = DB_PATH
        if not Path(args.db).exists():
            init_db()
    if not Path(args.db).exists():
        print(f"Database not found: {args.db}\nInitialize the Hub database first or pass a valid --db path.")
        return 2
    conn = open_db(args.db)
    missing = missing_tables(conn)
    if missing:
        print("The database does not have the agreed tables yet: " + ", ".join(missing))
        print("Ask the API dev to make app/db.py load db/schema.sql (see the Stage 3 guide).")
        return 2
    if args.reconcile:
        report = reconcile(conn, archive_dir=args.archive)
        conn.close()
        print(format_report(report))
        return 0 if report["ok"] else 1

    if not args.skip_registrar_sync:
        try:
            from app.registrar_client import RegistrarClient
            from app.schemas import StudentCreate
            from app.db import sync_students
            from app.clearance import recompute_with_audit
            from app.security.audit import add_audit_event

            registrar_rows = RegistrarClient().get_all_students(size=20)
            cleaned = [StudentCreate.model_validate(row).model_dump(exclude={"academic_term"})
                       for row in registrar_rows]
            with conn:
                stats = sync_students(conn, cleaned)
                recompute_with_audit(conn, student_ids=stats["inserted_ids"] | stats["status_changed"])
                add_audit_event(conn, "REGISTRAR_SYNC", None, "system", "registrar", None, None,
                                f"records={len(cleaned)} inserted={stats['inserted']} "
                                f"updated={stats['updated']} unchanged={stats['unchanged']}")
            print("Registrar sync: "
                  f"received={len(cleaned)} inserted={stats['inserted']} "
                  f"updated={stats['updated']} unchanged={stats['unchanged']}")
        except Exception as exc:
            conn.close()
            print(f"Registrar synchronization failed: {type(exc).__name__}: {exc}")
            print("Start the mock Registrar API, check REGISTRAR_API_KEY, or rerun with --skip-registrar-sync.")
            return 2

    summary = run_drop_folder(conn, args.drop, args.archive, args.logs, args.reports, key, echo=False)
    conn.close()
    print_summary(summary)
    counts_ok = summary["count_check"] is None or summary["count_check"]["ok"]
    return 0 if summary["status"] == "SUCCESS" and counts_ok else 1


if __name__ == "__main__":
    sys.exit(main())