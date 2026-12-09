"""Security tests through the real HTTP API (R12, R15, R16, R17): wrong role, expired token,
SQL injection, lockout, signed slips and the audit trail.

Uses FastAPI's TestClient with a throw-away SQLite file, so no server or .env is needed.
Skipped (not failed) only when fastapi/httpx are not installed at all.
"""
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

for _name, _value in (("REGISTRAR_API_KEY", "test"), ("HMAC_SIGNING_KEY", "test"),
                      ("APP_SECRET_KEY", "unit-test-secret-not-real-0123456789"), ("STARTER_HMAC_KEY", "test")):
    os.environ.setdefault(_name, _value)

try:
    from fastapi.testclient import TestClient
except ImportError:                                   # pragma: no cover
    TestClient = None

if TestClient is not None:
    import app.db as appdb
    from app.main import app
    from app.security import clock, tokens, users

PASSWORD = "Test-pass-1234"
RAW_ID = re.compile(r"(?<![0-9A-Za-z-])\d{4}-\d{5}(?![0-9A-Za-z-])")      # an UNmasked student ID (not inside a UUID)
RHEA, ANA = "2023-59928", "2025-81367"
API = "/api/v1"


@unittest.skipIf(TestClient is None, "fastapi / httpx are not installed")
class ApiSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._orig_path = appdb.DB_PATH
        appdb.DB_PATH = Path(cls._tmp.name) / "test.sqlite"
        appdb.init_db(force=True)
        cls.db = sqlite3.connect(appdb.DB_PATH)
        cls.db.execute("PRAGMA foreign_keys = ON")
        for sid, last, first, prog in ((RHEA, "MORALES", "Rhea", "AGRI"), (ANA, "MORALES", "Ana", "EDMATH")):
            cls.db.execute("INSERT INTO students VALUES (?, ?, ?, NULL, ?, 'Program', 2, 'x@dnsc.edu.ph', "
                           "'ENROLLED', '2026-11-20T22:30:00+08:00')", (sid, last, first, prog))
        cls.db.commit()
        for name, role, kw in (("rhea", "student", {"student_id": RHEA}), ("ana", "student", {"student_id": ANA}),
                               ("lib.staff", "staff", {"office_code": "LIBRARY"}),
                               ("acc.staff", "staff", {"office_code": "ACCOUNTING"}),
                               ("registrar.staff", "staff", {"office_code": "REGISTRAR"}),
                               ("boss", "admin", {})):
            users.create_user(cls.db, f"{name}", PASSWORD, role, iterations=1000, **kw)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        appdb.DB_PATH = cls._orig_path
        cls._tmp.cleanup()

    # ------------------------------------------------------------------ helpers
    def login(self, name, password=PASSWORD):
        return self.client.post(f"{API}/auth/login", json={"username": name, "password": password})

    _tokens = {}

    def auth(self, name):
        if name not in self._tokens:                       # one real login per user keeps the suite fast
            r = self.login(name)
            self.assertEqual(r.status_code, 200, r.text)
            self._tokens[name] = r.json()["access_token"]
        return {"Authorization": "Bearer " + self._tokens[name]}

    def sign(self, who, office, status="CLEARED", student=RHEA, reason=None):
        body = {"student_id": student, "office_code": office, "status": status}
        if reason:
            body["reason"] = reason
        return self.client.post(f"{API}/clearance", json=body, headers=self.auth(who))

    def clear_everything(self, student=RHEA):
        for who, office in (("lib.staff", "LIBRARY"), ("acc.staff", "ACCOUNTING"), ("boss", "STUDENT_AFFAIRS")):
            self.assertEqual(self.sign(who, office, student=student).status_code, 200)

    # ------------------------------------------------------------------ login and tokens
    def test_login_returns_token_without_secrets(self):
        r = self.login("rhea")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual((body["token_type"], body["expires_in"], body["user"]["role"]), ("Bearer", 1800, "student"))
        self.assertNotIn("password", r.text.lower())
        me = self.client.get(f"{API}/auth/me", headers={"Authorization": "Bearer " + body["access_token"]})
        self.assertEqual(me.json()["username"], "rhea")

    def test_bad_logins_give_the_same_401(self):
        a = self.login("rhea", "wrong-password-1")
        b = self.login("nobody", "wrong-password-1")
        self.assertEqual((a.status_code, b.status_code), (401, 401))
        self.assertEqual(a.json(), b.json())

    def test_no_token_or_garbage_token_is_401(self):
        for headers in ({}, {"Authorization": "Bearer garbage"}, {"Authorization": "Basic abc"}):
            self.assertEqual(self.client.get(f"{API}/auth/me", headers=headers).status_code, 401, headers)

    def test_expired_token_is_401(self):
        user_id = self.db.execute("SELECT user_id FROM users WHERE username = 'rhea'").fetchone()[0]
        old = tokens.create_access_token(user_id, "student", now=clock.now() - timedelta(hours=2))
        r = self.client.get(f"{API}/auth/me", headers={"Authorization": "Bearer " + old})
        self.assertEqual(r.status_code, 401)
        self.assertIn("expired", r.text.lower())

    def test_token_of_a_deactivated_user_stops_working(self):
        users.create_user(self.db, "temp.user", PASSWORD, "admin", iterations=1000)
        headers = self.auth("temp.user")
        self.db.execute("UPDATE users SET is_active = 0 WHERE username = 'temp.user'")
        self.db.commit()
        self.assertEqual(self.client.get(f"{API}/auth/me", headers=headers).status_code, 401)

    def test_lockout_after_five_failures(self):
        users.create_user(self.db, "lock.me", PASSWORD, "admin", iterations=1000)
        for _ in range(5):
            self.assertEqual(self.login("lock.me", "wrong-password-1").status_code, 401)
        self.assertEqual(self.login("lock.me").status_code, 429)          # even the right password

    # ------------------------------------------------------------------ wrong role
    def test_student_cannot_sign_off_or_hold(self):
        r = self.sign("rhea", "LIBRARY")
        self.assertEqual(r.status_code, 403)

    def test_staff_cannot_change_another_office(self):
        self.assertEqual(self.sign("lib.staff", "ACCOUNTING").status_code, 403)

    def test_staff_cannot_read_audit_log_or_reports_and_student_cannot_list_students(self):
        self.assertEqual(self.client.get(f"{API}/audit-log", headers=self.auth("lib.staff")).status_code, 403)
        self.assertEqual(self.client.get(f"{API}/reports/clearance?format=csv",
                                         headers=self.auth("lib.staff")).status_code, 403)
        self.assertEqual(self.client.get(f"{API}/students", headers=self.auth("rhea")).status_code, 403)
        self.assertEqual(self.client.post(f"{API}/students", json=[], headers=self.auth("lib.staff")).status_code, 403)

    def test_student_sees_only_their_own_clearance_and_slip(self):
        h = self.auth("rhea")
        self.assertEqual(self.client.get(f"{API}/clearance/{RHEA}", headers=h).status_code, 200)
        self.assertEqual(self.client.get(f"{API}/clearance/{ANA}", headers=h).status_code, 403)
        self.assertEqual(self.client.post(f"{API}/clearance/{ANA}/slip", headers=h).status_code, 403)

    def test_every_protected_endpoint_needs_a_token(self):
        for method, path in (("get", "/students"), ("get", f"/students/{RHEA}"), ("post", "/clearance"),
                             ("post", "/clearance/summary"), ("get", f"/clearance/{RHEA}"),
                             ("post", f"/clearance/{RHEA}/slip"), ("get", "/reports/clearance?format=csv"),
                             ("get", "/audit-log"), ("get", "/deadline"), ("get", "/imports"),
                             ("post", "/imports/run")):
            r = getattr(self.client, method)(API + path)
            self.assertEqual(r.status_code, 401, f"{method} {path}")

    # ------------------------------------------------------------------ injection and allow-lists
    def test_sql_injection_attempts_are_refused_and_the_data_survives(self):
        before = self.db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        self.assertEqual(self.login("' OR 1=1 --", "x").status_code, 401)
        self.assertEqual(self.login("rhea", "' OR '1'='1").status_code, 401)
        h = self.auth("boss")
        evil = quote(f"{RHEA}' OR '1'='1")
        self.assertEqual(self.client.get(f"{API}/clearance/{evil}", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"{API}/students/{evil}", headers=h).status_code, 400)
        r = self.client.post(f"{API}/clearance", headers=h, json={
            "student_id": f"{RHEA}'; DROP TABLE students; --", "office_code": "LIBRARY", "status": "CLEARED"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"{API}/clearance", headers=h, json={
            "student_id": RHEA, "office_code": "LIBRARY' OR '1'='1", "status": "CLEARED"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get(f"{API}/students?page=1%20OR%201%3D1", headers=h).status_code, 422)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM students").fetchone()[0], before)

    def test_unknown_query_parameters_and_body_fields_are_rejected(self):
        h = self.auth("boss")
        self.assertEqual(self.client.get(f"{API}/students?sort=name", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"{API}/reports/clearance?format=csv&debug=1", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"{API}/reports/clearance?format=pdf", headers=h).status_code, 400)
        r = self.client.post(f"{API}/clearance", headers=h, json={
            "student_id": RHEA, "office_code": "LIBRARY", "status": "CLEARED", "source": "AUTO"})
        self.assertEqual(r.status_code, 422)

    def test_hold_needs_a_reason_and_overall_cannot_be_set(self):
        self.assertEqual(self.sign("lib.staff", "LIBRARY", "HOLD").status_code, 400)
        self.assertEqual(self.sign("boss", "OVERALL", "CLEARED").status_code, 400)
        self.assertEqual(self.sign("boss", "LIBRARY", "MAYBE").status_code, 400)

    # ------------------------------------------------------------------ audit log (R16)
    def test_sign_off_and_hold_are_audited_with_who_what_when(self):
        self.assertEqual(self.sign("acc.staff", "ACCOUNTING", "HOLD", ANA, "Balance due").status_code, 200)
        self.assertEqual(self.sign("acc.staff", "ACCOUNTING", "CLEARED", ANA).status_code, 200)
        self.assertEqual(self.sign("rhea", "LIBRARY").status_code, 403)       # leaves an ACCESS_DENIED entry
        r = self.client.get(f"{API}/audit-log?action=SET_HOLD&size=50", headers=self.auth("boss"))
        self.assertEqual(r.status_code, 200)
        mine = [e for e in r.json()["data"] if e["target_id"] == "2025-***67"]
        self.assertTrue(mine, "the hold on 2025-***67 is in the log")
        entry = mine[0]
        self.assertEqual((entry["actor_role"], entry["action"]), ("staff", "SET_HOLD"))
        self.assertIsNotNone(entry["actor_user"])
        self.assertRegex(entry["ts"], r"^\d{4}-\d\d-\d\dT")
        everything = self.client.get(f"{API}/audit-log?size=50", headers=self.auth("boss")).text
        self.assertIsNone(RAW_ID.search(everything))                          # no raw student ID anywhere
        self.assertIn("SIGN_OFF", everything)
        self.assertIn("LOGIN_OK", everything)
        self.assertIn("ACCESS_DENIED", everything)

    def test_tampered_audit_row_is_found_by_the_chain_check(self):
        h = self.auth("boss")
        self.assertTrue(self.client.get(f"{API}/audit-log?verify=true", headers=h).json()["chain_valid"])
        self.db.execute("UPDATE audit_log SET actor_role = 'tampered' WHERE audit_id = (SELECT MIN(audit_id) FROM audit_log)")
        self.db.commit()
        body = self.client.get(f"{API}/audit-log?verify=true", headers=h).json()
        self.assertFalse(body["chain_valid"])
        self.assertIsNotNone(body["first_bad_audit_id"])

    # ------------------------------------------------------------------ reports (R10, R16)

    def test_registrar_staff_can_export_reports_but_cannot_sign_clearance(self):
        headers = self.auth("registrar.staff")
        report = self.client.get(f"{API}/reports/clearance?format=json", headers=headers)
        self.assertEqual(report.status_code, 200, report.text)
        self.assertEqual(self.sign("registrar.staff", "LIBRARY").status_code, 403)

    def test_report_masks_ids_and_is_audited(self):
        h = self.auth("boss")
        for fmt in ("csv", "json", "xml"):
            r = self.client.get(f"{API}/reports/clearance?format={fmt}", headers=h)
            self.assertEqual(r.status_code, 200, fmt)
            self.assertIsNone(RAW_ID.search(r.text), fmt)
            self.assertIn("2023-***28", r.text)
        log = self.client.get(f"{API}/audit-log?action=EXPORT", headers=h).json()
        self.assertGreaterEqual(log["total"], 3)

    # ------------------------------------------------------------------ slips (R15)
    def test_slip_flow_signed_verifiable_and_revoked_by_a_hold(self):
        student = self.auth("rhea")
        # Not cleared yet -> no slip.
        self.db.execute("DELETE FROM clearance_status WHERE student_id = ?", (RHEA,))
        self.db.commit()
        self.assertEqual(self.client.post(f"{API}/clearance/{RHEA}/slip", headers=student).status_code, 409)

        self.clear_everything()
        r = self.client.post(f"{API}/clearance/{RHEA}/slip", headers=student)
        self.assertEqual(r.status_code, 201, r.text)
        slip = r.json()
        import base64
        self.assertEqual(base64.b64decode(slip["qr_png_base64"])[:4], b"\x89PNG")
        self.assertTrue(slip["verify_url"].endswith(f"/api/v1/slips/{slip['slip_id']}/verify"))

        public = self.client.get(f"{API}/slips/{slip['slip_id']}/verify")          # no token: any office
        self.assertEqual(public.status_code, 200)
        self.assertTrue(public.json()["valid"])
        self.assertEqual(public.json()["student_id"], "2023-***28")
        self.assertNotIn("59928", public.text)

        # Edit the stored payload: the signature no longer matches.
        self.db.execute("UPDATE clearance_slips SET payload_json = replace(payload_json, ?, ?) WHERE slip_id = ?",
                        (RHEA, ANA, slip["slip_id"]))
        self.db.commit()
        tampered = self.client.get(f"{API}/slips/{slip['slip_id']}/verify").json()
        self.assertEqual((tampered["valid"], tampered["reason"]), (False, "SIGNATURE_MISMATCH"))
        self.db.execute("UPDATE clearance_slips SET payload_json = replace(payload_json, ?, ?) WHERE slip_id = ?",
                        (ANA, RHEA, slip["slip_id"]))
        self.db.commit()
        self.assertTrue(self.client.get(f"{API}/slips/{slip['slip_id']}/verify").json()["valid"])

        # A new hold revokes it.
        self.assertEqual(self.sign("lib.staff", "LIBRARY", "HOLD", reason="Unreturned book").status_code, 200)
        revoked = self.client.get(f"{API}/slips/{slip['slip_id']}/verify").json()
        self.assertEqual((revoked["valid"], revoked["reason"]), (False, "REVOKED"))

    def test_unknown_or_malformed_slip_id_is_404(self):
        for sid in ("00000000-0000-4000-8000-000000000000", "not-a-uuid", "1' OR '1'='1"):
            self.assertEqual(self.client.get(f"{API}/slips/{quote(sid)}/verify").status_code, 404, sid)


if __name__ == "__main__":
    unittest.main()
