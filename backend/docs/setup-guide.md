# Setup and operations

Local setup (Docker and direct) is in the [root README](../../README.md) and the
[backend README](../README.md). All settings are listed in [`.env.example`](../../.env.example).

## Production checklist

1. Set `ENVIRONMENT=production`. The app then refuses to start unless:
   - `JWT_SECRET_KEY` is random and at least 32 characters;
   - `DATABASE_URL` does not use the default password;
   - `ALLOWED_ORIGINS`, `FRONTEND_BASE_URL` and `PUBLIC_SITE_URL` are https.
2. Terminate TLS in a reverse proxy and set uvicorn `--forwarded-allow-ips` to its address.
   Without this every visitor shares one rate-limit bucket.
3. If a server-side renderer calls the public API, add its address to `RATE_LIMIT_EXEMPT_IPS`.
4. Configure SMTP; without it, invitation and reset links are only shown to a Super Admin.
5. Run `alembic upgrade head`, then `python -m app.db.seed.base`. Re-run the seed after upgrades
   that add permissions (it never overwrites edits).
6. Persist both media volumes and back them up together with the database.
7. Agree an inquiry retention period, set `INQUIRY_RETENTION_DAYS`, and schedule
   `python -m scripts.purge_inquiries --execute`. It is a dry run without `--execute`.

## Maintenance commands

| Command | Purpose |
|---|---|
| `python -m scripts.export_openapi --snapshot` | Refresh `docs/openapi.json` after an API change |
| `python -m scripts.export_openapi --contract` | Deliberately change the frozen contract |
| `python -m scripts.generate_api_docs` | Refresh the API reference |
| `python -m scripts.generate_schema_docs` | Refresh the schema reference |
| `python -m scripts.load_check` | Time public lists against a throwaway `*_load` database |

## Troubleshooting

- A test run that appears frozen on a laptop is usually the machine entering standby.
- `/health/ready` returns 503 when the database is unreachable or migrations are behind.
