# ADR 0007: Cookie scope

**Plan reference:** D7
**Status:** Proposed (not yet accepted by the project owner)

## Decision

Same-origin API paths through each frontend's proxy; host-only cookies.

## Why

Browsers do not isolate cookies by port.

## How it is built

Cookies: HttpOnly access and refresh, readable CSRF cookie, SameSite=Lax, Secure outside development. CSRF uses a double-submit token plus an Origin allow-list. The refresh cookie is limited to `/api/v1/auth`.

## State

Backend implemented. The proxy setup belongs to the frontend.
