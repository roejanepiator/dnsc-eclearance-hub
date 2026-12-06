"""Salted password hashes (R12). PBKDF2-HMAC-SHA256 from the standard library: the spec names
PBKDF2 or bcrypt, and this needs no extra package.

Stored form:  pbkdf2_sha256$<iterations>$<salt b64>$<hash b64>
"""
import base64
import hashlib
import hmac
import os

ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 600_000          # OWASP 2023 guidance for PBKDF2-HMAC-SHA256
MAX_ITERATIONS = 5_000_000            # refuse absurd values read from a damaged or hostile row
SALT_BYTES = 16
MAX_PASSWORD_BYTES = 1024             # stop huge inputs from burning CPU


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _derive(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def hash_password(password, iterations=DEFAULT_ITERATIONS):
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("password too long")
    salt = os.urandom(SALT_BYTES)
    return f"{ALGORITHM}${iterations}${_b64(salt)}${_b64(_derive(password, salt, iterations))}"


def verify_password(password, stored):
    """True only for the right password. Malformed hashes return False instead of raising."""
    try:
        algorithm, iters, salt_b64, hash_b64 = stored.split("$")
        iterations = int(iters)
        if algorithm != ALGORITHM or not 1 <= iterations <= MAX_ITERATIONS:
            return False
        salt = base64.b64decode(salt_b64, validate=True)
        expected = base64.b64decode(hash_b64, validate=True)
    except (AttributeError, ValueError):
        return False
    if not isinstance(password, str) or len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return False
    return hmac.compare_digest(_derive(password, salt, iterations), expected)


def needs_rehash(stored, iterations=DEFAULT_ITERATIONS):
    try:
        return int(stored.split("$")[1]) < iterations
    except (AttributeError, IndexError, ValueError):
        return True


# A real hash that matches no password: login verifies against it when the username is unknown,
# so a wrong username and a wrong password take about the same time.
_DUMMY_HASH = hash_password("dummy-password-for-timing", iterations=DEFAULT_ITERATIONS)


def verify_dummy(password):
    verify_password(password, _DUMMY_HASH)
    return False
