"""Security layer (Security engineer, R11-R16).

Only the light, dependency-free helper is re-exported here, because app.exports looks up
`security.mask_student_id`. Import the other modules explicitly:

    keys        per-purpose subkeys derived from APP_SECRET_KEY
    passwords   salted PBKDF2-HMAC-SHA256 hashes (R12)
    tokens      signed, expiring access tokens (R12)
    roles       role and office rules (R12)
    validators  allow-list validation of every input (R11)
    audit       hash-chained audit log in SQLite (R16)
    slips       signed clearance slips and QR codes (R15)
    users       user records, login and lockout (R12)
    deps        FastAPI dependencies: current user, role guard, query allow-list
"""
from .masking import mask_student_id  # noqa: F401
