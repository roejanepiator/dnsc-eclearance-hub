"""Security tests (R11-R17) that need no server: passwords, tokens, validators, audit chain, slips,
login lockout, injection attempts and signed import files.

Plain unittest classes, so `python -m pytest` and `python -m unittest` both run them.
"""
import json
import os
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path

# The settings object reads these when first imported; real values come from .env on a real run.
for _name, _value in (("REGISTRAR_API_KEY", "test"), ("HMAC_SIGNING_KEY", "test"),
                      ("APP_SECRET_KEY", "unit-test-secret-not-real-0123456789"), ("STARTER_HMAC_KEY", "test")):
    os.environ.setdefault(_name, _value)

import jwt  # noqa: E402

from app.security import audit, clock, passwords, slips, tokens, users  # noqa: E402
from app.security.masking import mask_ids_in_text, mask_student_id  # noqa: E402
from app.security.roles import can_set_office_status, can_view_student_clearance, has_role  # noqa: E402
from app.security.validators import (ValidationError, validate_import_file, validate_int_range,  # noqa: E402
                                     validate_query_params, validate_reason, validate_report_format,
                                     validate_slip_id, validate_student_id, validate_username)

HUB = Path(__file__).resolve().parent.parent
DROP = HUB / "drop_folder"
LIB = DROP / "library_export_2026-11-20.xml"
ACC = DROP / "accounting_balances_2026-11-20.csv"
TAMPERED = HUB / "tamper_tests" / "accounting_balances_2026-11-20.csv"
STARTER_KEY = "it312-starter-demo-key-change-me"      # public demo key from the starter kit
FAST = 1000                                            # PBKDF2 rounds for tests only


def make_db(with_students=True):
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((HUB / "db" / "schema.sql").read_text(encoding="utf-8"))
    if with_students:
        for s in json.loads((HUB / "registrar_students.json").read_text(encoding="utf-8"))["students"]:
            conn.execute("INSERT INTO students VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '2026-11-20T22:30:00+08:00')",
                         (s["student_id"], s["last_name"], s["first_name"], s["middle_initial"],
                          s["program_code"], s["program_name"], s["year_level"], s["email"], s["status"]))
        conn.commit()
    return conn


