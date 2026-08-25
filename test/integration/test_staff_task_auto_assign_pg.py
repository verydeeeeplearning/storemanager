"""자동배정이 **정책이 허용할 때만** 실 DB 에 행을 만든다 — PLAN_57 Phase 5.

## 🔴 무엇이 없었나

점검 현황 화면은 `자동 처리된 것` 이라는 제목으로 `tasks.filter(overdue)` — **그냥 기한이
지난 업무** — 를 그렸다. 봉투에 자동배정 표식이 아예 없었으므로 그 제목은 근거 없는
주장이었고, PLAN_57 Phase 1 이 그것을 `기한이 지난 업무` 로 되돌려 두었다.

## 🔒 여기서 위험한 것은 "배정이 틀리는 것" 이 아니다

**배정하면 안 될 때 배정하는 것**이다. 점주가 위임한 적이 없는데 시스템이 사람을 고르면,
그것은 이 제품이 *"제안만 하고 실행하지 않는다"* 고 말해 온 것과 정면으로 부딪힌다.
그래서 이 파일에서 검사하는 것의 대부분은 **거절**이고, 거절은 데이터로 확인한다 —
응답이 *"안 했다"* 라고 말하는 것과 실제로 행이 없는 것은 다른 사실이다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
)
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION
from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import AUTO_ASSIGN_FEATURE_ID, PostgresOperationsService
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "aa-owner-a"
_STAFF_CLOSER = "aa-staff-closer"
_STAFF_MORNING = "aa-staff-morning"
_STAFF_LEFT = "aa-staff-left"
_AUDITOR = "aa-auditor-a"
_TENANT_B_OWNER = "aa-owner-b"

#: 서울 18:00 — 마감 점검이 걸리는 시각.
_DUE = datetime(2026, 8, 25, 9, 0, tzinfo=UTC)
_BUSINESS_DATE = "2026-08-25"


@pytest.fixture
def client(_seed: None, app_conn_factory: Any) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF_CLOSER, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_OWNER, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        operations_service=PostgresOperationsService(app_conn_factory),
    )
    return TestClient(app)


@pytest.fixture
def _seed(seed_tenants: Any, pg_admin: Any) -> None:
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner", "active"),
        (DB_TENANT_A, _STAFF_CLOSER, DB_STORE_A, "staff", "active"),
        (DB_TENANT_A, _STAFF_MORNING, DB_STORE_A, "staff", "active"),
        # 🔒 나간 사람. 근무표에는 남아 있지만 후보가 되면 안 된다.
        (DB_TENANT_A, _STAFF_LEFT, DB_STORE_A, "staff", "revoked"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor", "active"),
        (DB_TENANT_B, _TENANT_B_OWNER, DB_STORE_B, "owner", "active"),
    )
    for tenant_id, user_id, store_id, role, status in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (str(uuid4()), tenant_id, user_id, store_id, role, status),
        )


def _shift(pg_admin: Any, staff_id: str, *, start: str, end: str) -> None:
    """근무 계획 한 줄. `work_sessions` 가 *"오늘 누가 일하나"* 의 출처다."""
    pg_admin.execute(
        "INSERT INTO work_sessions(id,tenant_id,store_id,session_id,staff_id,work_date,"
        "planned_start,planned_end,source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'schedule')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            f"session-{staff_id}",
            staff_id,
            _BUSINESS_DATE,
            start,
            end,
        ),
    )


def _policy(
    app_conn_factory: Any,
    *,
    allowed: tuple[str, ...] = (),
    forbidden: tuple[str, ...] = (),
    feature_id: str = AUTO_ASSIGN_FEATURE_ID,
) -> None:
    """점주가 실제로 적는 위임 정책 한 장 — **제품 생산자로** 만든다.

    🔴 처음엔 `INSERT` 로 손수 넣었는데 `DelegationPolicyVersion` 은 `canonical_json` 과
       `canonical_hash` 가 **나머지 필드에서 파생된 값과 일치하는지** 검사한다. 손으로
       넣은 행은 읽는 순간 `InvalidValue` 로 죽었고, 그 실패는 라우트에서
       `422 invalid_or_incomplete_input` 으로만 보였다 — *"내 요청이 틀렸나"* 로 읽히는
       모양이라 원인을 전혀 가리키지 않았다.

    🥇 그래서 대역을 만들지 않고 **실제로 그 행을 만드는 코드**를 부른다. 그러면 정책의
       모양이 바뀌어도 이 픽스처가 따라온다([[narrow-test-runs-hide-broken-doubles]]).
    """
    policy = create_delegation_policy_version(
        policy_id=str(uuid4()),
        tenant_id=DB_TENANT_A,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=DB_STORE_A,
        feature_id=feature_id,
        version=1,
        goal="점검은 근무 중인 사람에게 맡긴다.",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=allowed,
        a1_bundle_limits={},
        forbidden_actions=forbidden,
        retention_days=None,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=None,
        created_by=_OWNER,
        approved_by=_OWNER,
        supersedes_version=None,
    )
    PostgresDelegationPolicyRepository(app_conn_factory).create_version(
        policy,
        expected_version=0,
        idempotency_key=f"policy-{uuid4()}",
        request_hash="b" * 64,
        scope=GucTenantScope(DB_TENANT_A),
    )


def _auto_assign(
    client: TestClient,
    token: str = "owner",
    *,
    store_id: str = DB_STORE_A,
    title: str = "마감 점검",
    due_at: datetime = _DUE,
) -> Any:
    return client.post(
        "/v1/staff-tasks/auto-assign",
        headers={"Authorization": f"Bearer {token}"},
        json={"storeId": store_id, "title": title, "dueAt": due_at.isoformat()},
    )


def _tasks(pg_admin: Any, tenant_id: str = DB_TENANT_A) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in pg_admin.execute(
            "SELECT assignee_id, title, assignment_origin, assignment_basis "
            "FROM staff_tasks WHERE tenant_id=%s ORDER BY title",
            (tenant_id,),
        )
    ]


class TestTheRefusalsAreRealRefusals:
    """🔒 응답이 *"안 했다"* 라고 말하는 것과 **행이 없는 것**은 다른 사실이다."""

    def test_without_a_policy_nothing_is_assigned(self, client: TestClient, pg_admin: Any) -> None:
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T12:00:00Z")

        response = _auto_assign(client)

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "refused"
        assert response.json()["refusal"] == "policy_absent"
        assert _tasks(pg_admin) == []

    def test_plan40_does_not_gate_this_route_and_that_is_only_safe_because_of_the_above(
        self, client: TestClient, pg_admin: Any
    ) -> None:
        """🔒 **두 사실을 한 단언 안에 묶는다.**

        이 라우트는 `/v1/staff-tasks` 접두사 아래 있고, 그 접두사는
        `test_plan40_route_gate_coverage` 에서 *"기반 표면"* 으로 **선언돼** 있다
        (직원 표면이 그것 없이는 아무것도 못 그린다). 즉 배포 플래그는 이 쓰기를
        막지 않는다 — 막는 것은 **위임 정책의 기본 거절**이다.

        ⚠️ 그 둘은 서로 다른 파일에 살아서, 한쪽이 조용히 바뀌면 나머지 한쪽은
           아무 말도 하지 않는다. 누가 `policy_absent` 기본값을 *"불편하다"* 며
           허용으로 뒤집으면, 그 순간 **플래그도 정책도 없는 쓰기 경로**가 열린다.
           그래서 여기서 둘을 함께 센다([[register-gaps-as-sensors]]).

        🥇 양성 대조도 같이 둔다 — `required_plan40_flag` 가 *"항상 None"* 이라서
           통과하는 것이 아니라는 증거. 옆 기능(F02)은 실제로 매핑돼 있다.
        """
        assert required_plan40_flag("POST", "/v1/staff-tasks/auto-assign") is None, (
            "이 라우트에 PLAN_40 플래그가 생겼다면 좋은 일이다 — 다만 아래 기본 거절과 "
            "역할이 겹치는지 확인하고 이 테스트의 설명을 고쳐라"
        )
        assert required_plan40_flag("GET", "/v1/operations/daily-status") is not None, (
            "탐침이 빗나갔다 — `required_plan40_flag` 가 무엇이든 None 을 돌려주고 있다"
        )

        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T12:00:00Z")
        response = _auto_assign(client)

        assert response.json()["refusal"] == "policy_absent", (
            "플래그가 안 막는 자리에서 **정책마저** 기본 거절이 아니면, 이 쓰기는 "
            "아무 게이트도 없이 열린다"
        )
        assert _tasks(pg_admin) == []

    def test_an_explicit_forbid_beats_an_allow(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        """🔒 점주가 껐다는 것과 위임한 적이 없다는 것은 **다른 이유**로 보고된다."""
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T12:00:00Z")
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,), forbidden=(AUTO_ASSIGN_ACTION,))

        response = _auto_assign(client)

        assert response.json()["refusal"] == "policy_forbids"
        assert _tasks(pg_admin) == []

    def test_a_policy_on_another_feature_does_not_open_this_one(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        """🔴 **위임은 기능별이다.** 점주가 *발주*(F07)에 대해 허용한 것이 *점검*(F02)으로
        새면, 점주는 자기가 허용한 적 없는 곳에서 시스템이 움직이는 것을 보게 된다."""
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T12:00:00Z")
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,), feature_id="F07")

        assert _auto_assign(client).json()["refusal"] == "policy_absent"
        assert _tasks(pg_admin) == []

    def test_nobody_on_duty_is_its_own_reason(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))

        assert _auto_assign(client).json()["refusal"] == "no_candidate"
        assert _tasks(pg_admin) == []

    def test_a_morning_only_shift_is_not_a_closing_candidate(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_MORNING, start="2026-08-25T00:00:00Z", end="2026-08-25T06:00:00Z")

        assert _auto_assign(client).json()["refusal"] == "no_candidate"
        assert _tasks(pg_admin) == []

    def test_a_member_who_left_is_not_a_candidate(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        """🔴 **나간 사람에게 배정하면 그 업무는 사라진다** — 미이행이 되는 것이 아니라
        아무 화면에도 안 뜨면서 목록에는 남는다. 그래서 후보를 **거르고**, 뒤에서 막지
        않는다: 뒤에서 막으면 `PermissionDenied` 가 되어 *"점주에게 권한이 없다"* 로
        읽히는데 사실은 *"오늘 맡길 사람이 없다"* 다."""
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_LEFT, start="2026-08-25T06:00:00Z", end="2026-08-25T12:00:00Z")

        assert _auto_assign(client).json()["refusal"] == "no_candidate"
        assert _tasks(pg_admin) == []


class TestTheAssignmentLandsWithItsReason:
    def test_the_person_who_stays_latest_gets_it_and_the_row_says_why(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_MORNING, start="2026-08-25T00:00:00Z", end="2026-08-25T10:00:00Z")
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T14:00:00Z")

        response = _auto_assign(client)

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "assigned"
        rows = _tasks(pg_admin)
        assert len(rows) == 1
        assert rows[0]["assignee_id"] == _STAFF_CLOSER
        assert rows[0]["assignment_origin"] == "auto"
        # 🔒 근거가 **그 사람의 근무 구간**을 가리킨다. "auto" 만 적혀 있고 왜인지 없으면
        #    점주는 그것을 검증할 수 없다.
        assert rows[0]["assignment_basis"].startswith("shift:")
        assert "14:00" in rows[0]["assignment_basis"]

    def test_a_hand_written_task_stays_manual(self, client: TestClient, pg_admin: Any) -> None:
        """🔒 사람이 고른 것이 자동배정으로 보고되면 화면 전체가 거짓말이 된다."""
        response = client.post(
            "/v1/staff-tasks",
            headers={"Authorization": "Bearer owner"},
            json={
                "storeId": DB_STORE_A,
                "assigneeId": _STAFF_CLOSER,
                "title": "직접 지시",
                "dueAt": _DUE.isoformat(),
            },
        )

        assert response.status_code == 201, response.text
        rows = _tasks(pg_admin)
        assert rows[0]["assignment_origin"] == "manual"
        assert rows[0]["assignment_basis"] is None

    def test_the_envelope_counts_what_the_system_assigned(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        """🔒 화면이 `tasks` 를 다시 세지 않게 서버가 센다 — 서버가 거른 창과 화면이 받은
        목록이 어긋나면 그 숫자는 조용히 거짓이 된다."""
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T14:00:00Z")
        assert _auto_assign(client).json()["status"] == "assigned"

        envelope = client.get(
            f"/v1/operations/daily-status?store_id={DB_STORE_A}&date={_BUSINESS_DATE}",
            headers={"Authorization": "Bearer owner"},
        )

        assert envelope.status_code == 200, envelope.text
        data = envelope.json()["data"]
        assert data["normal_summary"]["auto_assigned_tasks"] == 1
        assert [row["assignment_origin"] for row in data["tasks"]] == ["auto"]
        assert data["tasks"][0]["assignment_basis"].startswith("shift:")


class TestTheBoundariesAreEnforced:
    def test_staff_cannot_auto_assign(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T14:00:00Z")

        assert _auto_assign(client, "staff").status_code == 403
        assert _tasks(pg_admin) == []

    def test_an_auditor_cannot_auto_assign(self, client: TestClient, app_conn_factory: Any) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))

        assert _auto_assign(client, "auditor").status_code == 403

    def test_another_tenants_store_is_refused_and_writes_nothing(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        """🥇 **대조 호출을 단언의 일부로 둔다.** `status >= 400` 만 보면 검증(422)에 막힌
        것을 거부로 오독한다([[4xx-without-reaching-authz]])."""
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        _shift(pg_admin, _STAFF_CLOSER, start="2026-08-25T06:00:00Z", end="2026-08-25T14:00:00Z")

        own = _auto_assign(client)
        foreign = _auto_assign(client, store_id=DB_STORE_B)

        assert own.status_code == 200, own.text
        assert foreign.status_code in {401, 403, 404}, foreign.text
        assert own.status_code != foreign.status_code
        assert _tasks(pg_admin, DB_TENANT_B) == []

    def test_a_naive_due_time_is_rejected(
        self, client: TestClient, pg_admin: Any, app_conn_factory: Any
    ) -> None:
        _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
        response = client.post(
            "/v1/staff-tasks/auto-assign",
            headers={"Authorization": "Bearer owner"},
            json={"storeId": DB_STORE_A, "title": "마감 점검", "dueAt": "2026-08-25T09:00:00"},
        )
        assert response.status_code == 422, response.text
        assert _tasks(pg_admin) == []

    def test_the_request_cannot_name_an_assignee(self, client: TestClient) -> None:
        """🔒 담당자를 받으면 *"자동배정인데 사람이 고른 것"* 이 되고, `origin='auto'` 라는
        기록이 거짓이 된다. `extra="forbid"` 가 그것을 막는다."""
        response = client.post(
            "/v1/staff-tasks/auto-assign",
            headers={"Authorization": "Bearer owner"},
            json={
                "storeId": DB_STORE_A,
                "title": "마감 점검",
                "dueAt": _DUE.isoformat(),
                "assigneeId": _STAFF_MORNING,
            },
        )
        assert response.status_code == 422, response.text


class TestTheContractLivesInTheSchema:
    """🥇 **코드가 아니라 스키마가 지킨다.** 코드로만 막으면 다음 경로가 그것을 우회한다.

    ⚠️ `_seed` 를 받는다 — 테넌트·매장이 없으면 FK 위반으로 죽어서, 우리가 세려던
       `CheckViolation` 대신 **다른 이유로** 빨개진다(그러면 이 검사는 아무것도 증명하지
       못하면서 초록이 될 수도 있다).
    """

    def test_an_auto_row_without_a_reason_is_rejected_by_the_database(
        self, _seed: None, pg_admin: Any
    ) -> None:
        with pytest.raises(CheckViolation):
            pg_admin.execute(
                "INSERT INTO staff_tasks(id,tenant_id,store_id,assignee_id,title,status,"
                "assignment_origin,assignment_basis) VALUES (%s,%s,%s,%s,'근거 없는 자동',"
                "'todo','auto',NULL)",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, _STAFF_CLOSER),
            )

    def test_a_manual_row_carrying_a_reason_is_rejected_too(
        self, _seed: None, pg_admin: Any
    ) -> None:
        """⚠️ 반대 방향도 막는다 — 한쪽만 막으면 나머지 한쪽이 조용히 쌓인다."""
        with pytest.raises(CheckViolation):
            pg_admin.execute(
                "INSERT INTO staff_tasks(id,tenant_id,store_id,assignee_id,title,status,"
                "assignment_origin,assignment_basis) VALUES (%s,%s,%s,%s,'사람이 고른 것',"
                "'todo','manual','shift:x/y')",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, _STAFF_CLOSER),
            )

    def test_an_unknown_origin_is_rejected(self, _seed: None, pg_admin: Any) -> None:
        with pytest.raises(CheckViolation):
            pg_admin.execute(
                "INSERT INTO staff_tasks(id,tenant_id,store_id,assignee_id,title,status,"
                "assignment_origin) VALUES (%s,%s,%s,%s,'모르는 출처','todo','agent')",
                (str(uuid4()), DB_TENANT_A, DB_STORE_A, _STAFF_CLOSER),
            )


def test_the_business_day_is_seoul_not_utc(
    client: TestClient, pg_admin: Any, app_conn_factory: Any
) -> None:
    """🔴 **KST 자정 경계.** 서울 00:00 마감은 UTC 로 전날 15:00 이다 — 근무표를 UTC 날짜로
    찾으면 **하루 전** 사람을 고르거나 아무도 못 찾는다. 그리고 그 어긋남은 KST 00~09 시에만
    나타나므로 낮에 확인하면 영원히 정상으로 보인다([[timezone-boundary-defects]]).
    """
    _policy(app_conn_factory, allowed=(AUTO_ASSIGN_ACTION,))
    # 서울 8/25 의 근무 — UTC 로는 8/24 저녁부터다.
    pg_admin.execute(
        "INSERT INTO work_sessions(id,tenant_id,store_id,session_id,staff_id,work_date,"
        "planned_start,planned_end,source) VALUES (%s,%s,%s,'late','" + _STAFF_CLOSER + "',"
        "%s,%s,%s,'schedule')",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _BUSINESS_DATE,
            "2026-08-25T12:00:00Z",
            "2026-08-25T16:00:00Z",
        ),
    )

    # 서울 8/26 00:30 = UTC 8/25 15:30 → **서울 영업일 8/26** 이므로 8/25 근무표에 없다.
    next_day = _auto_assign(client, due_at=datetime(2026, 8, 25, 15, 30, tzinfo=UTC))
    # 서울 8/25 23:30 = UTC 8/25 14:30 → 여전히 8/25 다.
    same_day = _auto_assign(client, due_at=datetime(2026, 8, 25, 14, 30, tzinfo=UTC))

    assert next_day.json()["refusal"] == "no_candidate", next_day.text
    assert same_day.json()["status"] == "assigned", same_day.text
    assert _tasks(pg_admin)[0]["assignment_origin"] == "auto"
