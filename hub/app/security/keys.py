"""Per-purpose signing keys (R13). Nothing is hard-coded: the root secret comes from .env.

JWTs, the audit log and R15 clearance slips each use a purpose-specific key derived from
APP_SECRET_KEY (or SLIP_SIGNING_KEY for slips, if set). Import manifests are checked with
IMPORT_HMAC_KEY (falling back to HMAC_SIGNING_KEY): that key is shared with the office systems that
sign their export files, so it is deliberately NOT used to sign clearance slips.
"""
import hashlib
import hmac


def derive_key(purpose, root_secret=None):
    """Return a 32-byte key for `purpose` (for example b"slip-v1")."""
    if root_secret is None:
        from ..config import settings          # imported late so this module needs no .env to import
        root_secret = settings.app_secret_key
    if not root_secret:
        raise RuntimeError("APP_SECRET_KEY is empty")
    root = root_secret.encode() if isinstance(root_secret, str) else root_secret
    return hmac.new(root, b"dnsc-hub/" + purpose, hashlib.sha256).digest()


def slip_key():
    """Key that signs and verifies clearance slips (R15). Never the office-shared manifest key."""
    from ..config import settings
    if settings.slip_signing_key:
        return settings.slip_signing_key.encode("utf-8")
    return derive_key(b"slip-v1")
