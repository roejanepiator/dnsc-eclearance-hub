"""One place for 'now', in Philippine time, so tests can pass a fixed time."""
from datetime import datetime, timedelta, timezone

PH_TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(PH_TZ)


def iso(dt):
    return dt.astimezone(PH_TZ).isoformat(timespec="seconds")


def parse(text):
    """Parse an ISO-8601 time with offset. Raises ValueError for anything else."""
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("timestamp has no UTC offset")
    return dt
