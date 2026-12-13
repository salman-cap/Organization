# SAVEXA — Backend Plan

**Scope:** Central FastAPI + PostgreSQL backend serving two independent React apps (public website, admin application).
**Status:** In progress — BE-1 to BE-10 complete, except the cross-app E2E item (the frontend apps do not exist yet). BE-0 sign-off was not formally recorded (see below).
**Last status review:** 2026-12-13
**Companion documents:** `SAVEXA-frontend-plan.md`, `savexa-ui-screens.html`.

---

## Implementation status (as of 2026-12-13)

| Phase | Status | Summary |
|---|---|---|
| BE-0 Sign-off | ⚠️ Skipped | No `docs/` or ADRs. Code follows D2 (sync SQLAlchemy + psycopg 3), D3 (Argon2id), D8 (`Mailer` interface) but acceptance of D1–D10 is not recorded. |
| BE-1 Foundation | 🟢 Done | Compose stack, structured logging + request IDs, error envelope, pagination, content mixin, real readiness check, strict mypy, PostgreSQL test setup, CI workflow. Dependencies audited clean (FastAPI 0.165.2). |
| BE-2 Schema & seed | 🟢 Done | All 39 tables, migrations 0001–0007 (round trip + no drift), audit trigger, generated `tsvector` search, content mixins, expanded permission seed, constraint tests, schema docs. Demo seed has no content records yet. |
| BE-3 Auth & RBAC | 🟢 Done | All auth flows, CSRF/Origin, lockout, rate limit, mailer, permission dependency + startup check, user management (incl. `GET /admin/users/{id}`), audit hooks, and a role × route permission matrix test generated from the live route table. |
| BE-4 Media & storage | 🟢 Done | `StorageBackend` (local disk, in-memory), upload pipeline (magic-byte sniff, Pillow re-encode, EXIF stripped, WebP variants, SHA-256 de-dup, SVG sanitiser for logos), admin media API, public cached serving, private storage namespace. |
| BE-5 Core content | 🟢 Done | Services, projects, case studies, technologies, project categories: admin CRUD + child collections, workflow engine, one `public_scope()` rule, separate `Public*` schemas, public catalogue with filters/FTS/sort/pagination/ETag, preview tokens, verified-results rule, HTML sanitiser, frozen OpenAPI contract. |
| BE-6 Products, updates, blog, testimonials, team | 🟢 Done | Products (+features/media/technologies/milestones), updates with the linked-entity disclosure guard, blog (categories, tags, reading time, weighted search, author name only), testimonials (approval + recorded consent), team, `/public/ongoing`, RSS, `/public/seo/urls`; leak-canary and N+1 tests extended. |
| BE-7 Inquiries & lead capture | 🟢 Done | `GET /public/inquiries/form-token` + `POST /public/inquiries` (multipart): field-level validation, consent, honeypot, signed-form-token timing check, optional captcha adapter, link-count spam score, one generic `submission_rejected` for every bot signal, per-IP burst limit + DB-backed per-IP/per-email hourly limits (429 + `Retry-After`), duplicate detection, hashed IP, reference code `SX-<year>-XXXXXX`, PDF/JPEG/PNG/WebP attachment in private storage. Admin list/detail/PATCH (status, assignee)/notes/attachment download with history + audit rows; optional notification email; `scripts/purge_inquiries.py` (dry run by default). |
| BE-8 Dashboard, settings, audit | 🟢 Done | `/admin/dashboard/summary`, `/inquiries-timeseries`, `/pipeline`, `/recent-activity`; `GET/PUT /admin/settings/{key}` with a validated model per group; `/public/site` projects the stored settings (ETag); `/admin/audit-logs` with filters and CSV export (audited, formula-injection safe). |
| BE-9 Public hardening & performance | 🟡 Done, one caveat | ETag/304 on all public reads, gzip, per-IP read limit, security headers on every response, refusal to start in production with unsafe settings, `content_version` + optional rebuild webhook, `scripts/load_check.py`. Paginated lists meet p95 < 200 ms on 1,200 rows; unpaginated `/public/ongoing` does not when over 1,000 items qualify. |
| BE-10 Quality gate & handover | 🟡 Done, E2E pending | 93.9% coverage (services and repositories ≥ 88%, CI gate 85%), typed responses on every JSON endpoint, Contract Freezes 1–3, captcha adapters, forced-password-change fix, security pass with three fixes, `pip-audit` clean, full OpenAPI snapshot + breaking-change check in CI, Dependabot, architecture/API/setup docs and an implementation report in `backend/docs/`. |

**Test status:** 347 tests pass against PostgreSQL 16 (`TEST_DATABASE_URL` → the Compose `savexa_test` database), including migration round trip, drift check, audit trigger, `citext`, and content/inquiry constraint tests. Without `TEST_DATABASE_URL` the suite falls back to SQLite (267 pass, 80 PostgreSQL-only skipped; counts approximate).

### Known deviations from this plan

- Schema docs live in `backend/docs/database-schema.md`, not the top-level `docs/`.
- BE-2 additions beyond the plan: a `milestones` table (owned by exactly one project or product, `ck_milestones_single_owner`), `projects.is_featured`, and the content mixin split into `SlugMixin` / `PublicationMixin` / `SeoMixin` (testimonials use publication only). `inquiries.consent_at` is NOT NULL.
- Permission naming: the backend seed uses `blog_post:*`; the frontend plan says `blog:*`. Unresolved — pick one before FE-10.
- The demo seed was not extended with content records yet; add `[DEMO]` content with the BE-5 endpoints.

- Public media is served at `/api/v1/public/media/{key}` (API-prefixed, `media/…` keys only); the frontends should use the `url`/`variants` returned by the API rather than build URLs.
- Media de-duplication is by SHA-256 of the *re-encoded* bytes; a repeat upload returns the existing asset (200, not 201) and ignores the new `alt_text`/`kind`.
- Inquiry attachments (BE-7) will use the `private/…` key namespace; the storage layer and public route already refuse it. The upload is built in BE-7 (`POST /public/inquiries`); files are downloadable only through the authenticated admin route.

- BE-5 workflow notes: Admin may publish straight from `draft` (no second reviewer needed); `archive` works from any live state; an archived item is restored with `unpublish`. Publishing requires `summary`/`short_description` (422 `publish_incomplete`). Published items cannot be deleted until archived. `PUT` of case-study results resets verification when a result's wording/evidence changes.
- Rich-text sanitising (`app/core/html_sanitizer.py`) landed in BE-5 rather than BE-6 because projects/services/case studies already store HTML; BE-6 only needs to apply it to its own fields.
- Contract Freeze 1: `backend/docs/openapi-contract-1.json`, enforced by `tests/test_openapi_contract.py`. Change it deliberately with `python -m scripts.export_openapi --contract`.
- Demo seed still has no content; with BE-5 endpoints available it can now be added through the services.

