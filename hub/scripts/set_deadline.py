"""Set the nominal clearance deadline of the active term. The Hub then recomputes the final deadline
(skipping weekends and Philippine public holidays) the next time GET /api/v1/deadline is called.

    python -m scripts.set_deadline 2026-12-18
"""
import argparse
import sys
from datetime import date
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HUB))

from app.db import get_db, init_db  # noqa: E402
from app.security import clock  # noqa: E402
from app.security.audit import add_audit_event  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("nominal_deadline", help="YYYY-MM-DD")
    args = parser.parse_args(argv)
    try:
        nominal = date.fromisoformat(args.nominal_deadline)
    except ValueError:
        sys.exit("The date must be a real date written YYYY-MM-DD.")
    init_db()
    with get_db() as conn:
        row = conn.execute("SELECT period_id, term, nominal_deadline FROM clearance_periods "
                           "ORDER BY period_id DESC LIMIT 1").fetchone()
        if row is None:
            sys.exit("No clearance period exists. Initialize the database first.")
        conn.execute("UPDATE clearance_periods SET nominal_deadline = ?, final_deadline = ?, computed_at = ? "
                     "WHERE period_id = ?",
                     (nominal.isoformat(), nominal.isoformat(), clock.iso(clock.now()), row["period_id"]))
        add_audit_event(conn, "DEADLINE_CHANGED", None, "system", "period", str(row["period_id"]), None,
                        f"term={row['term']} nominal {row['nominal_deadline']} -> {nominal.isoformat()}")
    print(f"Deadline for {row['term']} set to {nominal.isoformat()} (the final date is computed on the next request).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
