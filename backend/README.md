# Savexa Backend

FastAPI backend for the Savexa platform.

Documentation: [architecture](docs/architecture.md) · [API reference](docs/api-documentation.md) ·
[database schema](docs/database-schema.md) · [setup and operations](docs/setup-guide.md) ·
[implementation report](docs/implementation-report.md)

## Local development

The quickest route is Docker Compose from the repository root; see the
[root README](../README.md). To run the API directly on your machine instead:

1. Create a virtual environment.
2. Install dependencies: `pip install -r requirements-dev.txt`
3. Copy `.env.example` to `.env` and configure the PostgreSQL URL, JWT secret, and frontend origins.
   (`docker compose up -d db` from the root gives you a PostgreSQL on `localhost:5432`.)
4. Apply the PostgreSQL schema: `alembic upgrade head` (run from `backend/`).
5. Seed roles, permissions, taxonomy, default settings, and the first super admin:
   `python -m app.db.seed.base`.
6. Run: `uvicorn app.main:app --reload --no-access-log`

### API conventions

- Success responses: `{"data": ...}`; lists add `"meta": {page, page_size, total, total_pages}`.
- Errors: `{"error": {"code", "message", "details", "request_id"}}`, produced centrally by
  `app/core/errors.py`. Services should raise `AppError` subclasses (`NotFoundError`,
  `ConflictError`, ...); a plain `HTTPException` is also converted. Validation errors list
  each invalid field but never echo submitted values.
- Pagination: use the `Pagination` dependency from `app/utils/pagination.py`
  (`page` ≥ 1, `page_size` default 12, max 50).
- Every response has an `X-Request-ID` header. A safe incoming value (for example from a
  reverse proxy) is reused. The same ID appears in the error body and in every log line.
- Logs are JSON, one object per line (`LOG_FORMAT=text` for local readability). The app writes
  its own access log; run uvicorn with `--no-access-log`.
- `/health` is liveness only. `/health/ready` returns 503 unless the database is reachable and
  its Alembic revision matches the code's head.

### Tests

Set `TEST_DATABASE_URL` to a **dedicated** PostgreSQL database (the Compose `db` service
creates `savexa_test`) to run the full suite, including migration round trip, drift check,
audit trigger and `citext` tests. Without it, tests fall back to in-memory SQLite and the
PostgreSQL-only tests are skipped. Each test runs in a transaction that is rolled back.

To bootstrap a super admin, set `SAVEXA_SUPERADMIN_EMAIL` and `SAVEXA_SUPERADMIN_PASSWORD` (minimum 12 characters). The seed marks the initial account `must_change_password` and does not overwrite existing credentials.

### Development demo data

After migrations, run `python -m app.db.seed.demo` only in development or test environments. This separate command creates only fake taxonomy entries prefixed `[DEMO]`; it refuses to run when `ENVIRONMENT=production`. The baseline seed never creates portfolio content.

### Authentication and account administration

Authentication uses Argon2id password hashes, short-lived JWT access cookies, and opaque rotating
refresh tokens stored as SHA-256 hashes. Refresh-token reuse revokes its entire session family.
Unsafe requests carrying auth cookies must include both an allowed `Origin` and the matching
`X-CSRF-Token` header/cookie pair.

The initial Super Admin is created by the baseline seed from environment variables. Admins with
the `user:write` permission can invite editors/admins, disable accounts, request password resets,
and revoke sessions. Invitation and reset tokens are one-time use and only their hashes are stored.
Development email is printed by the console mailer; when SMTP is unavailable outside development,
admin-generated links are returned only to an authorized Super Admin. Public reset requests remain
generic and do not reveal whether an account exists.

Set `ALLOWED_ORIGINS` to a JSON array, for example
`["https://www.example.com","https://admin.example.com"]`. Production cookies are Secure.

### Schema maintenance

Migrations are split into identity, taxonomy/media/settings, audit, and refresh-session hardening
revisions under `alembic/versions`. The audit migration installs a PostgreSQL trigger to reject
audit-log updates and deletions. Generate/update the schema reference with
`python -m scripts.generate_schema_docs`. Export the OpenAPI document with
`python -m scripts.export_openapi`.

New content tables should combine `UUIDPrimaryKeyMixin`, `TimestampMixin` and `ContentMixin`
from `app/db/mixins.py`. These give the slug, the publication state and visibility (each a
VARCHAR with a CHECK constraint, defaulting to a private draft), publish stamps, SEO fields
and author columns.

Production baseline seeding requires the Super Admin email and password variables above;
demo seeding is always disabled in production.


