"""Idempotent baseline seed command. Run after Alembic migrations."""

from __future__ import annotations

import logging

from app.db.seed.foundation import seed_foundation
from app.db.session import get_session_factory

logging.basicConfig(level=logging.INFO)


def main() -> None:
    with get_session_factory().begin() as session:
        seed_foundation(session)
    logging.info("Savexa baseline seed complete.")


if __name__ == "__main__":
    main()
