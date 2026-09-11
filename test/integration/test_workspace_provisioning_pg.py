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

from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.onboarding import PostgresWorkspaceProvisioningService

pytestmark = pytest.mark.integration


class _RecordingDirectory:
    """`AuthDirectoryPort` 스파이. `fail=True` 면 실패 경로를 재현한다."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, str | None]] = []
        self.fail = fail

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        # 🔒 대역은 실물과 **같은 것을 기록**해야 한다. `store_id` 를 삼키면 "직원 토큰이
        #    매장을 싣는가" 를 이 대역으로는 영영 확인할 수 없고, 그 확인이 F0 의 핵심이다.
        self.calls.append(
            {"subject": subject, "tenant_id": tenant_id, "role": role, "store_id": store_id}
        )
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
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )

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
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )

        body = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()

        # 🔒 `store_id` 는 **명시적 `None`** 이다. 키를 빼면 Admin API 가 병합이라 이전 값이
        #    살아남고, 그러면 점주 토큰이 옛 매장을 계속 주장한다.
        assert directory.calls == [
            {
                # 🔒 공급자 계정 id 다 — `users.id` 와 같은 값인 것은 이 시험의 신원이
                #    Supabase 모양(둘이 같음)이기 때문이다(PLAN_63 Phase B).
                "subject": actor,
                "tenant_id": body["tenantId"],
                "role": "owner",
                "store_id": None,
            }
        ]

    def test_calling_it_twice_returns_the_same_workspace(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 멱등하지 않으면 한 사람이 워크스페이스 둘을 갖고 과금이 어긋난다."""
        directory = _RecordingDirectory()
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )

        first = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()
        before = _tenant_count(pg_admin)
        second = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()

        assert second["tenantId"] == first["tenantId"]
        assert _tenant_count(pg_admin) == before
        # 기존 사용자도 user-scope 로그인 때 현재 DB 소속을 provider에 동기화한다.
        assert len(directory.calls) == 2
        assert directory.calls[0] == directory.calls[1]

    def test_the_client_cannot_choose_its_tenant(self, admin_conn_factory, actor: str) -> None:
        """🔒 바디로 테넌트를 지목할 수 있으면 남의 워크스페이스에 붙을 수 있다."""
        directory = _RecordingDirectory()
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )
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
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )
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
        client = _client(
            admin_conn_factory, directory, identity=UserScopeIdentity(actor_id=actor, subject=actor)
        )
        before = _tenant_count(pg_admin)

        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert _tenant_count(pg_admin) == before + 1


class TestTheDoorIsNarrow:
    def test_a_missing_bearer_token_is_unauthorized(self, admin_conn_factory, actor: str) -> None:
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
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
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
            provisioning=None,
        )
        response = client.post("/v1/onboarding/workspaces/provisional", headers=_auth())
        assert response.status_code == 503


