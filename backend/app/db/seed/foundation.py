"""Idempotent baseline data for Savexa backend environments."""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import Permission, ProjectCategory, Role, SiteSetting, Technology, User

ModelType = TypeVar("ModelType", bound=DeclarativeBase)

ROLE_DATA = {
    "super_admin": ("Super Admin", "Full access to all backend capabilities."),
    "admin": ("Admin", "Content, media, inquiry and settings administration."),
    "editor": ("Editor", "Draft content and media management."),
}

PERMISSION_DATA = {
    "dashboard:read": "View the admin dashboard.",
    "project:read": "Read project records.",
    "project:write": "Create and update project drafts.",
    "project:submit": "Submit project drafts for review.",
    "project:publish": "Publish, unpublish and archive projects.",
    "project:edit_published": "Edit published projects.",
    "project:delete": "Delete projects.",
    "case_study:read": "Read case studies.",
    "case_study:write": "Create and update case study drafts.",
    "case_study:submit": "Submit case studies for review.",
    "case_study:publish": "Publish case studies.",
    "case_study:edit_published": "Edit published case studies.",
    "case_study:delete": "Delete case studies.",
    "product:read": "Read product records.",
    "product:write": "Create and update product drafts.",
    "product:submit": "Submit product drafts for review.",
    "product:publish": "Publish products.",
    "product:edit_published": "Edit published products.",
    "product:delete": "Delete products.",
    "service:read": "Read service records.",
    "service:write": "Create and update service drafts.",
    "service:submit": "Submit service drafts for review.",
    "service:publish": "Publish services.",
    "service:edit_published": "Edit published services.",
    "service:delete": "Delete services.",
    "blog_post:read": "Read blog posts.",
    "blog_post:write": "Create and update blog drafts.",
    "blog_post:submit": "Submit blog posts for review.",
    "blog_post:publish": "Publish blog posts.",
    "blog_post:edit_published": "Edit published blog posts.",
    "blog_post:delete": "Delete blog posts.",
    "case_study:verify": "Mark case study results as verified.",
    "update:read": "Read updates.",
    "update:write": "Create and update update drafts.",
    "update:submit": "Submit updates for review.",
    "update:publish": "Publish updates.",
    "update:edit_published": "Edit published updates.",
    "update:delete": "Delete updates.",
    "testimonial:read": "Read testimonials.",
    "testimonial:write": "Create and update testimonials.",
    "testimonial:submit": "Submit testimonials for review.",
    "testimonial:edit_published": "Edit published testimonials.",
    "testimonial:approve": "Approve testimonials (requires recorded client consent).",
    "testimonial:publish": "Publish testimonials.",
    "testimonial:delete": "Delete testimonials.",
    "team:read": "Read team members.",
    "team:write": "Create and update team members.",
    "team:delete": "Delete team members.",
    "technology:read": "Read technologies.",
    "technology:write": "Create and update technologies.",
    "technology:delete": "Delete technologies.",
    "taxonomy:read": "Read categories and tags.",
    "taxonomy:write": "Create and update categories and tags.",
    "taxonomy:delete": "Delete categories and tags.",
    "media:read": "Read media assets.",
    "media:write": "Upload and update media assets.",
    "media:delete": "Delete media assets.",
    "inquiry:read": "Read inquiries.",
    "inquiry:write": "Update inquiries and add notes.",
    "inquiry:assign": "Assign inquiries to users.",
    "settings:read": "Read website settings.",
    "settings:write": "Update website settings.",
    "audit:read": "Read the audit log.",
    "user:read": "Read users and roles.",
    "user:write": "Manage users and role assignments.",
    "role:read": "Read roles and permissions.",
    "role:write": "Manage roles and permissions.",
}

