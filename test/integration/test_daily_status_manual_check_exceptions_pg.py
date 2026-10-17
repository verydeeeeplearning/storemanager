"""일일 운영 요약의 점검 예외는 **지금 판정**을 따른다. 실 Postgres (P71 fixops 과제 1).

## 이 파일이 지키는 것

`manual_checks.status` 는 append-only 증빙의 제출 상태라 언제나 `received` 다. 사람이 내린
판정은 `manual_check_judgments` 에 따로 쌓이고, 판정의 정본은
`latest_manual_check_judgment`·`effective_manual_check_status` 다.

일일 봉투의 `manual_checks[].status` 는 이미 정본 함수를 쓴다. 그러나 점주 예외 목록
(`owner_exceptions`)의 `manual_check_incomplete` 는 증빙 행의 원본 상태를 읽으면
`FAIL`/`INVALID` 가 절대 나올 수 없다. 이 경우 점주가 FAIL 로 판정한 점검이 예외 목록과
알림 필요 여부(`manager_notification_required`)에서 빠진다.

같은 봉투 안의 두 칸(`manual_checks[].status` 와 `owner_exceptions`)이 같은 점검에 대해
   같은 답을 하는지를 함께 단언한다. 한쪽만 보면 다른 쪽의 어긋남이 가려진다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import (
    DAILY_MANUAL_CHECK_EXCEPTION_KIND,
    PostgresOperationsService,
)

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "owner-a"
_BUSINESS_DATE = "2026-06-25"
_NOW = datetime(2026, 6, 25, 10, 0, tzinfo=UTC)


@pytest.fixture
def _owner_store(pg_admin: Any) -> None:
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s, %s, %s, %s, 'owner', 'active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )


@pytest.fixture
def api(_owner_store: None, app_conn_factory: Any) -> tuple[TestClient, PostgresOperationsService]:
    owner = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    service = PostgresOperationsService(app_conn_factory, now=lambda: _NOW)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: owner,
        operations_service=service,
    )
    return TestClient(app), service


def _submit(pg_admin: Any, *, manual_id: str) -> str:
    """제출만 된 점검(`received`)을 하나 넣는다. 사진 경로는 열람 시험이 아니라 형식만 맞춘다."""
    check_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO manual_checks("
        "id, tenant_id, store_id, manual_id, submitted_by, photo_object_path, "
        "captured_at, received_at, content_sha256, status) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'received')",
        (
            check_id,
            DB_TENANT_A,
            DB_STORE_A,
            manual_id,
            str(uuid4()),
            f"{DB_TENANT_A}/{DB_STORE_A}/{check_id}.jpg",
            datetime(2026, 6, 25, 3, 0, tzinfo=UTC),
            datetime(2026, 6, 25, 9, 58, tzinfo=UTC),
            "0" * 64,
        ),
    )
    return check_id


def _judge(
    service: PostgresOperationsService, check_id: str, judgment: str, key: str, note: str | None
) -> None:
    owner = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    service.judge_manual_check(
        owner, check_id=check_id, judgment=judgment, idempotency_key=key, note=note
    )


def _daily(client: TestClient) -> dict[str, Any]:
    response = client.get(
        "/v1/operations/daily-status",
        headers={"Authorization": "Bearer owner"},
        params={"store_id": DB_STORE_A, "date": _BUSINESS_DATE},
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _manual_exceptions(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        item["source_ref"]: item
        for item in body["data"]["owner_exceptions"]
        if item["kind"] == DAILY_MANUAL_CHECK_EXCEPTION_KIND
    }


@pytest.mark.parametrize("judgment", ["FAIL", "INVALID"])
def test_a_failed_or_invalid_judgment_reaches_the_owner_exceptions(
    api: tuple[TestClient, PostgresOperationsService], pg_admin: Any, judgment: str
) -> None:
    client, service = api
    check_id = _submit(pg_admin, manual_id="close-kitchen")
    _judge(service, check_id, judgment, f"j-{judgment}", "냉장고 문이 열려 있다")

    body = _daily(client)

    shown = {item["id"]: item for item in body["data"]["manual_checks"]}
    assert shown[check_id]["status"] == judgment, "봉투의 점검 목록이 이미 판정을 따르지 않는다"
    exceptions = _manual_exceptions(body)
    ref = f"state:manual_checks:{check_id}"
    assert ref in exceptions, (
        "점주가 판정한 점검이 owner_exceptions 에 없다. 증빙 원본 상태(received)를 읽고 있다"
    )
    assert exceptions[ref]["status"] == judgment, "예외의 status 가 지금 판정이 아니다"
    assert body["data"]["manager_notification_required"] is True


def test_a_pass_judgment_is_not_an_exception(
    api: tuple[TestClient, PostgresOperationsService], pg_admin: Any
) -> None:
    """대조. 통과 판정은 예외가 아니다. 판정이 없는 제출(`received`)도 예외가 아니다."""
    client, service = api
    passed = _submit(pg_admin, manual_id="open-hall")
    pending = _submit(pg_admin, manual_id="close-hall")
    _judge(service, passed, "PASS", "j-pass", None)

    body = _daily(client)

    assert _manual_exceptions(body) == {}
    assert body["data"]["manager_notification_required"] is False
    shown = {item["id"]: item["status"] for item in body["data"]["manual_checks"]}
    assert shown == {passed: "PASS", pending: "received"}


def test_a_recheck_resolved_to_pass_leaves_the_exceptions(
    api: tuple[TestClient, PostgresOperationsService], pg_admin: Any
) -> None:
    """재확인(INVALID) 뒤 통과(PASS)가 최신이면 예외에서 빠진다. 반대로 INVALID 만 있으면 남는다."""
    client, service = api
    resolved = _submit(pg_admin, manual_id="open-kitchen")
    still_open = _submit(pg_admin, manual_id="close-kitchen")
    _judge(service, resolved, "INVALID", "r-1", "사진이 흐리다")
    _judge(service, resolved, "PASS", "r-2", "다시 찍어 확인했다")
    _judge(service, still_open, "INVALID", "o-1", "사진이 흐리다")

    body = _daily(client)

    exceptions = _manual_exceptions(body)
    assert set(exceptions) == {f"state:manual_checks:{still_open}"}
    assert exceptions[f"state:manual_checks:{still_open}"]["status"] == "INVALID"


def test_the_evidence_watermark_moves_when_the_judgment_changes(
    api: tuple[TestClient, PostgresOperationsService], pg_admin: Any
) -> None:
    """근거 워터마크도 지금 판정을 따른다. 원본 상태만 쓰면 판정 전후의 워터마크가 같다."""
    client, service = api
    check_id = _submit(pg_admin, manual_id="close-kitchen")
    ref = f"state:manual_checks:{check_id}"

    before = {i["source_ref"]: i["watermark"] for i in _daily(client)["source_evidence"]}
    _judge(service, check_id, "FAIL", "w-1", None)
    after = {i["source_ref"]: i["watermark"] for i in _daily(client)["source_evidence"]}

    assert before[ref] != after[ref], "판정이 바뀌어도 근거 워터마크가 그대로다"
    assert after[ref].startswith("FAIL:")


def test_the_agent_sensor_and_tool_read_the_judgment_on_real_postgres(
    api: tuple[TestClient, PostgresOperationsService], pg_admin: Any, app_conn_factory: Any
) -> None:
    """에이전트 센서와 읽기 도구도 실 RLS 저장소에서 지금 판정을 읽는다(판정 표를 읽을 수 있다)."""
    from src.domain.interfaces.ports import ActionRiskTier
    from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
    from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry

    from test.builders import make_identity, make_sync_decision, make_tool_call

    _, service = api
    check_id = _submit(pg_admin, manual_id="close-kitchen")
    _judge(service, check_id, "FAIL", "agent-1", "냉장고 문이 열려 있다")
    repo = PostgresStateRepository(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    identity = make_identity(tenant_id=DB_TENANT_A, store_id=DB_STORE_A)

    sensor = CapabilitySensorRegistry(repo).resolve("exe01")
    assert sensor is not None
    facts = sensor.observe(identity, scope).facts
    assert [f for f in facts if "상태=FAIL" in f.text], "센서가 판정 대신 제출 상태를 싣는다"

    call = make_tool_call(
        "check_manual_submission",
        category="read",
        tier=ActionRiskTier.R1,
        identity=identity,
        arguments={"check_id": check_id},
    )
    result = ToolExecutionRegistry(repo).execute(call, scope, decision=make_sync_decision())
    assert result.success and result.trusted_projection is not None
    assert result.trusted_projection["check"]["status"] == "FAIL"
