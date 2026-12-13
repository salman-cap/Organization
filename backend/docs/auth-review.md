# Authentication review (BE-10)

A reading review of the critical authentication paths, in place of mutation testing (plan
BE-10). Scope: `app/core/security.py`, `app/api/deps.py`, `app/middleware/csrf.py`,
`app/api/v1/auth.py`, `app/services/auth_service.py`. Reviewed 2026-12-13; each point is backed
by a test unless noted.

## Sound

- **Passwords:** Argon2id; unknown, disabled and locked accounts run a dummy verification, so
  response time does not reveal which case it was; one generic 401 message.
- **Access tokens:** HS256 pinned on decode, `exp` checked, `token_type=access` required, and
  every request re-checks the user's active flag and that the session family is still live, so
  disabling a user or revoking sessions takes effect immediately.
- **Refresh tokens:** opaque, stored only as SHA-256, rotated on every use under a row lock;
  presenting a used or revoked token revokes the whole family and is audited.
- **One-time tokens (invite/reset):** hashed, single use, expiring (2 days / 1 hour), older
  tokens of the same purpose are voided, and accepting one revokes all sessions.
- **Cookies:** HttpOnly access and refresh cookies, SameSite=Lax, Secure outside development,
  refresh cookie scoped to `/api/v1/auth`.
- **CSRF:** with auth cookies present, unsafe requests need an allowed `Origin` and an
  `X-CSRF-Token` equal to the cookie, compared in constant time.
- **Password change:** requires the current password and revokes the other sessions.

## Found and fixed

1. **Forced password change was not enforced.** The seeded Super Admin and invited users carry
   `must_change_password`, but only the frontend would have acted on it. The permission guard now
   answers 403 `password_change_required` on every admin route until the password is changed.
   `/auth/me`, `/auth/change-password`, `/auth/logout` and `/auth/refresh` stay available.
2. **Failed logins were not audited.** Now recorded as `auth.login_failed` with a reason.

## Accepted risks and notes for the frontend

- **Lockout can be abused to lock a real user out.** Anyone can fail logins for a known address;
  the lock doubles per failure up to 24 hours. An admin password-reset link clears it. Per-IP
  login limiting reduces but does not remove this.
- **No grace window on refresh rotation.** Two tabs refreshing with the same token at once look
  like token reuse and end the session. The frontend must refresh through a single shared call.
- **Password-reset request timing:** the request does extra work (sending mail) for existing
  accounts. The response text is identical; the timing difference is small and unmeasured.
- **Rate limits are per process** (see ADR 0006) and depend on correct proxy headers.
- **HS256 with one shared secret:** rotating `JWT_SECRET_KEY` signs everyone out. There is no
  key-rotation scheme.
