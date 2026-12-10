"""Cross-resource public reads: ongoing work, sitemap data, and the blog RSS feed."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # noqa: S405  # we only build XML here, never parse input
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import BlogPost, CaseStudy, Milestone, Product, Project, Service, Update
from app.repositories.public_scope import public_scope
from app.services.content_common import MediaLookup
from app.services.update_service import _public_conditions as update_public_conditions
from app.storage import StorageBackend

ONGOING_PRODUCT_STATUSES = ("in_development", "beta")
RSS_LIMIT = 20

# resource label, model, public path prefix, extra public conditions
SITEMAP_SOURCES: list[tuple[str, Any, str]] = [
    ("services", Service, "/services"),
    ("projects", Project, "/projects"),
    ("case-studies", CaseStudy, "/case-studies"),
    ("products", Product, "/products"),
    ("updates", Update, "/updates"),
    ("blog", BlogPost, "/insights"),
]


def ongoing(session: Session, storage: StorageBackend) -> dict[str, Any]:
    projects = list(
        session.scalars(
            select(Project)
            .where(public_scope(Project), Project.lifecycle_status == "in_progress")
            .order_by(Project.published_at.desc(), Project.id)
        ).all()
    )
    products = list(
        session.scalars(
            select(Product)
            .where(public_scope(Product), Product.status.in_(ONGOING_PRODUCT_STATUSES))
            .order_by(Product.published_at.desc(), Product.id)
        ).all()
    )
    milestones = session.scalars(
        select(Milestone)
        .where(
            Milestone.is_public.is_(True),
            Milestone.project_id.in_([p.id for p in projects])
            | Milestone.product_id.in_([p.id for p in products]),
        )
        .order_by(Milestone.sort_order)
    ).all()
    by_project: dict[Any, list[dict[str, str]]] = {}
    by_product: dict[Any, list[dict[str, str]]] = {}
    for m in milestones:
        target = by_project if m.project_id else by_product
        target.setdefault(m.project_id or m.product_id, []).append(
            {"title": m.title, "state": m.state}
        )
    media = MediaLookup(
        session,
        storage,
        {p.thumbnail_media_id for p in projects} | {p.logo_media_id for p in products},
    )
    return {
        "projects": [
            {
                "slug": p.slug,
                "name": p.name,
                "summary": p.short_description,
                "image": media.out(p.thumbnail_media_id),
                "status": p.lifecycle_status,
                "milestones": by_project.get(p.id, []),
            }
            for p in projects
        ],
        "products": [
            {
                "slug": p.slug,
                "name": p.name,
                "summary": p.tagline,
                "image": media.out(p.logo_media_id),
                "status": p.status,
                "milestones": by_product.get(p.id, []),
            }
            for p in products
        ],
    }


def seo_urls(session: Session) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for resource, model, prefix in SITEMAP_SOURCES:
        conditions = update_public_conditions() if model is Update else [public_scope(model)]
        for slug, updated_at in session.execute(
            select(model.slug, model.updated_at).where(*conditions).order_by(model.slug)
        ):
            rows.append(
                {
                    "resource": resource,
                    "slug": slug,
                    "path": f"{prefix}/{slug}",
                    "lastmod": updated_at,
                }
            )
    return rows


def blog_feed_xml(session: Session) -> bytes:
    posts = session.scalars(
        select(BlogPost)
        .where(public_scope(BlogPost))
        .order_by(BlogPost.published_at.desc(), BlogPost.id)
        .limit(RSS_LIMIT)
    ).all()
    base = settings.public_site_url.rstrip("/")
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "Savexa Insights"
    ET.SubElement(channel, "link").text = f"{base}/insights"
    ET.SubElement(channel, "description").text = "Articles from the Savexa team."
    ET.SubElement(channel, "language").text = "en"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(UTC))
    for post in posts:
        link = f"{base}/insights/{post.slug}"
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = post.title
        ET.SubElement(item, "link").text = link
        ET.SubElement(item, "guid", isPermaLink="true").text = link
        if post.published_at:
            ET.SubElement(item, "pubDate").text = format_datetime(post.published_at)
        if post.excerpt:
            ET.SubElement(item, "description").text = post.excerpt
    document: bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    return document
