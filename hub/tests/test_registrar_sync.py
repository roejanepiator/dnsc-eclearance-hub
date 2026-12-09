import json
from pathlib import Path

import app.db as appdb
from app.registrar_sync import sync_registrar_students


HUB = Path(__file__).resolve().parent.parent


class FixtureRegistrarClient:
    def __init__(self):
        self.records = json.loads((HUB / "registrar_students.json").read_text(encoding="utf-8"))["students"]
        self.calls = []

    def get_all_students(self, size=20):
        self.calls.append(size)
        return self.records


def test_registrar_sync_inserts_then_idempotently_updates_existing_masterlist(tmp_path, monkeypatch):
    db_path = tmp_path / "registrar-sync.sqlite"
    monkeypatch.setattr(appdb, "DB_PATH", db_path)
    appdb.init_db()
    client = FixtureRegistrarClient()

    first = sync_registrar_students(client, page_size=20)
    second = sync_registrar_students(client, page_size=20)

    assert first == {"received": 40, "inserted": 40, "updated": 0, "unchanged": 0, "total_in_database": 40}
    assert second == {"received": 40, "inserted": 0, "updated": 0, "unchanged": 40, "total_in_database": 40}
    assert client.calls == [20, 20]
    with appdb.get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM students").fetchone()[0] == 40
        assert conn.execute("SELECT status FROM students WHERE student_id = ?", ("2023-59928",)).fetchone()[0] == "ENROLLED"
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'REGISTRAR_SYNC'").fetchone()[0] == 2
