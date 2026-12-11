"""Report exports (Data engineer, R10) and the daily HOLD summary (R2).

* build_clearance_report()  -> CSV, JSON or XML text with MASKED student IDs
                               (the Hub API's GET /reports/clearance calls this)
* write_hold_summaries()    -> one CSV per office listing the students on HOLD
                               (the automation script calls this every run)
All functions take an open sqlite3 connection and only read from it.
"""
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from . import security
from .clearance import OFFICES, current_term, get_clearance
from .importers.common import now_iso

CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "xml": "application/xml; charset=utf-8",
}
_PROGRAM_RE = re.compile(r"[A-Za-z0-9-]{1,12}")          # allow-list for the program filter (R11)
_COLUMNS = ["student_id", "name", "program_code", "year_level", "student_status", "overall",
            "library_status", "library_reason", "accounting_status", "accounting_reason",
            "student_affairs_status", "student_affairs_reason"]


# --------------------------------------------------------------------------- masking
def _fallback_mask(student_id):
    """Contract format: 2023-59928 -> 2023-***28. Used only until Security's function exists."""
    return student_id[:4] + "-***" + student_id[-2:]


def _masker(mask=None):
    """Use the given function, else the Security engineer's mask_student_id, else the fallback."""
    return mask or getattr(security, "mask_student_id", None) or _fallback_mask


# --------------------------------------------------------------------------- data
def _display_name(last, first, middle):
    return f"{last.upper()}, {first}" + (f" {middle}." if middle else "")


def _safe_cell(value):
    """Stop spreadsheet formula injection: a cell that starts with = + - @ is shown as text."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _collect(conn, overall=None, program=None, mask=None):
    """One dict per student (masked ID) with per-office status, newest data from the database."""
    if overall is not None and overall not in ("CLEARED", "HOLD"):
        raise ValueError("overall must be CLEARED or HOLD")
    if program is not None and not _PROGRAM_RE.fullmatch(program):
        raise ValueError("program must be 1-12 letters, digits or dashes")
    mask = _masker(mask)

    sql = ("SELECT student_id, last_name, first_name, middle_initial, program_code, year_level, status "
           "FROM students")
    params = ()
    if program is not None:
        sql += " WHERE program_code = ?"
        params = (program,)
    sql += " ORDER BY last_name, first_name, student_id"

    rows = []
    for sid, last, first, middle, prog, year, status in conn.execute(sql, params).fetchall():
        data = get_clearance(conn, sid, status)
        if overall is not None and data["overall"] != overall:
            continue
        offices = {o["office"]: o for o in data["offices"]}
        rows.append({
            "student_id": mask(sid), "name": _display_name(last, first, middle),
            "program_code": prog, "year_level": year, "student_status": status,
            "overall": data["overall"],
            "offices": [{"office": o, "status": offices[o]["status"], "reason": offices[o]["reason"]}
                        for o in OFFICES],
        })
    return rows


# --------------------------------------------------------------------------- report formats
def _to_csv(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(_COLUMNS)
    for r in rows:
        line = [r["student_id"], r["name"], r["program_code"], r["year_level"], r["student_status"], r["overall"]]
        for office in r["offices"]:
            line += [office["status"], office["reason"]]
        writer.writerow([_safe_cell(v) for v in line])
    return out.getvalue()


def _to_json(rows, generated_at, filters):
    body = {"generated_at": generated_at, "filters": filters, "total": len(rows), "data": rows}
    return json.dumps(body, ensure_ascii=False, indent=2)


def _to_xml(rows, generated_at):
    root = ET.Element("clearanceReport", generatedAt=generated_at, total=str(len(rows)))
    for r in rows:
        student = ET.SubElement(root, "student")
        for tag, key in (("studentId", "student_id"), ("name", "name"), ("program", "program_code"),
                         ("yearLevel", "year_level"), ("status", "student_status"), ("overall", "overall")):
            ET.SubElement(student, tag).text = "" if r[key] is None else str(r[key])
        offices = ET.SubElement(student, "offices")
        for o in r["offices"]:
            attrs = {"code": o["office"], "status": o["status"]}
            if o["reason"]:
                attrs["reason"] = o["reason"]
            ET.SubElement(offices, "office", attrs)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def build_clearance_report(conn, fmt, overall=None, program=None, mask=None, now=None):
    """Return (content_type, text) for the Registrar report. Raises ValueError for bad input."""
    fmt = (fmt or "").lower()
    if fmt not in CONTENT_TYPES:
        raise ValueError("format must be csv, json or xml")
    rows = _collect(conn, overall, program, mask)
    generated_at = now or now_iso()
    if fmt == "csv":
        text = _to_csv(rows)
    elif fmt == "json":
        text = _to_json(rows, generated_at, {"overall": overall, "program": program})
    else:
        text = _to_xml(rows, generated_at)
    return CONTENT_TYPES[fmt], text


# --------------------------------------------------------------------------- daily HOLD summary
def hold_summary(conn, mask=None):
    """{office: [row, ...]} with every student whose status for that office is HOLD (active term only).

    A student with no saved status row yet (for example a Registrar record added a moment ago) is
    judged with the same rules as the API, so nobody on HOLD is missing from the daily summary.
    """
    mask = _masker(mask)
    term = current_term(conn)
    summary = {office: [] for office in OFFICES}
    sql = ("SELECT c.office_code, s.student_id, s.last_name, s.first_name, s.middle_initial, "
           "s.program_code, s.year_level, c.reason, c.source, c.updated_at "
           "FROM clearance_status c JOIN students s ON s.student_id = c.student_id "
           "WHERE c.status = 'HOLD' AND c.academic_term = ? "
           "ORDER BY c.office_code, s.last_name, s.first_name, s.student_id")
    for office, sid, last, first, middle, prog, year, reason, source, updated in conn.execute(sql, (term,)):
        summary[office].append({
            "student_id": mask(sid), "name": _display_name(last, first, middle),
            "program_code": prog, "year_level": year, "reason": reason,
            "decided_by": source, "updated_at": updated})

    missing = conn.execute(
        "SELECT s.student_id, s.last_name, s.first_name, s.middle_initial, s.program_code, s.year_level, s.status "
        "FROM students s WHERE NOT EXISTS (SELECT 1 FROM clearance_status c "
        "WHERE c.student_id = s.student_id AND c.academic_term = ?) "
        "ORDER BY s.last_name, s.first_name, s.student_id", (term,)).fetchall()
    for sid, last, first, middle, prog, year, status in missing:
        for item in get_clearance(conn, sid, status)["offices"]:
            if item["status"] == "HOLD":
                summary[item["office"]].append({
                    "student_id": mask(sid), "name": _display_name(last, first, middle),
                    "program_code": prog, "year_level": year, "reason": item["reason"],
                    "decided_by": "AUTO", "updated_at": None})
    return summary


def write_hold_summaries(conn, folder, day, mask=None):
    """Write hold_summary_<day>_<OFFICE>.csv for each office. Returns {office: (path, count)}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written = {}
    for office, rows in hold_summary(conn, mask).items():
        path = folder / f"hold_summary_{day}_{office}.csv"
        out = io.StringIO(newline="")
        writer = csv.writer(out, lineterminator="\r\n")
        writer.writerow(["student_id", "name", "program_code", "year_level", "reason", "decided_by", "updated_at"])
        for r in rows:
            writer.writerow([_safe_cell(r[k]) for k in ("student_id", "name", "program_code", "year_level",
                                                       "reason", "decided_by", "updated_at")])
        path.write_text(out.getvalue(), encoding="utf-8", newline="")
        written[office] = (path, len(rows))
    return written