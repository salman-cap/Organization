from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import current_user, get_db
from app.api.route_inspection import admin_routes, verify_admin_routes_are_protected
from app.core.config import settings
from app.core.rate_limit import reset_login_rate_limits
from app.core.security import hash_password
from app.db.seed.foundation import seed_foundation
from app.main import app
from app.models import Role, User


@pytest.fixture
def client(
    monkeypatch: pytest.MonkeyPatch,
    session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    test_sessions = session_factory

    with test_sessions() as session:
        seed_foundation(session)
        super_admin = session.query(Role).filter_by(key="super_admin").one()
        editor_role = session.query(Role).filter_by(key="editor").one()
        session.add_all(
            [
                User(
                    email="admin@savexa.com",
                    full_name="Test Super Admin",
                    password_hash=hash_password("TestPass123!"),
                    is_active=True,
                    roles=[super_admin],
                ),
                User(
                    email="editor@savexa.com",
                    full_name="Test Editor",
                    password_hash=hash_password("EditorPass123!"),
                    is_active=True,
                    roles=[editor_role],
                ),
            ]
        )
        session.commit()

    def override_get_db() -> Generator[Session, None, None]:
        with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "environment", "test")
    reset_login_rate_limits()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    reset_login_rate_limits()


def _login(client: TestClient, email: str, password: str):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )


def _csrf_headers(client: TestClient) -> dict[str, str]:
    return {
        "origin": settings.allowed_origins[0],
        "x-csrf-token": client.cookies[settings.cookie_csrf_name],
    }


def test_login_issues_cookies_and_me_reads_database_user(client: TestClient) -> None:
    response = _login(client, "admin@savexa.com", "TestPass123!")

    assert response.status_code == 200
    assert settings.cookie_access_name in response.cookies
    assert settings.cookie_refresh_name in response.cookies
    assert settings.cookie_csrf_name in response.cookies
    assert response.cookies[settings.cookie_access_name].startswith("ey")
    assert (
        response.cookies[settings.cookie_refresh_name]
        != response.cookies[settings.cookie_access_name]
    )

    me_response = client.get("/api/v1/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["data"]["user"]["email"] == "admin@savexa.com"
    assert "password_hash" not in response.text
    assert "TestPass123!" not in response.text


def test_admin_route_requires_database_permission(client: TestClient) -> None:
    assert _login(client, "editor@savexa.com", "EditorPass123!").status_code == 200

    response = client.get("/api/v1/admin/users")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert response.json()["error"]["message"] == "Permission denied"


def test_admin_user_list_uses_shared_pagination(client: TestClient) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200

    response = client.get("/api/v1/admin/users?page=1&page_size=1")
    assert response.status_code == 200
    body = response.json()
    assert len(body["data"]) == 1
    assert body["meta"] == {"page": 1, "page_size": 1, "total": 2, "total_pages": 2}

    too_large = client.get("/api/v1/admin/users?page_size=51")
    assert too_large.status_code == 422
    assert too_large.json()["error"]["details"][0]["field"] == "query.page_size"


def test_refresh_rotates_opaque_token_and_reuse_revokes_family(client: TestClient) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    old_refresh = client.cookies[settings.cookie_refresh_name]

    rotated = client.post("/api/v1/auth/refresh", headers=_csrf_headers(client))

    assert rotated.status_code == 200
    new_refresh = client.cookies[settings.cookie_refresh_name]
    assert new_refresh != old_refresh
    assert rotated.json()["data"]["user"]["email"] == "admin@savexa.com"

    replay = client.post(
        "/api/v1/auth/refresh",
        headers=_csrf_headers(client),
        cookies={
            settings.cookie_refresh_name: old_refresh,
            settings.cookie_csrf_name: client.cookies[settings.cookie_csrf_name],
        },
    )
    assert replay.status_code == 401

    protected = client.get("/api/v1/auth/me")
    assert protected.status_code == 401


def test_cookie_mutation_requires_csrf_and_allowed_origin(client: TestClient) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200

    no_csrf = client.post("/api/v1/auth/logout")
    assert no_csrf.status_code == 403

    wrong_origin = client.post(
        "/api/v1/auth/logout",
        headers={
            "origin": "https://attacker.example",
            "x-csrf-token": client.cookies[settings.cookie_csrf_name],
        },
    )
    assert wrong_origin.status_code == 403

    logout = client.post("/api/v1/auth/logout", headers=_csrf_headers(client))
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_logout_revokes_refresh_family_even_if_access_token_is_invalid(
    client: TestClient,
) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    refresh_token = client.cookies[settings.cookie_refresh_name]
    csrf_token = client.cookies[settings.cookie_csrf_name]
    client.cookies.set(settings.cookie_access_name, "expired-or-tampered")

    logout = client.post("/api/v1/auth/logout", headers=_csrf_headers(client))

    assert logout.status_code == 200
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={
            "origin": settings.allowed_origins[0],
            "x-csrf-token": csrf_token,
        },
        cookies={
            settings.cookie_refresh_name: refresh_token,
            settings.cookie_csrf_name: csrf_token,
        },
    )
    assert replay.status_code == 401


