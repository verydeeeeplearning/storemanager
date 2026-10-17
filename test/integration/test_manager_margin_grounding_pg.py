"""P71-F025: 실제 정본 마진 조회 결과가 설명 근거 대조의 근거가 된다."""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import ToolMessage
from src.domain.services.margin_explanation import render_margin_claim_text
from src.infrastructure.agents.tools.manager_margin_grounding import (
    MarginClaimArgument,
    collect_margin_evidence,
    withheld_margin_response,
)

from test.integration.test_manager_read_tools_pg import _adapter
from test.integration.test_manager_work_sources_pg import work_sources as _existing_work_sources

pytestmark = [pytest.mark.integration, pytest.mark.security]
work_sources = _existing_work_sources


def _state(adapter: Any, tool: str) -> dict[str, Any]:
    content = adapter.call(tool, {"business_date": "2026-07-14"}, f"{tool}-1")
    return {"messages": [ToolMessage(content=content, tool_call_id=f"{tool}-1", name=tool)]}


def _claims(margin: int) -> tuple[list[MarginClaimArgument], str]:
    ref = "margin-day:2026-07-14"
    return (
        [MarginClaimArgument(claim_key="direct_cost_margin_krw", value=margin, evidence_ref=ref)],
        render_margin_claim_text("direct_cost_margin_krw", margin),
    )


def _with_coverage(state: dict[str, Any], coverage: str) -> dict[str, Any]:
    message = state["messages"][0]
    body = json.loads(message.content)
    body["coverage"] = coverage
    return {"messages": [message.model_copy(update={"content": json.dumps(body)})]}


@pytest.mark.parametrize("tool", ["manager_margin_evidence", "manager_margin_compute"])
def test_real_projection_grounds_the_canonical_margin_and_withholds_a_different_number(
    work_sources: Any, app_conn_factory: Any, tool: str
) -> None:
    adapter, _ = _adapter(work_sources, app_conn_factory, day=False)
    state = _state(adapter, tool)
    body = json.loads(state["messages"][0].content)
    data = body["data"]
    margin = data["total_sales_krw"] - data["total_direct_ingredient_cost_krw"]

    evidence = collect_margin_evidence(state["messages"])
    assert [item.evidence_ref for item in evidence] == ["margin-day:2026-07-14"]
    assert evidence[0].facts["direct_cost_margin_krw"] == margin
    assert evidence[0].stale is (body["coverage"] == "stale")

    claims, sentence = _claims(margin)
    # 이 픽스처의 원천 시각은 실제 시계 기준으로 낡아질 수 있다. 실제 coverage가 complete가
    # 아니면 숫자가 맞아도 보류돼야 하고, 숫자 대조는 coverage를 complete로 고정해 확인한다.
    raw = withheld_margin_response(state, sentence, claims)
    if body["coverage"] == "complete":
        assert raw is None
    else:
        assert raw is not None and json.loads(raw)["status"] == "withheld"

    fresh = _with_coverage(state, "complete")
    assert withheld_margin_response(fresh, sentence, claims) is None
    wrong, wrong_sentence = _claims(margin + 1)
    withheld = json.loads(withheld_margin_response(fresh, wrong_sentence, wrong) or "{}")
    assert withheld["status"] == "withheld"
    assert withheld["reason_codes"] == ["numeric_mismatch"]
