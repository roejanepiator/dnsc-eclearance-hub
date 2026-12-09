"""Role rules (R12). Roles: student, staff, admin (group project). Pure functions, easy to test."""

ROLES = ("student", "staff", "admin")
OFFICES = ("LIBRARY", "ACCOUNTING", "STUDENT_AFFAIRS")


def has_role(user_role, allowed):
    """True if user_role is one of `allowed` (a single role name or a collection of them)."""
    if isinstance(allowed, str):
        allowed = (allowed,)
    return user_role in allowed


def can_set_office_status(user, office_code):
    """Admin: any office. Staff: only their own office. Students: never."""
    if user["role"] == "admin":
        return True
    return user["role"] == "staff" and user.get("office_code") == office_code


def can_view_student_clearance(user, student_id):
    """Students see only their own record; staff and admin see any."""
    if user["role"] in ("staff", "admin"):
        return True
    return user["role"] == "student" and user.get("student_id") == student_id


def can_export_reports(user):
    """Only admins and Registrar staff can export the official clearance report."""
    return user["role"] == "admin" or (
        user["role"] == "staff" and user.get("office_code") == "REGISTRAR"
    )
