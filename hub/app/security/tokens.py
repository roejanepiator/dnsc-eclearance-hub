"""Signed access tokens (R12): HS256 JWT, 30 minutes, no refresh (API contract decision 6)."""
from datetime import timedelta

import jwt

from . import clock
from .keys import derive_key

ALGORITHM = "HS256"
LIFETIME = timedelta(minutes=30)
ISSUER = "dnsc-eclearance-hub"


class TokenError(Exception):
    """code is EXPIRED or INVALID."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def _key(key):
    return key if key is not None else derive_key(b"jwt-v1")


def create_access_token(user_id, role, now=None, key=None, lifetime=LIFETIME):
    """The token carries only who (sub) and when. Role and office are read from the database on
    every request, so a deactivated or demoted user loses access immediately."""
    issued = now or clock.now()
    payload = {"sub": str(user_id), "role": role, "iss": ISSUER,
               "iat": int(issued.timestamp()), "exp": int((issued + lifetime).timestamp())}
    return jwt.encode(payload, _key(key), algorithm=ALGORITHM)


def decode_token(token, now=None, key=None):
    """Return the claims or raise TokenError. Only HS256 is accepted (blocks alg=none tricks)."""
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != ALGORITHM:
            raise TokenError("INVALID", "unexpected algorithm")
        # PyJWT checks exp against the real clock; to allow a fixed 'now' in tests we check it ourselves.
        claims = jwt.decode(token, _key(key), algorithms=[ALGORITHM], issuer=ISSUER,
                            options={"require": ["exp", "iat", "sub", "iss"], "verify_exp": False})
    except TokenError:
        raise
    except jwt.PyJWTError as exc:
        raise TokenError("INVALID", str(exc)) from exc
    current = (now or clock.now()).timestamp()
    if not isinstance(claims.get("exp"), (int, float)) or current >= claims["exp"]:
        raise TokenError("EXPIRED", "token expired")
    return claims
