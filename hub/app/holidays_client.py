"""Philippine holiday integration and clearance-deadline calculation (R6)."""
from datetime import date, datetime, timedelta, timezone

import httpx

from .db import get_db_connection

HOLIDAY_API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/PH"
MANILA = timezone(timedelta(hours=8))
CACHE_TTL = timedelta(hours=24)       # how long cached holidays are trusted before asking Nager.Date again
REQUEST_TIMEOUT = 5.0


class HolidayUnavailable(Exception):
    """The public API is unavailable and no usable cached holidays exist."""


def fetch_holidays(year: int):
    response = httpx.get(HOLIDAY_API_URL.format(year=year), timeout=REQUEST_TIMEOUT)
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


def _year_cache(conn, year: int):
    """(has_rows, newest fetched_at as datetime or None) for the cached holidays of one calendar year."""
    count, newest = conn.execute(
        "SELECT COUNT(*), MAX(fetched_at) FROM holidays WHERE holiday_date BETWEEN ? AND ?",
        (f"{year}-01-01", f"{year}-12-31"),
    ).fetchone()
    stamp = None
    if newest:
        try:
            stamp = datetime.fromisoformat(newest)
        except ValueError:
            stamp = None
    return count > 0, stamp


def _is_fresh(has_rows, stamp, now):
    return bool(has_rows and stamp is not None and stamp.tzinfo is not None and now - stamp < CACHE_TTL)


def deadline_details(conn, period_id=None, now=None):
    """Return the deadline payload for one period (or the latest), using cached holidays first.

    The public API is called only for a calendar year whose cache is missing or older than
    CACHE_TTL (24 h), so a student opening the page does not trigger a network call each time and
    the page still works when Nager.Date is down. If the refresh fails, the cached dates are used;
    if there is no cache at all, HolidayUnavailable is raised instead of inventing a deadline.
    The database is written only when something actually changed.
    """
    now = now or datetime.now(MANILA)
    query = ("SELECT period_id, term, nominal_deadline, final_deadline FROM clearance_periods "
             + ("ORDER BY period_id DESC LIMIT 1" if period_id is None else "WHERE period_id = ?"))
    period = conn.execute(query, () if period_id is None else (period_id,)).fetchone()
    if period is None:
        raise HolidayUnavailable("No active clearance period has been configured")

    nominal = date.fromisoformat(period[2])
    window_start = nominal - timedelta(days=31)
    refreshed, refresh_failed = False, False
    for year in sorted({nominal.year, window_start.year}):
        has_rows, stamp = _year_cache(conn, year)
        if _is_fresh(has_rows, stamp, now):
            continue
        try:
            _save_holidays(conn, year, fetch_holidays(year))
            refreshed = True
        except Exception:
            refresh_failed = True

    holiday_map = _cached_holidays(conn, window_start, nominal)
    if refresh_failed and not holiday_map:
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

    computed_at = now.isoformat(timespec="seconds")
    if period[3] != final.isoformat():
        conn.execute(
            "UPDATE clearance_periods SET final_deadline = ?, computed_at = ? WHERE period_id = ?",
            (final.isoformat(), computed_at, period[0]),
        )
    return {
        "term": period[1],
        "nominal_deadline": nominal.isoformat(),
        "final_deadline": final.isoformat(),
        "adjusted_for": adjusted,
        "holidays_source": "date.nager.at" if refreshed and not refresh_failed else "cached",
        "refresh_failed": refresh_failed,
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
