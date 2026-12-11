"""Publish-event hook (plan BE-9).

Whenever a committed transaction changes something the public site can show, a new
``content_version`` is stored in the same transaction and, if configured, a rebuild webhook is
called afterwards. Hooking the ORM session means no service can forget to announce a change.

It errs on the side of announcing too much (e.g. editing a draft's child rows): a spare rebuild
is harmless, a stale public page is not.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from typing import Any

from sqlalchemy import event, inspect
from sqlalchemy.orm import ORMExecuteState, Session

from app.core.config import settings
from app.models import (
    AuditLog,
    Inquiry,
    InquiryAttachment,
    InquiryNote,
    InquiryStatusHistory,
    MediaAsset,
    OneTimeToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    SiteSetting,
    User,
    UserRole,
)

logger = logging.getLogger(__name__)

KEY = "content_version"
_FLAG = "content_changed"
_PRIVATE_MODELS = (
    AuditLog,
    Inquiry,
    InquiryAttachment,
    InquiryNote,
    InquiryStatusHistory,
    OneTimeToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserRole,
)


def _is_public_change(session: Session, obj: Any, *, new: bool) -> bool:
    if isinstance(obj, _PRIVATE_MODELS):
        return False
    if isinstance(obj, SiteSetting):
        return obj.key != KEY
    if isinstance(obj, MediaAsset) and new:
        return False  # an upload is invisible until something references it
    state = inspect(obj)
    if "publication_state" in state.mapper.attrs:
        history = state.attrs.publication_state.history
        # Drafts that were never public do not affect the public site.
        return "published" in (obj.publication_state, *history.deleted)
    return True


def _before_flush(session: Session, context: Any, instances: Any) -> None:
    changed = (
        any(_is_public_change(session, o, new=True) for o in session.new)
        or any(_is_public_change(session, o, new=False) for o in session.deleted)
        or any(
            session.is_modified(o) and _is_public_change(session, o, new=False)
            for o in session.dirty
        )
    )
    if changed:
        session.info[_FLAG] = True


def _on_bulk_statement(state: ORMExecuteState) -> None:
    """Bulk UPDATE/DELETE bypasses the flush events above."""
    if not (state.is_update or state.is_delete) or state.bind_mapper is None:
        return
    if state.bind_mapper.class_ not in (*_PRIVATE_MODELS, SiteSetting):
        state.session.info[_FLAG] = True


def _before_commit(session: Session) -> None:
    session.flush()
    if not session.info.get(_FLAG):
        return
    version = str(time.time_ns())
    row = session.get(SiteSetting, KEY)
    if row is None:
        session.add(SiteSetting(key=KEY, value={"version": version}))
    else:
        row.value = {"version": version}
    session.info[KEY] = version


def _after_commit(session: Session) -> None:
    session.info.pop(_FLAG, None)
    version = session.info.pop(KEY, None)
    if version:
        notify(version)


def _after_rollback(session: Session) -> None:
    session.info.pop(_FLAG, None)
    session.info.pop(KEY, None)


def _post(url: str, version: str, token: str | None) -> None:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps({KEY: version}).encode()
    try:
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
        urllib.request.urlopen(request, timeout=5).close()  # noqa: S310 - scheme checked in config
    except Exception:  # noqa: BLE001 - a rebuild service outage must not affect publishing
        logger.warning("Rebuild webhook failed for content version %s", version, exc_info=True)


def notify(version: str) -> None:
    """Call the rebuild webhook in the background, if one is configured."""
    if not settings.rebuild_webhook_url:
        return
    token = settings.rebuild_webhook_token
    threading.Thread(
        target=_post,
        args=(
            settings.rebuild_webhook_url,
            version,
            token.get_secret_value() if token else None,
        ),
        daemon=True,
    ).start()


def current_version(session: Session) -> str:
    row = session.get(SiteSetting, KEY)
    return str(row.value.get("version", "0")) if row else "0"


def register() -> None:
    """Attach the hooks once to every ORM session."""
    if event.contains(Session, "before_commit", _before_commit):
        return
    event.listen(Session, "before_flush", _before_flush)
    event.listen(Session, "do_orm_execute", _on_bulk_statement)
    event.listen(Session, "before_commit", _before_commit)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_rollback", _after_rollback)
