# Backend architecture

FastAPI + PostgreSQL, serving the public website and the admin application.

## Layers

| Layer | Location | Responsibility |
|---|---|---|
| Routers | `app/api/v1/` | HTTP only: validation, permission dependency, response envelope |
| Schemas | `app/schemas/` | Pydantic input models and separate `Public*` output models |
| Services | `app/services/` | Business rules, transactions, audit entries |
| Repositories | `app/repositories/` | `public_scope()`, the one public-visibility rule |
| Models | `app/models/` | SQLAlchemy tables; migrations in `alembic/versions` |
| Adapters | `app/storage/`, `app/services/mailer.py`, `captcha.py` | Swappable infrastructure |

Services query the ORM directly; there is no repository class per model.

## Request path

Security headers → request ID and access log → gzip → CORS → public read limit → CSRF/Origin
→ body size limit → router.

## Key rules

- **Visibility.** Content is public only when published, public and `published_at <= now`.
  Public responses are built from `Public*` models, so internal fields cannot leak by default.
- **Authorisation.** Every `/admin` route needs a session and a permission key. The app refuses
  to start if one lacks either, and a role × route matrix test is generated from the route table.
- **Workflow.** draft → in_review → published → archived (`app/services/workflow.py`).
- **Publish events.** An ORM session hook stores a new `content_version` when public content
  changes and calls the optional rebuild webhook (`app/services/content_version.py`).
- **Private data.** Inquiries and their attachments are reachable only through admin routes.
  Attachments live under `private/` keys, which the public media route refuses.
- **Audit.** `audit_logs` is append-only, enforced by a database trigger.

## Known limits

- Rate limiters are in memory, so each worker process counts separately (decision D6).
- `/public/services`, `/public/ongoing` and `/public/seo/urls` are not paginated.
- Most operations return untyped dictionaries, so OpenAPI does not describe their response
  fields, and the contract checks cannot detect changes to them.