def test_disabled_user_cannot_refresh_an_existing_session(client: TestClient) -> None:
    assert _login(client, "editor@savexa.com", "EditorPass123!").status_code == 200
    editor_refresh = client.cookies[settings.cookie_refresh_name]
    csrf_token = client.cookies[settings.cookie_csrf_name]
    client.cookies.clear()

    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    users = client.get("/api/v1/admin/users").json()["data"]
    editor = next(user for user in users if user["email"] == "editor@savexa.com")
    disabled = client.patch(
        f"/api/v1/admin/users/{editor['id']}",
        headers=_csrf_headers(client),
        json={"is_active": False},
    )
    assert disabled.status_code == 200

    refresh = client.post(
        "/api/v1/auth/refresh",
        headers={
            "origin": settings.allowed_origins[0],
            "x-csrf-token": csrf_token,
        },
        cookies={
            settings.cookie_refresh_name: editor_refresh,
            settings.cookie_csrf_name: csrf_token,
        },
    )
    assert refresh.status_code == 401


def test_admin_can_revoke_another_users_sessions(client: TestClient) -> None:
    assert _login(client, "editor@savexa.com", "EditorPass123!").status_code == 200
    editor_access = client.cookies[settings.cookie_access_name]
    client.cookies.clear()

    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    users = client.get("/api/v1/admin/users").json()["data"]
    editor = next(user for user in users if user["email"] == "editor@savexa.com")
    response = client.post(
        f"/api/v1/admin/users/{editor['id']}/revoke-sessions",
        headers=_csrf_headers(client),
    )
    assert response.status_code == 200

    client.cookies.clear()
    client.cookies.set(settings.cookie_access_name, editor_access)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_password_change_keeps_current_session_and_revokes_others(
    client: TestClient,
) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    previous_session_access = client.cookies[settings.cookie_access_name]
    client.cookies.clear()

    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    changed = client.post(
        "/api/v1/auth/change-password",
        headers=_csrf_headers(client),
        json={
            "current_password": "TestPass123!",
            "new_password": "ChangedAdminPass123!",
        },
    )
    assert changed.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200

    client.cookies.clear()
    client.cookies.set(settings.cookie_access_name, previous_session_access)
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.clear()
    assert _login(client, "admin@savexa.com", "ChangedAdminPass123!").status_code == 200


def test_login_lockout_returns_generic_error(client: TestClient) -> None:
    for _ in range(settings.login_lockout_threshold):
        response = _login(client, "admin@savexa.com", "IncorrectPassword123!")
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Invalid email or password"

    locked = _login(client, "admin@savexa.com", "TestPass123!")
    assert locked.status_code == 401
    assert locked.json()["error"]["message"] == "Invalid email or password"


