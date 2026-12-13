# ADR 0006: Rate-limit store

**Plan reference:** D6
**Status:** Proposed (not yet accepted by the project owner)

## Decision

In-process limiters plus database-backed counters; Redis is a documented upgrade.

## Why

No Redis in the stack.

## How it is built

Login and public-read limits are per process. Inquiry hourly limits are counted in the database, so they hold across workers. Running several API instances needs Redis (or sticky routing) for the per-process limiters.

## State

Implemented.
