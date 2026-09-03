"""F0 직원 초대 — 실 PostgreSQL (`AUDIT_remaining_plan_20260817` §1 · SPEC §4 착수 #0/#4).

## 🔴 이 파일의 정본 단언은 하나다

**초대를 수락한 계정이 직원 전용 엔드포인트를 실제로 통과한다.**

행이 생겼다는 단언(`SELECT ... FROM tenant_memberships`)은 이음매를 증명하지 못한다 —
2026-08-17 오전에 그렇게 했다가 절반만 열린 채로 "제품이 열린다" 고 적었다. `staff` 는
읽는 쪽 요구가 점주보다 **더 많다**:

    operations._require_active_store_member  → tenant_memberships(store_id **NOT NULL**)
    schedules._self_access                   → 위 + staff(employment_status='employed') JOIN
                                             + identity.store_id == store_id (토큰)

셋 중 하나만 빠져도 직원은 403 을 보고 화면에는 "불러오지 못했습니다" 로만 뜬다.
그래서 RED 를 **소비자 쪽에서** 건다([[readers-without-a-writer]]).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.incidents import PostgresIncidentService
from src.infrastructure.api.invitations import (
    PostgresInvitationAcceptanceService,
    PostgresStaffInvitationService,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService


def _anonymous_user_scope() -> UserScopeIdentity:
    """초대와 무관한 아무 사용자.

    🔒 `actor_id` 와 `subject` 에 **같은 값**을 넣는다 — Supabase 시절 공급자 계정 id 가
    `users.id` 와 같았던 사실의 정확한 표현이다. 둘을 따로 뽑으면 "다른 사람의 계정에
    소속을 쓰는" 상태를 시험이 정상으로 취급하게 된다.
    """
    value = str(uuid4())
    return UserScopeIdentity(actor_id=value, subject=value)


pytestmark = pytest.mark.integration


class _RecordingDirectory:
    """`AuthDirectoryPort` 스파이 — 토큰에 무엇이 실리는지 본다."""

    def __init__(self, *, fail: bool = False) -> None:
        self.calls: list[dict[str, str | None]] = []
        self.fail = fail

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        self.calls.append(
            {"subject": subject, "tenant_id": tenant_id, "role": role, "store_id": store_id}
        )
        if self.fail:
            raise RuntimeError("supabase admin unavailable")


@pytest.fixture
def tenant(pg_admin) -> str:
    tenant_id = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'초대 테스트')", (tenant_id,))
    return tenant_id


@pytest.fixture
def store(pg_admin, tenant: str) -> str:
    store_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'1호점')", (store_id, tenant)
    )
    return store_id


@pytest.fixture
def owner(pg_admin, tenant: str) -> str:
    """점주 — `store_id=NULL` 테넌트 전역 멤버십(가입 경로가 만드는 모양 그대로)."""
    actor = str(uuid4())
    pg_admin.execute("INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (actor, tenant))
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'owner','active')",
        (str(uuid4()), tenant, actor),
    )
    return actor


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer any"}


def _client(
    app_conn_factory,
    admin_conn_factory,
    directory: _RecordingDirectory,
    *,
    identity: object | None = None,
    user: object | None = None,
    now: datetime | None = None,
) -> TestClient:
    clock = (lambda: now) if now is not None else (lambda: datetime.now(UTC))
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            user_scope_resolver=lambda token: user,
            invitation_service=PostgresStaffInvitationService(app_conn_factory, clock=clock),
            invitation_acceptance=PostgresInvitationAcceptanceService(
                admin_conn_factory, auth_directory=directory, clock=clock
            ),
        )
    )


def _issue(
    app_conn_factory,
    admin_conn_factory,
    directory: _RecordingDirectory,
    *,
    tenant: str,
    owner: str,
    store: str,
    role: str = "staff",
    issuer_role: str = "owner",
    ttl_days: int = 7,
) -> tuple[str, dict]:
    client = _client(
        app_conn_factory,
        admin_conn_factory,
        directory,
        identity=ProductIdentity(tenant, owner, issuer_role),  # type: ignore[arg-type]
    )
    response = client.post(
        "/v1/invitations",
        headers=_auth(),
        json={"storeId": store, "role": role, "inviteeLabel": "새 직원", "ttlDays": ttl_days},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["token"], body["invitation"]


def _accept_body() -> dict[str, str]:
    return {
        "name": "김직원",
        "selfConsentRef": "consent:staff-2026-08",
        "birthDate": "2000-03-05",
        "hireDate": "2026-08-01",
    }


class TestTheInvitedStaffCanActuallyWork:
    """🔴 **정본 RED.** 여기가 초록이어야 F그룹 5장이 실사용자에게 도달한다."""

    def test_an_accepted_invitation_opens_a_staff_only_endpoint(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 **소비자 쪽에서 확인한다.**

        `clock-in` 은 두 가지를 함께 요구한다 — `_CLOCK_ROLES={staff}` 역할 게이트와
        `_require_active_store_member`(= `tenant_memberships` 의 **매장 범위** 행). 초대가
        만드는 것이 정확히 그 행이므로, 이 200 하나가 "직원이 생겼다" 의 증거다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())

        accept = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert accept.status_code == 200, accept.text
        assert accept.json() == {
            "tenantId": tenant,
            "storeId": store,
            "role": "staff",
            "requiresTokenRefresh": True,
        }

        # 토큰이 갱신됐다고 가정한 직원 신원 — `store_id` 는 디렉터리에 적힌 그 값이다.
        work = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda t: ProductIdentity(
                    tenant, invitee_id, "staff", store
                ),
                operations_service=PostgresOperationsService(app_conn_factory),
            )
        )
        response = work.post("/v1/attendance/clock-in", headers=_auth(), json={"storeId": store})

        # 초대 백엔드가 생기기 전에는 이 계정이 **존재할 수 없었다** — 403 이었다.
        assert response.status_code == 201, response.text

    def test_without_the_invitation_the_same_account_is_denied(
        self, app_conn_factory, tenant, store
    ) -> None:
        """🔒 **양성 대조.** 위 200 이 "게이트가 없어서" 난 것이 아님을 고정한다.

        이것이 없으면 `_require_active_store_member` 를 통째로 지워도 위 테스트는 통과한다.
        """
        stranger = str(uuid4())
        work = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda t: ProductIdentity(
                    tenant, stranger, "staff", store
                ),
                operations_service=PostgresOperationsService(app_conn_factory),
            )
        )
        response = work.post("/v1/attendance/clock-in", headers=_auth(), json={"storeId": store})
        assert response.status_code == 403, response.text

    def test_the_invited_staff_also_passes_the_role_matched_reader(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 **읽는 쪽 판정이 하나가 아니다** (2026-08-18).

        위 `clock-in` 이 초록이어도 이것이 초록이라는 보장은 없다 — 두 판정이 **다른 열**을
        본다:

        | 소비자 | 질의 |
        |---|---|
        | `operations._require_active_store_member` | `tenant_id·store_id·user_id·status`
          — **역할 무관** |
        | `authz.active_membership_store_ids`(사고 등) | `tenant_id·user_id·**role**·status` |

        즉 초대가 행에 적는 `role` 문자열이 토큰의 `identity.role` 과 어긋나면 **출퇴근은
        되는데 사고 접수는 403** 이 된다. 화면에는 "불러오지 못했습니다" 로만 뜬다.
        `clock-in` 하나만 보고 "직원 표면이 열렸다" 고 적으면 정확히 그 절반을 놓친다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())
        accept = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert accept.status_code == 200, accept.text

        def _report_as(role: str):
            client = TestClient(
                create_app(
                    readiness_probe=lambda: [],
                    tick_runner=lambda: {},
                    product_identity_resolver=lambda t: ProductIdentity(
                        tenant, invitee_id, role, store
                    ),
                    incident_service=PostgresIncidentService(app_conn_factory),
                )
            )
            return client.post(
                "/v1/incidents",
                headers=_auth(),
                json={
                    "storeId": store,
                    "incidentType": "safety_or_medical",
                    "sourceRef": f"report:invited-{role}",
                    "redactedSummaryRef": f"redacted:invited-{role}",
                    "startedAt": "2026-08-18T09:00:00+09:00",
                    "nextCheckAt": "2026-08-18T09:10:00+09:00",
                    "currentDanger": None,
                    "majorOperationalImpact": False,
                    "facts": [
                        {
                            "factCode": "current_danger",
                            "valueRef": "observation:unknown",
                            "sourceRef": "source:staff-report",
                            "observedAt": "2026-08-18T09:00:00+09:00",
                            "status": "unknown",
                            "confidence": 0,
                        }
                    ],
                },
            )

        assert _report_as("staff").status_code == 201, (
            "초대가 적은 role 이 역할 대조 판정을 못 넘는다"
        )

        # 🔒 양성 대조 — 위 201 이 "역할을 안 보기 때문" 이 아님을 고정한다. 같은 계정·같은
        #    매장인데 토큰의 role 만 다르면 멤버십 행을 못 찾아야 한다.
        assert _report_as("store_manager").status_code == 403, (
            "역할 대조가 죽어 있다 — 그러면 위 201 은 아무것도 증명하지 않는다"
        )

    def test_the_token_carries_the_store_so_self_endpoints_can_verify_it(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 `schedules._self_access` 는 `identity.store_id != store_id` 를 검사한다.

        멤버십 행만 만들고 `app_metadata.store_id` 를 안 적으면 DB 는 옳은데 토큰이 매장을
        주장하지 못해 **전원 403** 이다. 그 실패는 인가 결함이 아니라 "화면이 안 나온다"로
        보인다 — 그래서 디렉터리에 무엇이 실렸는지를 직접 센다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())

        _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )

        assert directory.calls == [
            {
                # 🔒 공급자 계정 id 다. 이 시험의 초대자는 Supabase 시절처럼 `users.id` 와
                #    같은 값을 쓰므로 `invitee_id` 가 그대로 나온다(PLAN_63 Phase B).
                "subject": invitee_id,
                "tenant_id": tenant,
                "role": "staff",
                "store_id": store,
            }
        ]

    def test_acceptance_writes_the_staff_row_keyed_by_the_auth_actor(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        """🔒 `staff.staff_id` 가 `actor_id` 여야 `_self_access` 의 JOIN 이 성립한다.

        임의 사번을 넣으면 행 두 개가 다 생기는데 JOIN 만 비어 근무표가 조용히 403 이 된다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())

        _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )

        row = pg_admin.execute(
            "SELECT staff.staff_id, staff.employment_status, staff.is_minor, staff.hire_date "
            "FROM staff JOIN tenant_memberships membership "
            "ON membership.tenant_id=staff.tenant_id AND membership.user_id=staff.staff_id "
            "WHERE staff.tenant_id=%s AND membership.store_id=%s AND membership.role='staff' "
            "AND membership.status='active'",
            (tenant, store),
        ).fetchone()

        assert row is not None, "`_self_access` 의 JOIN 이 비었다 — 두 행의 키가 어긋났다"
        assert row["staff_id"] == invitee_id
        assert row["employment_status"] == "employed"
        assert row["is_minor"] is False
        # 🔴 `hire_date` 는 도메인에만 있고 컬럼이 없었다 — 없으면 LAB-01 자격 판정이
        #    "입사일 미상" 으로 **전원 언제나** fail-closed 다.
        assert row["hire_date"] == date(2026, 8, 1)


