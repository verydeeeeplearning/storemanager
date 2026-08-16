"""`POST /v1/onboarding/workspaces/provisional` — 실 PostgreSQL (PLAN_49 M1.1 · `23` §2.1).

## 🔒 이 파일이 지키는 것

- **멱등이다.** OAuth 콜백이 두 번 뛰거나 사용자가 새로고침하면 그대로 다시 온다.
  두 번째 호출이 두 번째 테넌트를 만들면 한 사람이 워크스페이스 둘을 갖고, 과금이
  매장 단위라 **결제 화면에서야 발견된다.**
- **디렉터리 쓰기가 실패하면 테넌트도 남지 않는다.** 남기면 존재하는데 토큰이 모르는
  계정이 생기고, 사용자에게는 원인 없는 401 로만 보인다.
- **`tenant_id` 는 서버만 정한다.** 바디로 지목할 수 있으면 남의 테넌트에 붙을 수 있다.
- **tenant-scope 토큰의 신원(`ProductIdentity`)으로는 이 문을 통과하지 못한다** — 반대
  방향(user-scope 로 tenant 라우트)만 막으면 배선 실수가 조용히 지나간다.
- **`app` 롤로는 이 쓰기를 하지 못한다.** `tenants` 는 FORCE RLS 이고 정책이
  `id = app.tenant_id` 라, 아직 없는 테넌트를 만들 GUC 값이 존재하지 않는다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresWorkspaceProvisioningService

pytestmark = pytest.mark.integration


class _RecordingDirectory:
    """`AuthDirectoryPort` 스파이. `fail=True` 면 실패 경로를 재현한다."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, str]] = []
        self.fail = fail

    def assign_tenant(self, *, actor_id: str, tenant_id: str, role: str) -> None:
        self.calls.append({"actor_id": actor_id, "tenant_id": tenant_id, "role": role})
        if self.fail:
            raise RuntimeError("supabase admin unavailable")


@pytest.fixture
def actor() -> str:
    return str(uuid4())


def _client(
    conn_factory,
    directory: _RecordingDirectory,
    *,
    identity: object | None = None,
    provisioning: object | None = ...,  # type: ignore[assignment]
) -> TestClient:
    service = PostgresWorkspaceProvisioningService(conn_factory, auth_directory=directory)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            user_scope_resolver=lambda token: identity,
            workspace_provisioning=service if provisioning is ... else provisioning,
        )
    )


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer any"}


def _tenant_count(pg_admin) -> int:
    return int(pg_admin.execute("SELECT count(*) AS total FROM tenants").fetchone()["total"])


