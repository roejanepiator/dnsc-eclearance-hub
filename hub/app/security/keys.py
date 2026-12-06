"""Per-purpose signing keys (R13). Nothing is hard-coded: the root secret comes from .env.

Tokens, slips and the audit log each get their own key derived from APP_SECRET_KEY, so a leak or
a mistake in one place cannot be replayed against another. HMAC_SIGNING_KEY is deliberately NOT
used here: it is shared with the office systems that sign the import manifests.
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
