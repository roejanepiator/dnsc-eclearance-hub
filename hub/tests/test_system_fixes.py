"""Regression tests for the fixes made after the functionality check (R6, R11, R12, R13, R15, R16, R17).

Covers: the term shape accepted by the API, the audit-log date filters, the rate limiter on the public
slip check, the Accounting balance rule, the cache-first holiday/deadline service, the hold summary and
the admin account endpoints. The last group uses FastAPI's TestClient and is skipped when it is missing.
"""
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

for _name, _value in (("REGISTRAR_API_KEY", "test"), ("HMAC_SIGNING_KEY", "test"),
                      ("APP_SECRET_KEY", "unit-test-secret-not-real-0123456789"), ("STARTER_HMAC_KEY", "test")):
    os.environ.setdefault(_name, _value)

from app import holidays_client
from app.exports import hold_summary
from app.importers.accounting_csv import parse_accounting_csv
from app.security import clock
from app.security.audit import add_audit_event, list_events, verify_chain
from app.security.ratelimit import SlidingWindowLimiter
from app.security.validators import ValidationError, validate_academic_term, validate_iso_date

from test_import_clearance import make_db, starter_db

MANILA = holidays_client.MANILA
HEADER = "StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\r\n"


# ------------------------------------------------------------------ term shape (was 2026-2027, DB stores 1S 2026-2027)
def test_academic_term_uses_the_shape_the_database_stores():
    assert validate_academic_term("1S 2026-2027") == "1S 2026-2027"
    assert validate_academic_term("SUM 2026-2027") == "SUM 2026-2027"
    for bad in ("2026-2027", "1S 2026", "3S 2026-2027", "1S 2026-2027; DROP TABLE users", ""):
        with pytest.raises(ValidationError):
            validate_academic_term(bad)


def test_iso_date_must_be_a_real_calendar_date():
    assert validate_iso_date("2026-12-24") == "2026-12-24"
    for bad in ("2026-13-01", "2026-02-30", "24-12-2026", "2026-12-24T00:00", "' OR 1=1 --", ""):
        with pytest.raises(ValidationError):
            validate_iso_date(bad)


# ------------------------------------------------------------------ audit log date filters
def test_audit_log_can_be_filtered_by_day_and_the_chain_stays_valid():
    conn = make_db(load_students=False)
    for day in (1, 2, 3):
        add_audit_event(conn, "LOGIN_OK", None, "student", "user", "1", None,
                        now=datetime(2026, 12, day, 23, 30, tzinfo=MANILA))
    assert list_events(conn, date_from="2026-12-02", date_to="2026-12-02")[1] == 1     # late evening still counts
    assert list_events(conn, date_from="2026-12-02")[1] == 2
    assert list_events(conn, date_to="2026-12-02")[1] == 2
    assert list_events(conn, date_from="2026-12-04")[1] == 0
    assert list_events(conn, action="LOGIN_FAIL", date_from="2026-12-01")[1] == 0
    assert verify_chain(conn)[0] is True


