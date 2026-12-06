"""POST /api/v1/auth/login and GET /api/v1/auth/me (R12)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..db import get_db
from ..security import clock
from ..security.deps import client_ip, get_current_user
from ..security.tokens import LIFETIME, create_access_token
from ..security.users import AuthError, authenticate, public_user

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=1024)


@router.post("/login")
def login(data: LoginRequest, request: Request):
    with get_db() as conn:
        try:
            user = authenticate(conn, data.username, data.password, ip=client_ip(request))
        except AuthError as exc:
            if exc.code == "LOCKED":
                raise HTTPException(429, "Too many failed attempts. Try again later.") from None
            raise HTTPException(401, "Wrong username or password",
                                headers={"WWW-Authenticate": "Bearer"}) from None
    token = create_access_token(user["user_id"], user["role"], now=clock.now())
    return {"access_token": token, "token_type": "Bearer",
            "expires_in": int(LIFETIME.total_seconds()), "user": public_user(user)}


@router.get("/me")
def me(user=Depends(get_current_user)):
    return public_user(user)
