# ADR 0003: Password hashing

**Plan reference:** D3
**Status:** Proposed (not yet accepted by the project owner)

## Decision

`argon2-cffi`, Argon2id (time 3, memory 64 MiB, parallelism 4).

## Why

Passlib is lightly maintained.

## How it is built

`app/core/security.py`. Unknown and disabled accounts still run a dummy verification to equalise timing.

## State

Implemented.
