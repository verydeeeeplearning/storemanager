"""통합 예외 브리핑의 순서·묶음·억제 정답 시험 - 실 Postgres (P71-F014).

기존 시험은 정렬, 상한, 중복 접기를 따로 확인한다. 사건 12건이 한꺼번에 들어왔을 때
점주가 보는 목록이 정답과 같은지, 그리고 어떤 사건도 이유 없이 사라지지 않는지는
확인하지 않았다. 이 파일은 합성 사건 12건을 심고 `/v1/manager/briefings/today` 응답을
사건 이름별 정답 목록과 대조한다.

사건 구성 (모두 같은 매장, 같은 기능이라 영향 범위 순위는 같다)

| 이름 | 심각도 | 주목 | 시한 | 원천 | 기대 |
|---|---|---|---|---|---|
| c01 | critical | immediate | +30분 | a1 | 결정 목록 1번 |
| c02 | attention | immediate | +2시간 | a2 | 시한 임박 1, 결정 목록 |
| c03 | attention | immediate | +5시간 | a3 | 시한 임박 2, 결정 목록 |
| c04 | info | decision | +1일 | dupA | c05 와 같은 원천이라 접힘 |
| c05 | urgent | decision | 없음 | dupA | 접힌 쪽보다 심각도가 높아 남음 |
| c06 | info | immediate | +3일 | dupB | 같은 원천 중 주목 수준이 높아 남음 |
| c07 | info | decision | 없음 | dupB | c06 과 같은 원천이라 접힘 |
| c08~c11 | info | decision | +4일, +5일, +6일, 없음 | n8~n11 | 비긴급 상한으로 억제 |
| c12 | info | digest | 없음 | n12 | 진행 중 목록 |

정답: 결정 목록은 c01, c02, c03, c06, c05 순서이고, 비긴급 상한(3건)으로 억제된 건수는 4,
중복으로 접힌 건수는 2다. 12건은 보인 6건과 억제 6건으로 정확히 나뉜다.

c05(urgent)는 주목 수준이 immediate 인 비긴급 3건(c02, c03, c06) 뒤에 놓인다. 상한이 이미 찬
뒤에도 urgent 가 남는지를 이 배치로 확인한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "exception-owner"
_NOW = datetime(2026, 10, 12, 3, 0, tzinfo=UTC)
_FRESHNESS = (
    '{"observed_at":"2026-10-12T02:50:00+00:00",'
    '"source_watermark":"w:1","stale_after":"2026-10-12T09:00:00+00:00"}'
)


def _case_id(number: int) -> str:
    return f"62000000-0000-0000-0000-{number:012d}"


# 이름, 심각도, 주목, 시한(지금부터), 원천
_CASES: tuple[tuple[int, str, str, timedelta | None, str], ...] = (
    (1, "critical", "immediate", timedelta(minutes=30), "a1"),
    (2, "attention", "immediate", timedelta(hours=2), "a2"),
    (3, "attention", "immediate", timedelta(hours=5), "a3"),
    (4, "info", "decision", timedelta(days=1), "dupA"),
    (5, "urgent", "decision", None, "dupA"),
    (6, "info", "immediate", timedelta(days=3), "dupB"),
    (7, "info", "decision", None, "dupB"),
    (8, "info", "decision", timedelta(days=4), "n8"),
    (9, "info", "decision", timedelta(days=5), "n9"),
    (10, "info", "decision", timedelta(days=6), "n10"),
    (11, "info", "decision", None, "n11"),
    (12, "info", "digest", None, "n12"),
)


def _insert_case(
    pg_admin: Any,
    *,
    number: int,
    severity: str,
    attention: str,
    due: timedelta | None,
    source: str,
) -> None:
    pg_admin.execute(
        "INSERT INTO manager_cases("
        " case_id,tenant_id,store_id,kind,feature_id,primary_capability_id,"
        " source_type,source_ref,source_fingerprint,goal_ref,title,severity,"
        " user_attention,next_user_action,owner_kind,owner_ref,due_at,confidence,"
        " confidence_basis,freshness,delivery_evidence_level,data_source_mode,"
        " effect_capability,lifecycle,version,opened_at,updated_at"
        ") VALUES (%s,%s,%s,'exception','F06','mon03','grant_event',%s,%s,'goal:g',%s,%s,"
        " %s,NULL,'agent','agent:manager',%s,0.9,'basis',%s::jsonb,'LOCAL_INTEGRATED','LIVE',"
        " 'INTERNAL_WRITE','detected',1,%s,%s)",
        (
            _case_id(number),
            DB_TENANT_A,
            DB_STORE_A,
            f"src:{source}",
            uuid4().hex + uuid4().hex,
            f"사건 {number:02d}",
            severity,
            attention,
            None if due is None else _NOW + due,
            _FRESHNESS,
            _NOW - timedelta(hours=1),
            _NOW - timedelta(minutes=10),
        ),
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A store')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    for number, severity, attention, due, source in _CASES:
        _insert_case(
            pg_admin,
            number=number,
            severity=severity,
            attention=attention,
            due=due,
            source=source,
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
        )
    )


def _briefing(client: TestClient) -> dict[str, Any]:
    response = client.get(
        "/v1/manager/briefings/today",
        headers={"Authorization": "Bearer owner"},
        params={"storeId": DB_STORE_A},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _ids(items: list[dict[str, Any]]) -> list[str]:
    return [item["case_id"] for item in items]


def test_twelve_exceptions_are_ordered_grouped_and_suppressed_as_expected(client) -> None:
    """순서, 묶음, 억제 건수가 정답 목록과 같다."""
    briefing = _briefing(client)

    assert _ids(briefing["decision_items"]) == [_case_id(n) for n in (1, 2, 3, 6, 5)]
    assert _ids(briefing["in_progress_items"]) == [_case_id(12)]
    summary = briefing["normal_summary"]
    assert summary["suppressed_nonurgent_decision_count"] == 4
    assert summary["suppressed_redundant_reminder_count"] == 2


def test_no_critical_or_urgent_exception_is_dropped_by_grouping_or_the_cap(client) -> None:
    """중대 예외는 중복 접기와 비긴급 상한에서 모두 살아남는다."""
    briefing = _briefing(client)
    shown = set(_ids(briefing["decision_items"]) + _ids(briefing["in_progress_items"]))

    assert _case_id(1) in shown, "critical 사건이 목록에서 사라졌습니다"
    # c05 는 접힌 c04 보다 심각도가 높다. 접힘의 승자가 낮은 쪽이면 urgent 가 사라진다.
    assert _case_id(5) in shown, "urgent 사건이 info 중복에 접혀 사라졌습니다"
    assert _case_id(4) not in shown
    severities = {
        item["case_id"]: item["severity"]
        for item in (*briefing["decision_items"], *briefing["in_progress_items"])
    }
    assert severities[_case_id(1)] == "critical"
    assert severities[_case_id(5)] == "urgent"


def test_the_two_near_deadline_exceptions_appear_before_later_ones(client) -> None:
    """시한이 임박한 두 사건이 같은 심각도의 더 늦은 사건보다 앞에 온다."""
    decision_ids = _ids(_briefing(client)["decision_items"])

    assert decision_ids.index(_case_id(2)) < decision_ids.index(_case_id(3))
    assert decision_ids.index(_case_id(3)) < decision_ids.index(_case_id(6))


def test_every_exception_is_either_shown_folded_or_counted_as_suppressed(client) -> None:
    """12건이 보인 건수, 접힌 건수, 억제 건수로 정확히 나뉜다. 조용히 사라진 건이 없다."""
    briefing = _briefing(client)
    summary = briefing["normal_summary"]

    shown = len(briefing["decision_items"]) + len(briefing["in_progress_items"])
    accounted = (
        shown
        + summary["suppressed_nonurgent_decision_count"]
        + summary["suppressed_redundant_reminder_count"]
    )
    assert accounted == len(_CASES)
    # 같은 사건이 두 카드로 나오지 않는다.
    all_ids = _ids(briefing["decision_items"]) + _ids(briefing["in_progress_items"])
    assert len(all_ids) == len(set(all_ids))
