# app/clearance.py — THIS FILE HAS HELPER FUNCTIONS ONLY, NO ROUTER!
from .db import get_db
from datetime import datetime

CURRENT_TERM = "2026-2027"  # Active academic term


def get_clearance(conn, student_id):
    """Get full clearance report for a single student — all offices + overall status"""
    # Get each office's status for this student in the current term
    rows = conn.execute("""
        SELECT office_code, status, reason, source, updated_at
        FROM clearance_status
        WHERE student_id = ? AND academic_term = ?
    """, (student_id, CURRENT_TERM)).fetchall()
    
    offices = {row["office_code"]: {
        "status": row["status"],
        "reason": row["reason"],
        "source": row["source"],
        "updated_at": row["updated_at"]
    } for row in rows}
    
    # Calculate overall — CLEARED only when ALL offices are CLEARED
    all_offices = conn.execute("SELECT code FROM offices").fetchall()
    total_offices = len(all_offices)
    cleared_count = sum(1 for o in offices.values() if o["status"] == "CLEARED")
    
    if cleared_count == total_offices:
        overall = "CLEARED"
    elif cleared_count == 0:
        overall = "NO_RECORD"
    else:
        overall = "HOLD"
    
    return {
        "student_id": student_id,
        "academic_term": CURRENT_TERM,
        "offices": offices,
        "overall_status": overall,
        "cleared_count": cleared_count,
        "total_offices": total_offices
    }


def evaluate_clearance(conn, student_id, office_code, status, reason=None, source="AUTO", updated_by=None):
    """
    Save one office's clearance status, then recalculate & save OVERALL.
    RULE: If ANY office = HOLD → OVERALL = HOLD
    """
    now = datetime.now().isoformat()
    
    # Upsert this specific office's status
    conn.execute("""
        INSERT OR REPLACE INTO clearance_status 
        (student_id, office_code, academic_term, status, reason, source, updated_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 
                COALESCE((SELECT created_at FROM clearance_status 
                         WHERE student_id = ? AND office_code = ? AND academic_term = ?), ?),
                ?)
    """, (student_id, office_code, CURRENT_TERM, status, reason, source, updated_by,
          student_id, office_code, CURRENT_TERM, now, now))
    
    # ✅ RECALCULATE OVERALL — CRITICAL FIX!
    # Get ALL office statuses for this student
    all_statuses = conn.execute("""
        SELECT status FROM clearance_status
        WHERE student_id = ? AND academic_term = ?
    """, (student_id, CURRENT_TERM)).fetchall()
    
    # If ANY office is HOLD → OVERALL = HOLD
    has_hold = any(s["status"] == "HOLD" for s in all_statuses)
    overall_status = "HOLD" if has_hold else "CLEARED"
    
    # Save OVERALL status as a special "office" record
    conn.execute("""
        INSERT OR REPLACE INTO clearance_status
        (student_id, office_code, academic_term, status, reason, source, updated_by, created_at, updated_at)
        VALUES (?, 'OVERALL', ?, ?, ?, ?, ?,
                COALESCE((SELECT created_at FROM clearance_status
                         WHERE student_id = ? AND office_code = 'OVERALL' AND academic_term = ?), ?),
                ?)
    """, (student_id, CURRENT_TERM, overall_status, None, source, updated_by,
          student_id, CURRENT_TERM, now, now))
    
    return {
        "student_id": student_id,
        "office_code": office_code,
        "status": status,
        "overall_status": overall_status
    }


def build_clearance_report(conn, program=None, status=None):
    """Build summary report of all students' clearance status"""
    # Base query
    if program:
        students = conn.execute("""
            SELECT s.student_id, s.last_name, s.first_name, s.program_code, c.overall_status
            FROM students s
            LEFT JOIN clearance_overall c ON s.student_id = c.student_id
            WHERE s.program_code = ?
            ORDER BY s.last_name, s.first_name
        """, (program,)).fetchall()
    else:
        students = conn.execute("""
            SELECT s.student_id, s.last_name, s.first_name, s.program_code, c.overall_status
            FROM students s
            LEFT JOIN clearance_overall c ON s.student_id = c.student_id
            ORDER BY s.last_name, s.first_name
        """).fetchall()
    
    # Count totals
    total = len(students)
    cleared = sum(1 for s in students if s["overall_status"] == "CLEARED")
    hold = sum(1 for s in students if s["overall_status"] == "HOLD")
    no_record = total - cleared - hold
    
    # Filter by status if requested
    if status:
        students = [s for s in students if s["overall_status"] == status]
    
    return {
        "total_students": total,
        "cleared": cleared,
        "hold": hold,
        "no_record": no_record,
        "students": [dict(s) for s in students]
    }


def clearance_summary(conn, program=None):
    """Get simple summary counts"""
    report = build_clearance_report(conn, program=program)
    return {
        "total": report["total_students"],
        "cleared": report["cleared"],
        "hold": report["hold"],
        "no_record": report["no_record"]
    }