- BE-6 notes: `public_scope()` now compares against the application clock (a bound `datetime.now(UTC)`), not SQL `now()`, because `now()` is frozen at transaction start on PostgreSQL and hid just-published items inside one transaction. Testimonials cannot be published until approved with a recorded consent note, and editing an approved testimonial's wording voids the approval. A public update is hidden automatically whenever its linked project/product is not public. New permissions `testimonial:submit` and `testimonial:edit_published` were added to the seed (re-run the seed on existing databases).
- Contract Freeze 1 was refreshed once, additively, for `PUT/GET /admin/projects/{id}/milestones` (served from the BE-6 milestone feature).
- Contract Freezes 1–3 are snapshotted (`backend/docs/openapi-contract-{1,2,3}.json`, enforced by tests); regenerate all three with `python -m scripts.export_openapi --contract`.

- BE-7 notes: bot signals (honeypot, bad/too-fast/stale form token, captcha, spam score ≥ 60) all return the identical 400 `submission_rejected`; only rate limits reveal themselves (429). The in-process burst limiter is per worker (decision D6: no Redis), so the DB-backed hourly limits are the real cap across workers. Duplicate = same lower(email) + identical description within 24 h → 201 with the original reference, no new row, no email. Attachments are re-encoded (images) or stored as-is (PDF, `%PDF-` magic), max 5 MB, `scan_status='skipped'` (no antivirus yet; an `infected` flag blocks download). Only a keyed HMAC of the IP is stored. Assigning needs `inquiry:assign` in addition to the route's `inquiry:write`. No captcha provider is wired (`CAPTCHA_PROVIDER=none`); add a `CaptchaVerifier`. Retention is off until a policy is agreed (`INQUIRY_RETENTION_DAYS`, `python -m scripts.purge_inquiries [--execute]`).
- BE-8 notes: dashboard "active" = `in_progress`; "pending inquiries" = reviewed, contacted, proposal_sent, in_discussion (`new` is counted separately). Editors get `null` inquiry counts, 403 on pipeline/time series, and only content events in recent activity. Time series buckets are UTC months. A settings `PUT` replaces the whole group; `/public/site` has a new shape (nothing invented: empty until an Admin fills it in), and hidden navigation items are omitted. Media used by a setting cannot be deleted. Audit `action` filter accepts an exact name, a `prefix.` or a `.suffix`; export is capped at 10,000 rows (`X-Export-Truncated`). `content_version` and the rebuild hook stay with BE-9.

- BE-9 notes: load check (1,200 rows per content type, local PostgreSQL, 2026-12-11): every list SQL statement ran in about 10 ms or less under `EXPLAIN ANALYZE`, so no indexes were added; paginated lists p95 about 20–110 ms. `/public/ongoing` took about 390 ms with ~1,100 ongoing items and `/public/seo/urls` and `/public/services` (also unpaginated) 140–260 ms between runs; realistic volumes are far smaller, and paginating them would change the API contract. Production mode (`ENVIRONMENT=production`) requires a strong JWT secret, a non-default database password and https origins/URLs, and disables docs and OpenAPI. Behind a proxy, set uvicorn `--forwarded-allow-ips` or all visitors share one rate-limit bucket; an SSR server needs `RATE_LIMIT_EXEMPT_IPS`. Rate limits are per process (D6). `content_version` over-announces by design (e.g. draft child rows).

- BE-10 notes: see `backend/docs/implementation-report.md`. Fixed during the security pass: failed logins now audited (`auth.login_failed`), a request body size limit (`MAX_REQUEST_BODY_BYTES`), and `/\host`-style links rejected by the sanitiser and settings. The HTML sanitiser is our own allow-list parser, not `nh3`. The earlier "stalled test" runs were the laptop entering Modern Standby, not a code fault. Most operations have no typed response model (161 of 181), so the OpenAPI snapshot and breaking-change check cannot see response-field changes on them. Cross-app E2E (FE-15) is not possible until the frontends exist.

