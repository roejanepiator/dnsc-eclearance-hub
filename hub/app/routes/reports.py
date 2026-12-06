"""GET /api/v1/reports/clearance (R10, R16): masked IDs, and every export is audited."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from ..db import get_db
from ..security.audit import add_audit_event
from ..security.deps import client_ip, require_roles
from ..security.validators import (ValidationError, validate_program_code, validate_query_params,
                                   validate_report_format, validate_status)

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])

# Admin only for now: the schema has no REGISTRAR office, so a Registrar staff login is an admin account.
_QUERY = {"format": validate_report_format, "overall": validate_status, "program": validate_program_code}


@router.get("/clearance")
def clearance_report(request: Request, user=Depends(require_roles("admin"))):
    try:
        q = validate_query_params(request.query_params, _QUERY)
        if "format" not in q:
            raise ValidationError("format", "is required")
    except ValidationError as exc:
        raise HTTPException(400, exc.message if exc.field == "query" else f"{exc.field}: {exc.message}") from None
    # Imported here, not at the top: app.exports needs the Data engineer's clearance helpers, and a
    # problem there must not stop the whole Hub from starting.
    from ..exports import build_clearance_report
    with get_db() as conn:
        content_type, text = build_clearance_report(conn, q["format"], q.get("overall"), q.get("program"))
        add_audit_event(conn, "EXPORT", user["user_id"], user["role"], "report", None, client_ip(request),
                        f"format={q['format']} overall={q.get('overall')} program={q.get('program')}")
    return Response(content=text, media_type=content_type)
