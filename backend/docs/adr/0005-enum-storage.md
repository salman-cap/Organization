# ADR 0005: Enum storage

**Plan reference:** D5
**Status:** Proposed (not yet accepted by the project owner)

## Decision

`VARCHAR` plus a `CHECK` constraint.

## Why

Native PostgreSQL enums are painful to migrate.

## How it is built

Every status/kind column has a named check constraint, covered by constraint tests.

## State

Implemented.
