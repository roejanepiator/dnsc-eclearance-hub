from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
import time
from ..db import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])

class LoginRequest(BaseModel):
    username: str
    password: str

def format_user(user_row):
    """Helper to format the user and add the display_name the frontend expects."""
    if not user_row:
        return None
    u = dict(user_row)
    # Generate a display name based on role
    if u["role"] == "staff":
        u["display_name"] = f"{u['office_code'].title()} Staff" if u.get('office_code') else "Staff"
    elif u["role"] == "admin":
        u["display_name"] = "Hub Admin"
    else:
        u["display_name"] = "Student User"
    return u

@router.post("/login")
def login(data: LoginRequest):
    with get_db() as conn:
        user = conn.execute(
            "SELECT user_id, username, role, office_code, student_id FROM users WHERE username = ?",
            (data.username,)
        ).fetchone()

        if not user:
            if data.username in ("student", "staff", "admin"):
                office = "LIBRARY" if data.username == "staff" else None
                sid = "2023-59928" if data.username == "student" else None
                
                conn.execute(
                    """INSERT INTO users 
                       (username, password_hash, role, office_code, student_id, created_at) 
                       VALUES (?, 'mock', ?, ?, ?, datetime('now'))""",
                    (data.username, data.username, office, sid)
                )
                conn.commit()
                
                user = conn.execute(
                    "SELECT user_id, username, role, office_code, student_id FROM users WHERE username = ?",
                    (data.username,)
                ).fetchone()
            else:
                raise HTTPException(status_code=401, detail="Invalid username or password")

        mock_token = f"demo-token-{user['username']}-{int(time.time())}"
        return {
            "access_token": mock_token,
            "token_type": "bearer",
            "user": format_user(user)
        }

@router.get("/me")
def get_current_user(authorization: Optional[str] = Header(None)):
    with get_db() as conn:
        # For the demo, grab the first user (since we don't decode the token yet)
        user = conn.execute(
            "SELECT user_id, username, role, office_code, student_id FROM users LIMIT 1"
        ).fetchone()
        
        if not user:
            raise HTTPException(status_code=401, detail="Not authenticated")
            
        return format_user(user)