-- Runs once, when the pg_data volume is first initialised (as POSTGRES_USER, in POSTGRES_DB).
-- Migrations also create the extensions they need; this keeps a fresh database usable from
-- psql/pgAdmin before migrations run.
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
