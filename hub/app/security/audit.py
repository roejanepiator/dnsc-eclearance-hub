"""Hash-chained audit log (R16, R4 option): who, what, when.

Each row stores prev_hash (the previous row's entry_hash, 'GENESIS' for the first) and an
entry_hash = HMAC-SHA256 over the row's fields plus prev_hash. The key comes from APP_SECRET_KEY,
so someone who can edit the database file still cannot recompute a valid chain. Editing, deleting
or re-ordering any row breaks verify_chain().
"""
import hashlib
import hmac
import json

from . import clock
from .keys import derive_key
from .masking import mask_ids_in_text, mask_student_id

GENESIS = "GENESIS"
_FIELDS = ("ts", "actor_user", "actor_role", "action", "target_type", "target_id",
           "ip_address", "details")


def _entry_hash(row, prev_hash, key):
    body = json.dumps([row[f] for f in _FIELDS] + [prev_hash], separators=(",", ":"),
                      ensure_ascii=True).encode()
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def _key(key):
    return key if key is not None else derive_key(b"audit-v1")


def add_audit_event(conn, action, actor_user=None, actor_role=None, target_type=None, target_id=None,
                    ip_address=None, details=None, now=None, key=None):
    """Append one event. Student IDs are masked before they are stored. Returns the stored row.

    The caller's connection is used; this function commits only the insert it makes itself.
    """
    key = _key(key)
    if target_id is not None:
        target_id = mask_student_id(target_id)
    if details is not None:
        details = mask_ids_in_text(str(details))[:500]
    if isinstance(now, str):
        # Import jobs already carry an ISO timestamp string; preserve that exact job time.
        timestamp = clock.parse(now).astimezone(clock.PH_TZ).isoformat(timespec="seconds")
    else:
        timestamp = clock.iso(now or clock.now())
    row = {"ts": timestamp, "actor_user": actor_user, "actor_role": actor_role,
           "action": action, "target_type": target_type, "target_id": target_id,
           "ip_address": ip_address, "details": details}
    own_txn = not conn.in_transaction
    if own_txn:
        conn.execute("BEGIN IMMEDIATE")      # two writers must not both extend the same chain tip
    try:
        last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY audit_id DESC LIMIT 1").fetchone()
        prev_hash = last[0] if last else GENESIS
        row["prev_hash"] = prev_hash
        row["entry_hash"] = _entry_hash(row, prev_hash, key)
        cur = conn.execute(
            "INSERT INTO audit_log (ts, actor_user, actor_role, action, target_type, target_id, "
            "ip_address, details, prev_hash, entry_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row["ts"], row["actor_user"], row["actor_role"], row["action"], row["target_type"],
             row["target_id"], row["ip_address"], row["details"], row["prev_hash"], row["entry_hash"]))
        row["audit_id"] = cur.lastrowid
        if own_txn:
            conn.commit()
    except Exception:
        if own_txn:
            conn.rollback()
        raise
    return row


def verify_chain(conn, key=None):
    """Re-walk the whole chain. Returns (True, None) or (False, audit_id of the first bad row)."""
    key = _key(key)
    prev = GENESIS
    cur = conn.execute("SELECT audit_id, ts, actor_user, actor_role, action, target_type, target_id, "
                       "ip_address, details, prev_hash, entry_hash FROM audit_log ORDER BY audit_id")
    for r in cur:
        row = dict(zip(("audit_id",) + _FIELDS + ("prev_hash", "entry_hash"), tuple(r)))
        if row["prev_hash"] != prev:
            return False, row["audit_id"]
        if not hmac.compare_digest(_entry_hash(row, prev, key), row["entry_hash"]):
            return False, row["audit_id"]
        prev = row["entry_hash"]
    return True, None


def list_events(conn, page=1, size=20, action=None, date_from=None, date_to=None):
    """Newest first. Returns (rows, total). Only masked IDs are ever stored, so rows are safe to show.

    date_from / date_to are YYYY-MM-DD strings (both days included). Timestamps are ISO-8601 text in
    Philippine time, so plain text comparison orders them correctly.
    """
    conditions, args = [], ()
    if action:
        conditions.append("action = ?")
        args += (action,)
    if date_from:
        conditions.append("ts >= ?")
        args += (date_from,)
    if date_to:
        from datetime import date, timedelta
        conditions.append("ts < ?")
        args += ((date.fromisoformat(date_to) + timedelta(days=1)).isoformat(),)
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    total = conn.execute(f"SELECT COUNT(*) FROM audit_log {where}", args).fetchone()[0]
    rows = conn.execute(
        f"SELECT audit_id, ts, actor_user, actor_role, action, target_type, target_id, details, "
        f"prev_hash, entry_hash FROM audit_log {where} ORDER BY audit_id DESC LIMIT ? OFFSET ?",
        args + (size, (page - 1) * size)).fetchall()
    cols = ("audit_id", "ts", "actor_user", "actor_role", "action", "target_type", "target_id",
            "details", "prev_hash", "entry_hash")
    return [dict(zip(cols, tuple(r))) for r in rows], total
