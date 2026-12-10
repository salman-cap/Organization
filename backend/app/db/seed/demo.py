"""Development-only fake taxonomy records for frontend demos."""

from __future__ import annotations

from sqlalchemy import select

from app.core.config import settings
from app.db.seed.foundation import seed_foundation
from app.db.session import get_session_factory
from app.models import ProjectCategory, Technology


def main() -> None:
    if settings.environment.strip().lower() in {"prod", "production"}:
        raise SystemExit("Demo seed is disabled when ENVIRONMENT is production.")

    with get_session_factory().begin() as session:
        seed_foundation(session)
        if (
            session.scalar(
                select(ProjectCategory).where(ProjectCategory.slug == "demo-sample-project")
            )
            is None
        ):
            session.add(
                ProjectCategory(
                    name="[DEMO] Sample Project",
                    slug="demo-sample-project",
                    sort_order=999,
                )
            )
        if session.scalar(select(Technology).where(Technology.slug == "demo-sample-stack")) is None:
            session.add(
                Technology(
                    name="[DEMO] Sample Stack",
                    slug="demo-sample-stack",
                    technology_group="backend",
                    description="Fake development-only taxonomy; not a real Savexa project.",
                    sort_order=999,
                )
            )
    print("Development demo seed complete. Demo records are explicitly marked [DEMO].")


if __name__ == "__main__":
    main()