EDITOR_PERMISSIONS = {
    "dashboard:read",
    "project:read",
    "project:write",
    "project:submit",
    "case_study:read",
    "case_study:write",
    "case_study:submit",
    "product:read",
    "product:write",
    "product:submit",
    "service:read",
    "service:write",
    "service:submit",
    "blog_post:read",
    "blog_post:write",
    "blog_post:submit",
    "update:read",
    "update:write",
    "update:submit",
    "testimonial:read",
    "testimonial:write",
    "testimonial:submit",
    "team:read",
    "technology:read",
    "technology:write",
    "taxonomy:read",
    "taxonomy:write",
    "media:read",
    "media:write",
}
ADMIN_ONLY_PERMISSIONS = {"user:read", "user:write", "role:read", "role:write"}
DEFAULT_SETTINGS: dict[str, dict[str, object]] = {
    "company": {"name": "Savexa"},
    "contact": {},
    "social": {"links": []},
    "seo_defaults": {},
    "footer": {},
    "navigation": {"items": []},
    "theme": {},
    "content_version": {"version": "0"},
}
CATEGORY_DATA = (
    ("Web Applications", "web-applications"),
    ("Cloud & Infrastructure", "cloud-infrastructure"),
    ("Data & AI", "data-ai"),
    ("APIs & Integrations", "apis-integrations"),
)
TECHNOLOGY_DATA = (
    ("React", "react", "frontend"),
    ("TypeScript", "typescript", "frontend"),
    ("Tailwind CSS", "tailwind-css", "frontend"),
    ("Python", "python", "backend"),
    ("FastAPI", "fastapi", "backend"),
    ("PostgreSQL", "postgresql", "database"),
    ("Docker", "docker", "devops"),
)


def _get_or_create_by_key(
    session: Session,
    model: type[ModelType],
    key: str,
    values: dict[str, Any],
) -> ModelType:
    instance = session.scalar(select(model).where(getattr(model, key) == values[key]))
    if instance is None:
        instance = model(**values)
        session.add(instance)
        session.flush()
    return instance


def _seed_first_super_admin(session: Session) -> None:
    email = os.getenv("SAVEXA_SUPERADMIN_EMAIL", "").strip().lower()
    password = os.getenv("SAVEXA_SUPERADMIN_PASSWORD", "")
    full_name = os.getenv("SAVEXA_SUPERADMIN_NAME", "Savexa Super Admin").strip()
    if not email and not password:
        if settings.environment.strip().lower() in {"prod", "production"}:
            raise ValueError("Production seeding requires a configured super admin account.")
        return
    if not email or not password:
        raise ValueError(
            "Set both SAVEXA_SUPERADMIN_EMAIL and SAVEXA_SUPERADMIN_PASSWORD "
            "to bootstrap the admin."
        )
    if len(password) < 12:
        raise ValueError("SAVEXA_SUPERADMIN_PASSWORD must be at least 12 characters.")

    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            must_change_password=True,
        )
        role = session.scalar(select(Role).where(Role.key == "super_admin"))
        if role is None:
            raise RuntimeError("The super_admin role must be seeded before the admin account.")
        user.roles.append(role)
        session.add(user)


def seed_foundation(session: Session) -> None:
    """Insert roles, permissions, taxonomy and settings without overwriting edits."""
    roles = {
        key: _get_or_create_by_key(
            session,
            Role,
            "key",
            {"key": key, "name": name, "description": description},
        )
        for key, (name, description) in ROLE_DATA.items()
    }
    permissions = {
        key: _get_or_create_by_key(
            session,
            Permission,
            "key",
            {"key": key, "description": description},
        )
        for key, description in PERMISSION_DATA.items()
    }

    all_permission_keys = set(permissions)
    role_permissions: dict[str, Iterable[str]] = {
        "super_admin": all_permission_keys,
        "admin": all_permission_keys - ADMIN_ONLY_PERMISSIONS,
        "editor": EDITOR_PERMISSIONS,
    }
    for role_key, permission_keys in role_permissions.items():
        current = {permission.key for permission in roles[role_key].permissions}
        roles[role_key].permissions.extend(
            permissions[key] for key in sorted(set(permission_keys) - current)
        )

    for order, (name, slug) in enumerate(CATEGORY_DATA):
        _get_or_create_by_key(
            session,
            ProjectCategory,
            "name",
            {"name": name, "slug": slug, "sort_order": order},
        )
    for order, (name, slug, group) in enumerate(TECHNOLOGY_DATA):
        _get_or_create_by_key(
            session,
            Technology,
            "name",
            {
                "name": name,
                "slug": slug,
                "technology_group": group,
                "sort_order": order,
            },
        )
    for key, value in DEFAULT_SETTINGS.items():
        if session.get(SiteSetting, key) is None:
            session.add(SiteSetting(key=key, value=value))

    _seed_first_super_admin(session)
