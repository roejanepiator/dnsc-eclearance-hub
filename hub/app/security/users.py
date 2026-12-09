"""User records, login and lockout (R12). Parameterized SQL only (R13)."""
from datetime import timedelta

from . import clock
from .audit import add_audit_event
from .passwords import DEFAULT_ITERATIONS, hash_password, needs_rehash, verify_dummy, verify_password
from .validators import (ValidationError, validate_staff_office_code, validate_password, validate_role,
                         validate_student_id, validate_username)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT = timedelta(minutes=15)

_COLUMNS = "user_id, username, password_hash, role, office_code, student_id, is_active, failed_attempts, locked_until"


class AuthError(Exception):
    """code: INVALID_CREDENTIALS or LOCKED. The message never says which part was wrong."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _as_user(row):
    keys = ("user_id", "username", "password_hash", "role", "office_code", "student_id",
            "is_active", "failed_attempts", "locked_until")
    return dict(zip(keys, tuple(row)))


def public_user(user):
    """What may be sent to a client: never the hash or the lockout counters."""
    # Generate a friendly display name from the username (e.g., 'lib.staff' -> 'Lib Staff')
    display_name = user["username"].replace(".", " ").replace("_", " ").title()
    
    return {
        "user_id": user["user_id"], 
        "username": user["username"], 
        "display_name": display_name,  # <--- Added this so the frontend doesn't crash
        "role": user["role"],
        "office": user["office_code"], 
        "student_id": user["student_id"]
    }

def create_user(conn, username, password, role, office_code=None, student_id=None, now=None,
                iterations=DEFAULT_ITERATIONS):
    validate_username(username)
    validate_password(password)
    validate_role(role)
    if role == "staff":
        validate_staff_office_code(office_code, "office_code")
    elif office_code is not None:
        raise ValidationError("office_code", "only staff accounts have an office")
    if role == "student":
        validate_student_id(student_id)
    elif student_id is not None:
        raise ValidationError("student_id", "only student accounts are linked to a student")
    with conn:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, role, office_code, student_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (username, hash_password(password, iterations), role, office_code, student_id,
             clock.iso(now or clock.now())))
    return cur.lastrowid


def load_user(conn, user_id):
    row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return _as_user(row) if row else None


def authenticate(conn, username, password, ip=None, now=None):
    """Return the user dict or raise AuthError. Every outcome is written to the audit log."""
    now = now or clock.now()
    row = None
    try:
        validate_username(username)
        row = conn.execute(f"SELECT {_COLUMNS} FROM users WHERE username = ?", (username,)).fetchone()
    except ValidationError:
        pass                                             # malformed names are just 'unknown user'
    shown = username if isinstance(username, str) and len(username) <= 32 else "?"

    if row is None:
        verify_dummy(password if isinstance(password, str) else "")   # same work as a real check
        add_audit_event(conn, "LOGIN_FAIL", ip_address=ip, details=f"unknown user {shown}", now=now)
        raise AuthError("INVALID_CREDENTIALS")
    user = _as_user(row)

    if user["locked_until"] and clock.parse(user["locked_until"]) > now:
        add_audit_event(conn, "LOGIN_LOCKED", user["user_id"], user["role"], "user", str(user["user_id"]),
                        ip, now=now)
        raise AuthError("LOCKED")

    if not user["is_active"] or not verify_password(password, user["password_hash"]):
        failed = user["failed_attempts"] + 1
        lock = clock.iso(now + LOCKOUT) if failed >= MAX_FAILED_ATTEMPTS else None
        with conn:
            conn.execute("UPDATE users SET failed_attempts = ?, locked_until = ? WHERE user_id = ?",
                         (0 if lock else failed, lock, user["user_id"]))
        add_audit_event(conn, "LOGIN_FAIL", user["user_id"], user["role"], "user", str(user["user_id"]),
                        ip, "account locked" if lock else None, now=now)
        raise AuthError("INVALID_CREDENTIALS")

    with conn:
        conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE user_id = ?",
                     (user["user_id"],))
        if needs_rehash(user["password_hash"]):          # quietly upgrade old hashes
            conn.execute("UPDATE users SET password_hash = ? WHERE user_id = ?",
                         (hash_password(password), user["user_id"]))
    add_audit_event(conn, "LOGIN_OK", user["user_id"], user["role"], "user", str(user["user_id"]), ip, now=now)
    return user
