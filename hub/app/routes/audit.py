"""GET /api/v1/audit-log (R16): admin only. ?verify=true re-walks the hash chain."""
from fastapi import APIRouter, Depends, HTTPException, Request

from ..db import get_db
from ..security.audit import list_events, verify_chain
from ..security.deps import require_roles
from ..security.validators import (ValidationError, validate_audit_action, validate_int_range,
                                   validate_iso_date, validate_query_params)

router = APIRouter(prefix="/api/v1", tags=["Audit"])

def _true_false(value):
    if value not in ("true", "false"):
        raise ValidationError("verify", "must be true or false")
    return value == "true"


_QUERY = {"page": lambda v: validate_int_range(v, 1, 100000, "page"),
          "size": lambda v: validate_int_range(v, 1, 50, "size"),
          "action": validate_audit_action,
          "from": lambda v: validate_iso_date(v, "from"),
          "to": lambda v: validate_iso_date(v, "to"),
          "verify": _true_false}


@router.get("/audit-log")
def audit_log(request: Request, user=Depends(require_roles("admin"))):
    try:
        q = validate_query_params(request.query_params, _QUERY)
    except ValidationError as exc:
        raise HTTPException(400, f"{exc.field}: {exc.message}") from None
    page, size = q.get("page", 1), q.get("size", 20)
    with get_db() as conn:
        if q.get("from") and q.get("to") and q["from"] > q["to"]:
            raise HTTPException(400, "from: must not be after to")
        rows, total = list_events(conn, page, size, q.get("action"), q.get("from"), q.get("to"))
        body = {"page": page, "size": size, "total": total, "has_next": page * size < total, "data": rows}
        if q.get("verify"):
            ok, bad_id = verify_chain(conn)
            body["chain_valid"], body["first_bad_audit_id"] = ok, bad_id
    return body
