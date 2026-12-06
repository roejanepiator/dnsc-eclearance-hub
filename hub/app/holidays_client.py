import httpx
from datetime import date, timedelta
import sqlite3
from .db import get_db_connection
from datetime import datetime

# We'll use a free public API for Philippine Holidays
HOLIDAY_API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/PH"

def fetch_and_save_holidays(year: int):
    """Fetch PH holidays from API and save to the database."""
    try:
        response = httpx.get(HOLIDAY_API_URL.format(year=year), timeout=10.0)
        response.raise_for_status()
        holidays = response.json()
    except Exception as e:
        print(f"Failed to fetch holidays: {e}")
        return False

    conn = get_db_connection()
    try:
        now = datetime.now().isoformat()
        for h in holidays:
            # The API returns date as YYYY-MM-DD
            holiday_date = h.get("date")
            name = h.get("localName") or h.get("name")
            if holiday_date and name:
                conn.execute(
                    "INSERT OR IGNORE INTO holidays (holiday_date, name, fetched_at) VALUES (?, ?, ?)",
                    (holiday_date, name, now)
                )
        conn.commit()
        return True
    finally:
        conn.close()

def calculate_final_deadline(nominal_deadline_str: str) -> str:
    """
    Takes a nominal deadline (YYYY-MM-DD) and moves it backwards to the nearest
    valid business day (skipping weekends and PH holidays).
    """
    nominal_date = date.fromisoformat(nominal_deadline_str)
    
    conn = get_db_connection()
    try:
        # Get all holiday dates for that year from our DB
        holidays_rows = conn.execute("SELECT holiday_date FROM holidays").fetchall()
        holiday_dates = {row["holiday_date"] for row in holidays_rows}
        
        current_date = nominal_date
        # Keep moving back 1 day while it's a weekend (5=Sat, 6=Sun) or a holiday
        while current_date.weekday() >= 5 or current_date.isoformat() in holiday_dates:
            current_date -= timedelta(days=1)
            
        return current_date.isoformat()
    finally:
        conn.close()

def compute_deadline_for_period(conn, period_id: int):
    """Calculates and updates the final_deadline for a specific clearance period."""
    row = conn.execute("SELECT nominal_deadline FROM clearance_periods WHERE period_id = ?", (period_id,)).fetchone()
    if not row:
        return None
        
    nominal = row["nominal_deadline"]
    final_deadline = calculate_final_deadline(nominal)
    
    conn.execute(
        "UPDATE clearance_periods SET final_deadline = ?, computed_at = datetime('now') WHERE period_id = ?",
        (final_deadline, period_id)
    )
    conn.commit()
    return final_deadline