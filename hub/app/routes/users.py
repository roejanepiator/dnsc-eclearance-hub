"""Account management (admin only, R12): list users, create users, switch an account on or off.

Until now accounts could only be made from the command line. Passwords are hashed with PBKDF2 before
they are stored, are never returned, and the audit log records who did what (never the password).
"""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..db import get_db
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.masking import mask_student_id
from ..security.users import create_user
from ..security.validators import ValidationError

router = APIRouter(prefix="/api/v1/users", tags=["Users"])


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., max_length=32)
    password: str = Field(..., max_length=128)
    role: str
    office_code: str | None = None
    student_id: str | None = None


class ActiveFlag(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


def _public(row):
    return {"user_id": row["user_id"], "username": row["username"], "role": row["role"],
            "office": row["office_code"], "student_id": mask_student_id(row["student_id"]) if row["student_id"] else None,
            "is_active": bool(row["is_active"]), "locked_until": row["locked_until"],
            "created_at": row["created_at"]}


@router.get("")
def list_users(user=Depends(require_roles("admin"))):
    with get_db() as conn:
        rows = conn.execute("SELECT user_id, username, role, office_code, student_id, is_active, locked_until, "
                            "created_at FROM users ORDER BY role, username").fetchall()
    return {"total": len(rows), "data": [_public(r) for r in rows]}


@router.post("", status_code=201)
def add_user(data: NewUser, request: Request, user=Depends(require_roles("admin"))):
    with get_db() as conn:
        try:
            new_id = create_user(conn, data.username, data.password, data.role, data.office_code, data.student_id)
        except ValidationError as exc:
            raise HTTPException(400, f"{exc.field}: {exc.message}") from None
        except sqlite3.IntegrityError:
            # duplicate username, or a student account for a student the Registrar does not have
            raise HTTPException(409, "That username is taken, or the student ID is not in the Registrar list") from None
        add_audit_event(conn, "USER_CREATED", user["user_id"], user["role"], "user", str(new_id), client_ip(request),
                        f"username={data.username} role={data.role}")
    return {"ok": True, "user_id": new_id, "username": data.username, "role": data.role}


@router.put("/{user_id}/active")
def set_active(user_id: int, data: ActiveFlag, request: Request, user=Depends(require_roles("admin"))):
    if user_id == user["user_id"] and not data.is_active:
        raise HTTPException(409, "You cannot deactivate your own account")
    with get_db() as conn:
        row = conn.execute("SELECT username FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "User not found")
        conn.execute("UPDATE users SET is_active = ?, failed_attempts = 0, locked_until = NULL WHERE user_id = ?",
                     (1 if data.is_active else 0, user_id))
        add_audit_event(conn, "USER_ACTIVATED" if data.is_active else "USER_DEACTIVATED", user["user_id"],
                        user["role"], "user", str(user_id), client_ip(request), f"username={row['username']}")
    return {"ok": True, "user_id": user_id, "is_active": data.is_active}