class TestProvisioning:
    def test_it_creates_a_trial_workspace_and_asks_for_a_token_refresh(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        directory = _RecordingDirectory()
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))

        response = client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert response.status_code == 200
        body = response.json()
        assert body["workspaceState"] == "WORKSPACE_TRIAL"
        # 🔒 `23` [L3] — 서버가 방금 app_metadata 를 갱신했으므로 클라이언트는 토큰을
        #    갱신한 뒤에야 tenant-scope API 를 부를 수 있다. 빠뜨리면 401 루프다.
        assert body["requiresTokenRefresh"] is True

        row = pg_admin.execute(
            "SELECT tenant_id::text AS t, role FROM users WHERE id=%s", (actor,)
        ).fetchone()
        assert row["t"] == body["tenantId"]
        # 가입자는 자기 계정의 ADMIN 이다 — 아니면 자기 매장을 등록하지 못한다.
        assert row["role"] == "owner"

    def test_it_writes_the_tenant_into_the_auth_directory(
        self, admin_conn_factory, actor: str
    ) -> None:
        directory = _RecordingDirectory()
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))

        body = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()

        assert directory.calls == [
            {"actor_id": actor, "tenant_id": body["tenantId"], "role": "owner"}
        ]

    def test_calling_it_twice_returns_the_same_workspace(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 멱등하지 않으면 한 사람이 워크스페이스 둘을 갖고 과금이 어긋난다."""
        directory = _RecordingDirectory()
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))

        first = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()
        before = _tenant_count(pg_admin)
        second = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()

        assert second["tenantId"] == first["tenantId"]
        assert _tenant_count(pg_admin) == before
        # 두 번째 호출은 디렉터리도 다시 건드리지 않는다.
        assert len(directory.calls) == 1

    def test_the_client_cannot_choose_its_tenant(self, admin_conn_factory, actor: str) -> None:
        """🔒 바디로 테넌트를 지목할 수 있으면 남의 워크스페이스에 붙을 수 있다."""
        directory = _RecordingDirectory()
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))
        planted = str(uuid4())

        body = client.post(
            "/v1/onboarding/workspaces/provisional",
            headers=_auth(),
            json={"tenantId": planted, "tenant_id": planted, "role": "hq_admin"},
        ).json()

        assert body["tenantId"] != planted
        assert directory.calls[0]["role"] == "owner"


class TestFailureLeavesNothingBehind:
    def test_a_directory_failure_rolls_back_the_tenant(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 테넌트만 남으면 사용자에게는 원인 없는 401 로만 보인다."""
        directory = _RecordingDirectory(fail=True)
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))
        before = _tenant_count(pg_admin)

        with pytest.raises(RuntimeError):
            client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert _tenant_count(pg_admin) == before
        orphans = pg_admin.execute(
            "SELECT count(*) AS total FROM users WHERE id=%s", (actor,)
        ).fetchone()
        assert int(orphans["total"]) == 0

    def test_the_rollback_test_is_not_vacuous(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """공허한 통과 방지 — 성공 경로에서는 실제로 행이 **늘어난다**."""
        directory = _RecordingDirectory()
        client = _client(admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor))
        before = _tenant_count(pg_admin)

        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert _tenant_count(pg_admin) == before + 1


class TestTheDoorIsNarrow:
    def test_a_missing_bearer_token_is_unauthorized(self, admin_conn_factory, actor: str) -> None:
        client = _client(
            admin_conn_factory, _RecordingDirectory(), identity=UserScopeIdentity(actor_id=actor)
        )
        assert client.post("/v1/onboarding/workspaces/provisional").status_code == 401

    def test_a_product_identity_cannot_pass_the_user_scope_door(self, admin_conn_factory) -> None:
        """🔒 배선을 바꿔 끼우는 실수(resolver 를 잘못 물림)가 조용히 통과하면 안 된다."""
        identity = ProductIdentity(tenant_id=str(uuid4()), actor_id=str(uuid4()), role="owner")
        client = _client(admin_conn_factory, _RecordingDirectory(), identity=identity)
        response = client.post("/v1/onboarding/workspaces/provisional", headers=_auth())
        assert response.status_code == 401

    def test_it_fails_closed_when_provisioning_is_not_configured(
        self, admin_conn_factory, actor: str
    ) -> None:
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor),
            provisioning=None,
        )
        response = client.post("/v1/onboarding/workspaces/provisional", headers=_auth())
        assert response.status_code == 503


class TestAppRoleCannotProvision:
    def test_the_app_role_is_blocked_by_row_level_security(
        self, app_conn_factory, actor: str
    ) -> None:
        """🔒 조립이 app DSN 으로 폴백하면 여기서 나는 오류가 런타임에 난다.

        `tenants` 는 FORCE RLS 이고 정책이 `id = app.tenant_id` 다 — 아직 없는 테넌트를
        만들 GUC 값은 존재하지 않으므로 app 롤로는 원리상 통과할 수 없다.
        """
        service = PostgresWorkspaceProvisioningService(
            app_conn_factory, auth_directory=_RecordingDirectory()
        )
        with pytest.raises(Exception):  # noqa: B017 — 드라이버 예외 종류를 고정하지 않는다
            service.provision(UserScopeIdentity(actor_id=actor))
