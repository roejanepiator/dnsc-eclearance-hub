"""Masked student IDs for public or posted output (R16). Contract format: 2023-59928 -> 2023-***28."""
import re

_STUDENT_ID = re.compile(r"[0-9]{4}-[0-9]{5}", re.ASCII)
# A UUID is matched first and returned unchanged, so slip ids in audit details are never mangled.
_ID_OR_UUID = re.compile(
    r"(?P<uuid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"|(?<![0-9])(?P<head>[0-9]{4})-[0-9]{3}(?P<tail>[0-9]{2})(?![0-9])", re.ASCII)


def mask_student_id(student_id):
    """Hide the middle of a student ID. Never raises; anything unexpected is masked more, not less."""
    if student_id is None:
        return ""
    text = str(student_id)
    if _STUDENT_ID.fullmatch(text):
        return text[:4] + "-***" + text[-2:]
    if len(text) <= 6:
        return "*" * len(text)
    return text[:2] + "*" * (len(text) - 4) + text[-2:]


def mask_ids_in_text(text):
    """Mask every student ID found inside free text (for audit-log details and error messages)."""
    if not text:
        return text
    return _ID_OR_UUID.sub(
        lambda m: m.group("uuid") or (m.group("head") + "-***" + m.group("tail")), str(text))