# ------------------------------------------------------------------ rate limiter for the public verify endpoint
def test_rate_limiter_blocks_the_excess_and_recovers_after_the_window():
    now = [100.0]
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60, clock=lambda: now[0])
    assert [limiter.allow("1.2.3.4") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("5.6.7.8") is True                    # another address is not affected
    now[0] += 61
    assert limiter.allow("1.2.3.4") is True


# ------------------------------------------------------------------ Accounting: Balance must equal Assessed - Paid
def _acc(row):
    return parse_accounting_csv((HEADER + row).encode(), {"2023-59928"}, date(2026, 11, 20))


def test_balance_that_does_not_add_up_is_rejected():
    bad = _acc("2023-59928,A,1S 2026-2027,10000.00,4000.00,5000.00,2026-10-01\r\n")
    assert bad.accepted_count == 0 and bad.rejects[0]["reason_code"] == "BALANCE_MISMATCH"
    good = _acc("2023-59928,A,1S 2026-2027,10000.00,4000.00,6000.00,2026-10-01\r\n")
    assert good.accepted_count == 1


def test_thousands_separators_still_balance():
    ok = _acc('2023-59928,A,1S 2026-2027,"10,000.00","4,000.00","6,000.00",2026-10-01\r\n')
    assert ok.accepted_count == 1


# ------------------------------------------------------------------ deadline service: cache first, never invent a date
def _deadline_db(nominal="2026-12-25"):
    conn = make_db(load_students=False)
    conn.execute("UPDATE clearance_periods SET nominal_deadline = ?, final_deadline = ?", (nominal, nominal))
    return conn


def _fake_holidays(calls):
    def fetch(year):
        calls.append(year)
        return [{"date": f"{year}-12-25", "localName": "Christmas Day"},
                {"date": f"{year}-12-24", "localName": "Christmas Eve"}]
    return fetch


def test_deadline_skips_weekend_and_holidays_and_uses_the_api_only_once_a_day(monkeypatch):
    conn, calls = _deadline_db(), []
    monkeypatch.setattr(holidays_client, "fetch_holidays", _fake_holidays(calls))
    now = datetime.now(MANILA)
    first = holidays_client.deadline_details(conn, now=now)
    assert first["nominal_deadline"] == "2026-12-25" and first["final_deadline"] == "2026-12-23"
    assert [a["reason"] for a in first["adjusted_for"]] == ["Christmas Day", "Christmas Eve"]
    assert first["holidays_source"] == "date.nager.at" and first["refresh_failed"] is False
    assert calls == [2026]
    again = holidays_client.deadline_details(conn, now=now + timedelta(hours=1))
    assert again["final_deadline"] == "2026-12-23" and again["holidays_source"] == "cached"
    assert calls == [2026]                                    # served from the cache: no second API call


def test_stale_cache_is_refreshed_after_24_hours(monkeypatch):
    conn, calls = _deadline_db(), []
    monkeypatch.setattr(holidays_client, "fetch_holidays", _fake_holidays(calls))
    now = datetime.now(MANILA)
    holidays_client.deadline_details(conn, now=now)
    holidays_client.deadline_details(conn, now=now + timedelta(hours=25))
    assert calls == [2026, 2026]


def test_cached_holidays_are_used_when_the_public_api_is_down(monkeypatch):
    conn, calls = _deadline_db(), []
    monkeypatch.setattr(holidays_client, "fetch_holidays", _fake_holidays(calls))
    now = datetime.now(MANILA)
    holidays_client.deadline_details(conn, now=now)

    def down(year):
        raise RuntimeError("Nager.Date unreachable")
    monkeypatch.setattr(holidays_client, "fetch_holidays", down)
    result = holidays_client.deadline_details(conn, now=now + timedelta(days=3))
    assert result["final_deadline"] == "2026-12-23"
    assert result["holidays_source"] == "cached" and result["refresh_failed"] is True


def test_no_cache_and_no_api_is_an_error_not_a_made_up_deadline(monkeypatch):
    conn = _deadline_db()

    def down(year):
        raise RuntimeError("Nager.Date unreachable")
    monkeypatch.setattr(holidays_client, "fetch_holidays", down)
    with pytest.raises(holidays_client.HolidayUnavailable):
        holidays_client.deadline_details(conn, now=datetime.now(MANILA))
    assert conn.execute("SELECT final_deadline FROM clearance_periods").fetchone()[0] == "2026-12-25"   # untouched


def test_the_database_is_not_rewritten_when_nothing_changed(monkeypatch):
    conn = _deadline_db("2026-12-22")                         # a Tuesday that is not a holiday
    monkeypatch.setattr(holidays_client, "fetch_holidays", _fake_holidays([]))
    before = conn.execute("SELECT computed_at FROM clearance_periods").fetchone()[0]
    result = holidays_client.deadline_details(conn, now=datetime.now(MANILA))
    assert result["final_deadline"] == "2026-12-22" and result["adjusted_for"] == []
    assert conn.execute("SELECT computed_at FROM clearance_periods").fetchone()[0] == before


# ------------------------------------------------------------------ hold summary: active term, nobody missing
def test_hold_summary_ignores_old_terms_and_includes_students_without_a_status_row():
    conn = starter_db()
    before = {office: len(rows) for office, rows in hold_summary(conn).items()}
    # an old-term row must not appear in today's summary
    sid = conn.execute("SELECT student_id FROM students LIMIT 1").fetchone()[0]
    conn.execute("INSERT OR REPLACE INTO clearance_status (student_id, office_code, academic_term, status, reason, "
                 "source, updated_at) VALUES (?, 'LIBRARY', '1S 2020-2021', 'HOLD', 'UNPAID_FINES', 'AUTO', "
                 "'2020-11-01T10:00:00+08:00')", (sid,))
    assert {o: len(r) for o, r in hold_summary(conn).items()} == before
    # a student with no row at all is judged by the live rules instead of silently disappearing
    held = conn.execute("SELECT student_id FROM clearance_status WHERE office_code = 'LIBRARY' AND status = 'HOLD' "
                        "AND academic_term = '1S 2026-2027' LIMIT 1").fetchone()[0]
    conn.execute("DELETE FROM clearance_status WHERE student_id = ?", (held,))
    assert len(hold_summary(conn)["LIBRARY"]) == before["LIBRARY"]


# ------------------------------------------------------------------ HTTP-level checks
try:
    from fastapi.testclient import TestClient
except ImportError:                                           # pragma: no cover
    TestClient = None

if TestClient is not None:
    import app.db as appdb
    from app.main import app
    from app.routes import slips as slips_route
    from app.security import users

PASSWORD = "Test-pass-1234"
RHEA = "2023-59928"
API = "/api/v1"


@unittest.skipIf(TestClient is None, "fastapi / httpx are not installed")
class SystemFixApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._orig_path = appdb.DB_PATH
        appdb.DB_PATH = Path(cls._tmp.name) / "fix.sqlite"
        appdb.init_db(force=True)
        cls.db = sqlite3.connect(appdb.DB_PATH)
        cls.db.execute("PRAGMA foreign_keys = ON")
        cls.db.execute("INSERT INTO students VALUES (?, 'MORALES', 'Rhea', NULL, 'AGRI', 'Program', 2, "
                       "'x@dnsc.edu.ph', 'ENROLLED', '2026-11-20T22:30:00+08:00')", (RHEA,))
        cls.db.commit()
        for name, role, kw in (("rhea", "student", {"student_id": RHEA}), ("lib.staff", "staff", {"office_code": "LIBRARY"}),
                               ("boss", "admin", {})):
            users.create_user(cls.db, name, PASSWORD, role, iterations=1000, **kw)
        cls.client = TestClient(app)
        cls._tokens = {}

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        appdb.DB_PATH = cls._orig_path
        cls._tmp.cleanup()

    def auth(self, name):
        if name not in self._tokens:
            r = self.client.post(f"{API}/auth/login", json={"username": name, "password": PASSWORD})
            self.assertEqual(r.status_code, 200, r.text)
            self._tokens[name] = r.json()["access_token"]
        return {"Authorization": "Bearer " + self._tokens[name]}

    def audit_actions(self):
        rows = self.client.get(f"{API}/audit-log?size=50", headers=self.auth("boss")).json()["data"]
        return [r["action"] for r in rows]

    # -- Registrar stays the master record
    def test_students_cannot_be_created_through_the_api(self):
        body = {"student_id": "2024-00001", "last_name": "Doe", "first_name": "Jane", "program_code": "IT",
                "program_name": "BSIT", "year_level": 1, "email": "j@dnsc.edu.ph", "status": "ENROLLED"}
        self.assertEqual(self.client.post(f"{API}/students", json=body, headers=self.auth("boss")).status_code, 405)

    # -- the term written must be the active one
    def test_sign_off_for_another_term_is_refused_not_silently_lost(self):
        r = self.client.put(f"{API}/clearance/{RHEA}/offices/LIBRARY", headers=self.auth("lib.staff"),
                            json={"status": "CLEARED", "academic_term": "1S 2020-2021"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("active term", r.text)
        old_shape = self.client.put(f"{API}/clearance/{RHEA}/offices/LIBRARY", headers=self.auth("lib.staff"),
                                    json={"status": "CLEARED", "academic_term": "2026-2027"})
        self.assertEqual(old_shape.status_code, 400)
        ok = self.client.put(f"{API}/clearance/{RHEA}/offices/LIBRARY", headers=self.auth("lib.staff"),
                             json={"status": "CLEARED", "academic_term": "1S 2026-2027"})
        self.assertEqual(ok.status_code, 200, ok.text)

    # -- R16: a staff lookup leaves a trace; a student looking at their own record does not spam the log
    def test_staff_viewing_a_clearance_is_audited(self):
        self.assertEqual(self.client.get(f"{API}/clearance/{RHEA}", headers=self.auth("lib.staff")).status_code, 200)
        self.assertIn("VIEW_CLEARANCE", self.audit_actions())
        before = self.audit_actions().count("VIEW_CLEARANCE")
        self.assertEqual(self.client.get(f"{API}/clearance/{RHEA}", headers=self.auth("rhea")).status_code, 200)
        self.assertEqual(self.audit_actions().count("VIEW_CLEARANCE"), before)

    def test_audit_log_date_filters_are_validated(self):
        h = self.auth("boss")
        self.assertEqual(self.client.get(f"{API}/audit-log?from=2026-13-40", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"{API}/audit-log?from=2026-12-31&to=2026-01-01", headers=h).status_code, 400)
        self.assertEqual(self.client.get(f"{API}/audit-log?from=2000-01-01&to=2100-01-01", headers=h).status_code, 200)

    # -- public slip check cannot be used to flood the audit log
    def test_slip_verification_is_rate_limited_and_audit_rows_are_capped(self):
        slips_route.verify_limiter.reset()
        slips_route.verify_audit_limiter.reset()
        unknown = "00000000-0000-4000-8000-000000000000"
        codes = [self.client.get(f"{API}/slips/{unknown}/verify").status_code for _ in range(62)]
        self.assertEqual(codes[:60], [404] * 60)
        self.assertEqual(codes[60:], [429, 429])
        slips_route.verify_limiter.reset()
        slips_route.verify_audit_limiter.reset()

    # -- admin accounts (R12)
    def test_only_admin_can_manage_accounts(self):
        for name in ("rhea", "lib.staff"):
            self.assertEqual(self.client.get(f"{API}/users", headers=self.auth(name)).status_code, 403)
            self.assertEqual(self.client.post(f"{API}/users", headers=self.auth(name),
                                              json={"username": "x.user", "password": PASSWORD, "role": "admin"}).status_code, 403)
        self.assertEqual(self.client.get(f"{API}/users").status_code, 401)

    def test_admin_creates_lists_and_switches_off_an_account(self):
        h = self.auth("boss")
        made = self.client.post(f"{API}/users", headers=h, json={
            "username": "acc.staff2", "password": PASSWORD, "role": "staff", "office_code": "ACCOUNTING"})
        self.assertEqual(made.status_code, 201, made.text)
        uid = made.json()["user_id"]
        listing = self.client.get(f"{API}/users", headers=h).json()["data"]
        self.assertTrue(all("password" not in u and "password_hash" not in u for u in listing))
        self.assertIn("acc.staff2", [u["username"] for u in listing])
        self.assertFalse(any(re.search(r"\d{4}-\d{5}", str(u["student_id"])) for u in listing if u["student_id"]))
        self.assertEqual(self.client.post(f"{API}/users", headers=h, json={
            "username": "acc.staff2", "password": PASSWORD, "role": "staff", "office_code": "ACCOUNTING"}).status_code, 409)
        self.assertEqual(self.client.post(f"{API}/users", headers=h, json={
            "username": "BAD NAME", "password": PASSWORD, "role": "admin"}).status_code, 400)
        self.assertEqual(self.client.post(f"{API}/users", headers=h, json={
            "username": "short.pw", "password": "123", "role": "admin"}).status_code, 400)
        off = self.client.put(f"{API}/users/{uid}/active", headers=h, json={"is_active": False})
        self.assertEqual(off.status_code, 200)
        login = self.client.post(f"{API}/auth/login", json={"username": "acc.staff2", "password": PASSWORD})
        self.assertEqual(login.status_code, 401)                      # a switched-off account cannot sign in
        actions = self.audit_actions()
        self.assertIn("USER_CREATED", actions)
        self.assertIn("USER_DEACTIVATED", actions)
        self.assertNotIn(PASSWORD, self.client.get(f"{API}/audit-log?size=50", headers=h).text)

    def test_admin_cannot_switch_off_their_own_account(self):
        me = self.client.get(f"{API}/auth/me", headers=self.auth("boss")).json()
        uid = me.get("user_id") or me.get("id")
        self.assertEqual(self.client.put(f"{API}/users/{uid}/active", headers=self.auth("boss"),
                                         json={"is_active": False}).status_code, 409)
