"""Signed clearance slips (R15). The slip id goes in a QR code; any office can verify it.

signature = HMAC-SHA256(slip key, canonical_json(payload))
payload   = {slip_id, student_id, overall, issued_at, expires_at}   (keys sorted, no spaces)
The exact signed JSON is stored in clearance_slips.payload_json, so verification re-computes the
HMAC over the stored text and also checks that the table columns still agree with the payload.
"""
import base64
import hashlib
import hmac
import io
import json
import uuid
from datetime import timedelta

from . import clock
from .keys import derive_key
from .masking import mask_student_id

SLIP_LIFETIME = timedelta(days=14)


class SlipError(Exception):
    """code: NOT_CLEARED."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def _key(key):
    return key if key is not None else derive_key(b"slip-v1")


def canonical_json(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sign_payload(payload_json, key=None):
    return hmac.new(_key(key), payload_json.encode(), hashlib.sha256).hexdigest()


def issue_slip(conn, student_id, overall_status, now=None, key=None, lifetime=SLIP_LIFETIME):
    """Create, sign and store a slip. Only a CLEARED student gets one."""
    if overall_status != "CLEARED":
        raise SlipError("NOT_CLEARED", "a slip is only issued when every office has cleared the student")
    issued = now or clock.now()
    payload = {"slip_id": str(uuid.uuid4()), "student_id": student_id, "overall": "CLEARED",
               "issued_at": clock.iso(issued), "expires_at": clock.iso(issued + lifetime)}
    payload_json = canonical_json(payload)
    signature = sign_payload(payload_json, key)
    with conn:
        conn.execute(
            "INSERT INTO clearance_slips (slip_id, student_id, overall_status, payload_json, signature, "
            "issued_at, expires_at, revoked) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (payload["slip_id"], student_id, "CLEARED", payload_json, signature,
             payload["issued_at"], payload["expires_at"]))
    return payload | {"signature": signature}


def verify_slip(conn, slip_id, now=None, key=None):
    """Return None for an unknown slip, else {valid, reason, ...masked details}.

    reason is SIGNATURE_MISMATCH, REVOKED or EXPIRED when valid is False. Nothing sensitive is
    returned: the student ID is masked, so whoever scans the QR learns almost nothing.
    """
    row = conn.execute(
        "SELECT slip_id, student_id, overall_status, payload_json, signature, issued_at, expires_at, revoked "
        "FROM clearance_slips WHERE slip_id = ?", (slip_id,)).fetchone()
    if row is None:
        return None
    slip_id_, student_id, overall, payload_json, signature, issued_at, expires_at, revoked = tuple(row)
    out = {"valid": False, "reason": None, "student_id": mask_student_id(student_id),
           "overall": overall, "issued_at": issued_at, "expires_at": expires_at}

    if not hmac.compare_digest(sign_payload(payload_json, key), signature):
        return out | {"reason": "SIGNATURE_MISMATCH"}
    try:
        payload = json.loads(payload_json)
        consistent = (payload["slip_id"] == slip_id_ and payload["student_id"] == student_id
                      and payload["overall"] == overall == "CLEARED"
                      and payload["issued_at"] == issued_at and payload["expires_at"] == expires_at
                      and canonical_json(payload) == payload_json)
        expires = clock.parse(payload["expires_at"])
    except (ValueError, KeyError, TypeError):
        return out | {"reason": "SIGNATURE_MISMATCH"}
    if not consistent:                      # a table column was edited after signing
        return out | {"reason": "SIGNATURE_MISMATCH"}
    if revoked:
        return out | {"reason": "REVOKED"}
    if (now or clock.now()) >= expires:
        return out | {"reason": "EXPIRED"}
    return out | {"valid": True}


def revoke_slips_for_student(conn, student_id):
    """Called when a HOLD is set: earlier slips stop verifying.

    The caller owns the transaction; this helper deliberately does not commit.
    """
    cur = conn.execute("UPDATE clearance_slips SET revoked = 1 WHERE student_id = ? AND revoked = 0",
                       (student_id,))
    return cur.rowcount


def qr_png_base64(text):
    """PNG QR code of `text`, base64 encoded (needs the `qrcode` package, already in requirements)."""
    import qrcode
    image = qrcode.make(text)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")
