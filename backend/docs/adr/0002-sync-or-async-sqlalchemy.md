# ADR 0002: Sync or async SQLAlchemy

**Plan reference:** D2
**Status:** Proposed (not yet accepted by the project owner)

## Decision

Sync SQLAlchemy 2.0 with psycopg 3 and `def` endpoints.

## Why

Traffic is modest; sync is simpler to test and debug.

## How it is built

All services and routes are synchronous. FastAPI runs them in a thread pool.

## State

Implemented.
