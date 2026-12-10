# Savexa

A FastAPI + PostgreSQL backend that serves two React apps: the public website and the
admin application. The architecture and phase plan live in [`plan/`](plan/).

| Path | Contents |
|---|---|
| [`backend/`](backend/) | FastAPI service, Alembic migrations, tests ([backend README](backend/README.md)) |
| [`infrastructure/docker/`](infrastructure/docker/) | PostgreSQL init scripts, pgAdmin server registration |
| [`plan/`](plan/) | Backend and frontend plans, UI screens |

The frontend apps (`apps/web`, `apps/admin`) are added in phase FE-1.

## Quick start (Docker)

Requirements: Docker Desktop (or Docker Engine with Compose v2.24+).

```bash
cp .env.example .env
# Edit .env and set POSTGRES_PASSWORD and JWT_SECRET_KEY (each a long random value).
# To create the first Super Admin, also set SAVEXA_SUPERADMIN_EMAIL / _PASSWORD.

docker compose up --build                       # db → migrate → backend
docker compose --profile seed run --rm seed     # roles, permissions, taxonomy, first admin
```

| URL | What |
|---|---|
| http://localhost:8000/health | Liveness |
| http://localhost:8000/health/ready | Readiness: database reachable and migrations at head |
| http://localhost:8000/docs | Swagger UI (development only) |
| http://localhost:8000/api/v1/openapi.json | OpenAPI document |

Optional pgAdmin (set `PGADMIN_DEFAULT_EMAIL` / `_PASSWORD` in `.env` first):

```bash
docker compose --profile tools up -d pgadmin    # http://localhost:5050
```

The backend source is mounted into the container and reloads automatically on change
(`docker-compose.override.yml`). All ports are bound to `127.0.0.1`.

### Useful commands

```bash
docker compose logs -f backend                  # structured logs, one line per request
docker compose run --rm migrate                 # apply new migrations
docker compose down                             # stop (data is kept in the pg_data volume)
docker compose down -v                          # stop AND delete all database data
```

## Running tests

Tests use the dedicated `savexa_test` database that the `db` container creates on first
start:

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows; use .venv/bin/activate elsewhere
pip install -r requirements-dev.txt
# PowerShell:  $env:TEST_DATABASE_URL = "postgresql+psycopg://savexa:<POSTGRES_PASSWORD>@localhost:5432/savexa_test"
export TEST_DATABASE_URL="postgresql+psycopg://savexa:<POSTGRES_PASSWORD>@localhost:5432/savexa_test"
pytest
```

Without `TEST_DATABASE_URL` the suite falls back to in-memory SQLite and skips the
PostgreSQL-only tests (migrations, triggers, `citext`). CI always runs against PostgreSQL.

## Quality checks

The same checks run locally (pre-commit) and in CI (`.github/workflows/backend-ci.yml`):

```bash
cd backend
ruff check .                 # lint, including security rules
mypy                         # strict type checking
pytest                       # tests
pip-audit -r requirements.txt
```

To run them on every commit: `pre-commit install` (from the repository root, requires git).
