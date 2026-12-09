"""Philippine holiday integration and clearance-deadline calculation (R6)."""
from datetime import date, datetime, timedelta, timezone

import httpx

from .db import get_db_connection

HOLIDAY_API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/PH"
MANILA = timezone(timedelta(hours=8))


class HolidayUnavailable(Exception):
    """The public API is unavailable and no usable cached holidays exist."""


def fetch_holidays(year: int):
    response = httpx.get(HOLIDAY_API_URL.format(year=year), timeout=10.0)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Nager.Date returned an unexpected response")
    return payload


def _save_holidays(conn, year: int, rows):
    fetched_at = datetime.now(MANILA).isoformat(timespec="seconds")
    saved = 0
    for item in rows:
        holiday_date = item.get("date")
        name = item.get("localName") or item.get("name")
        if not holiday_date or not name:
            continue
        date.fromisoformat(holiday_date)
        conn.execute(
            "INSERT INTO holidays (holiday_date, name, fetched_at) VALUES (?, ?, ?) "
            "ON CONFLICT(holiday_date) DO UPDATE SET name=excluded.name, fetched_at=excluded.fetched_at",
            (holiday_date, name, fetched_at),
        )
        saved += 1
    return saved


def fetch_and_save_holidays(year: int):
    """Compatibility helper used by the CLI; returns False when the public API is unavailable."""
    try:
        rows = fetch_holidays(year)
    except Exception:
        return False
    conn = get_db_connection()
    try:
        _save_holidays(conn, year, rows)
        conn.commit()
        return True
    finally:
        conn.close()


def _cached_holidays(conn, first_date: date, last_date: date):
    rows = conn.execute(
        "SELECT holiday_date, name FROM holidays WHERE holiday_date BETWEEN ? AND ?",
        (first_date.isoformat(), last_date.isoformat()),
    ).fetchall()
    return {date.fromisoformat(row[0]): row[1] for row in rows}


def deadline_details(conn, period_id=None):
    """Refresh/cache holidays and return a deadline payload for one or the latest period.

    If Nager.Date cannot be reached, cached dates are used. If there is no cache for the
    relevant year, HolidayUnavailable is raised instead of inventing a deadline.
    """
    if period_id is None:
        period = conn.execute(
            "SELECT period_id, term, nominal_deadline FROM clearance_periods "
            "ORDER BY period_id DESC LIMIT 1"
        ).fetchone()
    else:
        period = conn.execute(
            "SELECT period_id, term, nominal_deadline FROM clearance_periods WHERE period_id = ?",
            (period_id,),
        ).fetchone()
    if period is None:
        raise HolidayUnavailable("No active clearance period has been configured")

    nominal = date.fromisoformat(period[2])
    api_ok = True
    for year in {nominal.year, (nominal - timedelta(days=31)).year}:
        try:
            _save_holidays(conn, year, fetch_holidays(year))
        except Exception:
            api_ok = False

    holiday_map = _cached_holidays(conn, nominal - timedelta(days=31), nominal)
    if not api_ok and not holiday_map:
        raise HolidayUnavailable("Nager.Date is unavailable and no cached holidays exist for this deadline")

    final = nominal
    adjusted = []
    while final.weekday() >= 5 or final in holiday_map:
        if final.weekday() == 5:
            reason = "Saturday"
        elif final.weekday() == 6:
            reason = "Sunday"
        else:
            reason = holiday_map[final]
        adjusted.append({"date": final.isoformat(), "reason": reason})
        final -= timedelta(days=1)

    computed_at = datetime.now(MANILA).isoformat(timespec="seconds")
    conn.execute(
        "UPDATE clearance_periods SET final_deadline = ?, computed_at = ? WHERE period_id = ?",
        (final.isoformat(), computed_at, period[0]),
    )
    return {
        "term": period[1],
        "nominal_deadline": nominal.isoformat(),
        "final_deadline": final.isoformat(),
        "adjusted_for": adjusted,
        "holidays_source": "date.nager.at" if api_ok else "cached",
        "computed_at": computed_at,
    }


def calculate_final_deadline(nominal_deadline_str: str) -> str:
    """Legacy helper: calculate from the locally cached PH holiday table."""
    nominal = date.fromisoformat(nominal_deadline_str)
    conn = get_db_connection()
    try:
        holiday_dates = {r[0] for r in conn.execute("SELECT holiday_date FROM holidays")}
        current = nominal
        while current.weekday() >= 5 or current.isoformat() in holiday_dates:
            current -= timedelta(days=1)
        return current.isoformat()
    finally:
        conn.close()


def compute_deadline_for_period(conn, period_id: int):
    details = deadline_details(conn, period_id=period_id)
    return details["final_deadline"]
