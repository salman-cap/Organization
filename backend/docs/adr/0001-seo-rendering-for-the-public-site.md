# ADR 0001: SEO rendering for the public site

**Plan reference:** D1
**Status:** Proposed (not yet accepted by the project owner)

## Decision

Proposed: React Router v7 framework mode with server-side rendering in a small Node container; build-time prerender plus a rebuild hook is the fallback.

## Why

New projects and posts must appear without a rebuild.

## How it is built

The backend supports both. For SSR it only needs `/public/seo/urls` and the RSS feed. For prerender it provides `content_version` in `/public/site` and an optional `REBUILD_WEBHOOK_URL` called after public content changes. An SSR server calling the API from one address must be listed in `RATE_LIMIT_EXEMPT_IPS`.

## State

Not implemented on the frontend yet. This decision is still open.
