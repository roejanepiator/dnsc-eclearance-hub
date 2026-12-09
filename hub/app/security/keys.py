"""Per-purpose signing keys (R13). Nothing is hard-coded: the root secret comes from .env.

JWTs and the audit log use purpose-specific keys derived from APP_SECRET_KEY. R15 clearance
slips use the dedicated HMAC_SIGNING_KEY specified by the API contract; import manifests may
use IMPORT_HMAC_KEY (falling back to HMAC_SIGNING_KEY when no separate key is configured).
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
