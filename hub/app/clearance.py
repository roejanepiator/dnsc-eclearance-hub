"""CLEARED / HOLD rules (Data engineer, feature 3). Single source of truth: docs/api_contract.md
sections 5 and 6. All functions take an open sqlite3 connection and never commit; the caller does.
"""
import json
from .importers.common import now_iso

OFFICES = ("LIBRARY", "ACCOUNTING", "STUDENT_AFFAIRS")

# --------------------------------------------------------------------------- helpers
def current_term(conn):
    """The term whose balance counts."""
    row = conn.execute("SELECT term FROM clearance_periods ORDER BY period_id DESC LIMIT 1").fetchone()
    if row:
        return row[0]
    row = conn.execute(
        "SELECT term FROM accounting_records GROUP BY term ORDER BY COUNT(*) DESC, term DESC LIMIT 1").fetchone()
    return row[0] if row else "2026-2027"

def load_conflicts(conn):
    """Students whose rows disagreed (DATA_CONFLICT) in the newest ACCEPTED import."""
    conflicts = {"LIBRARY": set(), "ACCOUNTING": set()}
    for source in conflicts:
        latest = conn.execute(
            "SELECT MAX(import_id) FROM import_files WHERE source = ? AND status = 'ACCEPTED'",
            (source,)).fetchone()[0]
        if latest is None:
            continue
        rows = conn.execute(
            "SELECT raw_data FROM import_rejects WHERE import_id = ? AND reason_code = 'DATA_CONFLICT'",
            (latest,)).fetchall()
        for (raw,) in rows:
            try:
                conflicts[source].add(json.loads(raw)["student_id"])
            except (ValueError, KeyError, TypeError):
                pass
    return conflicts

def compute_student_offices(conn, student_id, student_status, term, conflicts):
    """Apply the contract rules."""
    if student_status == "LOA":
        return {o: ("HOLD", "ON_LOA") for o in OFFICES}
    result = {}
    # LIBRARY
    if student_id in conflicts["LIBRARY"]:
        result["LIBRARY"] = ("HOLD", "NEEDS_REVIEW")
    else:
        row = conn.execute(
            "SELECT unreturned_books, unpaid_fines FROM library_records WHERE student_id = ?",
            (student_id,)).fetchone()
        if row and row[0] > 0:
            result["LIBRARY"] = ("HOLD", "UNRETURNED_BOOKS")
        elif row and row[1] > 0:
            result["LIBRARY"] = ("HOLD", "UNPAID_FINES")
        else:
            result["LIBRARY"] = ("CLEARED", None)
    # ACCOUNTING
    if student_id in conflicts["ACCOUNTING"]:
        result["ACCOUNTING"] = ("HOLD", "NEEDS_REVIEW")
    else:
        row = None
        if term is not None:
            row = conn.execute(
                "SELECT balance FROM accounting_records WHERE student_id = ? AND term = ?",
                (student_id, term)).fetchone()
        if row is None:
            result["ACCOUNTING"] = ("HOLD", "NO_ACCOUNTING_RECORD")
        elif row[0] > 0:
            result["ACCOUNTING"] = ("HOLD", "BALANCE_DUE")
        else:
            result["ACCOUNTING"] = ("CLEARED", None)
    # STUDENT_AFFAIRS
    row = conn.execute(
        "SELECT 1 FROM affairs_records WHERE student_id = ? AND outstanding = 1 LIMIT 1",
        (student_id,)).fetchone()
    result["STUDENT_AFFAIRS"] = ("HOLD", "AFFAIRS_OUTSTANDING") if row else ("CLEARED", None)
    return result

# --------------------------------------------------------------------------- writing
def recompute(conn, student_ids=None, changed=None, now=None):
    """Recompute AUTO clearance_status rows."""
    changed = changed or {}
    now = now or now_iso()
    term = current_term(conn)
    conflicts = load_conflicts(conn)
    replaced = []
    students = conn.execute("SELECT student_id, status FROM students").fetchall()
    wanted = set(student_ids) if student_ids is not None else None
    
    for student_id, status in students:
        if wanted is not None and student_id not in wanted:
            continue
        computed = compute_student_offices(conn, student_id, status, term, conflicts)
        
        # WE ADDED: AND academic_term = ? so it doesn't pull history
        existing = {r[0]: r for r in conn.execute(
            "SELECT office_code, status, reason, source FROM clearance_status WHERE student_id = ? AND academic_term = ?",
            (student_id, term))}
            
        for office, (new_status, new_reason) in computed.items():
            old = existing.get(office)
            if old and old[3] == "MANUAL":
                if student_id not in changed.get(office, ()):
                    continue
                replaced.append({"student_id": student_id, "office": office,
                                 "manual_status": old[1], "manual_reason": old[2],
                                 "new_status": new_status, "new_reason": new_reason})
            elif old and old[1] == new_status and old[2] == new_reason:
                continue
            
            # WE ADDED: academic_term to the INSERT
            conn.execute(
                "INSERT OR REPLACE INTO clearance_status "
                "(student_id, office_code, academic_term, status, reason, source, updated_by, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'AUTO', NULL, ?)",
                (student_id, office, term, new_status, new_reason, now))
    return replaced