class TestTheOwnerGetsAMembership:
    """🔴 **가입자에게 멤버십을 주는 코드가 레포에 없었다** (2026-08-17).

    `src/` 는 `tenant_memberships` 를 **16곳에서 읽고 한 곳에서도 쓰지 않는다.** 유일한
    writer 가 `scripts/seed/seed_local_dev.py`(배포 이미지에 없다)였다. 그래서 실제로 가입한
    사용자는 `tenants`·`users` 행만 얻고 멤버십은 영원히 없으며, 그 행을 인가 근거로 읽는
    경로가 전부 **403** 이 된다 — 설정·동의·구성원·근태·스케줄·브리핑.

    기존 테스트가 이것을 못 본 이유는 분명하다. 소비자 쪽 테스트
    (`test_control_plane_api_pg.py::_seed` 등)가 멤버십 행을 **손으로 심고** 시작한다.
    양쪽 다 자기 자리에서는 옳은데 **이음매만 무검증**이었다([[seam-verification-both-sides]]).
    """

    @staticmethod
    def _memberships(pg_admin, actor: str) -> list[dict[str, object]]:
        return list(
            pg_admin.execute(
                "SELECT tenant_id::text AS tenant_id, store_id, brand_id, role, status "
                "FROM tenant_memberships WHERE user_id=%s",
                (actor,),
            ).fetchall()
        )

    def test_provisioning_grants_a_tenant_wide_owner_membership(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )

        body = client.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()

        rows = self._memberships(pg_admin, actor)
        assert len(rows) == 1
        # 🔒 매장 범위가 **아니다.** 가입 시점에는 매장이 하나도 없으므로 store_id 를 채울
        #    수 없다. `authz.active_membership_store_ids` 가 NULL 행을 "멤버십 존재로는
        #    인정하되 store 목록에서는 제외"하도록 이미 설계돼 있다.
        assert rows[0] == {
            "tenant_id": body["tenantId"],
            "store_id": None,
            "brand_id": None,
            "role": "owner",
            "status": "active",
        }

    def test_a_freshly_provisioned_owner_can_reach_the_control_plane(
        self, admin_conn_factory, app_conn_factory, actor: str
    ) -> None:
        """🔒 **소비자 쪽에서 확인한다.** 행이 생겼다는 것만으로는 부족하다 — 그 행을
        읽는 쪽이 실제로 통과해야 이음매가 산 것이다. 이 단언 하나가 결함의 정본이다.
        """
        provision_client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )
        tenant_id = provision_client.post(
            "/v1/onboarding/workspaces/provisional", headers=_auth()
        ).json()["tenantId"]

        control = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: ProductIdentity(tenant_id, actor, "owner"),
                control_plane_service=PostgresControlPlaneService(app_conn_factory),
            )
        )
        response = control.get("/v1/control/consents", headers=_auth())

        # 고치기 전에는 403 `forbidden` 이었다 — 가입 직후의 **모든** 사용자에게.
        assert response.status_code == 200
        assert response.json()["items"] == []

    def test_it_backfills_a_workspace_created_before_this_fix(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 이미 가입한 사용자는 `provision` 의 조기 반환 경로로만 돌아온다.

        생성 경로에만 멤버십을 넣으면 **결함이 있던 동안 가입한 사람은 영영 403** 이다.
        그들에게 남은 유일한 재진입점이 이 호출이므로 여기서 백필한다.
        """
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )
        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())
        pg_admin.execute("DELETE FROM tenant_memberships WHERE user_id=%s", (actor,))
        assert self._memberships(pg_admin, actor) == []

        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert len(self._memberships(pg_admin, actor)) == 1

    def test_calling_it_twice_does_not_duplicate_the_membership(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 `UNIQUE (tenant_id, user_id, brand_id, store_id)` 는 여기서 **무력**하다 —
        PostgreSQL 은 NULL 을 서로 다른 값으로 보므로 `brand_id`·`store_id` 가 둘 다 NULL 인
        행은 몇 개든 들어간다. 중복 방어는 제약이 아니라 쿼리가 해야 한다.
        """
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )

        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())
        client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert len(self._memberships(pg_admin, actor)) == 1

    def test_a_directory_failure_leaves_no_membership_either(
        self, admin_conn_factory, pg_admin, actor: str
    ) -> None:
        """멤버십만 남으면 테넌트 없는 소속이 되고 FK 가 깨진다."""
        client = _client(
            admin_conn_factory,
            _RecordingDirectory(fail=True),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )

        with pytest.raises(RuntimeError):
            client.post("/v1/onboarding/workspaces/provisional", headers=_auth())

        assert self._memberships(pg_admin, actor) == []


