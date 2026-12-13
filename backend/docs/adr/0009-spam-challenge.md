# ADR 0009: Spam challenge

**Plan reference:** D9
**Status:** Proposed (not yet accepted by the project owner)

## Decision

A `CaptchaVerifier` interface with Cloudflare Turnstile and hCaptcha adapters, off by default.

## Why

Provider independence. Honeypot, timing check and rate limits are always on.

## How it is built

`CAPTCHA_PROVIDER=none|turnstile|hcaptcha`. `/public/site` exposes the provider and site key only when configured. Failures reject with the same generic message as other bot signals.

## State

Implemented; the adapters are tested with a faked network, not against the live services.
