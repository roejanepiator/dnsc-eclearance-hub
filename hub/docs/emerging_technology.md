# R4 — Emerging Technology Design and Implementation

The group implementation uses two complementary emerging-technology components: **QR-based verifiable digital clearance credentials** and a **blockchain-inspired, tamper-evident audit trail**. These features support different trust questions: the QR credential proves that a clearance slip was issued by the Hub and remains valid; the audit chain makes later modification or deletion of recorded actions detectable.

## 1. QR-based verifiable digital clearance credential

### Purpose

Replace a paper-only clearance proof with a signed digital credential that can be checked by an office using a QR scan. A QR image is not trusted by itself: it points to a Hub verification endpoint, which checks the stored signed payload and the student's current clearance state.

### Implementation

Implemented in:

- `app/security/slips.py` — canonical payload, HMAC signing, expiration, revocation, verification and QR PNG generation.
- `app/routes/slips.py` — authenticated issuance and public verification endpoints.
- `client/student.html` and `client/verify.html` — student display and verification experience.

The signed payload contains only the credential fields required by the API contract:

```json
{
  "slip_id": "<UUID>",
  "student_id": "<student-id>",
  "overall": "CLEARED",
  "issued_at": "<ISO-8601 timestamp>",
  "expires_at": "<ISO-8601 timestamp>"
}
```

The Hub serializes this payload as canonical JSON (sorted keys and compact separators) and computes an HMAC-SHA256 signature using a dedicated **slip key** (`SLIP_SIGNING_KEY`, or a key derived from `APP_SECRET_KEY` when that is blank). The slip key is never the key shared with the office systems, so signing an import manifest does not allow anyone to forge a slip. The QR code contains a verification URL, not the student's raw data. The public endpoint verifies the signature, payload/table consistency, expiry and revocation, and then returns masked student information only. A credential is issued only when every clearance office is CLEARED; LOA students are always HOLD and cannot receive a slip. The default credential lifetime is 14 days. If a later import changes a student to HOLD, active slips are revoked; verification also checks the current clearance status.

### Demonstration

1. Log in as an enrolled student whose overall status is CLEARED.
2. Request `POST /api/v1/clearance/{student_id}/slip`.
3. Display the returned QR PNG (base64) in the student client.
4. Scan the QR or open its `verify_url` without a login.
5. Confirm that a valid credential returns `valid: true` and a masked ID.
6. Change an underlying clearance record to HOLD or let the credential expire; confirm verification returns `valid: false` (`REVOKED`, `EXPIRED`, or `STATUS_CHANGED`).
7. Modify a stored signed payload in a test database; confirm the endpoint reports `SIGNATURE_MISMATCH`.

### Scope and limitation

This is a **server-verifiable HMAC credential**, not a W3C Verifiable Credential and not an offline public-key credential. Verification requires the Hub endpoint and its signing key. HMAC is symmetric: the Hub can sign and verify, while a scanner only receives the result from the Hub. Do not describe it as an offline, decentralized or public-key credential. A future production version could use asymmetric signatures and a published verification key if independent offline verification were required.

## 2. Blockchain-inspired tamper-evident audit trail

### Purpose

Maintain a trustworthy sequence of events for important actions: login success/failure, staff sign-offs and HOLD decisions, import runs and rejections, report exports, manual-decision replacement, slip issuance and failed slip verification. Each event is linked cryptographically to the previous event.

### Implementation

Implemented in:

- `app/security/audit.py` — event append, hash calculation, paginated listing and chain verification.
- `db/schema.sql` — `audit_log` storage, previous hash and entry hash columns.
- `app/routes/audit.py` — admin-only audit view and chain verification endpoint.
- Import, clearance, account and slip services — append audit events as part of their workflows.

Each entry stores the event timestamp, actor, role, action, target type/ID, IP address, details, `prev_hash` and `entry_hash`. The first event uses `GENESIS` as its previous hash. Each `entry_hash` is an HMAC-SHA256 over the event fields and previous hash. The audit key is derived for the audit purpose from `APP_SECRET_KEY`, so the file-import signing key is not reused for the audit chain. Student IDs are masked before they are stored in audit targets/details.

`GET /api/v1/audit-log?verify=true` walks events in audit order and checks both the previous-hash link and each event's HMAC. Editing, deleting, inserting or reordering stored events should make verification fail at the first affected event.

### Demonstration

1. Log in as admin and generate a few actions (e.g., login, staff HOLD/sign-off, report export or import run).
2. Request `GET /api/v1/audit-log?verify=true`; confirm `chain_valid: true`.
3. In a disposable test database only, edit or delete one audit row.
4. Request the verification endpoint again; confirm `chain_valid: false` and that the first bad audit ID is reported.
5. Show that audit output contains masked student IDs and does not expose passwords or raw import-row data.

### Scope and limitation

This is a **blockchain-inspired hash chain**, not a distributed blockchain. The Hub uses a single SQLite database and a server-held HMAC key; it has no peer nodes, consensus protocol, mining, public ledger or decentralized governance. It provides tamper evidence, not absolute prevention: an attacker who can compromise both the database and the application secret can potentially rebuild the chain. Production deployment should protect backups, restrict database/secret access and export signed audit checkpoints to a separately controlled location.

## 3. R4 acceptance checklist

- [ ] Explain the problem solved by each component and why it is suitable for e-Clearance.
- [ ] Show a QR credential being issued only for a CLEARED student.
- [ ] Show a public scan/verification returning only masked details.
- [ ] Demonstrate expiry, revocation and signature-tampering detection.
- [ ] Show audit entries linking through `prev_hash` and `entry_hash`.
- [ ] Demonstrate that modifying/deleting an event is detected by `verify=true`.
- [ ] Document the HMAC/server-verification and centralized-database limitations.
- [ ] Include screenshots, test IDs and results in the team's R17 evidence.

## 4. Security configuration

- `SLIP_SIGNING_KEY`: optional. Signs/verifies QR clearance credentials (R15). When blank, a key derived from `APP_SECRET_KEY` is used.
- `HMAC_SIGNING_KEY`: signs/verifies office-file manifests when `IMPORT_HMAC_KEY` is blank. It is **not** used for slips.
- `APP_SECRET_KEY`: root secret from which purpose-specific JWT and audit keys are derived.
- `IMPORT_HMAC_KEY`: optional separate key for office-file manifests. If blank, the importer falls back to `HMAC_SIGNING_KEY`.
- `STARTER_HMAC_KEY`: public sample key for the instructor's supplied fixture files only; do not use it for real office data.

All real keys belong in `.env` or the deployment secret manager and must never be committed to Git.
