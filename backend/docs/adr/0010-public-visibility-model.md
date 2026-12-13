# ADR 0010: Public visibility model

**Plan reference:** D10
**Status:** Proposed (not yet accepted by the project owner)

## Decision

Three independent fields: `lifecycle_status`, `publication_state`, `visibility`.

## Why

Status and publication are independent; privacy is a kill switch.

## How it is built

`public_scope()` is the only place that decides public exposure, and a leak-canary test exercises every public endpoint.

## State

Implemented.
