"""Audit-fix tests (Data engineer, R11/R14/R17): three bugs found when auditing Stage 1 and 2."""
import json
import tempfile
from collections import Counter
from datetime import date

import pytest

from app.clearance import current_term
from app.importers.common import AdapterError
from app.importers.accounting_csv import parse_accounting_csv
from app.importers.manifest import ManifestError, verify_manifest
from app.importers.service import import_file

from test_import_clearance import TEST_KEY, make_db, manifest_for, starter_db, write_signed

HEADER = "StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\r\n"


def test_manifest_with_non_ascii_signature_is_rejected_cleanly():
    data = b"hello"
    manifest = manifest_for(data)
    manifest["signature"] = "é" * 64                      # used to crash with TypeError
    with pytest.raises(ManifestError) as err:
        verify_manifest(data, json.dumps(manifest).encode(), TEST_KEY, "LIBRARY")
    assert err.value.code == "SIGNATURE_INVALID"


def test_csv_field_larger_than_the_csv_limit_is_an_adapter_error():
    big = (HEADER + "2023-59928," + "x" * 200000 + ",1S 2026-2027,1.00,0.00,1.00,\r\n").encode()
    with pytest.raises(AdapterError):
        parse_accounting_csv(big, {"2023-59928"}, date(2026, 11, 20))


def test_oversized_csv_file_is_rejected_whole_by_the_importer():
    conn = make_db()
    big = (HEADER + "2023-59928," + "x" * 200000 + ",1S 2026-2027,1.00,0.00,1.00,\r\n").encode()
    with tempfile.TemporaryDirectory() as folder:
        path = write_signed(folder, "a.csv", big, "ACCOUNTING", 1, "n-big")
        assert import_file(conn, path, "ACCOUNTING", TEST_KEY)["reject_reason"] == "UNREADABLE_FILE"


def test_one_odd_term_row_does_not_change_the_current_term():
    conn = starter_db()
    row = '2026-29417,"Navarro, Mark",ZZZ-BAD,1.00,0.00,1.00,\r\n'
    with tempfile.TemporaryDirectory() as folder:
        path = write_signed(folder, "a.csv", (HEADER + row).encode(), "ACCOUNTING", 1, "n-odd")
        assert import_file(conn, path, "ACCOUNTING", TEST_KEY)["status"] == "ACCEPTED"
    assert current_term(conn) == "1S 2026-2027"
    overall = Counter(r[0] for r in conn.execute("SELECT overall_status FROM clearance_overall"))
    assert overall == Counter({"HOLD": 29, "CLEARED": 11})   # nothing changed for anyone



# ---------------------------------------------------------------- final audit fixes
def test_term_must_match_the_agreed_shape():
    row = "2023-59928,A,{},1.00,0.00,1.00,\r\n"
    for bad in ("<script>alert(1)</script>", "ZZZ-BAD", "", "2026-1"):
        result = parse_accounting_csv((HEADER + row.format(bad)).encode(), {"2023-59928"}, date(2026, 11, 20))
        assert result.accepted_count == 0 and result.rejects[0]["reason_code"] == "BAD_TERM", bad
    good = parse_accounting_csv((HEADER + row.format("1S 2026-2027")).encode(), {"2023-59928"}, date(2026, 11, 20))
    assert good.accepted_count == 1


def test_manifest_for_another_file_name_is_rejected():
    data = b"hello"
    manifest = json.dumps(manifest_for(data, name="library_export_A.xml")).encode()
    with pytest.raises(ManifestError) as err:
        verify_manifest(data, manifest, TEST_KEY, "LIBRARY", filename="library_export_B.xml")
    assert err.value.code == "BAD_MANIFEST"
    verify_manifest(data, manifest, TEST_KEY, "LIBRARY", filename="library_export_A.xml")   # same name: fine