class TestTheOwnerReachesStoreScopedSurfaces:
    """🔴 **위 수정은 절반이었다** (2026-08-17 오후 진단, `AUDIT_remaining_plan_20260817` §1).

    오전에 writer 를 넣고 `GET /v1/control/consents` 403→200 을 RED 로 세워 "제품이 열린다"
    고 적었다. 그 엔드포인트는 `_active_memberships` — **테넌트 범위**만 본다. 그런데 제품
    화면 대부분은 **매장 범위**를 묻는다:

        authz.require_store_in_scope → active_membership_store_ids 는
        `store_id` 가 NULL 인 행을 **목록에서 제외**한다(멤버십 존재로만 인정).
        그리고 `TENANT_WIDE_ROLES_DEFAULT` 에 `owner` 가 없었다.

    가입이 만드는 행은 `store_id = NULL` 이므로 점주는 목록이 비고, tenant-wide 도 아니라
    `finance`·`incidents`·`operations`·`operation_sessions`·`pos_webhooks`·
    `redacted_summaries` 가 전부 **403** 이었다.

    소비자 테스트 141곳이 이 행을 손으로 심는데 **대부분 `store_id` 를 실어서** 심어
    (`test_margin_api_pg.py:50-53` 이 `owner` 를 매장 범위로 심는다) 아무도 못 봤다.
    같은 테이블·같은 컬럼명이라 **확신은 똑같이 들었다**.

    결정(태환, 2026-08-17): **Owner = 테넌트 전 매장. 매장 지정 행은 매니저·직원용.**
    """

    def test_a_freshly_provisioned_owner_can_read_a_paid_store_scoped_surface(
        self, admin_conn_factory, app_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 **이것이 결함의 정본이다.** 위 클래스의 control-plane 단언은 통과하면서도
        이 단언은 실패했다 — 그 둘의 차이가 정확히 "테넌트 범위 vs 매장 범위" 다.

        매장 행은 데이터일 뿐이라 손으로 심는다. **인가 근거 행만 실제 가입 경로가 만든다** —
        그것이 이 테스트가 확인하려는 이음매다.
        """
        provision = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )
        tenant_id = provision.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()[
            "tenantId"
        ]
        store_id = str(uuid4())
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
            "VALUES (%s,%s,'1호점','STORE_ACTIVE')",
            (store_id, tenant_id),
        )
        # BIL-01: this tests the NULL-store owner membership, with paid eligibility satisfied.
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )

        client = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: ProductIdentity(tenant_id, actor, "owner"),
                finance_service=PostgresFinanceService(app_conn_factory),
            )
        )
        response = client.get(
            "/v1/finance/margins",
            headers=_auth(),
            params={"store_id": store_id, "date": date(2026, 8, 17).isoformat()},
        )

        # 고치기 전에는 403 이었다 — 자기 테넌트의, 자기가 방금 만든 매장인데도.
        assert response.status_code == 200, response.text

    def test_the_owner_still_cannot_read_another_tenants_store(
        self, admin_conn_factory, app_conn_factory, pg_admin, actor: str
    ) -> None:
        """🔒 **양성 대조.** 위 수정이 "매장 검사를 껐다" 가 되면 안 된다.

        `owner` 를 tenant-wide 로 올려도 `require_store_exists` 가 남아 **테넌트 경계는
        그대로**여야 한다. 이 단언이 없으면 위 테스트는 게이트를 통째로 없애도 통과한다.
        """
        provision = _client(
            admin_conn_factory,
            _RecordingDirectory(),
            identity=UserScopeIdentity(actor_id=actor, subject=actor),
        )
        tenant_id = provision.post("/v1/onboarding/workspaces/provisional", headers=_auth()).json()[
            "tenantId"
        ]
        other_tenant, other_store = str(uuid4()), str(uuid4())
        pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'남의 회사')", (other_tenant,))
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'남의 매장')",
            (other_store, other_tenant),
        )

        client = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: ProductIdentity(tenant_id, actor, "owner"),
                finance_service=PostgresFinanceService(app_conn_factory),
            )
        )
        response = client.get(
            "/v1/finance/margins",
            headers=_auth(),
            params={"store_id": other_store, "date": date(2026, 8, 17).isoformat()},
        )

        assert response.status_code == 403, response.text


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
            service.provision(UserScopeIdentity(actor_id=actor, subject=actor))
