"""도구 호출이 게이트웨이 경계를 지난다 — PLAN_45 Phase 3.1.

**왜 포트를 넓혔나.** 도너 엔진은 deepagents ReAct 루프다. 모델이 도구 호출을 돌려주지
못하면 retrieval·signal·execute 툴이 **한 번도 발화하지 않는다** — 엔진이 통째로 무력하다.
그런데 골격 `ModelGateway` 경로에는 도구 호출이 흐를 자리가 없었다(실측 2026-08-14):

    Provider = Callable[[Mapping], str | tuple[str, ModelUsage]]
    ModelResult(output_ref: str | None, structured_output: AgentDecision | None)

우회(도너가 provider를 직접 호출)는 privacy·예산·감사를 통째로 건너뛰므로 배제했다.
게이트웨이가 유일한 경계라면 도구 호출도 **그 경계를 지나야** 한다.

여기서 고정하는 것:

1. 도구 호출이 provider→게이트웨이→`ModelResult`로 **손실 없이** 건너온다
2. 🔒 BLOCK이면 도구 호출이 **비어 있다** — 차단이 도구 호출을 흘리면 차단이 아니다
3. 계약 밖 형태는 조용히 버리지 않고 **차단**한다(무음 손실 금지)
4. 도구 호출은 **요청이지 허가가 아니다** — 인가는 `ToolPolicyGateway`가 한다
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelToolCall,
    ModelUsage,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.infrastructure.model.gateway import StaticModelGateway

_CALL = ModelToolCall(name="grant_api_fetch", arguments={"region": "seoul"}, call_id="call-1")


def _identity() -> RuntimeIdentity:
    return RuntimeIdentity(
        tenant_id="t1",
        store_id=None,
        actor_id="a",
        actor_role="owner",
        session_id="s",
        thread_id="th",
        run_id="r",
        trace_id="tr",
        event_id="e",
        idempotency_key="ik",
        graph_version="g1",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version="p1",
        agent_version="a1",
        model_name="deepseek-chat",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_version="pv1",
        okf_commit_sha="",
        ruleset_version="r1",
    )


def _request() -> ModelRequest:
    return ModelRequest(
        request_id="req1",
        identity=_identity(),
        purpose="manual_check",
        data_class="public",
        pii_categories=(),
        consent_refs=(),
        legal_basis="contract",
        redaction_profile="none",
        trace_policy="metrics_only",
        eval_sampling_policy="none",
        retention_class="short",
        provider_allowlist=("deepseek",),
        model_policy_version="mp1",
        prompt_ref="pr1",
        raw_payload={"prompt": "지원금 공고 확인"},
        privacy_decision=PrivacyDecision(
            decision_id="pd1",
            request_id="req1",
            purpose="manual_check",
            data_class="public",
            allowed_provider_transfer=True,
            redaction_profile="none",
            trace_policy="metrics_only",
            legal_basis="contract",
            consent_refs=(),
            policy_version="pv1",
            data_classification_row_id="DCM-000",
            data_classification_policy_ref="dc1",
        ),
    )


def _policy() -> PolicySnapshot:
    return PolicySnapshot(
        tenant_id="t1",
        snapshot_hash="h",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        provider_allowlist=("deepseek",),
        delegation_policy_ref="delegation-policy:test-default",
        delegation_policy_version=1,
        delegation_policy_hash="d" * 64,
        compiled_authorization_digest="sha256:" + ("e" * 64),
        revocation_epoch=0,
        allowed_models=("deepseek-chat",),
    )


def _usage() -> ModelUsage:
    return ModelUsage(
        input_tokens=100,
        output_tokens=20,
        model_name="deepseek-chat",
        latency_ms=12,
        estimated_cost_krw=1,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )


def _complete(response: Any, *, provider_name: str = "deepseek") -> Any:
    gateway = StaticModelGateway(
        provider=lambda _payload: response,
        provider_name=provider_name,
        model_name="deepseek-chat",
    )
    budget = TokenBudget(
        max_input_tokens=1_000_000, max_output_tokens=200_000, max_cost_krw=100_000
    )
    return gateway.complete(_request(), _policy(), budget)


def test_tool_calls_survive_the_gateway_boundary() -> None:
    """도구 호출이 provider에서 ModelResult까지 그대로 건너온다."""
    result = _complete(("", _usage(), (_CALL,)))

    assert result.decision is not ModelDecision.BLOCK, result.reason
    assert result.tool_calls == (_CALL,)
    assert result.tool_calls[0].arguments == {"region": "seoul"}


def test_two_tuple_providers_keep_working_with_no_tool_calls() -> None:
    """도구 호출이 없는 provider는 기존 2-튜플 그대로다 — ReAct가 아닌 경로를 깨지 않는다."""
    result = _complete(("제안", _usage()))

    assert result.decision is not ModelDecision.BLOCK, result.reason
    assert result.tool_calls == ()


@pytest.mark.security
def test_blocked_call_never_carries_tool_calls() -> None:
    """🔒 allowlist 밖 provider는 차단된다 — 도구 호출이 함께 새어나오면 차단이 무의미하다."""
    result = _complete(("", _usage(), (_CALL,)), provider_name="openai")

    assert result.decision is ModelDecision.BLOCK
    assert result.tool_calls == ()


@pytest.mark.security
@pytest.mark.parametrize(
    ("bad", "match"),
    [
        ([_CALL], "must be a tuple"),
        ((("grant_api_fetch", {}, "c1"),), "must be ModelToolCall"),
        ((ModelToolCall(name="", arguments={}, call_id="c1"),), "tool name"),
        ((ModelToolCall(name="t", arguments="nope", call_id="c1"),), "mapping"),
        ((ModelToolCall(name="t", arguments={}, call_id=""),), "call id"),
    ],
    ids=["list", "raw_tuple", "blank_name", "str_args", "blank_id"],
)
def test_malformed_tool_calls_are_blocked_not_silently_dropped(bad: Any, match: str) -> None:
    """계약 밖 도구 호출은 **차단**한다.

    조용히 버리면 에이전트가 "모델이 아무것도 안 했다"로 읽고 루프를 끝낸다 —
    무음 손실은 오답을 정답처럼 보이게 한다.
    """
    result = _complete(("", _usage(), bad))

    assert result.decision is ModelDecision.BLOCK
    assert match in (result.reason or "")
    assert result.tool_calls == ()


def test_tool_calls_are_a_request_not_an_authorization() -> None:
    """🔒 게이트웨이는 도구 호출을 **전달**할 뿐 인가하지 않는다.

    모델이 정책에 없는 이름을 지어내도 게이트웨이는 그것을 그대로 돌려준다 —
    막는 것은 `ToolPolicyGateway`다. 여기서 거르면 인가 지점이 둘로 갈라진다.
    """
    invented = ModelToolCall(name="wire_transfer", arguments={"krw": 10_000_000}, call_id="c9")

    result = _complete(("", _usage(), (invented,)))

    assert result.tool_calls == (invented,)  # 전달됨 — 실행 인가는 여기가 아니다
