# app/clearance.py — helper functions only, no router
from .db import get_db
from datetime import datetime
import os

# Active academic term (Task 4): env override, falls back to seeded period at runtime.
CURRENT_TERM = os.getenv("CURRENT_TERM", "2026-2027")


def _resolve_term(conn, academic_term=None):
    """Resolve the term: explicit arg > latest clearance_periods row > env fallback."""
    if academic_term:
        return academic_term
    row = conn.execute(
        "SELECT term FROM clearance_periods ORDER BY period_id DESC LIMIT 1"
    ).fetchone()
    if row:
        return row["term"]
    return CURRENT_TERM


def _compute_overall(conn, student_id, term):
    """
    Single source of truth for OVERALL status.
    CLEARED only when EVERY signing office has a CLEARED record for the term.
    Mirrors the clearance_overall view exactly.
    """
    total = conn.execute("SELECT COUNT(*) AS n FROM offices").fetchone()["n"]
    if total == 0:
        return "HOLD"
    cleared = conn.execute("""
        SELECT COUNT(*) AS n
        FROM clearance_status c
        JOIN offices o ON o.code = c.office_code
        WHERE c.student_id = ? AND c.academic_term = ? AND c.status = 'CLEARED'
    """, (student_id, term)).fetchone()["n"]
    return "CLEARED" if cleared == total else "HOLD"


def get_clearance(conn, student_id, academic_term=None):
    """Get full clearance report for a single student — all offices + overall status."""
    term = _resolve_term(conn, academic_term)

    rows = conn.execute("""
        SELECT office_code, status, reason, source, updated_at
        FROM clearance_status
        WHERE student_id = ? AND academic_term = ?
    """, (student_id, term)).fetchall()

    offices = {row["office_code"]: {
        "status": row["status"],
        "reason": row["reason"],
        "source": row["source"],
        "updated_at": row["updated_at"],
    } for row in rows}

    all_offices = conn.execute("SELECT code FROM offices").fetchall()
    total_offices = len(all_offices)
    valid_codes = {o["code"] for o in all_offices}

    # Only count real signing offices (defensive: ignore any stray rows)
    cleared_count = sum(
        1 for code, info in offices.items()
        if code in valid_codes and info["status"] == "CLEARED"
    )
    hold_count = sum(
        1 for code, info in offices.items()
        if code in valid_codes and info["status"] == "HOLD"
    )
    record_count = cleared_count + hold_count

    if total_offices > 0 and cleared_count == total_offices:
        overall = "CLEARED"
    elif record_count == 0:
        overall = "NO_RECORD"
    else:
        overall = "HOLD"

    return {
        "student_id": student_id,
        "academic_term": term,
        "offices": offices,
        "overall_status": overall,
        "cleared_count": cleared_count,
        "total_offices": total_offices,
    }


def evaluate_clearance(conn, student_id, office_code, status, reason=None,
                       source="AUTO", updated_by=None, academic_term=None):
    """
    Save one office's clearance status, then return the recomputed OVERALL status.

    Note: OVERALL is NOT persisted into clearance_status. The clearance_overall
    view (and _compute_overall) are the source of truth. Persisting an OVERALL
    row would violate the office_code FK and would corrupt the view's
    'all offices CLEARED' count.
    """
    if office_code == "OVERALL":
        raise ValueError("office_code 'OVERALL' is server-computed and cannot be set directly")
    if status not in ("CLEARED", "HOLD"):
        raise ValueError(f"status must be CLEARED or HOLD, got {status!r}")

    term = _resolve_term(conn, academic_term)
    now = datetime.now().isoformat()

    # Upsert the office row (preserves created_at via ON CONFLICT DO UPDATE)
    conn.execute("""
        INSERT INTO clearance_status
        (student_id, office_code, academic_term, status, reason, source,
         updated_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?,
                COALESCE((SELECT created_at FROM clearance_status
                          WHERE student_id = ? AND office_code = ?
                            AND academic_term = ?), ?),
                ?)
        ON CONFLICT(student_id, office_code, academic_term) DO UPDATE SET
            status     = excluded.status,
            reason     = excluded.reason,
            source     = excluded.source,
            updated_by = excluded.updated_by,
            updated_at = excluded.updated_at
    """, (student_id, office_code, term, status, reason, source, updated_by,
          student_id, office_code, term, now,
          now))
    conn.commit()

    overall = _compute_overall(conn, student_id, term)

    return {
        "student_id": student_id,
        "office_code": office_code,
        "status": status,
        "academic_term": term,
        "overall_status": overall,
    }


def build_clearance_report(conn, program=None, status=None):
    """Build summary report of all students' clearance status (view-backed)."""
    if program:
        students = conn.execute("""
            SELECT s.student_id, s.last_name, s.first_name, s.program_code,
                   COALESCE(c.overall_status, 'HOLD') AS overall_status
            FROM students s
            LEFT JOIN clearance_overall c ON s.student_id = c.student_id
            WHERE s.program_code = ?
            ORDER BY s.last_name, s.first_name
        """, (program,)).fetchall()
    else:
        students = conn.execute("""
            SELECT s.student_id, s.last_name, s.first_name, s.program_code,
                   COALESCE(c.overall_status, 'HOLD') AS overall_status
            FROM students s
            LEFT JOIN clearance_overall c ON s.student_id = c.student_id
            ORDER BY s.last_name, s.first_name
        """).fetchall()

    total = len(students)
    cleared = sum(1 for s in students if s["overall_status"] == "CLEARED")
    hold = sum(1 for s in students if s["overall_status"] == "HOLD")
    no_record = total - cleared - hold

    if status:
        students = [s for s in students if s["overall_status"] == status]

    return {
        "total_students": total,
        "cleared": cleared,
        "hold": hold,
        "no_record": no_record,
        "students": [dict(s) for s in students],
    }


def clearance_summary(conn, program=None):
    """Get simple summary counts."""
    report = build_clearance_report(conn, program=program)
    return {
        "total": report["total_students"],
        "cleared": report["cleared"],
        "hold": report["hold"],
        "no_record": report["no_record"],
    }