"""Create a Hub user from the command line (the only way accounts are made: no default passwords).

    python -m scripts.create_user --username lib.staff --role staff --office LIBRARY
    python -m scripts.create_user --username rhea.morales --role student --student-id 2023-59928
    python -m scripts.create_user --username registrar --role admin

The password is typed at a hidden prompt (or read from the HUB_NEW_PASSWORD variable); it is never
passed on the command line or stored anywhere except as a salted PBKDF2 hash.
"""
import argparse
import getpass
import os
import sys

from app.db import get_db, init_db
from app.security.users import create_user
from app.security.validators import ValidationError


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--username", required=True)
    p.add_argument("--role", required=True, choices=("student", "staff", "admin"))
    p.add_argument("--office", help="LIBRARY, ACCOUNTING or STUDENT_AFFAIRS (staff only)")
    p.add_argument("--student-id", help="e.g. 2023-59928 (students only)")
    args = p.parse_args(argv)

    password = os.environ.get("HUB_NEW_PASSWORD") or getpass.getpass("Password: ")
    if not os.environ.get("HUB_NEW_PASSWORD") and getpass.getpass("Repeat password: ") != password:
        sys.exit("Passwords do not match.")
    init_db()
    try:
        with get_db() as conn:
            user_id = create_user(conn, args.username, password, args.role, args.office, args.student_id)
    except ValidationError as exc:
        sys.exit(f"Not created: {exc}")
    except Exception as exc:                                   # e.g. duplicate username, unknown student
        sys.exit(f"Not created: {type(exc).__name__}: {exc}")
    print(f"Created {args.role} account '{args.username}' (user_id {user_id}).")


if __name__ == "__main__":
    main()
