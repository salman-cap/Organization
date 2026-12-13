# Backend implementation report (BE-1 to BE-10)

## What was built

Authentication and RBAC, media storage, services, projects, case studies, products, updates,
blog, testimonials, team, public lead capture and triage, dashboard, website settings, audit log,
and public-API hardening. Endpoints: [api-documentation.md](api-documentation.md). Design:
[architecture.md](architecture.md).

## How it was tested

| Check | Result (2026-12-11, local) |
|---|---|
| `pytest` on PostgreSQL 16 | 333 passed |
| `pytest` on SQLite | 253 passed, 80 PostgreSQL-only skipped |
| Coverage (line and branch) | 93.7% overall; every module under `app/services` and `app/repositories` at 88% or more (CI enforces 85%) |
| `ruff check .`, `mypy` (strict) | clean |
| `pip-audit` (runtime and dev) | no known vulnerabilities |
| Load check, 1,200 rows per content type | paginated lists p95 about 20–110 ms; see caveat below |
| Docker image | built and smoke-tested locally |

The suite covers the role × route permission matrix, CSRF, lockout, refresh-token reuse, upload
abuse, the public leak canary, migration round trip and drift, and constraint tests.

## Security review against plan §6

| Area | Finding |
|---|---|
| Headers, CORS | In place; wildcard and non-https origins are refused in production |
| Input | **Fixed in BE-10:** no overall request body limit (now 1 MB outside upload routes) |
| SQL injection | ORM queries; ruff `S608` enabled |
| Stored XSS | Allow-list sanitiser (our own parser, not `nh3` as planned). **Fixed:** `/\host`-style links were accepted by it and by settings links |
| Uploads | Magic-byte sniffing, re-encoding, SVG sanitiser, private attachments. No antivirus |
| Abuse | Honeypot, timing, rate limits, duplicate and spam checks |
| Secrets | Environment only. Pattern search of git history, and a search for the local `.env` password and JWT key, found nothing. No dedicated scanning tool was used |
| Audit | **Fixed:** failed logins were not recorded (`auth.login_failed`) |
| Privacy | Inquiry IPs are hashed. Audit log and refresh tokens keep raw IPs. Retention policy undecided |
| Dependencies | `pytest` upgraded for a known vulnerability; Dependabot configured |

## Not done or not verified

- **CI has not been observed.** `mypy` as CI runs it was failing from BE-7 until BE-10; check the
  Actions tab after the next push.
- **Cross-app end-to-end tests (FE-15):** the frontend apps do not exist yet.
- **Contract checks are shallow:** most operations declare no response model (161 of 181 when
  measured), so neither snapshot detects changed response fields. Add response models before the
  frontends generate types from the OpenAPI document.
- `/public/ongoing` exceeds 200 ms p95 when about 1,000 items qualify; `/public/services` and
  `/public/seo/urls` are close to the limit. All three are unpaginated.
- No captcha provider or attachment virus scanner is wired in.
- Pre-commit hooks are not installed on the dev machine (blocked by Windows Application Control).
- Decisions D1–D10 are not recorded, and there are no ADRs.
- Permission naming differs from the frontend plan (`blog_post:*` here, `blog:*` there).
