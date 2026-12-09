"""GET /api/v1/deadline: public-holiday-adjusted academic clearance deadline."""
from fastapi import APIRouter, Depends, HTTPException

from ..db import get_db
from ..holidays_client import HolidayUnavailable, deadline_details
from ..security.deps import get_current_user

router = APIRouter(prefix="/api/v1", tags=["Deadline"])


@router.get("/deadline")
def get_deadline(user=Depends(get_current_user)):
    try:
        with get_db() as conn:
            return deadline_details(conn)
    except HolidayUnavailable as exc:
        raise HTTPException(502, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(500, f"Invalid deadline configuration: {exc}") from None