def test_missing_and_invalid_tokens_are_indistinguishable(client: TestClient) -> None:
    missing = client.get("/api/v1/auth/me")
    client.cookies.set(settings.cookie_access_name, "tampered")
    invalid = client.get("/api/v1/auth/me")
    expired_token = jwt.encode(
        {
            "sub": str(uuid4()),
            "token_type": "access",
            "family_id": str(uuid4()),
            "iat": datetime.now(UTC) - timedelta(minutes=20),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    client.cookies.set(settings.cookie_access_name, expired_token)
    expired = client.get("/api/v1/auth/me")

    assert missing.status_code == invalid.status_code == expired.status_code == 401
    # Identical apart from the per-request ID.
    def without_request_id(body: dict) -> dict:
        return {k: v for k, v in body["error"].items() if k != "request_id"}

    assert without_request_id(missing.json()) == without_request_id(invalid.json())
    assert without_request_id(invalid.json()) == without_request_id(expired.json())


def test_admin_route_table_requires_authentication_and_permission() -> None:
    def dependencies_include(dependant, predicate) -> bool:
        return any(
            predicate(dependency) or dependencies_include(dependency, predicate)
            for dependency in dependant.dependencies
        )

    routes = admin_routes(app, settings.api_v1_prefix)
    assert len(routes) >= 6  # guards against the route walk silently finding nothing
    for route in routes:
        assert dependencies_include(
            route.dependant,
            lambda dependency: dependency.call is current_user,
        ), route.path
        assert dependencies_include(
            route.dependant,
            lambda dependency: getattr(
                dependency.call,
                "__required_permission__",
                None,
            )
            is not None,
        ), route.path


def test_startup_guard_rejects_unprotected_admin_routes() -> None:
    from fastapi import APIRouter, FastAPI

    prefix = settings.api_v1_prefix

    unauthenticated = FastAPI()
    open_router = APIRouter(prefix="/admin")
    open_router.add_api_route("/open", lambda: {"ok": True}, methods=["GET"])
    unauthenticated.include_router(open_router, prefix=prefix)
    with pytest.raises(RuntimeError, match="missing authentication"):
        verify_admin_routes_are_protected(unauthenticated, prefix)

    no_permission = FastAPI()
    auth_only = APIRouter(prefix="/admin")
    auth_only.add_api_route(
        "/auth-only", lambda: {"ok": True}, methods=["GET"], dependencies=[Depends(current_user)]
    )
    no_permission.include_router(auth_only, prefix=prefix)
    with pytest.raises(RuntimeError, match="missing a permission"):
        verify_admin_routes_are_protected(no_permission, prefix)


def test_startup_guard_fails_closed_when_no_admin_routes_found() -> None:
    from fastapi import FastAPI

    with pytest.raises(RuntimeError, match="No admin routes were found"):
        verify_admin_routes_are_protected(FastAPI(), settings.api_v1_prefix)


def test_real_app_passes_startup_guard() -> None:
    verify_admin_routes_are_protected(app, settings.api_v1_prefix)


def test_super_admin_can_invite_user_and_invitation_token_is_single_use(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    headers = _csrf_headers(client)
    invitation = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "email": "new.editor@savexa.com",
            "full_name": "New Editor",
            "role": "editor",
        },
    )

    assert invitation.status_code == 201, invitation.text
    action_link = capsys.readouterr().out.splitlines()[-1]
    token = parse_qs(urlparse(action_link).query)["token"][0]

    accepted = client.post(
        "/api/v1/auth/accept-invite",
        headers=_csrf_headers(client),
        json={"token": token, "password": "NewEditorPass123!"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["data"]["user"]["email"] == "new.editor@savexa.com"

    replay = client.post(
        "/api/v1/auth/accept-invite",
        headers=_csrf_headers(client),
        json={"token": token, "password": "AnotherPass123!"},
    )
    assert replay.status_code == 400


def test_super_admin_can_disable_user_but_not_own_account(client: TestClient) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    headers = _csrf_headers(client)
    users_response = client.get("/api/v1/admin/users")
    assert users_response.status_code == 200
    users = users_response.json()["data"]
    editor = next(user for user in users if user["email"] == "editor@savexa.com")
    super_admin = next(user for user in users if user["email"] == "admin@savexa.com")

    self_disable = client.patch(
        f"/api/v1/admin/users/{super_admin['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert self_disable.status_code == 409

    disable_editor = client.patch(
        f"/api/v1/admin/users/{editor['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert disable_editor.status_code == 200
    assert disable_editor.json()["data"]["user"]["is_active"] is False
    client.cookies.clear()
    assert _login(client, "editor@savexa.com", "EditorPass123!").status_code == 401


def test_admin_password_reset_link_is_one_time_use(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _login(client, "admin@savexa.com", "TestPass123!").status_code == 200
    users = client.get("/api/v1/admin/users").json()["data"]
    editor = next(user for user in users if user["email"] == "editor@savexa.com")

    reset_link_response = client.post(
        f"/api/v1/admin/users/{editor['id']}/reset-password",
        headers=_csrf_headers(client),
    )
    assert reset_link_response.status_code == 200
    action_link = capsys.readouterr().out.splitlines()[-1]
    token = parse_qs(urlparse(action_link).query)["token"][0]

    reset = client.post(
        "/api/v1/auth/reset-password",
        headers=_csrf_headers(client),
        json={"token": token, "password": "ChangedPass123!"},
    )
    assert reset.status_code == 200
    replay = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "ChangedPass123!"},
    )
    assert replay.status_code == 400

    client.cookies.clear()
    assert _login(client, "editor@savexa.com", "ChangedPass123!").status_code == 200