class TestWhoMayInvite:
    def test_a_store_manager_may_invite_staff_into_their_own_store(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store
    ) -> None:
        """결정 D-H — *"매니저 또한 직원을 초대 할 수 있게하자"*."""
        manager = str(uuid4())
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'store_manager','active')",
            (str(uuid4()), tenant, manager, store),
        )
        token, invitation = _issue(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            tenant=tenant,
            owner=manager,
            store=store,
            issuer_role="store_manager",
        )
        assert token and invitation["role"] == "staff"

    def test_a_store_manager_cannot_invite_another_store_manager(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store
    ) -> None:
        """🔒 매니저 권한이 점주를 거치지 않고 **스스로 번식**하면 안 된다."""
        manager = str(uuid4())
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'store_manager','active')",
            (str(uuid4()), tenant, manager, store),
        )
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            identity=ProductIdentity(tenant, manager, "store_manager"),  # type: ignore[arg-type]
        )
        response = client.post(
            "/v1/invitations",
            headers=_auth(),
            json={"storeId": store, "role": "store_manager"},
        )
        assert response.status_code == 403, response.text

    def test_a_store_manager_cannot_invite_into_another_store(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store
    ) -> None:
        other_store = str(uuid4())
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'2호점')", (other_store, tenant)
        )
        manager = str(uuid4())
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'store_manager','active')",
            (str(uuid4()), tenant, manager, store),
        )
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            identity=ProductIdentity(tenant, manager, "store_manager"),  # type: ignore[arg-type]
        )
        response = client.post(
            "/v1/invitations", headers=_auth(), json={"storeId": other_store, "role": "staff"}
        )
        assert response.status_code == 403, response.text

    def test_staff_cannot_invite(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store
    ) -> None:
        worker = str(uuid4())
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), tenant, worker, store),
        )
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            identity=ProductIdentity(tenant, worker, "staff"),  # type: ignore[arg-type]
        )
        response = client.post(
            "/v1/invitations", headers=_auth(), json={"storeId": store, "role": "staff"}
        )
        assert response.status_code == 403, response.text

    def test_an_owner_role_cannot_be_minted_by_invitation(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 링크 하나가 테넌트 전역 권한을 만들면 안 된다."""
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            identity=ProductIdentity(tenant, owner, "owner"),  # type: ignore[arg-type]
        )
        response = client.post(
            "/v1/invitations", headers=_auth(), json={"storeId": store, "role": "owner"}
        )
        assert response.status_code == 422, response.text


class TestTheTokenIsSpentOnce:
    def test_accepting_twice_is_rejected_with_a_distinct_reason(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 두 번째는 실패가 아니라 **"이미 수락했다"** 다 — 사용자는 그냥 로그인하면 된다."""
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
        )
        first = client.post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert first.status_code == 200, first.text

        second = client.post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert second.status_code == 409
        assert second.json()["detail"] == "already_accepted"

    def test_an_expired_invitation_is_rejected_as_expired(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            ttl_days=1,
        )
        later = datetime.now(UTC) + timedelta(days=2)
        response = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
            now=later,
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "expired"

    def test_a_revoked_invitation_is_rejected_as_revoked(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        directory = _RecordingDirectory()
        token, invitation = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        revoke = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            identity=ProductIdentity(tenant, owner, "owner"),  # type: ignore[arg-type]
        ).post(f"/v1/invitations/{invitation['id']}/revoke", headers=_auth())
        assert revoke.status_code == 200, revoke.text

        response = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )
        assert response.status_code == 409
        assert response.json()["detail"] == "revoked"

    def test_an_accepted_invitation_cannot_be_revoked(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 취소로 멤버십은 사라지지 않는다 — "취소했으니 못 들어온다" 는 거짓 안심이다."""
        directory = _RecordingDirectory()
        token, invitation = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )

        response = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            identity=ProductIdentity(tenant, owner, "owner"),  # type: ignore[arg-type]
        ).post(f"/v1/invitations/{invitation['id']}/revoke", headers=_auth())
        assert response.status_code == 409


class TestFailureLeavesNothingBehind:
    def test_a_directory_failure_rolls_back_the_membership(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        """🔒 멤버십만 남으면 DB 는 직원인데 토큰은 영원히 모르는 계정이 생긴다."""
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())
        client = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(fail=True),
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
        )

        with pytest.raises(RuntimeError):
            client.post(
                "/v1/invitations/accept",
                headers=_auth(),
                params={"token": token},
                json=_accept_body(),
            )

        leftovers = pg_admin.execute(
            "SELECT count(*) AS total FROM tenant_memberships WHERE user_id=%s", (invitee_id,)
        ).fetchone()
        assert int(leftovers["total"]) == 0
        staff_rows = pg_admin.execute(
            "SELECT count(*) AS total FROM staff WHERE staff_id=%s", (invitee_id,)
        ).fetchone()
        assert int(staff_rows["total"]) == 0

    def test_an_account_already_in_another_tenant_is_a_conflict_not_a_takeover(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        """🔒 조용히 옮기면 그 계정이 점주였을 때 **자기 워크스페이스를 잃는다.**

        OAuth 콜백이 신규 로그인마다 워크스페이스를 만들기 때문에 이 상황은 드물지 않다 —
        초대받은 사람이 링크를 열기 전에 그냥 로그인부터 하면 바로 이 상태가 된다.
        """
        other_tenant = str(uuid4())
        pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'남의 회사')", (other_tenant,))
        squatter = str(uuid4())
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (squatter, other_tenant)
        )
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            tenant=tenant,
            owner=owner,
            store=store,
        )

        response = _client(
            app_conn_factory,
            admin_conn_factory,
            _RecordingDirectory(),
            user=UserScopeIdentity(actor_id=squatter, subject=squatter),
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json=_accept_body(),
        )

        assert response.status_code == 409
        assert response.json()["detail"] == "already_in_another_tenant"
        # 🔒 원래 소속이 그대로다 — 조용한 이관이 일어나지 않았다.
        still = pg_admin.execute(
            "SELECT tenant_id::text AS tenant_id FROM users WHERE id=%s", (squatter,)
        ).fetchone()
        assert still["tenant_id"] == other_tenant


class TestPreviewShowsWhatIsBeingAccepted:
    def test_preview_needs_no_login_and_names_the_store(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 로그인 **전에** 보여야 한다 — 보려고 먼저 로그인하면 엉뚱한 계정으로
        로그인해 버린 사람이 `already_in_another_tenant` 에 걸린다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        # 신원 resolver 를 **주지 않는다** — 인증 없이 도달함을 보인다.
        client = _client(app_conn_factory, admin_conn_factory, directory)

        response = client.get("/v1/invitations/preview", params={"token": token})

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["storeName"] == "1호점"
        assert body["role"] == "staff"
        assert body["acceptable"] is True
        assert body["rejection"] is None

    def test_an_unknown_token_is_not_found_without_leaking_existence(
        self, app_conn_factory, admin_conn_factory
    ) -> None:
        client = _client(app_conn_factory, admin_conn_factory, _RecordingDirectory())
        response = client.get("/v1/invitations/preview", params={"token": "x" * 43})
        assert response.status_code == 404
        assert response.json()["detail"] == "invitation_not_found"

    def test_an_expired_invitation_previews_with_its_reason(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """🔒 만료·취소·이미수락은 사용자가 할 일이 다르다 — 한 덩어리로 접지 않는다."""
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
            ttl_days=1,
        )
        later = datetime.now(UTC) + timedelta(days=2)
        response = _client(app_conn_factory, admin_conn_factory, directory, now=later).get(
            "/v1/invitations/preview", params={"token": token}
        )
        assert response.status_code == 200
        assert response.json()["acceptable"] is False
        assert response.json()["rejection"] == "expired"


class TestConsentAndAgeAreCollected:
    def test_a_missing_self_consent_is_rejected(
        self, app_conn_factory, admin_conn_factory, tenant, store, owner
    ) -> None:
        """개인정보보호법 D6 — 본인 동의 증빙 없이는 직원 정보를 적재하지 않는다."""
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        body = _accept_body() | {"selfConsentRef": ""}
        response = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
        ).post("/v1/invitations/accept", headers=_auth(), params={"token": token}, json=body)
        assert response.status_code == 422

    def test_a_minor_is_flagged_so_night_work_rules_can_fire(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, store, owner
    ) -> None:
        """🔒 `is_minor` 가 기본 `False` 로 굳으면 **연소자 야간근로 금지(제70조)가
        조용히 꺼진다.** 그 실패는 근무표가 만들어질 때까지 보이지 않는다.
        """
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        invitee_id = str(uuid4())
        # 기준 시각을 고정해 "생일이 지났는가" 경계를 결정적으로 만든다.
        now = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)
        body = _accept_body() | {"birthDate": "2007-08-18"}  # 하루 뒤 19세 → 아직 연소자

        _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=UserScopeIdentity(actor_id=invitee_id, subject=invitee_id),
            now=now,
        ).post("/v1/invitations/accept", headers=_auth(), params={"token": token}, json=body)

        row = pg_admin.execute(
            "SELECT is_minor FROM staff WHERE tenant_id=%s AND staff_id=%s", (tenant, invitee_id)
        ).fetchone()
        assert row["is_minor"] is True


class TestNineteenIsCountedOnTheKoreanCalendar:
    """🔴 만 나이는 **한국 달력**으로 센다 (2026-08-23).

    `_is_minor(birth_date, now.date())` 의 `now` 는 UTC 였다. KST = UTC+9 이므로
    **KST 00:00~09:00 에는 UTC 날짜가 하루 뒤처진다.** 그 9시간 동안 *오늘* 열아홉이
    되는 사람은 아직 열여덟로 계산돼 미성년으로 저장된다 — 그러면 법정대리인 동의를
    요구받고, 연소자 야간근로 제한(근로기준법 제70조)이 그 사람에게 붙는다.

    ⚠️ 같은 파일의 `_business_today` 는 2026-08-23 07:23 KST 실측으로 **이미 고쳐졌다.**
       그런데 이 줄은 남았다 — 한 파일 안에서도 어휘가 갈린다는 뜻이고, 그래서 문서가
       아니라 테스트로 못박는다.
    """

    #: KST 2026-08-23 00:30 — 한국은 이미 23일, UTC 는 아직 22일.
    _JUST_AFTER_KOREAN_MIDNIGHT = datetime(2026, 8, 22, 15, 30, tzinfo=UTC)
    #: 같은 날 KST 12:00 — 두 시간대의 날짜가 일치하는 구간.
    _MIDDAY = datetime(2026, 8, 23, 3, 0, tzinfo=UTC)
    #: 정확히 2026-08-23 에 만 19세가 된다.
    _TURNS_NINETEEN_TODAY = "2007-08-23"

    def _accept_at(
        self,
        app_conn_factory,
        admin_conn_factory,
        pg_admin,
        *,
        tenant,
        owner,
        store,
        moment,
        birth_date,
    ) -> dict:
        directory = _RecordingDirectory()
        token, _ = _issue(
            app_conn_factory,
            admin_conn_factory,
            directory,
            tenant=tenant,
            owner=owner,
            store=store,
        )
        response = _client(
            app_conn_factory,
            admin_conn_factory,
            directory,
            user=_anonymous_user_scope(),
            now=moment,
        ).post(
            "/v1/invitations/accept",
            headers=_auth(),
            params={"token": token},
            json={**_accept_body(), "birthDate": birth_date},
        )
        assert response.status_code == 200, response.text
        row = pg_admin.execute(
            "SELECT is_minor FROM staff WHERE tenant_id=%s ORDER BY hire_date DESC LIMIT 1",
            (tenant,),
        ).fetchone()
        assert row is not None
        return row

    def test_someone_turning_nineteen_today_is_an_adult_at_00_30_kst(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, owner, store
    ):
        row = self._accept_at(
            app_conn_factory,
            admin_conn_factory,
            pg_admin,
            tenant=tenant,
            owner=owner,
            store=store,
            moment=self._JUST_AFTER_KOREAN_MIDNIGHT,
            birth_date=self._TURNS_NINETEEN_TODAY,
        )

        assert row["is_minor"] is False, (
            "한국에서 오늘 열아홉이 된 사람이 미성년으로 저장됐다 — 서버가 UTC 날짜로 "
            "만 나이를 세고 있다. 하루 중 9시간만 틀리므로 낮에는 드러나지 않는다."
        )

    def test_the_same_person_is_an_adult_at_midday_too(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, owner, store
    ):
        """🔒 양성 대조 — 일치하는 구간에서도 같은 답이어야 한다."""

        row = self._accept_at(
            app_conn_factory,
            admin_conn_factory,
            pg_admin,
            tenant=tenant,
            owner=owner,
            store=store,
            moment=self._MIDDAY,
            birth_date=self._TURNS_NINETEEN_TODAY,
        )

        assert row["is_minor"] is False

    def test_someone_turning_nineteen_tomorrow_is_still_a_minor(
        self, app_conn_factory, admin_conn_factory, pg_admin, tenant, owner, store
    ):
        """🔒 공허 방지 — *"항상 성년"* 으로 바꿔도 위 둘은 통과한다.

        생일이 하루 남은 사람은 미성년이다. 이것이 뒤집히면 연소자 야간근로 금지가
        **조용히 꺼진다** — `_is_minor` 의 docstring 이 경고하는 바로 그 방향이다.
        """

        row = self._accept_at(
            app_conn_factory,
            admin_conn_factory,
            pg_admin,
            tenant=tenant,
            owner=owner,
            store=store,
            moment=self._JUST_AFTER_KOREAN_MIDNIGHT,
            birth_date="2007-08-24",
        )

        assert row["is_minor"] is True
