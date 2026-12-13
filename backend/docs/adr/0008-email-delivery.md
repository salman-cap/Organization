# ADR 0008: Email delivery

**Plan reference:** D8
**Status:** Proposed (not yet accepted by the project owner)

## Decision

SMTP behind a `Mailer` interface; console mailer in development; links shown to the Super Admin if no transport exists.

## Why

No provider chosen.

## How it is built

`app/services/mailer.py`. Notification emails (new inquiry) never include the message body.

## State

Implemented. A provider still has to be chosen.
