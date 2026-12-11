"""Seed a throwaway database with bulk content, then time and EXPLAIN the public list queries
(plan BE-9: p95 < 200 ms on 1,000 rows).

DATABASE_URL=postgresql+psycopg://.../savexa_load python -m scripts.load_check [--rows 1000]

Refuses to run unless the database name ends in ``_load``. Run migrations first
(``alembic upgrade head``).
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.db.seed.foundation import seed_foundation
from app.db.session import get_session_factory
from app.main import app
from app.models import (
    BlogPost,
    CaseStudy,
    Product,
    Project,
    ProjectCategory,
    Service,
    Technology,
    Update,
    User,
)

URLS = (
    "/projects",
    "/projects?page=20",
    "/projects?q=portal",
    "/projects?technology=python&sort=-published_at",
    "/project-categories",
    "/case-studies",
    "/services",
    "/products",
    "/products?q=portal",
    "/updates",
    "/blog/posts",
    "/blog/posts?q=portal",
    "/ongoing",
    "/technologies",
    "/seo/urls",
    "/blog/feed.xml",
)
WORDS = "portal invoicing analytics mobile cloud booking inventory reporting workflow".split()


def phrase(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(n))


def seed(rows: int) -> None:
    rng = random.Random(1)  # noqa: S311 - repeatable fixture data, not security
    with get_session_factory()() as session:
        seed_foundation(session)
        session.commit()
        if session.scalar(select(func.count()).select_from(Project)):
            return
        author = User(email="load@example.com", full_name="Load", password_hash="x")  # noqa: S106 - not a usable hash
        session.add(author)
        session.flush()
        categories = session.scalars(select(ProjectCategory)).all()
        technologies = session.scalars(select(Technology)).all()
        now = datetime.now(UTC)

        def published(i: int) -> dict[str, Any]:
            return {
                "slug": f"item-{i}",
                "publication_state": "published" if i % 5 else "draft",
                "visibility": "public" if i % 7 else "private",
                "published_at": now - timedelta(hours=i),
            }

        for i in range(rows):
            project = Project(
                name=f"{phrase(rng, 3)} {i}",
                short_description=phrase(rng, 12),
                description=phrase(rng, 120),
                category_id=rng.choice(categories).id,
                lifecycle_status=rng.choice(("completed", "in_progress", "planned")),
                technologies=rng.sample(list(technologies), 3),
                **published(i),
            )
            session.add(project)
            session.add(
                CaseStudy(
                    title=f"{phrase(rng, 3)} {i}",
                    summary=phrase(rng, 15),
                    project=project,
                    **published(i),
                )
            )
            session.add(Product(name=f"{phrase(rng, 2)} {i}", status="beta", **published(i)))
            session.add(Service(name=f"{phrase(rng, 2)} {i}", summary="s", **published(i)))
            session.add(
                Update(
                    title=f"{phrase(rng, 4)} {i}", category="project_update", **published(i)
                )
            )
            session.add(
                BlogPost(
                    title=f"{phrase(rng, 4)} {i}",
                    body=phrase(rng, 200),
                    excerpt=phrase(rng, 15),
                    author_id=author.id,
                    **published(i),
                )
            )
        session.commit()
        session.execute(text("ANALYZE"))
        session.commit()


def measure(runs: int) -> bool:
    settings.public_read_limit_per_minute = 0
    engine = get_session_factory().kw["bind"]
    statements: list[tuple[str, Any]] = []

    def capture(conn: Any, cursor: Any, sql: str, params: Any, context: Any, many: bool) -> None:
        if sql.lstrip().upper().startswith("SELECT"):
            statements.append((sql, params))

    ok = True
    with TestClient(app) as client:
        for url in URLS:
            statements.clear()
            event.listen(engine, "before_cursor_execute", capture)
            response = client.get(f"/api/v1/public{url}")
            event.remove(engine, "before_cursor_execute", capture)
            response.raise_for_status()
            timings = []
            for _ in range(runs):
                started = time.perf_counter()
                client.get(f"/api/v1/public{url}")
                timings.append((time.perf_counter() - started) * 1000)
            p95 = statistics.quantiles(timings, n=20)[-1]
            ok = ok and p95 < 200
            seq: set[str] = set()
            slowest = 0.0
            with engine.connect() as connection:
                for sql, params in statements:
                    plan = [
                        row[0]
                        for row in connection.exec_driver_sql(f"EXPLAIN ANALYZE {sql}", params)
                    ]
                    seq.update(
                        line.split("Seq Scan on ")[1].split()[0]
                        for line in plan
                        if "Seq Scan on " in line
                    )
                    slowest = max(slowest, float(plan[-1].split(":")[1].split()[0]))
            print(
                f"{url:50} p95 {p95:7.1f} ms  size {len(response.content):>8}  "
                f"queries {len(statements):2}  slowest sql {slowest:6.1f} ms  "
                f"seq: {', '.join(sorted(seq)) or '-'}"
            )
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Public API load check")
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--runs", type=int, default=40)
    args = parser.parse_args(argv)
    if not (make_url(settings.database_url).database or "").endswith("_load"):
        parser.error("DATABASE_URL must point at a database whose name ends in _load")
    seed(args.rows)
    return 0 if measure(args.runs) else 1


if __name__ == "__main__":
    sys.exit(main())
