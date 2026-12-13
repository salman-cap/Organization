# ADR 0004: Rich-text storage

**Plan reference:** D4
**Status:** Proposed (not yet accepted by the project owner)

## Decision

Sanitised HTML, cleaned on write.

## Why

WYSIWYG editing for non-technical editors.

## How it is built

Deviation from the plan: `app/core/html_sanitizer.py` is our own allow-list parser built on `html.parser`, not `nh3`. It rebuilds output from allowed tags only, so unknown markup cannot pass through. It has tests, but `nh3` (a maintained Rust-based library) would be a stronger choice if you accept one more dependency.

## State

Implemented with the deviation above; the choice between the two needs your decision.
