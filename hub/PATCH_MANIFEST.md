# IT312 E-Clearance Hub — Patch Manifest

This archive contains only modified and newly added implementation files.
It does not include `.env`, SQLite databases, original starter-kit data, generated archives/logs, or `.git`.

## Validation performed

- `python -m compileall -q app scripts` — passed.
- `python -m pytest -q` — 188 tests passed.
- JavaScript syntax checks for `client/js/ui.js` and inline scripts in the modified HTML pages — passed.
- `git diff --check` — passed (Git emitted only a CRLF normalization notice for README).
- Registrar mock API sync check — 40 inserted on first sync; 40 unchanged on repeat sync.
- Existing database migration check on a temporary copy — passed with zero foreign-key violations; existing users preserved.
- `python scripts/run_imports.py --demo` — passed expected demo behavior: valid source files processed, tampered file rejected, replay rejected.

## Files included

- `.env.example`
- `PATCH_INSTALL.md`
- `README.md`
- `app/clearance.py`
- `app/config.py`
- `app/db.py`
- `app/holidays_client.py`
- `app/importers/accounting_csv.py`
- `app/importers/library_xml.py`
- `app/importers/runner.py`
- `app/importers/service.py`
- `app/main.py`
- `app/registrar_sync.py`
- `app/routes/affairs.py`
- `app/routes/clearance.py`
- `app/routes/deadline.py`
- `app/routes/imports.py`
- `app/routes/reports.py`
- `app/routes/slips.py`
- `app/routes/students.py`
- `app/schemas.py`
- `app/security/audit.py`
- `app/security/keys.py`
- `app/security/roles.py`
- `app/security/slips.py`
- `app/security/users.py`
- `app/security/validators.py`
- `client/js/ui.js`
- `client/reports.html`
- `client/staff.html`
- `client/student.html`
- `db/schema.sql`
- `docs/emerging_technology.md`
- `docs/team_implementation_runbook.md`
- `scripts/run_imports.py`
- `scripts/sync_registrar.py`
- `tests/test_db_migrations.py`
- `tests/test_reconcile.py`
- `tests/test_registrar_sync.py`
- `tests/test_security_api.py`
- `tests/test_team_decisions.py`
