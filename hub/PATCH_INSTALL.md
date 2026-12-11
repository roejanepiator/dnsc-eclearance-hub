# IT312 E-Clearance Hub patch package

This ZIP contains only files changed or added by the implementation update. It is intended to be merged into the existing repository, not to replace your whole project.

1. Back up your current `hub/` folder and `hub_db.sqlite`.
2. Extract this ZIP and copy the included `hub/` folder contents over your project's `hub/` folder, preserving relative paths. Allow overwriting only the included source, schema, docs and test files.
3. Do **not** replace your `.env`, `hub_db.sqlite`, `app.db`, archive, logs, reports or original starter data files. The ZIP intentionally excludes secrets and database contents.
4. Review `.env.example`, then manually add the optional `IMPORT_HMAC_KEY` to your existing `.env` if desired. Never overwrite existing private secret values with example values.
5. Install dependencies: `python -m pip install -r requirements.txt`.
6. Start the mock Registrar API and run `python -m scripts.sync_registrar`.
7. Run `python -m pytest -q` from the `hub/` directory.
8. Start the Hub with `uvicorn app.main:app --reload --port 8000`.

The updated `app.db.init_db()` performs additive migrations: it moves the staff-office foreign key to `staff_offices` (so Registrar staff can export reports without becoming a fourth clearance office) and adds a unique Library-record-per-student index. If an existing database already contains duplicate Library rows, initialization stops and reports the duplicate student IDs; reconcile them manually before retrying. It never deletes existing student or office records to hide a migration problem.

The two R4 features are documented in `hub/docs/emerging_technology.md`. The QR credential is server-verifiable HMAC, not an offline W3C credential; the audit chain is blockchain-inspired and centralized, not a distributed blockchain.
