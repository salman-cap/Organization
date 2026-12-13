# Contributing

**Status: proposed, matching current practice. Plan item BE-0 asks the owner to agree these.**

## Branches and commits

- `main` is always releasable. Work happens on short-lived branches (`feature/<topic>`,
  `fix/<topic>`) and merges through a pull request that passes CI.
- Commit messages: a short imperative summary (for example "Complete BE-8 dashboard, settings and
  audit log"), a blank line, then a few lines saying what changed and why.
- Every pull request describes what changed, how it was tested and what is left undone.

## Naming

- Python: PEP 8, `snake_case` modules and functions, `PascalCase` classes.
- API paths: lowercase, hyphenated, plural resources (`/admin/case-studies`).
- Permissions: `resource:action` with actions `read`, `write`, `submit`, `publish`,
  `edit_published`, `delete`.
- Database: plural `snake_case` tables; named constraints (`ck_<table>_<rule>`).
- Audit actions: `<entity>.<verb>` (`project.publish`).

## Before you push

From `backend/`: `ruff check .`, `mypy`, `pytest` (with `TEST_DATABASE_URL` set, see the
README). If you change the API, run `python -m scripts.export_openapi --snapshot`, add
`--contract` only for a deliberate contract change, and regenerate the API reference.
