from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.seed import demo
from app.db.seed.foundation import PERMISSION_DATA, seed_foundation
from app.models import Permission, ProjectCategory, Role, SiteSetting


def test_foundation_seed_is_idempotent(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        seed_foundation(session)
        session.commit()
        seed_foundation(session)
        session.commit()

        assert session.scalar(select(func.count()).select_from(Role)) == 3
        assert session.scalar(select(func.count()).select_from(Permission)) == len(PERMISSION_DATA)
        assert session.scalar(select(func.count()).select_from(ProjectCategory)) == 4
        assert session.scalar(select(func.count()).select_from(SiteSetting)) == 7
        editor = session.scalar(select(Role).where(Role.key == "editor"))
        assert editor is not None
        assert {permission.key for permission in editor.permissions} >= {
            "project:read",
            "project:write",
            "project:submit",
        }
        assert "project:publish" not in {permission.key for permission in editor.permissions}


def test_taxonomy_constraints_are_enforced(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        session.add(ProjectCategory(name="One", slug="duplicate"))
        session.add(ProjectCategory(name="Two", slug="duplicate"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_demo_seed_refuses_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(demo.settings, "environment", "production")
    with pytest.raises(SystemExit, match="disabled"):
        demo.main()
