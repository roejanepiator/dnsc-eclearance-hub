"""Allow-list validation of every input (R11): API bodies, query parameters, path parameters and
imported files. Everything is checked against what is ALLOWED, never against what is forbidden.

Each validate_* function returns the clean value or raises ValidationError(field, message).
All patterns use ASCII classes and fullmatch, so Unicode digits, trailing newlines and partial
matches cannot slip through.
"""
import re
from pathlib import PurePosixPath

OFFICE_CODES = ("LIBRARY", "ACCOUNTING", "STUDENT_AFFAIRS")
STAFF_OFFICE_CODES = OFFICE_CODES + ("REGISTRAR",)
STATUSES = ("CLEARED", "HOLD")
REPORT_FORMATS = ("csv", "json", "xml")
ROLE_NAMES = ("student", "staff", "admin")

MAX_IMPORT_BYTES = 5 * 1024 * 1024
IMPORT_EXTENSIONS = {"LIBRARY": ".xml", "ACCOUNTING": ".csv"}
ACCOUNTING_COLUMNS = ("StudentNo", "Name", "Term", "Assessed", "Paid", "Balance", "LastPaymentDate")

_STUDENT_ID = re.compile(r"[0-9]{4}-[0-9]{5}", re.ASCII)
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}", re.ASCII)
_PROGRAM = re.compile(r"[A-Z]{2,12}", re.ASCII)
_TERM = re.compile(r"(?:1S|2S|SUM) [0-9]{4}-[0-9]{4}", re.ASCII)       # same shape the importers store: 1S 2026-2027
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_SLIP_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.ASCII)
_ACTION = re.compile(r"[A-Z][A-Z_]{1,39}", re.ASCII)
_FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", re.ASCII)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class ValidationError(ValueError):
    def __init__(self, field, message):
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


def _text(field, value):
    if not isinstance(value, str):
        raise ValidationError(field, "must be text")
    return value


def validate_student_id(value, field="student_id"):
    if not _STUDENT_ID.fullmatch(_text(field, value)):
        raise ValidationError(field, "must look like 2023-59928")
    return value


def validate_office_code(value, field="office_code"):
    """Validate a clearance-signing office (Registrar is not a clearance office)."""
    if _text(field, value) not in OFFICE_CODES:
        raise ValidationError(field, "must be one of " + ", ".join(OFFICE_CODES))
    return value


def validate_staff_office_code(value, field="office_code"):
    """Validate a staff account's home office, including non-signing Registrar staff."""
    if _text(field, value) not in STAFF_OFFICE_CODES:
        raise ValidationError(field, "must be one of " + ", ".join(STAFF_OFFICE_CODES))
    return value


def validate_status(value, field="status"):
    if _text(field, value) not in STATUSES:
        raise ValidationError(field, "must be CLEARED or HOLD")
    return value


def validate_reason(value, required=False, field="reason", max_len=200):
    """Free text written by staff. Allowed: printable text up to 200 characters, no control chars."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValidationError(field, "is required")
        return None
    text = _text(field, value).strip()
    if len(text) > max_len:
        raise ValidationError(field, f"must be at most {max_len} characters")
    if _CONTROL.search(text):
        raise ValidationError(field, "contains control characters")
    return text


def validate_username(value, field="username"):
    if not _USERNAME.fullmatch(_text(field, value)):
        raise ValidationError(field, "3-32 characters: lowercase letters, digits, . _ -")
    return value


def validate_password(value, field="password"):
    text = _text(field, value)
    if not 8 <= len(text) <= 128:
        raise ValidationError(field, "must be 8-128 characters")
    return text


def validate_role(value, field="role"):
    if _text(field, value) not in ROLE_NAMES:
        raise ValidationError(field, "must be student, staff or admin")
    return value


def validate_program_code(value, field="program"):
    if not _PROGRAM.fullmatch(_text(field, value)):
        raise ValidationError(field, "must be a Registrar program code such as IT")
    return value


def validate_academic_term(value, field="academic_term"):
    if not _TERM.fullmatch(_text(field, value)):
        raise ValidationError(field, "must look like 1S 2026-2027")
    return value


def validate_iso_date(value, field="date"):
    """A real calendar date written YYYY-MM-DD (used by the audit-log from/to filters)."""
    from datetime import date
    text = _text(field, value)
    try:
        if not _ISO_DATE.fullmatch(text):
            raise ValueError
        date.fromisoformat(text)
    except ValueError:
        raise ValidationError(field, "must be a real date written YYYY-MM-DD") from None
    return text


def validate_report_format(value, field="format"):
    if _text(field, value).lower() not in REPORT_FORMATS:
        raise ValidationError(field, "must be csv, json or xml")
    return value.lower()


def validate_slip_id(value, field="slip_id"):
    if not _SLIP_ID.fullmatch(_text(field, value)):
        raise ValidationError(field, "must be a slip id (UUID)")
    return value


def validate_audit_action(value, field="action"):
    if not _ACTION.fullmatch(_text(field, value)):
        raise ValidationError(field, "must be an upper-case action name")
    return value


def validate_int_range(value, low, high, field):
    """Query parameters arrive as text; accept only plain digits."""
    if isinstance(value, bool):
        raise ValidationError(field, "must be a whole number")
    if isinstance(value, str):
        if not re.fullmatch(r"[0-9]{1,9}", value, re.ASCII):
            raise ValidationError(field, "must be a whole number")
        value = int(value)
    if not isinstance(value, int) or not low <= value <= high:
        raise ValidationError(field, f"must be between {low} and {high}")
    return value


def validate_query_params(params, spec):
    """Allow-list a query string. `spec` maps each ALLOWED name to a one-argument validator.
    Unknown names are rejected. Returns {name: clean value} for the names that were sent."""
    clean = {}
    for name in params:
        if name not in spec:
            raise ValidationError("query", "unknown parameter")
        clean[name] = spec[name](params[name])
    return clean


# ----------------------------------------------------------------------------- import files
def validate_import_file(filename, data, source):
    """Check a file BEFORE it is handed to the importer (the HMAC manifest check comes after).

    Allowed: a plain file name with the right extension for the source, non-empty, at most 5 MB,
    valid UTF-8 text. XML must not declare a DOCTYPE or ENTITY (XXE and entity bombs); CSV must have
    exactly the agreed header columns. Returns None or raises ValidationError.
    """
    source = (source or "").upper()
    if source not in IMPORT_EXTENSIONS:
        raise ValidationError("source", "must be LIBRARY or ACCOUNTING")
    name = _text("filename", filename)
    if PurePosixPath(name).name != name or "\\" in name or ".." in name or not _FILENAME.fullmatch(name):
        raise ValidationError("filename", "must be a plain file name")
    if not name.lower().endswith(IMPORT_EXTENSIONS[source]):
        raise ValidationError("filename", f"must end with {IMPORT_EXTENSIONS[source]}")
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValidationError("file", "is empty")
    if len(data) > MAX_IMPORT_BYTES:
        raise ValidationError("file", "is larger than 5 MB")
    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationError("file", "must be UTF-8 text") from None
    if "\x00" in text:
        raise ValidationError("file", "contains NUL bytes")
    if source == "LIBRARY":
        upper = text.upper()
        if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
            raise ValidationError("file", "XML must not declare a DOCTYPE or ENTITY")
        if not text.lstrip().startswith("<"):
            raise ValidationError("file", "is not XML")
    else:
        header = [c.strip() for c in text.split("\n", 1)[0].strip().split(",")]
        if tuple(header) != ACCOUNTING_COLUMNS:
            raise ValidationError("file", "CSV header does not match the agreed columns")
