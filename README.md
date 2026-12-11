# IT312 Final Project - Track A starter kit (DNSC e-Clearance Hub)

All data here is synthetic. No real student records.

## Contents
| File | Purpose |
|---|---|
| registrar_students.json | 40 students served by the mock Registrar API (master record) |
| registrar_mock_api.py | Mock Registrar REST API, Python standard library only |
| drop_folder/library_export_2026-11-20.xml | Library export, 29 borrowers (some deliberately invalid) |
| drop_folder/accounting_balances_2026-11-20.csv | Accounting export, 42 rows (some deliberately invalid) |
| drop_folder/*.manifest.json | HMAC-SHA256 signed manifests for the two exports (R14) |
| tamper_tests/ | Same accounting export with one balance changed after signing: your importer must reject it |
| verify_manifest.py | Reference manifest check you can compare your importer against |

## Run the mock Registrar API
    REGISTRAR_API_KEY=pick-your-own-dev-key python3 registrar_mock_api.py
    curl -H "X-API-Key: pick-your-own-dev-key" "http://127.0.0.1:8001/api/v1/students?page=1&size=10"

Endpoints: GET /api/v1/health, GET /api/v1/students?page=&size= (size 1-20), GET /api/v1/students/{student_id}
Errors on purpose: 401 bad key, 404 unknown student, 400 bad paging, 503 on every 10th request (with Retry-After).

## Verify the import files
Demo signing key for the starter files ONLY (your own system must use its own key from .env):

    STARTER_HMAC_KEY=it312-starter-demo-key-change-me python3 verify_manifest.py drop_folder/accounting_balances_2026-11-20.csv

Manifest signature = HMAC-SHA256 over the manifest JSON without "signature", keys sorted, separators (",", ":").

## Things your mapping must handle (find them all)
- Library: names not in "LAST, First M." format, malformed student numbers, unknown program codes (BSHM),
  impossible dates (31/09/2026), negative fines, duplicate cards for the same student,
  borrowers who are not in the Registrar masterlist.
- Accounting: amounts with thousands separators ("10,450.50"), empty payment dates, a student not in the
  Registrar masterlist, a row with non-numeric amounts and an invalid date.
- Registrar: one student is on LOA (status) - decide and document how the Hub treats them.

## Public holidays API (R6)
    GET https://date.nager.at/api/v3/PublicHolidays/2026/PH

## Run the Hub application

The application reads Registrar records through the mock REST API. It does not seed the operational database by reading `registrar_students.json` directly.

1. Install the pinned dependencies and create your local environment file:

   ```powershell
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

2. Edit `.env`. Use the same local `REGISTRAR_API_KEY` for the mock API and Hub client. Set unique, private values for `HMAC_SIGNING_KEY` and `APP_SECRET_KEY` (32 or more random characters; the Hub logs a warning at start-up if they are shorter, and refuses to start if a key still has the `.env.example` placeholder). Clearance slips are signed with a key derived from `APP_SECRET_KEY` (or `SLIP_SIGNING_KEY` if you set one), not with the office-file key. Never commit `.env`.

3. Start the mock Registrar API in Terminal 1:

   ```powershell
   $env:REGISTRAR_API_KEY = "your-local-development-key"
   python registrar_mock_api.py
   ```

4. In Terminal 2, from this `hub/` directory, synchronize the 40 Registrar master records:

   ```powershell
   python -m scripts.sync_registrar
   ```

   The first run inserts the records; a repeat sync updates changed records and reports unchanged records without creating duplicates.

5. Create the required accounts. Examples:

   ```powershell
   python -m scripts.create_user --username admin.user --role admin
   python -m scripts.create_user --username registrar.staff --role staff --office REGISTRAR
   python -m scripts.create_user --username rhea.morales --role student --student-id 2023-59928
   ```

6. Start the Hub:

   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```

   Open `http://127.0.0.1:8000/client/` or `http://127.0.0.1:8000/docs`.

## Run the import automation

The normal automation script refreshes the Registrar masterlist first, then verifies and processes Library/Accounting drop-folder files:

```powershell
python scripts/run_imports.py --key starter
```

Use `--key signing` for office files signed with your configured `IMPORT_HMAC_KEY` (or `HMAC_SIGNING_KEY` when no separate import key is configured). Use `--skip-registrar-sync` only when the local masterlist is already current and the Registrar API is intentionally unavailable. `--reconcile` performs a read-only reconciliation check. `--demo` runs an isolated practice database and does not modify `hub_db.sqlite`.

For the API-triggered import endpoint (`POST /api/v1/imports/run`), set `IMPORT_HMAC_KEY` in `.env` to the manifest key used by the files in `drop_folder/`. The starter key is public sample data and is for local demonstration only.

### Run it every night by itself (R1)

The Windows scheduled task is created by one command (run inside `hub\`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\schedule_nightly_import.ps1 -At 22:30
```

It registers *DNSC e-Clearance nightly import*, which runs `scripts/run_imports.py` every day, writes `logs/import_<time>.log`, archives the processed files and writes the per-office HOLD summaries in `reports/`. Use `Start-ScheduledTask -TaskName "DNSC e-Clearance nightly import"` to test it and keep a screenshot of Task Scheduler as evidence. On Mac or Linux, `sh scripts/schedule_nightly_import.sh` prints the equivalent cron line. The Mock Registrar API must be running at that time.

A real run **moves** the signed files from `drop_folder/` to `archive/`, and a file whose manifest was already imported is refused as a replay. The practice command `python scripts/run_imports.py --demo` therefore finds its sample files in `drop_folder/`, the starter kit or the newest `archive/` folder.

### Set the clearance deadline (R6)

```powershell
python -m scripts.set_deadline 2026-12-18
```

The Hub moves the date back past weekends and Philippine public holidays (date.nager.at). Holidays are cached for 24 hours, so the student page does not call the public API on every visit and still works when it is down.

## Emerging technologies (R4)

The group implementation includes two complementary components:

1. **QR-based verifiable digital clearance credentials** — signed using HMAC-SHA256, encoded as a QR verification URL, masked on public verification, expiring after 14 days and revocable when the student's clearance changes.
2. **Blockchain-inspired tamper-evident audit trail** — each event is HMAC-SHA256 chained to the previous event and verified by `GET /api/v1/audit-log?verify=true`.

These are server-verifiable QR credentials and a centralized hash chain, not an offline W3C credential or a distributed blockchain. See `docs/emerging_technology.md` for architecture, demo steps, limitations and the R4 evidence checklist. See `docs/team_implementation_runbook.md` for role assignments and the phase-by-phase implementation order.

## Tests

From the `hub/` directory:

```powershell
python -m pytest -q
```

The automated suite includes Registrar synchronization, XML/CSV mapping and rejects, future-date invalidation, duplicate protection, clearance decisions, role enforcement, signed QR slips, audit-chain tamper detection and migration behavior.
