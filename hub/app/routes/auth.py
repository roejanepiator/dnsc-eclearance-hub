from fastapi import APIRouter, HTTPException, Header
from typing import Optional

from ..db import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


# ─────────────────────────────────────────────
# 🔹 GET /auth/me — Get Current Logged-in User
# ─────────────────────────────────────────────
@router.get("/me")
def get_current_user(authorization: Optional[str] = Header(None)):
    # TODO: Replace this with actual JWT token decoding when the security team finishes it.
    # For now, we simulate a logged-in user by grabbing the first user in the database.
    
    with get_db() as conn:
        # Fetch a user from the DB to simulate a session
        user = conn.execute(
            "SELECT user_id, username, role, office_code, student_id FROM users LIMIT 1"
        ).fetchone()
        
        if not user:
            raise HTTPException(
                status_code=401, 
                detail="No users found in the database. Please run the seed script."
            )
            
        return {
            "ok": True,
            "data": dict(user)
        }