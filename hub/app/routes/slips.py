"""Clearance slips (R15): POST /api/v1/clearance/{id}/slip and GET /api/v1/slips/{id}/verify."""
from fastapi import APIRouter, Depends, HTTPException, Request

from ..clearance import get_clearance
from ..config import settings
from ..db import get_db
from ..security import slips
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.keys import slip_key
from ..security.ratelimit import SlidingWindowLimiter
from ..security.roles import can_view_student_clearance
from ..security.validators import ValidationError, validate_slip_id, validate_student_id

router = APIRouter(prefix="/api/v1", tags=["Slips"])

# The verify endpoint is public on purpose, so it is rate limited per client address, and the number of
# audit rows that failed checks can add is capped too (otherwise anyone could flood the audit log).
verify_limiter = SlidingWindowLimiter(limit=60, window_seconds=60)
verify_audit_limiter = SlidingWindowLimiter(limit=10, window_seconds=60)


def _verify_url(request, slip_id):
    base = settings.public_base_url.rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/api/v1/slips/{slip_id}/verify"


@router.post("/clearance/{student_id}/slip", status_code=201)
def create_slip(student_id: str, request: Request,
                user=Depends(require_roles("student", "staff", "admin"))):
    try:
        validate_student_id(student_id)
    except ValidationError as exc:
        raise HTTPException(400, exc.message) from None
    if not can_view_student_clearance(user, student_id):
        raise HTTPException(403, "You can only request your own slip")
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone():
            raise HTTPException(404, "Student not found")
        overall = get_clearance(conn, student_id)["overall_status"]
        try:
            slip = slips.issue_slip(conn, student_id, overall, key=slip_key())
        except slips.SlipError:
            raise HTTPException(409, "Clearance is not complete: no slip can be issued") from None
        add_audit_event(conn, "SLIP_ISSUED", user["user_id"], user["role"], "student", student_id,
                        client_ip(request), f"slip {slip['slip_id']}")
    url = _verify_url(request, slip["slip_id"])
    return {"slip_id": slip["slip_id"], "student_id": student_id, "overall": slip["overall"],
            "issued_at": slip["issued_at"], "expires_at": slip["expires_at"], "verify_url": url,
            "qr_png_base64": slips.qr_png_base64(url)}


@router.get("/slips/{slip_id}/verify")
def verify_slip(slip_id: str, request: Request):
    """Public on purpose: any office scans the QR. Returns masked data only."""
    ip = client_ip(request) or "unknown"
    if not verify_limiter.allow(ip):
        raise HTTPException(429, "Too many verification requests. Please wait a minute.",
                            headers={"Retry-After": "60"})
    try:
        validate_slip_id(slip_id)
    except ValidationError:
        raise HTTPException(404, "Slip not found") from None
    with get_db() as conn:
        result = slips.verify_slip(conn, slip_id, key=slip_key())
        if result is None:
            raise HTTPException(404, "Slip not found")
        if result["valid"]:                      # the student may have been put on HOLD after the slip was issued
            student_id = conn.execute("SELECT student_id FROM clearance_slips WHERE slip_id = ?",
                                      (slip_id,)).fetchone()[0]
            if get_clearance(conn, student_id)["overall_status"] != "CLEARED":
                result = result | {"valid": False, "reason": "STATUS_CHANGED"}
        if not result["valid"] and verify_audit_limiter.allow(ip):
            add_audit_event(conn, "SLIP_VERIFY_FAIL", None, None, "slip", None, client_ip(request),
                            f"slip {slip_id} {result['reason']}")
    return result