- BE-10 follow-up (2026-12-13): response models were added to the admin, auth, inquiry, dashboard, settings and health routes (`app/schemas/responses.py`), so every JSON endpoint now documents its response; only the CSV export, attachment download and RSS feed are bare, correctly, and the draft-preview route returns a union of the public detail models. Nine request models now reject unknown fields (the public inquiry form deliberately ignores them). Turnstile and hCaptcha adapters (D9) were built. A real gap was found and fixed in the auth review: `must_change_password` is now enforced server-side (`docs/auth-review.md`). **`ruff` became blocked by Windows Application Control during this work**, so lint was checked by a small script (line length, import order, unused imports) and `mypy --strict`, not by ruff itself; run `ruff check .` and `ruff format --check .` once on an unblocked machine or in CI.
- Deviations from the endpoint tables, recorded rather than fixed: team members, technologies, categories and tags have no draft state, so they have no submit/publish/preview-token routes; testimonials have no preview-token route (no standalone page); extra routes were added (`reject`, `request-password-reset`, milestones, features, `/admin/tags` for the plan's `tags`); `blog_post:*` permissions instead of `blog:*`; our own HTML sanitiser instead of `nh3` (ADR 0004); no S3 backend or ClamAV scanning; documentation lives in `backend/docs/`, not a top-level `docs/`.

**Recommended next steps:** install the pre-commit hooks (blocked by Windows Application Control on the dev machine); record D1–D10 decisions; accept or change the ADRs and agree the conventions (BE-0); start FE-1 (frontend foundation); watch the first CI run.

---

## 0. Decisions that need your confirmation

These are the points where the specification leaves a real choice, or where I recommend something different from the literal wording. Each one changes the plan, so please confirm or override before BE-1.

| # | Decision | Recommendation | Why |
|---|---|---|---|
| D1 | SEO rendering for the public site (Vite SPA is not crawler-friendly by default) | **React Router v7 framework mode (still React + Vite + React Router) with server-side rendering in a small Node container.** Fallback: build-time prerender plus a rebuild hook on publish. | New projects/posts must appear without a rebuild ("continuously updated portfolio"). SSR delivers that. Prerender is simpler to host but needs CI wired to publish events. Admin stays a plain SPA. |
| D2 | Sync or async SQLAlchemy | **Sync SQLAlchemy 2.0 with psycopg 3**, FastAPI `def` endpoints | Expected traffic is modest. Sync is simpler to test, debug and migrate. Async can be adopted later at the repository layer if load requires it. |
| D3 | Password hashing | **`argon2-cffi` (Argon2id) directly** | Passlib is lightly maintained and has known friction with recent bcrypt versions. The requirement ("Passlib or an appropriate secure library") is still met. |
| D4 | Rich-text storage | **Sanitised HTML** from a TipTap editor, sanitised again on write (`nh3`) and on render | WYSIWYG for non-technical editors. Alternative is Markdown (more portable, less friendly). |
| D5 | Enum storage | **`VARCHAR` + `CHECK` constraint** (SQLAlchemy `Enum(native_enum=False)`) | Native PG enums are painful to migrate when statuses change. |
| D6 | Rate-limit store (no Redis in the stack) | **In-process limiter plus database-backed counters** for login lockout and inquiry dedupe. Redis becomes a documented upgrade path when running more than one API instance. | Avoids adding infrastructure that is not requested. |
| D7 | Cookie scope | **Same-origin API paths through each frontend's dev proxy**; in production either a reverse proxy or sibling sub-domains. Cookies are host-only and never set on the public site. | Browsers do not isolate cookies by port, so `localhost:5173` and `:5174` share cookies. Proxying keeps auth first-party and CSRF simple. |
| D8 | Email delivery | **SMTP via an interface (`Mailer`)**, console/mailpit in dev. If no SMTP is configured, invitation and reset links are shown once to the Super Admin. | Provider is not chosen yet. |
| D9 | Spam challenge | **`CaptchaVerifier` interface**, with Cloudflare Turnstile and hCaptcha adapters, off by default | Keeps it provider-independent. Honeypot, timing check and rate limit are always on. |
| D10 | Public visibility model | **Three independent fields: `lifecycle_status`, `publication_state`, `visibility`.** Exposed publicly only when `published` AND `public`. | Implements the "status and publication are independent" rule and gives a kill switch if a client withdraws consent. |

Business inputs I still need (not blocking BE-1): domain names, brand assets, real team information, social links, currency for budget ranges, languages (English only?), privacy policy and terms text, whether analytics will be used.

---

## 1. System architecture

```
                        ┌───────────────────────────┐
  Visitors ────────────▶│  apps/web  (SSR, React)   │──┐
                        └───────────────────────────┘  │  HTTPS, JSON
                        ┌───────────────────────────┐  │  /api/v1/public/*
  Team ────────────────▶│  apps/admin (SPA, React)  │──┤  /api/v1/admin/*
                        └───────────────────────────┘  │  /api/v1/auth/*
                                                       ▼
                        ┌──────────────────────────────────────────────┐
                        │  backend  (FastAPI, modular monolith)         │
                        │  routers → services → repositories → models   │
                        │  security · permissions · storage · mailer    │
                        └───────┬──────────────────────┬───────────────┘
                                ▼                      ▼
                        PostgreSQL 16           Storage backend
                        (+ pgAdmin in dev)      (local volume → S3-compatible later)
```

Principles: one modular monolith; independent frontends; all business rules in the backend service layer; versioned REST; backend-enforced RBAC; configuration only through environment variables.

### 1.1 Component responsibility matrix

| Component | Owns | Does not own |
|---|---|---|
| **apps/web** | Public pages, SEO rendering, inquiry form UX, public API consumption | Authentication, any write other than inquiries, business rules |
| **apps/admin** | Admin UX, forms, optimistic UI, permission-aware navigation | Real authorisation (UI hides, API enforces), data validation authority |
| **API routers** (`api/v1/*`) | HTTP concerns: parsing, status codes, dependencies | Business logic, SQL |
| **Services** | Workflow rules, visibility rules, transactions, audit events | HTTP, ORM query construction |
| **Repositories** | All SQL and query composition, pagination, filters, public scope | Business decisions |
| **Models** (SQLAlchemy) | Schema, constraints, relationships | Validation messages |
| **Schemas** (Pydantic v2) | Request/response contracts; separate `Public`, `Admin` shapes | Persistence |
| **Security layer** | Password hashing, JWT, refresh rotation, CSRF, permissions, rate limits | Content rules |
| **Storage abstraction** | Put/get/delete/url of binary assets, variants | Deciding who may upload (service layer does) |
| **PostgreSQL** | Source of truth, integrity (FKs, CHECKs, unique indexes), full-text search | Business workflow |

---

## 2. Repository structure

```
savexa/
├── apps/
│   ├── web/                    # public website (see frontend plan)
│   └── admin/                  # admin application (see frontend plan)
├── packages/
│   ├── api-client/             # generated OpenAPI types + typed Axios helpers
│   ├── design-tokens/          # CSS variables / Tailwind preset shared by both apps
│   └── config/                 # shared tsconfig, eslint, prettier
├── backend/
│   ├── app/
│   │   ├── main.py             # app factory, middleware, routers
│   │   ├── api/
│   │   │   ├── deps.py         # db session, current_user, require(permission)
│   │   │   └── v1/
│   │   │       ├── public/     # projects.py, services.py, products.py, updates.py, blog.py, inquiries.py, site.py, seo.py …
│   │   │       ├── admin/      # projects.py, products.py, services.py, media.py, inquiries.py, users.py, settings.py, dashboard.py, audit.py …
│   │   │       └── auth.py
│   │   ├── core/               # config.py, logging.py, errors.py, security.py, rate_limit.py, constants.py
│   │   ├── db/                 # base.py, session.py, mixins.py, seed/
│   │   ├── models/             # one module per domain
│   │   ├── schemas/            # public/ and admin/ subpackages
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── storage/            # base.py, local.py, s3.py, image_processing.py
│   │   ├── middleware/         # request_id, security_headers, access_log
│   │   └── utils/              # slugs, html_sanitizer, pagination
│   ├── alembic/ + alembic.ini
│   ├── tests/                  # unit/, integration/, api/, security/, contract/
│   ├── pyproject.toml          # ruff, mypy (strict), pytest config
│   ├── requirements.txt (+ requirements-dev.txt)
│   └── Dockerfile
├── infrastructure/docker/      # pgadmin servers.json, nginx/ (prod-like), init scripts
├── docs/                       # architecture.md, database-schema.md, api-documentation.md, setup-guide.md, adr/
├── e2e/                        # Playwright suites spanning both apps
├── scripts/                    # seed, gen-openapi, check-contract
├── docker-compose.yml  + docker-compose.override.yml (dev)
├── .env.example  .gitignore  README.md  LICENSE
```

I have only listed folders that have a purpose in the first phases; none are created empty.

---

## 3. Data model

### 3.1 Conventions

- UUID primary keys (`uuid.uuid4`, server default `gen_random_uuid()`).
- Every table: `created_at`, `updated_at` (timestamptz, UTC). `updated_at` set by a DB trigger or ORM hook.
- Content tables (projects, case_studies, products, services, updates, blog_posts, testimonials) share a **content mixin**: `slug` (unique), `publication_state`, `visibility`, `published_at`, `published_by`, SEO fields (`seo_title`, `seo_description`, `og_media_id`), `created_by`, `updated_by`.
- Deletion: hard delete for join rows and notes; **restrict** on media in use; **soft-delete (`archived`)** for published content; cascade only from a parent to its owned children.
- Enums as `VARCHAR` + `CHECK`.
- Search: generated `tsvector` columns with GIN indexes on projects and blog_posts. `pg_trgm` for tolerant name search.

### 3.2 ER diagram

```mermaid
erDiagram
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  roles ||--o{ role_permissions : has
  permissions ||--o{ role_permissions : included_in
  users ||--o{ refresh_tokens : owns
  users ||--o{ audit_logs : performs

  project_categories ||--o{ projects : classifies
  projects ||--o{ project_points : has
  projects ||--o{ project_technologies : uses
  technologies ||--o{ project_technologies : used_in
  projects ||--o{ project_media : shows
  media_assets ||--o{ project_media : referenced_by
  projects ||--o| case_studies : documented_by
  case_studies ||--o{ case_study_results : reports
  case_studies ||--o{ case_study_media : shows
  case_studies ||--o{ case_study_related_projects : relates
  projects ||--o{ case_study_related_projects : related_to

  products ||--o{ product_features : has
  products ||--o{ product_media : shows
  products ||--o{ product_technologies : uses
  technologies ||--o{ product_technologies : used_in

  services ||--o{ service_points : has
  services ||--o{ service_technologies : uses
  technologies ||--o{ service_technologies : used_in

  updates }o--o| projects : about
  updates }o--o| products : about
  testimonials }o--o| projects : about

  blog_categories ||--o{ blog_posts : groups
  users ||--o{ blog_posts : writes
  blog_posts ||--o{ post_tags : tagged
  tags ||--o{ post_tags : applied

  inquiries ||--o{ inquiry_notes : has
  inquiries ||--o{ inquiry_attachments : has
  inquiries ||--o{ inquiry_status_history : tracks
  users ||--o{ inquiries : assigned_to
  users ||--o{ inquiry_notes : writes
```

Tables not drawn (standalone): `site_settings`, `team_members`.

### 3.3 Table specifications

Notation: `column type [constraints]`. All tables also have `id uuid PK`, `created_at`, `updated_at` unless stated.

**Identity and security**

```
users            email citext UNIQUE NOT NULL, password_hash text NOT NULL, full_name text NOT NULL,
                 is_active bool DEFAULT true, failed_login_count int DEFAULT 0, locked_until timestamptz,
                 last_login_at timestamptz, must_change_password bool DEFAULT false
roles            key text UNIQUE ('super_admin','admin','editor'), name text, description text
permissions      key text UNIQUE ('project:publish' …), description text
role_permissions role_id FK, permission_id FK, PK(role_id, permission_id)
user_roles       user_id FK, role_id FK, PK(user_id, role_id)          -- UI assigns one role per user
refresh_tokens   user_id FK, family_id uuid, token_hash text UNIQUE, expires_at, revoked_at, replaced_by_id FK self,
                 user_agent text, ip inet                                -- INDEX(user_id), INDEX(family_id)
one_time_tokens  user_id FK, purpose ('invite','reset'), token_hash UNIQUE, expires_at, used_at
audit_logs       actor_id FK NULL, action text, entity_type text, entity_id uuid NULL, metadata jsonb, ip inet,
                 user_agent text, created_at                              -- append-only: trigger rejects UPDATE/DELETE
                                                                         -- INDEX(created_at DESC), INDEX(entity_type, entity_id), INDEX(actor_id)
```

**Taxonomy and shared**

```
technologies        name UNIQUE, slug UNIQUE, group ('frontend','backend','mobile','database','devops','cloud','ai'),
                    icon_key text, description text, website_url text, is_published bool, sort_order int
project_categories  name UNIQUE, slug UNIQUE, sort_order int
media_assets        storage_key UNIQUE, original_filename, mime_type, size_bytes int CHECK(>0), width int, height int,
                    sha256 char(64), alt_text text, kind ('project','product','company','blog','logo','other'),
                    uploaded_by FK users, variants jsonb                  -- INDEX(kind), INDEX(sha256)
site_settings       key text PK, value jsonb NOT NULL, updated_by FK      -- keys: company, contact, social, seo_defaults,
                                                                         --       footer, navigation, theme (each validated by a Pydantic model)
team_members        name, role_title, bio, photo_media_id FK NULL, sort_order, is_published
testimonials        author_name, author_role, company, quote text, project_id FK NULL, is_approved bool DEFAULT false,
                    approved_by FK, approved_at, consent_note text, sort_order  + content mixin
```

**Projects and case studies**

```
projects            name, short_description (≤160), description (html), category_id FK RESTRICT,
                    lifecycle_status ('planned','in_progress','on_hold','completed','available_for_collaboration'),
                    started_on date, completed_on date CHECK(completed_on >= started_on),
                    client_name text (INTERNAL, never in public schema), client_display_name text,
                    show_client bool DEFAULT false, industry text, live_url, repo_url,
                    cover_media_id FK, thumbnail_media_id FK, search tsvector (generated)
                    + content mixin
                    INDEX(publication_state, visibility, lifecycle_status), INDEX(category_id), GIN(search)
project_points      project_id FK CASCADE, kind ('objective','challenge','solution','feature'), body text, sort_order
project_technologies project_id FK CASCADE, technology_id FK RESTRICT, PK(both)
project_media       project_id FK CASCADE, media_id FK RESTRICT, role ('screenshot'), caption, alt_text, sort_order
case_studies        project_id FK UNIQUE NULL, title, summary, problem html, challenges html, solution html,
                    architecture_html html, architecture_media_id FK, process html, features html + content mixin
case_study_results  case_study_id FK CASCADE, label, value_text, evidence_note text NOT NULL, verified_by FK users,
                    verified_at timestamptz, client_approved bool, sort_order
                    -- public API returns only rows with verified_at NOT NULL AND client_approved = true
case_study_media    case_study_id FK, media_id FK, kind ('screenshot','architecture'), caption, alt_text, sort_order
case_study_related_projects  case_study_id FK, project_id FK, PK(both)
```

**Products, services, updates, blog**

```
products            name, tagline, description html, category text, status ('in_development','beta','released','maintenance','discontinued'),
                    release_date date, website_url, docs_url, logo_media_id FK + content mixin
product_features    product_id FK CASCADE, title, description, sort_order
product_media       product_id FK CASCADE, media_id FK RESTRICT, caption, alt_text, sort_order
product_technologies product_id FK, technology_id FK, PK(both)
services            name, summary, description html, icon_key, sort_order int + content mixin     -- INDEX(sort_order)
service_points      service_id FK CASCADE, kind ('problem','included','process_step'), body, sort_order
service_technologies service_id FK, technology_id FK, PK(both)
updates             title, description, body html, category ('project_update','product_announcement','company_news','milestone','new_service'),
                    cover_media_id FK, project_id FK NULL, product_id FK NULL + content mixin
                    -- service rule: a public update may not link to a private project/product
blog_categories     name UNIQUE, slug UNIQUE
tags                name UNIQUE, slug UNIQUE
blog_posts          title, excerpt, body html, cover_media_id FK, author_id FK users, category_id FK, reading_minutes int,
                    search tsvector (generated) + content mixin             -- INDEX(published_at DESC), GIN(search)
post_tags           post_id FK CASCADE, tag_id FK, PK(both)
```

**Inquiries (private data)**

```
inquiries           reference_code text UNIQUE, full_name, email, phone, company,
                    project_type ('new_website','web_application','android_application','complete_product','bug_fixing',
                                  'feature_enhancement','monthly_maintenance','other'),
                    budget_range text, description text CHECK(length >= 30),
                    preferred_contact ('email','phone','whatsapp'),
                    status ('new','reviewed','contacted','proposal_sent','in_discussion','converted','closed') DEFAULT 'new',
                    assigned_to FK users NULL, consent_at timestamptz, ip_hash text, user_agent text,
                    spam_score numeric, source_page text
                    INDEX(status, created_at DESC), INDEX(assigned_to), INDEX(lower(email))
inquiry_notes       inquiry_id FK CASCADE, author_id FK users, body text
inquiry_attachments inquiry_id FK CASCADE, storage_key, original_name, mime_type, size_bytes, sha256, scan_status ('pending','clean','infected','skipped')
                    -- stored in PRIVATE storage; never exposed through public media URLs
inquiry_status_history inquiry_id FK CASCADE, from_status, to_status, changed_by FK, changed_at
```

### 3.4 The single public-exposure rule

```sql
publication_state = 'published' AND visibility = 'public' AND published_at <= now()
```

Implemented **once**, in a repository helper (`public_scope(Model)`), and used by every public query. Public Pydantic schemas are separate classes that omit internal fields (`client_name`, notes, audit data). Two automated guards: (1) a test that creates draft, in-review, archived and private rows with a canary string in every internal field, then calls every public endpoint and asserts the canary never appears; (2) a test that walks the route table and fails if any `/public` route uses a non-public repository method.

### 3.5 Content workflow

```
draft ──submit──▶ in_review ──publish──▶ published ──archive──▶ archived
  ▲                   │                      │
  └──────reject───────┘                      └──unpublish──▶ draft
```

| Transition | Minimum role |
|---|---|
| create / edit draft or in-review | Editor |
| submit for review | Editor |
| publish, unpublish, reject, archive | Admin |
| edit already-published content | Admin |
| change `visibility` | Admin |

---

## 4. API specification

### 4.1 Conventions

- Base: `/api/v1`. Namespaces: `/public`, `/admin`, `/auth`. OpenAPI at `/api/v1/openapi.json`; Swagger UI enabled in dev only.
- Success: `{"data": {...}}`. Lists: `{"data": [...], "meta": {"page", "page_size", "total", "total_pages"}}`.
- Error: `{"error": {"code", "message", "details", "request_id"}}` with correct HTTP status (400 malformed, 401, 403, 404, 409 conflict, 413, 422 validation, 429).
- Pagination: `page` (≥1), `page_size` (default 12, max 50). Sorting: `sort=-published_at`. Search: `q`.
- Unsafe methods on cookie-authenticated routes require `X-CSRF-Token`.
- Cache headers on public GETs: `ETag` + `Cache-Control: public, max-age=60, stale-while-revalidate=300` (tunable).

### 4.2 Public namespace (anonymous)

| Method | Path | Notes |
|---|---|---|
| GET | `/public/site` | Company info, contact, social, nav, footer, theme, SEO defaults |
| GET | `/public/services` · `/public/services/{slug}` | Ordered; includes points and technologies |
| GET | `/public/projects` | `q, category, status, technology, sort, page, page_size` |
| GET | `/public/projects/{slug}` | Includes points, media, technologies, related case study |
| GET | `/public/project-categories` | With counts of public projects |
| GET | `/public/case-studies` · `/public/case-studies/{slug}` | Results appear only when verified |
| GET | `/public/products` · `/public/products/{slug}` | `status` filter |
| GET | `/public/ongoing` | Public in-progress projects/products with public milestones |
| GET | `/public/updates` · `/public/updates/{slug}` | `category` filter |
| GET | `/public/technologies` | Grouped; empty groups omitted |
| GET | `/public/blog/posts` · `/public/blog/posts/{slug}` | `q, category, tag` |
| GET | `/public/blog/categories` · `/public/blog/tags` | |
| GET | `/public/blog/feed.xml` | RSS |
| GET | `/public/testimonials` | Approved only; empty list means the section is hidden |
| GET | `/public/team` | Published members |
| GET | `/public/seo/urls` | All public URLs with `lastmod` (consumed to build `sitemap.xml`) |
| GET | `/public/preview/{token}` | Short-lived signed token; returns the public-shaped document for a draft; `noindex` |
| POST | `/public/inquiries` | `multipart/form-data`; rate-limited; spam checks; optional attachment |
| GET | `/health` · `/health/ready` | Liveness; readiness (DB reachable, migrations at head) |

### 4.3 Auth namespace

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/login` | Sets `sx_at`, `sx_rt`, `sx_csrf` cookies; generic error message; lockout |
| POST | `/auth/refresh` | Rotates refresh token; reuse of an old token revokes the family |
| POST | `/auth/logout` | Revokes refresh family, clears cookies |
| GET | `/auth/me` | User, role, permission list (drives admin UI gating) |
| POST | `/auth/change-password` | Requires current password; revokes other sessions |
| POST | `/auth/accept-invite` · `/auth/reset-password` | One-time token flows |

### 4.4 Admin namespace (all require authentication and a permission)

For each content resource `R` in `projects, case-studies, products, services, updates, blog/posts, testimonials, team, technologies, project-categories, blog/categories, tags`:

| Method | Path | Permission |
|---|---|---|
| GET | `/admin/R` (filters, pagination) · `/admin/R/{id}` | `R:read` |
| POST | `/admin/R` | `R:write` |
| PATCH | `/admin/R/{id}` | `R:write` (`R:edit_published` if published) |
| DELETE | `/admin/R/{id}` | `R:delete` |
| POST | `/admin/R/{id}/submit` | `R:submit` |
| POST | `/admin/R/{id}/publish` · `/unpublish` · `/archive` | `R:publish` |
| POST | `/admin/R/{id}/preview-token` | `R:read` |

Resource-specific:

| Method | Path | Purpose |
|---|---|---|
| PUT | `/admin/projects/{id}/points` · `/technologies` · `/media` | Replace ordered child collections atomically |
| PUT | `/admin/services/reorder` | `[{id, sort_order}]` |
| PUT | `/admin/case-studies/{id}/results` | Results with evidence; verification is a separate action |
| POST | `/admin/case-studies/{id}/results/{rid}/verify` | Admin only |
| POST | `/admin/media` | Upload (multipart) |
| GET | `/admin/media` · `/admin/media/{id}` | `kind`, `q` filters, usage count |
| PATCH | `/admin/media/{id}` | Alt text, kind |
| DELETE | `/admin/media/{id}` | 409 if in use |
| GET | `/admin/inquiries` | `status, assignee, q, from, to` |
| GET | `/admin/inquiries/{id}` | Includes notes, history, attachments |
| PATCH | `/admin/inquiries/{id}` | Status, assignee (writes history row) |
| POST | `/admin/inquiries/{id}/notes` | |
| GET | `/admin/inquiries/{id}/attachments/{aid}` | Authenticated stream, `Content-Disposition: attachment` |
| GET | `/admin/dashboard/summary` | KPI counts |
| GET | `/admin/dashboard/inquiries-timeseries` · `/pipeline` · `/recent-activity` | |
| GET/POST/PATCH | `/admin/users` · `/admin/users/{id}` | Invite, change role, disable |
| POST | `/admin/users/{id}/reset-password` · `/revoke-sessions` | |
| GET/PUT | `/admin/settings/{key}` | One endpoint per validated settings group |
| GET | `/admin/audit-logs` | Filters; read-only; CSV export |

---

## 5. Authentication and RBAC

### 5.1 Session design

| Item | Design |
|---|---|
| Access token | JWT (HS256 initially, key from env; RS256 option), 10–15 min, in `HttpOnly; Secure; SameSite=Lax` cookie `sx_at` |
| Refresh token | Opaque 256-bit random value, stored **hashed**, 7 days (sliding to a hard cap), cookie `sx_rt`, `Path=/api/v1/auth` |
| Rotation | Every refresh issues a new token and marks the old one used. Presenting a used token revokes the whole family and records an audit event |
| CSRF | Double-submit: readable cookie `sx_csrf` must equal `X-CSRF-Token` header on unsafe methods. Also check `Origin` against the allow-list |
| Lockout | 5 consecutive failures → lock with exponential back-off; per-IP + per-email rate limit on `/auth/login`; constant-time comparison; identical error text for unknown user and wrong password |
| Passwords | Argon2id, minimum length 12, breach-list check optional; no self-registration |
| Bootstrap | First Super Admin created by the seed script from env variables; `must_change_password = true` |

### 5.2 Roles and permissions

Permission keys follow `resource:action`. Actions: `read, write, submit, publish, edit_published, delete`.

| Capability | Super Admin | Admin | Editor |
|---|:-:|:-:|:-:|
| Read content, dashboard | ✓ | ✓ | ✓ |
| Create and edit drafts, submit for review | ✓ | ✓ | ✓ |
| Publish / unpublish / archive | ✓ | ✓ | — |
| Edit published content | ✓ | ✓ | — |
| Delete content | ✓ | ✓ | — |
| Upload media | ✓ | ✓ | ✓ |
| Delete media | ✓ | ✓ | — |
| Inquiries (read, assign, status, notes) | ✓ | ✓ | — |
| Website settings | ✓ | ✓ | — |
| Audit log | ✓ | ✓ | — |
| Users and roles | ✓ | — | — |

Enforcement: a `require("project:publish")` FastAPI dependency on every admin route. Permissions come from the database (`role_permissions`), cached per request. A startup check fails the app if any route under `/admin` lacks a permission dependency.

---

## 6. Security design

| Area | Controls |
|---|---|
| Transport and headers | HSTS (prod), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, API `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` |
| CORS | Explicit origin allow-list from env, credentials allowed only for those origins, no wildcard |
| Input | Pydantic v2 strict models, max body sizes, field length limits, HTML sanitised with `nh3` on write |
| SQL injection | SQLAlchemy parameterised queries only; no string-built SQL; lint rule against `text()` with f-strings |
| XSS | Sanitised rich text; frontends escape by default; frontend CSP in FE plan |
| Uploads | Size caps; extension allow-list; **magic-byte sniffing**; images re-encoded with Pillow (strips EXIF and polyglots); SVG only for the `logo` kind, sanitised and served with `Content-Security-Policy: sandbox`; random storage keys (never user filenames); inquiry attachments private and optionally ClamAV-scanned |
| Inquiries | Honeypot field, minimum fill time, per-IP and per-email rate limits, duplicate hash window, link-count heuristic, optional `CaptchaVerifier` |
| Secrets | Env only; `.env` git-ignored; `.env.example` has placeholders; startup fails in production mode if default secrets are detected |
| Audit | Recorded: login success/failure, token reuse, user/role changes, publish/unpublish/delete, settings changes, media delete, inquiry status changes, audit export. Table is append-only |
| Privacy | IP stored hashed for inquiries; retention policy for inquiries and attachments to be agreed (open question) |
| Dependencies | `pip-audit` and `npm audit` in CI; Dependabot or equivalent |

---

## 7. Media storage abstraction

```python
class StorageBackend(Protocol):
    def put(self, key: str, data: BinaryIO, content_type: str, *, private: bool = False) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def delete(self, key: str) -> None: ...
    def public_url(self, key: str, variant: str | None = None) -> str: ...
```

- `LocalDiskStorage` (dev, volume `media_data`) and `S3CompatibleStorage` (added later without schema change). Selected by `STORAGE_BACKEND`.
- On upload the service validates, re-encodes, stores the original plus WebP variants (480 / 960 / 1600 px), writes a `media_assets` row with the variant map.
- Public media is served with `Cache-Control: public, max-age=31536000, immutable` (keys are content-addressed). Private keys are only reachable through authenticated admin endpoints.

---

## 8. Docker development architecture

| Service | Image / build | Port (host) | Notes |
|---|---|---|---|
| `db` | `postgres:16` (pinned tag) | 127.0.0.1:5432 | Volume `pg_data`; healthcheck `pg_isready`; init script enables `citext`, `pg_trgm`, `pgcrypto` |
| `pgadmin` | `dpage/pgadmin4` | 5050 | Pre-registered server from `servers.json`; volume `pgadmin_data`; profile `tools` |
| `migrate` | backend image | — | One-shot: `alembic upgrade head`; backend waits for `service_completed_successfully` |
| `seed` | backend image | — | Profile `seed`; idempotent roles, permissions, categories, technologies, settings, first Super Admin |
| `backend` | `backend/Dockerfile` (multi-stage, non-root) | 8000 | `uvicorn --reload` in dev override; healthcheck `/health` |
| `web` | `apps/web` | 5173 | Vite dev server with `/api` proxy to backend |
| `admin` | `apps/admin` | 5174 | Vite dev server with `/api` proxy to backend |
| `mailpit` (optional) | `axllent/mailpit` | 8025 | Captures invitation/reset email in dev |

Workflow: `docker compose up --build` (starts db → migrate → backend → web, admin). `docker compose --profile seed run --rm seed` for seed data. `docker compose --profile tools up pgadmin`. Production-like profile builds optimised images and adds an Nginx reverse proxy; **no hosting provider is assumed**. Restart policy `unless-stopped`. Environment variables are listed in `.env.example` with a one-line description each.

---

## 9. Phases

Size key: S ≈ days, M ≈ 1–2 weeks, L ≈ 2–3 weeks for one engineer. These are relative sizes for sequencing, not commitments.

### BE-0 — Discovery and architecture sign-off (S)

**Goal:** Lock decisions before code.
**Work**
*Status: not formally completed — implementation began without a recorded sign-off.*

- [ ] Confirm D1–D10 and answer the business inputs list.
- [ ] Review and adjust this document, the ER diagram and endpoint list.
- [x] Create `docs/` skeleton and the ADR folder; record accepted decisions as ADRs. — *`backend/docs/adr/` holds ADRs 0001–0010 for D1–D10, all marked **Proposed**: they record what was built and none is accepted until the owner says so.*
- [ ] Agree naming conventions, branch strategy, commit/PR conventions. — *Proposed in `CONTRIBUTING.md` (matches current practice); awaiting agreement.*

**Deliverable:** Signed-off architecture pack. **Exit:** No open decision that blocks BE-1.

### BE-1 — Foundation and tooling (M)

**Goal:** A running, observable, tested empty backend with the full Docker environment.
**Work**
- [x] Monorepo skeleton; `backend/` project with `pyproject.toml`, `ruff`, `mypy --strict`, `pytest`, pre-commit. — *Root README, `.gitignore`, `.pre-commit-config.yaml`, `infrastructure/docker/`. `apps/` and `packages/` are left for FE-1 (no empty folders, per §2). Ruff now also enforces bandit rules (incl. S608 string-built SQL).*
- [x] App factory, settings (`pydantic-settings`), JSON logging with request-ID middleware, access log. — *`create_app()` in `app/main.py`; `app/core/logging.py`; `app/middleware/request_context.py` (X-Request-ID, access log without query strings, last-resort 500 handler).*
- [x] Central exception handling → error envelope; response envelope helpers; pagination utility. — *`app/core/errors.py` (`AppError` family; `HTTPException` and validation errors converted; submitted values never echoed), `app/schemas/common.py`, `app/utils/pagination.py`.*
- [x] DB engine/session, declarative base, mixins (id, timestamps, content mixin), Alembic wired up. — *`app/db/mixins.py`: `UUIDPrimaryKeyMixin`, `ContentMixin` (VARCHAR + CHECK, defaults to private draft). Alembic `env.py` accepts an injected connection for tests.*
- [x] `/health` and `/health/ready`. — *Readiness returns 503 unless the DB is reachable and at the Alembic head; connection errors are logged, not returned.*
- [x] Docker Compose: db, pgadmin, migrate, backend; `.env.example`. — *Plus `seed` profile, dev override with hot reload, Postgres init scripts (extensions + `savexa_test` DB), multi-stage non-root Dockerfile. Ports bound to 127.0.0.1.*
- [x] CI pipeline: lint, type check, tests, `pip-audit`, OpenAPI export. — *`.github/workflows/backend-ci.yml`: tests run against a PostgreSQL service; also builds the image and checks it is non-root. Not yet run (no git remote).*

**BE-1 notes (2026-12-08)**

- Tests run on PostgreSQL when `TEST_DATABASE_URL` is set: migration round trip, model-vs-migration drift check, audit trigger and `citext` tests included. Without it they fall back to SQLite and skip the PostgreSQL-only tests.
- Upgraded PyJWT 2.9.0 → 2.15.1 and python-multipart 0.0.9 → 0.0.34 (known vulnerabilities found by the new `pip-audit` step).
- Upgraded FastAPI 0.115.0 → 0.165.2 (Starlette 0.38.6 → 1.10.0, Pydantic 2.9.2 → 2.14.4); `pip-audit` now reports no known vulnerabilities. Starlette is pinned explicitly so the audited set is reproducible. **Behaviour change found during the upgrade:** `app.routes` now holds opaque included-router wrappers, so the old route walk found zero admin routes and the startup protection guard would have passed while checking nothing. Route inspection now lives in `app/api/route_inspection.py` (using `fastapi.routing.iter_route_contexts`), and the guard fails closed if it finds no admin routes; tests cover rejection of unauthenticated routes, routes without a permission, and the empty case.
- Fixed `FRONTEND_BASE_URL` default (5173 → 5174): invitation and reset links belong to the admin app.
- `backend/docs/database-schema.md` was stale (predated migration 0004) and has been regenerated.
- Running the suite on PostgreSQL for the first time exposed two bugs SQLite had hidden, both fixed: (1) login/refresh returned 500 when the client address was not an IP (e.g. Unix socket, some proxies), because it was written unchecked into `inet` columns; it is now validated (`app/utils/net.py`); (2) `audit_logs.actor_id` was `ON DELETE SET NULL` in the model but not in the migration. The model now matches the migration, since the append-only trigger makes SET NULL impossible anyway.

**BE-1 verification (2026-12-08):** `docker compose up --build` green (db healthy → migrate applied 0001–0004 → backend healthy, running as uid 10001); `/health/ready` 200 with `database: ok, migrations: ok`; Swagger UI loads; seed profile runs; `alembic check` reports no drift; ruff and `mypy --strict` clean; **43 tests pass on PostgreSQL 16** (39 pass + 4 skipped on the SQLite fallback). Not yet verified: the CI workflow (the repository has no git remote, and git is not installed on the dev machine), and the "under 15 minutes from the README" exit check with a new contributor.

**Verify:** `docker compose up --build` is green; `/health/ready` returns 200; Swagger loads; `pytest` passes; a failing lint blocks CI.
**Exit:** New contributor can run everything from the README in under 15 minutes.
**Unblocks:** FE-1.

### BE-2 — Schema, migrations and seed (L)

**Goal:** The complete schema exists and is reproducible.
**Work**
- [x] SQLAlchemy models for every table in §3.3, with constraints, indexes, generated `tsvector` columns. — *39 tables; weighted generated `tsvector` + GIN on `projects` and `blog_posts`.*
- [x] Alembic migrations by domain (identity, taxonomy+media, content, inquiries, audit). Audit-immutability trigger. — *0001 identity, 0002 taxonomy+media, 0003 audit (with trigger), 0004 auth hardening, 0005 projects/case studies/services, 0006 products/updates/blog/people, 0007 inquiries.*
- [x] Seed script: roles, permissions, role-permission map, project categories, technologies from the real stack, default settings groups, first Super Admin from env. **No invented portfolio content.**
- [x] A separate, clearly named **dev-only demo seed** that creates obviously fake records (flagged `[DEMO]`) so the frontends can be developed; it refuses to run in production mode.
- [x] `docs/database-schema.md` generated from models. — *Located at `backend/docs/database-schema.md`; covers all 39 tables.*
- [x] Constraint tests on PostgreSQL: `tests/test_content_schema.py`, `tests/test_inquiry_schema.py` (each asserts the specific constraint that fired).

**Verify:** `alembic upgrade head` on empty DB; `downgrade base` then `upgrade head` round-trips; `alembic check` reports no drift; constraint tests (bad enums, date order, duplicate slugs, FK restrict) pass.
**Exit:** Schema reviewed against the ER diagram.

### BE-3 — Authentication, sessions and RBAC (L)

**Goal:** Secure admin access with backend-enforced permissions.
**Work**
- [x] Argon2id hashing; login, logout, refresh rotation with reuse detection; `/auth/me`.
- [x] Cookie issuing, CSRF double-submit, Origin allow-list; lockout and login rate limit.
- [x] Invitation and password-reset one-time tokens; `Mailer` interface with console and SMTP adapters.
- [x] `current_user` and `require(permission)` dependencies; startup check for unprotected admin routes.
- [x] User management endpoints (invite, list, detail, change role, disable, revoke sessions).
- [x] Audit service and hooks. — *Covers auth and user events; content/settings/media hooks come with their phases.*

*BE-3 exit met:* `test_permission_matrix_is_enforced_for_every_role_and_admin_route` derives every admin route and its required permission from the route table and checks anonymous (401), super admin, admin and editor against the seeded role grants. The auth suite runs on PostgreSQL in CI.

**Verify (pytest):** every role × representative admin endpoint matrix; expired and tampered tokens; refresh reuse revokes family; missing/incorrect CSRF → 403; lockout after repeated failures; disabled user cannot refresh; passwords never logged or returned.
**Exit:** Permission matrix test is generated from the route table and passes. **Unblocks:** FE-10.

### BE-4 — Media and storage (M)

**Goal:** Safe uploads and delivery.
**Work**
- [x] `StorageBackend` protocol, local implementation, factory by env. — *`STORAGE_BACKEND=local|memory`; S3 later.*
- [x] Upload service: size/type limits, magic-byte sniff, Pillow re-encode, variants, hash de-duplication, SVG sanitiser for logos.
- [x] Media endpoints (list, upload, patch, delete with in-use check); public serving route with cache headers; usage counting.
- [x] Private storage path for inquiry attachments. — *Namespace and isolation done and tested; the attachment upload itself is BE-7.*

**Verify:** polyglot and renamed-executable uploads rejected; oversized file → 413; EXIF removed; delete of in-use asset → 409; private keys unreachable anonymously.
**Exit:** Storage can be swapped by config in a test using an in-memory backend.

### BE-5 — Core content: technologies, services, projects, case studies (L)

**Goal:** The portfolio core, with the visibility rule enforced.
**Work**
- [x] Repositories and services for categories, technologies, services (+points, +reorder), projects (+points, technologies, media), case studies (+results, media, related projects).
- [x] Workflow engine (draft → review → published → archived) with role checks; `published_at` and `published_by` stamping; slug generation and uniqueness.
- [x] `public_scope()` helper; separate `Public*` and `Admin*` Pydantic schemas.
- [x] Public list endpoints: filter by category/status/technology, full-text `q`, sorting, pagination.
- [x] Preview-token mechanism. — *30-minute signed token; `GET /public/preview/{token}` returns the public shape, `no-store` + `noindex`.*
- [x] Case-study results verification rule (public API returns only verified, client-approved rows).

**Verify:** leak canary test across all states; independence test (completed+private, in_progress+public, etc. each behaves correctly); filter/sort/pagination edge cases; N+1 query check (query-count assertions on list endpoints).
**Exit (Contract Freeze 1):** OpenAPI for services/projects/case-studies/technologies frozen. **Unblocks:** FE-5, FE-6, FE-12.

### BE-6 — Products, updates, blog, testimonials, team (L)

**Goal:** The remaining publishable content.
**Work**
- [x] Products (+features, media, technologies, statuses); updates (+category, project/product link and disclosure guard); blog (+categories, tags, search, reading time, author); testimonials (approval required); team members.
- [x] `/public/ongoing`, RSS feed, `/public/seo/urls`.
- [x] Rich-text sanitiser applied to all `html` fields. — *Done in BE-5 (`app/core/html_sanitizer.py`) and applied to every BE-6 html field.*

**Verify:** a public update linked to a private project cannot be published (409) and, if the project later becomes private, disappears from public output; unapproved testimonial never public; RSS validates.
**Exit (Contract Freeze 2).** *Snapshotted in `backend/docs/openapi-contract-2.json` and enforced by `tests/test_openapi_contract.py`.* **Unblocks:** FE-7, FE-13.

### BE-7 — Inquiries and lead capture (M)

**Goal:** Real, safe lead capture and triage.
**Work**
- [x] `POST /public/inquiries` (multipart) with validation, honeypot, timing check, rate limit, duplicate detection, optional captcha adapter, attachment handling, reference code.
- [x] Admin inquiry list/detail/status/assign/notes/status-history; attachment download.
- [x] Optional notification email to the business address (via `Mailer`).
- [x] Retention/purge command (configurable, default off until policy agreed).

**Verify:** valid submission persisted; invalid payloads return field-level errors; flood from one IP → 429; bot-like submissions rejected without revealing why; status changes write history and audit rows; Editor receives 403.
**Exit (Contract Freeze 3).** *Snapshotted in `backend/docs/openapi-contract-3.json`, enforced by the same test.* **Unblocks:** FE-8, FE-14.

### BE-8 — Admin operations: dashboard, settings, audit (M)

**Goal:** Everything the admin dashboard needs to show and configure.
**Work**
- [x] Dashboard summary, time series, pipeline and recent-activity queries (single efficient queries, indexed).
- [x] Settings groups with Pydantic validation (company, contact, social, SEO defaults, footer, navigation, theme); public `/public/site` projection.
- [x] Audit log viewer endpoint with filters and CSV export.

**Verify:** numbers match a hand-computed fixture; invalid settings rejected; settings changes appear in `/public/site`; audit export is permission-gated.
**Unblocks:** FE-11, FE-14.

### BE-9 — Public API hardening and performance (M)

**Goal:** Fast, cache-friendly, abuse-resistant public surface.
**Work**
- [x] ETag and cache headers; conditional GET; gzip.
- [x] Rate limits on all public routes (generous reads, strict writes).
- [x] `EXPLAIN` review of every list/search query; add or adjust indexes; seed 1,000+ rows for load check.
- [x] Security headers middleware; production-mode startup validation (no default secrets, CORS set, docs disabled).
- [x] Publish-event hook: updates `content_version` and (if D1 = prerender) calls a configurable rebuild webhook.

**Verify:** public list p95 < 200 ms on 1,000 rows locally; conditional requests return 304; headers present on every response.
**Unblocks:** FE-9.

### BE-10 — Quality gate, security review and handover (M)

**Goal:** Prove it works end to end and document it.
**Work**
- [x] Coverage report (target ≥ 85% on services/repositories); mutation of critical auth paths by review rather than tooling.
- [x] Full security pass against §6; dependency audit; secret scan.
- [x] OpenAPI snapshot committed; breaking-change check wired to CI.
- [x] Complete `docs/architecture.md`, `database-schema.md`, `api-documentation.md`, `setup-guide.md`; backend README sections.
- [ ] Participate in cross-app E2E (see FE-15).
- [x] Final implementation report listing what was tested and how.

**Exit:** Backend portion of the Definition of Done is met.

---

## 10. Testing strategy

| Layer | Tooling | What it proves |
|---|---|---|
| Unit | pytest | Workflow transitions, slug rules, sanitiser, visibility predicate |
| Repository integration | pytest + real PostgreSQL (compose db, transaction-rollback fixtures) | Queries, constraints, full-text search, pagination |
| API | FastAPI `TestClient` | Status codes, envelopes, validation errors, auth cookies |
| Security | pytest | Role × route matrix (generated from route table), CSRF, lockout, token reuse, upload abuse, leak canary |
| Contract | OpenAPI snapshot + diff | No accidental breaking change; generated TS types stay in sync |
| Migration | pytest + alembic | Upgrade/downgrade round trip, no drift |
| Cross-app E2E | Playwright (in `e2e/`) | Contact form → DB; admin login; create/publish project and see it on the public site; inquiry triage |

Nothing is reported as working unless the relevant tests were run and passed.

---

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| SEO rendering decision made late | D1 is confirmed in BE-0; FE-4 builds on it |
| Accidentally exposing private data | Single public scope, separate public schemas, leak-canary tests, field-level disclosure flags |
| Cookie/CSRF complexity across two apps | Same-origin proxy approach (D7), explicit E2E tests of login/refresh/logout in both dev and prod-like profiles |
| In-process rate limiting does not scale past one instance | Documented upgrade to Redis; interface isolates it |
| Fabricated content creeping in via seed data | Production seed contains no portfolio rows; demo seed is flagged and blocked in production mode |
| Scope size | Contract-freeze checkpoints let the frontends proceed in parallel; each phase has an independent exit test |

---

## 12. Definition of done (backend)

- [x] All tables, constraints, indexes and migrations in place; round-trip verified.
- [x] Public and admin APIs implemented, documented in OpenAPI, and covered by tests.
- [x] Admin routes reject anonymous and under-privileged users, proven by the generated matrix test.
- [x] Public endpoints expose only published + public data, proven by the leak-canary test.
- [x] Inquiries stored in PostgreSQL with validation, rate limiting and spam protection.
- [x] Media uploads validated and stored through the storage abstraction.
- [x] Docker Compose brings up db, migrate, backend (and pgadmin) cleanly. — *pgAdmin verified 2026-12-13: with `PGADMIN_DEFAULT_EMAIL`/`_PASSWORD` set it answers on :5050; without them it restarts in a loop (pgAdmin requires a login), as the README says.*
- [x] Documentation complete; no TODO placeholders for core features. — *Docs are in `backend/docs/`; no `TODO`/`FIXME` in `app/` or `scripts/`.*