# --------------------------------------------------------------------------- reading
def get_clearance(conn, student_id, student_status=None, academic_term=None):
    """One student's clearance."""
    if student_status is None:
        row = conn.execute("SELECT status FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if row is None:
            return None
        student_status = row[0]
    
    term = academic_term or current_term(conn)
    saved = {r[0]: r for r in conn.execute(
        "SELECT office_code, status, reason, updated_at FROM clearance_status WHERE student_id = ? AND academic_term = ?",
        (student_id, term))}
        
    computed = compute_student_offices(conn, student_id, student_status, term, load_conflicts(conn))
    offices = []
    for office in OFFICES:
        if office in saved:
            _, status, reason, updated_at = saved[office]
        else:
            (status, reason), updated_at = computed[office], None
        offices.append({"office": office, "status": status, "reason": reason, "updated_at": updated_at})
        
    overall = "CLEARED" if all(o["status"] == "CLEARED" for o in offices) else "HOLD"
    
    return {"student_id": student_id, "overall": overall, "overall_status": overall, 
            "offices": offices, "academic_term": term}

def clearance_summary(conn, now=None, program=None):
    """Counts for GET /clearance/summary."""
    total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    cleared = conn.execute("SELECT COUNT(*) FROM clearance_overall WHERE overall_status = 'CLEARED'").fetchone()[0]
    by_office = {office: {"cleared": 0, "hold": 0} for office in OFFICES}
    for office, status, count in conn.execute(
            "SELECT office_code, status, COUNT(*) FROM clearance_status GROUP BY office_code, status"):
        if office in by_office:
            by_office[office][status.lower()] = count
            
    hold = total_students - cleared
    # WE ADDED: total and no_record to keep your route happy
    return {"total_students": total_students, "total": total_students, "cleared": cleared, 
            "hold": hold, "no_record": 0, "by_office": by_office, "as_of": now or now_iso()}

def evaluate_clearance(*args, **kwargs):
    """Hybrid function: supports both the team's legacy dict input and the route's manual update."""
    
    # 1. Handle legacy dict input (from team's tests)
    if args and isinstance(args[0], dict):
        student = args[0]
        from .db import get_db
        with get_db() as conn:
            data = get_clearance(conn, student["student_id"], student.get("status") or "ENROLLED")
        return {
            "student_id": data["student_id"],
            "status": data["overall"],
            "reasons": [o["reason"] for o in data["offices"] if o["reason"]],
        }
        
    # 2. Handle new manual update signature (from our route)
    conn = kwargs.get("conn") or (args[0] if len(args) > 0 else None)
    student_id = kwargs.get("student_id") or (args[1] if len(args) > 1 else None)
    office_code = kwargs.get("office_code") or (args[2] if len(args) > 2 else None)
    status = kwargs.get("status") or (args[3] if len(args) > 3 else None)
    reason = kwargs.get("reason") or (args[4] if len(args) > 4 else None)
    source = kwargs.get("source") or "AUTO"
    updated_by = kwargs.get("updated_by")
    academic_term = kwargs.get("academic_term")

    if office_code == "OVERALL":
        raise ValueError("office_code 'OVERALL' is server-computed and cannot be set directly")
    if status not in ("CLEARED", "HOLD"):
        raise ValueError(f"status must be CLEARED or HOLD, got {status!r}")

    term = academic_term or current_term(conn)
    now = now_iso()
    
    conn.execute("""
        INSERT INTO clearance_status 
        (student_id, office_code, academic_term, status, reason, source, updated_by, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(student_id, office_code, academic_term) DO UPDATE SET
            status = excluded.status, reason = excluded.reason, source = excluded.source,
            updated_by = excluded.updated_by, updated_at = excluded.updated_at
    """, (student_id, office_code, term, status, reason, source, updated_by, now))
    
    data = get_clearance(conn, student_id, academic_term=term)
    return {
        "student_id": student_id, 
        "office_code": office_code, 
        "status": status, 
        "academic_term": term, 
        "overall_status": data["overall"]
    }