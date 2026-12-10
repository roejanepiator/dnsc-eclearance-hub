
"""One-time correction of the active clearance term."""

from app.db import get_db
from app.clearance import recompute_with_audit

OLD_TERM = "2026-2027"
NEW_TERM = "1S 2026-2027"


def main():
    with get_db() as conn:

        # Check the active period.
        period = conn.execute("""
            SELECT period_id, term
            FROM clearance_periods
            ORDER BY period_id DESC
            LIMIT 1
        """).fetchone()

        if period is None:
            raise RuntimeError("No active clearance period found.")

        if period["term"] == NEW_TERM:
            print("The active term is already correct.")
            recompute_with_audit(conn)
            return

        if period["term"] != OLD_TERM:
            raise RuntimeError(
                f"Unexpected active term: {period['term']}"
            )

        # Do not create a duplicate clearance period.
        if conn.execute(
            "SELECT 1 FROM clearance_periods WHERE term = ?",
            (NEW_TERM,)
        ).fetchone():
            raise RuntimeError(
                "Target clearance period already exists. "
                "Migration cancelled."
            )

        # Verify that all existing statuses are automatic.
        statuses = conn.execute("""
            SELECT academic_term, source, COUNT(*) AS total
            FROM clearance_status
            GROUP BY academic_term, source
        """).fetchall()

        if len(statuses) != 1:
            raise RuntimeError(
                "Unexpected clearance status records. "
                "Migration cancelled for manual inspection."
            )

        item = statuses[0]

        if (
            item["academic_term"] != OLD_TERM
            or item["source"] != "AUTO"
            or item["total"] != 120
        ):
            raise RuntimeError(
                "Clearance statuses differ from the verified "
                "database state. Migration cancelled."
            )

        # Correct the period label.
        conn.execute("""
            UPDATE clearance_periods
            SET term = ?
            WHERE period_id = ? AND term = ?
        """, (NEW_TERM, period["period_id"], OLD_TERM))

        # Relabel the existing automatic status records.
        conn.execute("""
            UPDATE clearance_status
            SET academic_term = ?
            WHERE academic_term = ?
              AND source = 'AUTO'
        """, (NEW_TERM, OLD_TERM))

        # Recompute every student's clearance using the
        # Accounting records under the corrected term.
        recompute_with_audit(conn)

        print("\nTERM MIGRATION SUCCESSFUL")
        print("------------------------------")
        print(f"Previous term: {OLD_TERM}")
        print(f"Corrected term: {NEW_TERM}")

        print("\nACCOUNTING RECORDS:")
        accounting = conn.execute("""
            SELECT COUNT(*) AS total,
                   SUM(balance = 0) AS zero_balance,
                   SUM(balance > 0) AS positive_balance
            FROM accounting_records
            WHERE term = ?
        """, (NEW_TERM,)).fetchone()

        print(f"Records: {accounting['total']}")
        print(f"Zero balance: {accounting['zero_balance']}")
        print(f"Positive balance: {accounting['positive_balance']}")

        print("\nUPDATED CLEARANCE RESULTS:")
        results = conn.execute("""
            SELECT office_code, status, COALESCE(reason, '-') AS reason,
                   COUNT(*) AS total
            FROM clearance_status
            WHERE academic_term = ?
            GROUP BY office_code, status, reason
            ORDER BY office_code, status, reason
        """, (NEW_TERM,)).fetchall()

        for row in results:
            print(
                f"{row['office_code']}: {row['status']} "
                f"({row['reason']}) = {row['total']}"
            )


if __name__ == "__main__":
    main()
