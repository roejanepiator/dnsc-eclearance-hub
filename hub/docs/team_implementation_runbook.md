# Team Implementation Runbook — DNSC e-Clearance Hub

This runbook is the build order for the group project. The five phases are sequential where data contracts depend on earlier work, but members can work in parallel on isolated modules after agreeing on interfaces.

## Phase 0 — Align the team

**Project Lead / Architect:** freeze the architecture, maintain the API contract and data-mapping decisions, review pull requests, and track R3/R4.

**API Developer:** own Registrar/Nager.Date clients and the Hub REST API (R5–R7).

**Data Integration Engineer:** own scheduled imports, manifests, XML/CSV mapping, reconciliation and exports (R1–R2, R9–R10).

**Security Engineer:** own login, roles, keys, signed imports/slips and audit trail (R11–R16), including both R4 trust features with the architect.

**Front-end / QA:** own the role-specific client views, test plan and evidence (R8, R17). In a four-person group, the project lead also covers front-end and QA.

Use feature branches and small pull requests. Do not commit `.env`, SQLite databases, student data exports, access tokens or signing keys. Do not modify the supplied synthetic source files to make tests pass.

## Phase 1 — Registrar integration and database baseline

1. Copy `.env.example` to `.env`; set a shared development `REGISTRAR_API_KEY` for the mock server and client, plus unique app secrets.
2. Start `python registrar_mock_api.py` in one terminal.
3. Initialize the Hub database using `python -m scripts.sync_registrar` (requires the mock API to be running).
4. Confirm 40 master records are present, including `2023-59928` and the LOA student `2025-81367`.
5. Repeat synchronization; it should report 40 unchanged, not create duplicate rows.
6. Create sample student, Library, Accounting, Student Affairs, Registrar and admin users with `scripts.create_user`.

**Exit gate:** Registrar paging works; 401/404/400 are handled as non-retryable; 503 honours `Retry-After` and uses bounded retries; no duplicate student IDs exist; the database foreign-key check is clean.

## Phase 2 — Office data integration

1. Validate the signed manifest before reading/parsing the data file.
2. Verify HMAC, SHA-256, filename/source, nonce replay and record count. A bad signature, hash, replay or unreadable file is rejected whole.
3. Map the Library XML codes to Registrar codes using `docs/mapping_spec.md`.
4. Convert currency to integer centavos; parse dates as real dates; keep empty payment date as NULL only when accepted by the mapping rules.
5. Validate each row; log all reject reasons. Preserve original input files.
6. Enforce one Library row per student and one Accounting row per student/term. Use UPSERT for a later valid import.
7. Apply the team duplicate rule: invalid rows are rejected first; one valid row remains; identical valid duplicates keep one and log extra `DUPLICATE` rows; disagreeing valid rows are all rejected `DATA_CONFLICT` and put the office on `NEEDS_REVIEW`.
8. A future Accounting payment row is rejected as `FUTURE_DATE`; when it is the only candidate for that student/term, invalidate the previous record so clearance becomes `NO_ACCOUNTING_RECORD`.

**Exit gate:** supplied fixtures produce Library 25 accepted/4 rejected and Accounting 37 accepted/5 rejected. Tampered Accounting file is rejected whole. Each rejected row has a reason in `import_rejects`.

## Phase 3 — Clearance logic and manual decisions

Use `app/clearance.py` as the single source of truth. Implement exactly the seven team decisions recorded in `docs/api_contract.md`: LOA -> all offices HOLD/`ON_LOA`/no slip; no Library record -> CLEARED; no Accounting record -> HOLD/`NO_ACCOUNTING_RECORD`; future payment -> `FUTURE_DATE` rejection then no Accounting record; duplicate resolution; 30-minute token lifetime; manual decision persists until underlying import data changes, then is replaced and audited.

Manual office decisions must be scoped to the user's office. Registrar staff can export reports but do not sign clearance. Staff decisions must not override LOA. Import changes should recompute affected statuses, append `MANUAL_DECISION_REPLACED` events where appropriate and revoke previously issued credentials when the student is no longer cleared.

**Exit gate:** every student has one status per each of the three clearance offices for the current term; every HOLD has a reason; an LOA student cannot receive a slip; the current-term summary matches independently calculated answers.

## Phase 4 — Security and R4 emerging technologies

1. Enforce salted password hashing, role checks, parameterized SQL, allow-listed inputs, 30-minute access tokens and no refresh token.
2. Keep secrets out of source control. Use distinct secret values for the Registrar API, app root secret, slip signing and (optionally) office import manifests.
3. Use signed QR clearance credentials and the public masked verification endpoint; see `docs/emerging_technology.md`.
4. Use a purpose-keyed HMAC hash chain for audit events; demonstrate tamper detection with `GET /api/v1/audit-log?verify=true`.
5. Ensure all report/audit/slip responses mask student identifiers where the API contract requires it.

**Exit gate:** authorization tests pass; forged/expired/revoked slips fail verification; the audit chain validates when untouched and fails after a test-only alteration.

## Phase 5 — Automation, reports, QA and release

1. Use `python scripts/run_imports.py --key starter` for the supplied starter-signed files; it synchronizes the Registrar list first. Use `--key signing` for files signed with the configured import key.
2. `--skip-registrar-sync` is only for a run where the masterlist is already current and the Registrar API is intentionally unavailable.
3. Verify logs, archive paths, row/file rejects, import history, job status, reconciliation and per-office HOLD summary CSVs.
4. Test API routes and the role-specific client views. The automated suite currently checks 20+ scenarios; retain output as test evidence.
5. Complete the 30-person external evaluation and the final appendices required by the briefing.

**Release gate:** `python -m pytest -q` passes; OpenAPI/docs show the implemented endpoints; no secret/database files are in the patch or Git; README and user guide match the actual run commands; demo data is clearly labelled synthetic.

## Local startup sequence

Terminal 1 — mock Registrar API:

```powershell
$env:REGISTRAR_API_KEY = "your-local-development-key"
python registrar_mock_api.py
```

Terminal 2 — from `hub/`, install dependencies and create `.env` from `.env.example`, then run:

```powershell
python -m scripts.sync_registrar
python -m scripts.create_user --username admin.user --role admin
python -m scripts.create_user --username registrar.staff --role staff --office REGISTRAR
uvicorn app.main:app --reload --port 8000
```

To process the supplied signed test exports, run in another terminal:

```powershell
python scripts/run_imports.py --key starter
```

For the API-triggered import endpoint, set `IMPORT_HMAC_KEY` to the appropriate office-manifest signing key in `.env`. Use the starter key only for local demonstration files; use a separate private key for real office exports.
