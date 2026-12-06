"""FastAPI dependencies: who is calling, are they allowed, and is the query string on the allow-list."""
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..db import get_db
from .audit import add_audit_event
from .roles import has_role
from .tokens import TokenError, decode_token
from .users import load_user

_bearer = HTTPBearer(auto_error=False)
_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def client_ip(request):
    return request.client.host if request.client else None


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(_bearer)):
    """401 for a missing, bad or expired token. The user row is re-read on every call, so a
    deactivated account stops working at once."""
    if credentials is None:
        raise HTTPException(401, "Not authenticated", headers=_CHALLENGE)
    try:
        claims = decode_token(credentials.credentials)
        user_id = int(claims["sub"])
    except TokenError as exc:
        raise HTTPException(401, "Token expired" if exc.code == "EXPIRED" else "Invalid token",
                            headers=_CHALLENGE) from None
    except ValueError:
        raise HTTPException(401, "Invalid token", headers=_CHALLENGE) from None
    with get_db() as conn:
        user = load_user(conn, user_id)
    if user is None or not user["is_active"]:
        raise HTTPException(401, "Invalid token", headers=_CHALLENGE)
    return user


def require_roles(*allowed):
    """Dependency factory: `Depends(require_roles("staff", "admin"))`. 403 (and an audit entry) otherwise."""
    def dependency(request: Request, user=Depends(get_current_user)):
        if not has_role(user["role"], allowed):
            with get_db() as conn:
                add_audit_event(conn, "ACCESS_DENIED", user["user_id"], user["role"], "endpoint",
                                None, client_ip(request), f"{request.method} {request.url.path}")
            raise HTTPException(403, "You do not have access to this resource")
        return user
    return dependency


def allow_query(*names):
    """Dependency factory: reject any query parameter that is not on the list (R11)."""
    allowed = set(names)

    def dependency(request: Request):
        unknown = set(request.query_params.keys()) - allowed
        if unknown:
            raise HTTPException(400, "Unknown query parameter: " + ", ".join(sorted(unknown))[:80])
    return dependency
