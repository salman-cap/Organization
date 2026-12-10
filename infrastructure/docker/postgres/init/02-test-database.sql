-- Dedicated database for the pytest suite (TEST_DATABASE_URL). Tests migrate it, roll back
-- their writes, and the migration round-trip test downgrades it to empty — never point
-- TEST_DATABASE_URL at the development database.
CREATE DATABASE savexa_test;
\connect savexa_test
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
