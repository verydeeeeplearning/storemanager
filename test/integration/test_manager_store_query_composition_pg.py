"""실제 매니저 조립에서 모델이 매장 조회 도구로 질문 패널과 같은 답을 받는 경로 (P71-Q87).

모델 응답만 스크립트이고 그래프, 정책, 쿼터, 감사, 멤버십 범위, 조회 계산은 운영 조립 그대로다.
"""

import json
from uuid import uuid4

import pytest
from src.domain.interfaces.ports import ModelToolCall

from test.conftest import DB_STORE_B, DB_TENANT_B
from test.integration.test_manager_agent_composition_pg import (
    assert_policy_and_budget,
    drive,
    gateway_for,
)
from test.integration.test_manager_agent_composition_pg import (
    checkpoint_schema as checkpoint_schema,
)
from test.integration.test_manager_agent_composition_pg import (
    observed_graphs as observed_graphs,
)
from test.integration.test_manager_agent_composition_pg import (
    production as production,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration

DAY = "2026-07-14"


def _second_store(admin, tenant):
    store = str(uuid4())
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'둘째 지점','STORE_ACTIVE')",
        (store, tenant),
    )
    return store


def _script(first_call, second_text="조회 결과를 확인했습니다."):
    return [
        ("", (first_call,)),
        ("", (ModelToolCall("manager_answer", {"text": second_text}, "answer-one"),)),
        ("조회 결과로 답했습니다.", ()),
    ]


def test_owner_run_lists_every_store_of_the_tenant_and_nothing_of_another_tenant(production):
    _, _, _, _, _, context, env = production
    admin, tenant = env["admin"], context.identity.tenant_id
    second = _second_store(admin, tenant)
    admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'타사 지점')",
        (str(uuid4()), DB_TENANT_B),
    )
    gateway, calls = gateway_for(
        production,
        _script(ModelToolCall("manager_store_query", {"kind": "store_list"}, "store-list")),
    )
    assert drive(production, gateway).termination_reason == "completed"
    second_request = json.dumps(calls[1], ensure_ascii=False)
    assert second in second_request and "둘째 지점" in second_request
    assert context.identity.store_id in second_request
    assert "타사 지점" not in second_request
    assert_policy_and_budget(production, gateway, calls, {"manager_store_query", "manager_answer"})
    audit = json.dumps(
        admin.execute(
            "SELECT diff_ref FROM audit_log WHERE action LIKE 'tool_policy.%'"
        ).fetchall(),
        ensure_ascii=False,
    )
    assert "manager_store_query" in audit and "둘째 지점" not in audit


def test_margin_for_a_named_store_carries_the_panel_computation_and_evidence(production):
    _, _, _, _, _, context, env = production
    admin, tenant, store = env["admin"], context.identity.tenant_id, context.identity.store_id
    admin.execute("UPDATE menu_costs SET effective_from=%s WHERE tenant_id=%s", (DAY, tenant))
    admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "business_date,ingested_at) VALUES (%s,%s,%s,'2026-07-14T09:30:00Z','menu-coffee',10,"
        "40000,10,'pos',%s,now())",
        (str(uuid4()), tenant, store, DAY),
    )
    gateway, calls = gateway_for(
        production,
        _script(
            ModelToolCall(
                "manager_store_query",
                {"kind": "store_margin", "store_ids": [store], "business_date": DAY},
                "store-margin",
            )
        ),
    )
    assert drive(production, gateway).termination_reason == "completed"
    second_request = json.dumps(calls[1], ensure_ascii=False)
    assert "공헌이익률 = (매출 − 직접원가) ÷ 매출" in second_request
    assert "70.0%" in second_request


def test_a_store_of_another_tenant_named_by_the_model_is_refused_without_a_trace(production):
    _, _, _, _, _, context, env = production
    gateway, calls = gateway_for(
        production,
        _script(
            ModelToolCall(
                "manager_store_query",
                {"kind": "store_margin", "store_ids": [DB_STORE_B], "business_date": DAY},
                "foreign-store",
            )
        ),
    )
    assert drive(production, gateway).termination_reason == "completed"
    second_request = json.dumps(calls[1], ensure_ascii=False)
    assert "foreign_store" in second_request
    # 거절은 매장 이름도, 근거 표도 싣지 않는다. 호출 인자의 id만 요청에 남는다.
    assert "B1" not in second_request and "공헌이익률 =" not in second_request
    assert_policy_and_budget(production, gateway, calls, {"manager_store_query", "manager_answer"})