class SecretsTests(unittest.TestCase):
    """R13: no key, password or token is written into the source code."""

    def test_no_hardcoded_secrets_in_app_code(self):
        import re
        pattern = re.compile(r"""(?i)\b\w*(secret|api_?key|password|passwd|token|signing_?key)\w*\s*=\s*["'][^"'\s]{6,}["']""")
        offenders = []
        for path in (HUB / "app").rglob("*.py"):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    offenders.append(f"{path.relative_to(HUB)}:{number}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_env_files_are_ignored_by_git(self):
        ignore = (HUB / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", ignore.splitlines())


class PasswordTests(unittest.TestCase):
    def test_round_trip_and_wrong_password(self):
        h = passwords.hash_password("correct horse", iterations=FAST)
        self.assertTrue(h.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(passwords.verify_password("correct horse", h))
        self.assertFalse(passwords.verify_password("correct horsE", h))
        self.assertNotIn("correct horse", h)

    def test_same_password_gets_a_different_salt_each_time(self):
        a = passwords.hash_password("same-password", iterations=FAST)
        b = passwords.hash_password("same-password", iterations=FAST)
        self.assertNotEqual(a, b)

    def test_damaged_hashes_return_false_not_an_error(self):
        for bad in ("", "plaintext", "pbkdf2_sha256$x$y$z", "md5$1$AA==$AA==", None,
                    "pbkdf2_sha256$99999999999$AA==$AA=="):
            self.assertFalse(passwords.verify_password("x", bad), bad)

    def test_rehash_flag(self):
        self.assertTrue(passwords.needs_rehash(passwords.hash_password("x", iterations=FAST)))
        self.assertFalse(passwords.needs_rehash(passwords.hash_password("x", iterations=700_000)))


class TokenTests(unittest.TestCase):
    KEY = b"k" * 32

    def test_valid_token_decodes(self):
        t = tokens.create_access_token(7, "staff", key=self.KEY)
        claims = tokens.decode_token(t, key=self.KEY)
        self.assertEqual((claims["sub"], claims["role"]), ("7", "staff"))

    def test_expired_token_is_rejected(self):
        t = tokens.create_access_token(7, "staff", key=self.KEY)
        later = clock.now() + timedelta(minutes=31)
        with self.assertRaises(tokens.TokenError) as ctx:
            tokens.decode_token(t, now=later, key=self.KEY)
        self.assertEqual(ctx.exception.code, "EXPIRED")

    def test_token_just_inside_its_lifetime_still_works(self):
        t = tokens.create_access_token(7, "staff", key=self.KEY)
        tokens.decode_token(t, now=clock.now() + timedelta(minutes=29), key=self.KEY)

    def test_tampered_or_foreign_tokens_are_rejected(self):
        t = tokens.create_access_token(7, "student", key=self.KEY)
        head, body, sig = t.split(".")
        forged_body = jwt.api_jws.base64url_encode(json.dumps(
            {"sub": "1", "role": "admin", "iss": tokens.ISSUER, "iat": 1, "exp": 4102444800}).encode()).decode()
        for bad in (f"{head}.{forged_body}.{sig}", t + "x", "garbage", ""):
            with self.assertRaises(tokens.TokenError, msg=bad):
                tokens.decode_token(bad, key=self.KEY)
        with self.assertRaises(tokens.TokenError):                      # signed with another key
            tokens.decode_token(t, key=b"z" * 32)

    def test_alg_none_is_rejected(self):
        unsigned = jwt.encode({"sub": "1", "iss": tokens.ISSUER, "iat": 1, "exp": 4102444800},
                              None, algorithm="none")
        with self.assertRaises(tokens.TokenError):
            tokens.decode_token(unsigned, key=self.KEY)


class MaskingAndRoleTests(unittest.TestCase):
    def test_contract_format(self):
        self.assertEqual(mask_student_id("2023-59928"), "2023-***28")

    def test_odd_input_is_masked_harder_never_leaked(self):
        self.assertEqual(mask_student_id(None), "")
        self.assertEqual(mask_student_id("abc"), "***")
        self.assertNotIn("59928", mask_student_id("2023-599288"))

    def test_ids_inside_free_text(self):
        self.assertEqual(mask_ids_in_text("held 2023-59928 and 2025-81367"), "held 2023-***28 and 2025-***67")

    def test_slip_ids_survive_masking_in_details(self):
        text = "slip 1b2c3d4e-1234-5678-9012-345678901234 for 2023-59928"
        self.assertEqual(mask_ids_in_text(text), "slip 1b2c3d4e-1234-5678-9012-345678901234 for 2023-***28")

    def test_role_rules(self):
        staff = {"role": "staff", "office_code": "LIBRARY", "student_id": None}
        student = {"role": "student", "office_code": None, "student_id": "2023-59928"}
        admin = {"role": "admin", "office_code": None, "student_id": None}
        self.assertTrue(has_role("staff", ("staff", "admin")))
        self.assertFalse(has_role("student", ("staff", "admin")))
        self.assertTrue(can_set_office_status(staff, "LIBRARY"))
        self.assertFalse(can_set_office_status(staff, "ACCOUNTING"))
        self.assertFalse(can_set_office_status(student, "LIBRARY"))
        self.assertTrue(can_set_office_status(admin, "ACCOUNTING"))
        self.assertTrue(can_view_student_clearance(student, "2023-59928"))
        self.assertFalse(can_view_student_clearance(student, "2025-81367"))
        self.assertTrue(can_view_student_clearance(staff, "2025-81367"))


class ValidatorTests(unittest.TestCase):
    def test_student_id_allow_list(self):
        self.assertEqual(validate_student_id("2023-59928"), "2023-59928")
        for bad in ("2023-5992", "2023-599288", "20235-9928", "2023-59928\n", " 2023-59928",
                    "\uff12\uff10\uff12\uff13-59928",                       # full-width digits
                    "2023-59928' OR '1'='1", "2023-59928; DROP TABLE students", "", None, 20235992):
            with self.assertRaises(ValidationError, msg=repr(bad)):
                validate_student_id(bad)

    def test_other_fields(self):
        self.assertEqual(validate_username("rhea.morales"), "rhea.morales")
        for bad in ("A", "ab", "UPPER", "has space", "x" * 33, "a;b", "admin' --"):
            with self.assertRaises(ValidationError, msg=bad):
                validate_username(bad)
        self.assertEqual(validate_report_format("CSV"), "csv")
        with self.assertRaises(ValidationError):
            validate_report_format("pdf")
        with self.assertRaises(ValidationError):
            validate_slip_id("1; DROP TABLE clearance_slips")
        self.assertIsNone(validate_reason("  ", required=False))
        with self.assertRaises(ValidationError):
            validate_reason("", required=True)
        with self.assertRaises(ValidationError):
            validate_reason("bad\x00text")
        with self.assertRaises(ValidationError):
            validate_reason("x" * 201)

    def test_query_string_allow_list(self):
        spec = {"page": lambda v: validate_int_range(v, 1, 100, "page")}
        self.assertEqual(validate_query_params({"page": "3"}, spec), {"page": 3})
        for bad in ({"page": "1 OR 1=1"}, {"page": "0"}, {"page": "-1"}, {"page": "1.5"}, {"sort": "name"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                validate_query_params(bad, spec)

    def test_real_starter_files_pass_import_validation(self):
        validate_import_file(LIB.name, LIB.read_bytes(), "LIBRARY")
        validate_import_file(ACC.name, ACC.read_bytes(), "ACCOUNTING")
        validate_import_file(TAMPERED.name, TAMPERED.read_bytes(), "ACCOUNTING")   # tamper is the HMAC's job

    def test_bad_import_files_are_refused(self):
        xml = LIB.read_bytes()
        csv_ = ACC.read_bytes()
        cases = [
            ("library.xml", b"", "LIBRARY"),
            ("library.csv", xml, "LIBRARY"),                                  # wrong extension
            ("../library.xml", xml, "LIBRARY"),                               # path traversal
            ("a/b.xml", xml, "LIBRARY"),
            ("library.xml", xml.replace(b"<borrowers", b'<!DOCTYPE x [<!ENTITY a "b">]><borrowers', 1), "LIBRARY"),
            ("library.xml", "<a/>".encode("utf-16"), "LIBRARY"),              # not UTF-8
            ("library.xml", b"x" * (5 * 1024 * 1024 + 1), "LIBRARY"),         # too big
            ("acc.csv", csv_.replace(b"StudentNo", b"Student", 1), "ACCOUNTING"),   # header changed
            ("acc.csv", b"StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate,Extra\n", "ACCOUNTING"),
            ("acc.csv", csv_ + b"\x00", "ACCOUNTING"),
            ("acc.csv", csv_, "REGISTRAR"),
        ]
        for name, data, source in cases:
            with self.assertRaises(ValidationError, msg=f"{name} {source}"):
                validate_import_file(name, data, source)


class AuditTests(unittest.TestCase):
    KEY = b"a" * 32

    def setUp(self):
        self.conn = make_db(with_students=False)

    def fill(self):
        for i in range(4):
            audit.add_audit_event(self.conn, "SIGN_OFF", actor_user=None, actor_role="staff", target_type="student",
                                  target_id="2023-59928", details=f"office=LIBRARY n={i}", key=self.KEY)

    def test_who_what_when_are_stored_and_ids_are_masked(self):
        row = audit.add_audit_event(self.conn, "SET_HOLD", actor_role="staff", target_type="student",
                                    target_id="2023-59928", details="reason: 2023-59928 owes fines", key=self.KEY)
        stored = self.conn.execute("SELECT ts, actor_role, action, target_id, details FROM audit_log").fetchone()
        self.assertEqual(stored[1:4], ("staff", "SET_HOLD", "2023-***28"))
        self.assertNotIn("59928", stored[4])
        self.assertRegex(stored[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+08:00$")
        self.assertEqual(row["prev_hash"], audit.GENESIS)

    def test_clean_chain_verifies(self):
        self.fill()
        self.assertEqual(audit.verify_chain(self.conn, key=self.KEY), (True, None))

    def test_edited_row_breaks_the_chain(self):
        self.fill()
        self.conn.execute("UPDATE audit_log SET action = 'SIGN_OFF', details = 'edited' WHERE audit_id = 2")
        self.assertEqual(audit.verify_chain(self.conn, key=self.KEY), (False, 2))

    def test_deleted_row_breaks_the_chain(self):
        self.fill()
        self.conn.execute("DELETE FROM audit_log WHERE audit_id = 2")
        self.assertEqual(audit.verify_chain(self.conn, key=self.KEY), (False, 3))

    def test_attacker_without_the_key_cannot_rebuild_a_valid_chain(self):
        self.fill()
        self.conn.execute("DELETE FROM audit_log")
        for i in range(3):
            audit.add_audit_event(self.conn, "SIGN_OFF", details=f"forged {i}", key=b"b" * 32)
        self.assertFalse(audit.verify_chain(self.conn, key=self.KEY)[0])


class SlipTests(unittest.TestCase):
    KEY = b"s" * 32

    def setUp(self):
        self.conn = make_db()
        self.now = clock.now()

    def issue(self):
        return slips.issue_slip(self.conn, "2023-59928", "CLEARED", now=self.now, key=self.KEY)

    def check(self, slip_id, when=None):
        return slips.verify_slip(self.conn, slip_id, now=when or self.now, key=self.KEY)

    def test_good_slip_verifies_and_shows_masked_id_only(self):
        slip = self.issue()
        result = self.check(slip["slip_id"])
        self.assertTrue(result["valid"])
        self.assertEqual(result["student_id"], "2023-***28")
        self.assertNotIn("59928", json.dumps(result))

    def test_hold_student_gets_no_slip(self):
        for status in ("HOLD", "NO_RECORD"):
            with self.assertRaises(slips.SlipError):
                slips.issue_slip(self.conn, "2023-59928", status, key=self.KEY)

    def test_tampered_payload_is_detected(self):
        slip = self.issue()
        self.conn.execute("UPDATE clearance_slips SET payload_json = replace(payload_json, '2023-59928', '2025-81367')")
        self.assertEqual(self.check(slip["slip_id"])["reason"], "SIGNATURE_MISMATCH")

    def test_edited_columns_are_detected(self):
        slip = self.issue()
        self.conn.execute("UPDATE clearance_slips SET expires_at = '2099-01-01T00:00:00+08:00'")
        self.assertEqual(self.check(slip["slip_id"])["reason"], "SIGNATURE_MISMATCH")

    def test_forged_signature_is_detected(self):
        slip = self.issue()
        self.conn.execute("UPDATE clearance_slips SET signature = ?", ("0" * 64,))
        self.assertEqual(self.check(slip["slip_id"])["reason"], "SIGNATURE_MISMATCH")

    def test_slip_signed_with_another_key_is_detected(self):
        slip = slips.issue_slip(self.conn, "2023-59928", "CLEARED", now=self.now, key=b"x" * 32)
        self.assertEqual(self.check(slip["slip_id"])["reason"], "SIGNATURE_MISMATCH")

    def test_expired_slip(self):
        slip = self.issue()
        result = self.check(slip["slip_id"], self.now + timedelta(days=15))
        self.assertEqual((result["valid"], result["reason"]), (False, "EXPIRED"))
        self.assertTrue(self.check(slip["slip_id"], self.now + timedelta(days=13))["valid"])

    def test_hold_revokes_earlier_slips(self):
        slip = self.issue()
        self.assertEqual(slips.revoke_slips_for_student(self.conn, "2023-59928"), 1)
        self.assertEqual(self.check(slip["slip_id"])["reason"], "REVOKED")

    def test_unknown_slip_is_none(self):
        self.assertIsNone(self.check("00000000-0000-4000-8000-000000000000"))

    def test_payload_is_canonical_json_with_the_contract_fields(self):
        slip = self.issue()
        stored = self.conn.execute("SELECT payload_json FROM clearance_slips").fetchone()[0]
        self.assertEqual(sorted(json.loads(stored)), ["expires_at", "issued_at", "overall", "slip_id", "student_id"])
        self.assertNotIn(" ", stored)
        self.assertEqual(slips.sign_payload(stored, self.KEY), slip["signature"])

    def test_qr_png(self):
        try:
            import qrcode  # noqa: F401
        except ImportError:
            self.skipTest("qrcode not installed here (it is in requirements.txt)")
        import base64
        png = base64.b64decode(slips.qr_png_base64("https://example.test/api/v1/slips/x/verify"))
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_db()
        self.now = clock.now()
        users.create_user(self.conn, "rhea.morales", "S3cret-pass!", "student", student_id="2023-59928",
                          iterations=FAST)
        users.create_user(self.conn, "lib.staff", "L1brary-pass!", "staff", office_code="LIBRARY", iterations=FAST)

    def actions(self):
        return [r[0] for r in self.conn.execute("SELECT action FROM audit_log ORDER BY audit_id")]

    def test_good_login_is_audited(self):
        user = users.authenticate(self.conn, "rhea.morales", "S3cret-pass!", now=self.now)
        self.assertEqual((user["role"], user["student_id"]), ("student", "2023-59928"))
        self.assertEqual(self.actions(), ["LOGIN_OK"])
        self.assertNotIn("password_hash", users.public_user(user))

    def test_wrong_password_and_unknown_user_look_the_same(self):
        codes = []
        for name, pw in (("rhea.morales", "wrong-password"), ("nobody.here", "whatever-123")):
            with self.assertRaises(users.AuthError) as ctx:
                users.authenticate(self.conn, name, pw, now=self.now)
            codes.append(ctx.exception.code)
        self.assertEqual(codes, ["INVALID_CREDENTIALS", "INVALID_CREDENTIALS"])
        self.assertEqual(self.actions(), ["LOGIN_FAIL", "LOGIN_FAIL"])

    def test_lockout_after_five_failures_then_recovery(self):
        for _ in range(5):
            with self.assertRaises(users.AuthError):
                users.authenticate(self.conn, "rhea.morales", "bad-password", now=self.now)
        with self.assertRaises(users.AuthError) as ctx:                  # even the RIGHT password is refused
            users.authenticate(self.conn, "rhea.morales", "S3cret-pass!", now=self.now)
        self.assertEqual(ctx.exception.code, "LOCKED")
        self.assertIn("LOGIN_LOCKED", self.actions())
        later = self.now + users.LOCKOUT + timedelta(seconds=1)
        self.assertEqual(users.authenticate(self.conn, "rhea.morales", "S3cret-pass!", now=later)["username"],
                         "rhea.morales")

    def test_inactive_account_cannot_log_in(self):
        self.conn.execute("UPDATE users SET is_active = 0 WHERE username = 'lib.staff'")
        with self.assertRaises(users.AuthError):
            users.authenticate(self.conn, "lib.staff", "L1brary-pass!", now=self.now)

    def test_sql_injection_in_login_fields(self):
        before = self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        for name, pw in (("' OR 1=1 --", "x"), ("admin'--", "x"), ("rhea.morales", "' OR '1'='1"),
                         ("rhea.morales'; DROP TABLE users; --", "x")):
            with self.assertRaises(users.AuthError, msg=name):
                users.authenticate(self.conn, name, pw, now=self.now)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], before)

    def test_injection_text_is_stored_as_data_not_run(self):
        evil = "2023-59928'; DROP TABLE audit_log; --"
        audit.add_audit_event(self.conn, "VIEW_STUDENT", details=evil, key=b"a" * 32)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], 1)

    def test_create_user_rules(self):
        for kwargs in ({"role": "staff"},                                  # staff needs an office
                       {"role": "student"},                                # student needs an ID
                       {"role": "student", "student_id": "2023-59928", "office_code": "LIBRARY"},
                       {"role": "root"}):
            with self.assertRaises(ValidationError, msg=str(kwargs)):
                users.create_user(self.conn, "someone.new", "Another-pass1", iterations=FAST, **kwargs)
        with self.assertRaises(ValidationError):
            users.create_user(self.conn, "weak.pw", "short", "admin", iterations=FAST)


class SignedImportTests(unittest.TestCase):
    """R14 evidence at the security layer: a changed file and a replayed file never get imported.

    These tests need app.importers.service, which imports `recompute` from app.clearance. If that
    import fails, these tests fail on purpose: the import pipeline is broken, not the test.
    """

    def setUp(self):
        from app.importers.service import import_file
        self.import_file = import_file

    def test_tampered_file_is_rejected_before_any_row_is_read(self):
        conn = make_db()
        result = self.import_file(conn, TAMPERED, "ACCOUNTING", STARTER_KEY)
        self.assertEqual((result["status"], result["reject_reason"]), ("REJECTED", "HASH_MISMATCH"))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_records").fetchone()[0], 0)

    def test_replayed_file_is_rejected(self):
        conn = make_db()
        self.assertEqual(self.import_file(conn, LIB, "LIBRARY", STARTER_KEY)["status"], "ACCEPTED")
        again = self.import_file(conn, LIB, "LIBRARY", STARTER_KEY)
        self.assertEqual((again["status"], again["reject_reason"]), ("REJECTED", "REPLAY"))

    def test_wrong_key_is_rejected(self):
        result = self.import_file(make_db(), LIB, "LIBRARY", "not-the-signing-key")
        self.assertEqual((result["status"], result["reject_reason"]), ("REJECTED", "SIGNATURE_INVALID"))


if __name__ == "__main__":
    unittest.main()
