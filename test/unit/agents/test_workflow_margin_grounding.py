"""Only a matching executed workflow receipt can ground a typed margin answer."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from src.domain.entities.store_workflow import withheld_notice
from src.domain.services.margin_explanation import render_margin_claim_text
from src.infrastructure.agents.tools.manager_margin_grounding import (
    MarginClaimArgument,
    withheld_margin_notice,
    withheld_margin_response,
)


def fixture():
    context = SimpleNamespace(
        identity=SimpleNamespace(tenant_id="tenant", store_id="store", run_id="agent")
    )
    result = {
        "run_id": "workflow-run",
        "tenant_id": "tenant",
        "store_id": "store",
        "agent_run_id": "agent",
        "workflow_id": "workflow",
        "revision": 1,
        "semantic_digest": "a" * 64,
        "business_date": "2026-10-24",
        "status": "completed",
        "result": {
            "status": "completed",
            "business_date": "2026-10-24",
            "verified": True,
            "reason_codes": [],
            "source_refs": ["sales:synthetic", "costs:synthetic"],
            "margin": {
                "total_sales_krw": 100000,
                "total_direct_ingredient_cost_krw": 30000,
                "total_direct_cost_margin_krw": 70000,
                "direct_cost_margin_rate": 0.7,
            },
            "margin_projection": {
                "schema_version": "manager-work-context.v1",
                "feature_id": "F05",
                "coverage": "complete",
                "data": {
                    "business_date": "2026-10-24",
                    "total_sales_krw": 100000,
                    "total_direct_ingredient_cost_krw": 30000,
                    "direct_cost_margin_rate": 0.7,
                    "source_refs": ["sales:synthetic", "costs:synthetic"],
                },
                "missing_inputs": [],
            },
        },
    }
    return context, result


def state(result, *, called=True):
    call = AIMessage(
        content="",
        tool_calls=[{"name": "manager_workflow", "args": {"action": "execute"}, "id": "execute"}],
    )
    tool = ToolMessage(content=json.dumps(result), name="manager_workflow", tool_call_id="execute")
    return {"messages": [call, tool] if called else [tool]}


def answer(value=70000):
    return render_margin_claim_text("direct_cost_margin_krw", value), [
        MarginClaimArgument(
            claim_key="direct_cost_margin_krw",
            value=value,
            evidence_ref="margin-day:2026-10-24",
        )
    ]


def test_matching_completed_workflow_grounds_existing_typed_claims():
    context, result = fixture()
    text, claims = answer()
    assert withheld_margin_response(state(result), text, claims, context=context) is None
    wrong, wrong_claims = answer(99999)
    raw = withheld_margin_response(state(result), wrong, wrong_claims, context=context)
    assert "numeric_mismatch" in json.loads(raw)["reason_codes"]


def test_synthetic_trial_never_grounds_live_margin_claims():
    context, result = fixture()
    trial = {
        "outcome": "trial",
        "simulation_only": True,
        "trial": {"simulation_only": True, "simulation_result": result["result"]},
    }
    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": "manager_workflow", "args": {"action": "trial"}, "id": "trial"}],
        ),
        ToolMessage(content=json.dumps(trial), name="manager_workflow", tool_call_id="trial"),
    ]
    text, claims = answer()
    response = withheld_margin_response({"messages": messages}, text, claims, context=context)
    assert json.loads(response)["status"] == "withheld"


@pytest.mark.parametrize(
    "key", ["tenant_id", "store_id", "agent_run_id", "business_date", "status"]
)
def test_workflow_receipts_for_another_context_or_inconsistent_result_fail_closed(key):
    context, result = fixture()
    result[key] = "other"
    text, claims = answer()
    raw = withheld_margin_response(state(result), text, claims, context=context)
    assert json.loads(raw)["status"] == "withheld"
    assert json.loads(raw)["retryable"] is False


def test_workflow_tool_without_its_execute_call_or_current_context_is_not_evidence():
    context, result = fixture()
    text, claims = answer()
    for current, runtime in [(state(result, called=False), context), (state(result), None)]:
        assert (
            json.loads(withheld_margin_response(current, text, claims, context=runtime))["status"]
            == "withheld"
        )


def test_withheld_workflow_blocks_even_free_answer_without_numeric_claims():
    context, result = fixture()
    result["status"] = result["result"]["status"] = "withheld"
    result["result"].update(verified=False, margin=None, reason_codes=["stale_evidence"])
    result["result"]["margin_projection"]["coverage"] = "stale"
    raw = withheld_margin_response(state(result), "마진이 정상입니다.", None, context=context)
    assert json.loads(raw)["retryable"] is False
    assert "stale_evidence" in json.loads(raw)["reason_codes"]
    assert (
        withheld_margin_response(
            state(result),
            "자료가 오래되었거나 빠진 내용이 있어 마진 결과를 확정하지 않았습니다.",
            None,
            context=context,
        )
        is None
    )


def test_changed_projection_or_undeclared_claims_do_not_publish():
    context, original = fixture()
    result = deepcopy(original)
    result["result"]["margin_projection"]["data"]["total_sales_krw"] = 200000
    text, claims = answer()
    assert (
        json.loads(withheld_margin_response(state(result), text, claims, context=context))["status"]
        == "withheld"
    )
    assert json.loads(withheld_margin_response(state(original), text, None, context=context))[
        "reason_codes"
    ] == ["no_claims"]


def inventory_receipt(status="completed", reasons=()):
    """PLAN_72 Phase 6: an inventory workflow result carries no margin evidence at all."""
    context, result = fixture()
    verified = status == "completed"
    result["status"] = status
    result["result"] = {
        "result_kind": "inventory_shortage",
        "status": status,
        "business_date": "2026-10-24",
        "verified": verified,
        "reason_codes": list(reasons),
        "margin": None,
        "shortage": {"count": 1, "as_of": "2026-10-25", "items": []} if verified else None,
        "source_refs": ["state:inventory_snapshots:1"],
        "answer_claims": [],
        "answer_text": "재주문 시점이 된 재고 품목은 1개입니다."
        if verified
        else withheld_notice("inventory_shortage", list(reasons)),
    }
    return context, result


def test_completed_inventory_workflow_is_not_margin_evidence_and_does_not_block():
    context, result = inventory_receipt()
    text = result["result"]["answer_text"]
    assert withheld_margin_response(state(result), text, None, context=context) is None


@pytest.mark.parametrize(
    ("kind", "reasons"),
    [
        ("inventory_shortage", ["stale_evidence"]),
        ("inventory_shortage", ["decision_unavailable"]),
        ("direct_cost_margin", ["decision_uncertain"]),
    ],
)
def test_withheld_workflow_accepts_only_the_engines_own_notice(kind, reasons):
    if kind == "inventory_shortage":
        context, result = inventory_receipt("withheld", reasons)
    else:
        context, result = fixture()
        result["status"] = result["result"]["status"] = "withheld"
        result["result"].update(verified=False, margin=None, reason_codes=reasons)
    notice = withheld_notice(kind, reasons)
    assert withheld_margin_response(state(result), notice, None, context=context) is None
    other = withheld_notice("direct_cost_margin", ["stale_evidence"])
    if other != notice:
        raw = withheld_margin_response(state(result), other, None, context=context)
        assert json.loads(raw)["retryable"] is False


def blocked_answer(result, context, text):
    """The answer tool's withheld reply, as the runner sees it after the model's free answer."""
    raw = withheld_margin_response(state(result), text, None, context=context)
    assert raw is not None
    reply = ToolMessage(content=raw, name="manager_answer", tool_call_id="answer")
    return [*state(result)["messages"], reply]


@pytest.mark.parametrize(
    ("kind", "reasons"),
    [
        ("inventory_shortage", ["decision_unavailable"]),
        ("inventory_shortage", ["stale_evidence"]),
        ("direct_cost_margin", ["stale_evidence"]),
    ],
)
def test_a_blocked_free_answer_reaches_the_owner_as_the_engines_own_notice(kind, reasons):
    # 2026-10-25 live run: a withheld inventory run whose free answer was blocked reached the
    # owner as the margin notice with incomplete_evidence instead of the Decision notice.
    if kind == "inventory_shortage":
        context, result = inventory_receipt("withheld", reasons)
    else:
        context, result = fixture()
        result["status"] = result["result"]["status"] = "withheld"
        result["result"].update(verified=False, margin=None, reason_codes=reasons)
    messages = blocked_answer(result, context, "결과는 보류입니다. 원천 대조는 끝났습니다.")

    assert withheld_margin_notice(messages) == withheld_notice(kind, reasons)


def test_an_owner_notice_outside_the_engines_fixed_notices_is_ignored():
    context, result = inventory_receipt("withheld", ["decision_unavailable"])
    messages = blocked_answer(result, context, "결과는 보류입니다.")
    body = json.loads(messages[-1].content)
    body["owner_notice"] = "발주를 바로 넣었습니다."
    messages[-1] = ToolMessage(
        content=json.dumps(body), name="manager_answer", tool_call_id="answer"
    )

    notice = withheld_margin_notice(messages)

    assert notice is not None and "발주를 바로 넣었습니다" not in notice
