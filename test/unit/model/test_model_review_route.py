"""근거 대조 모델은 별도 frozen 슬롯을 지난다 — review 라우트 (PLAN_46 Phase 3).

**왜 라우트를 늘렸나.** 골격은 "run 하나 = 모델 하나"다 — `gateway.py`가
`selected_model != identity.model_name`이면 차단하고, `allowed_models`도 한 개다.
도너는 반대로 **검토자가 판정자와 달라야 한다**고 요구한다(설계서 7.1):
같은 모델이 같은 컨텍스트로 자기 판정을 검토하면 통과율만 올라가고 게이트가 무력해진다.

두 불변식 다 옳다. 독립적으로 설계됐을 뿐이다. 그래서 **필드를 지어내지 않고 계약을
넓힌다** — `embedding`이 이미 같은 모양의 별도 frozen 슬롯이라(`policy.embedding_model`)
`review`를 셋째 라우트로 둔다. 발명이 아니라 선례 확장이다.

🔒 **독립성은 게이트웨이가 강제한다.** 도너는 `Settings` validator로 config 시점에만
막았는데, 설정 출처가 둘이면(F-9) 그 검증을 우회할 수 있다. 런타임 경계에서 막아야
"프롬프트가 아니라 코드로 강제"가 성립한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import (
    ModelDecision,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.infrastructure.model.gateway import StaticModelGateway

_ANALYST = "deepseek-chat"
_REVIEWER = "deepseek-reasoner"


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
        model_name=_ANALYST,
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_version="pv1",
        okf_commit_sha="",
        ruleset_version="r1",
    )


def _request(**kw: Any) -> ModelRequest:
    base: dict[str, Any] = dict(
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
        raw_payload={"prompt": "claim과 원문을 대조"},
        model_route="review",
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
    base.update(kw)
    return ModelRequest(**base)


def _policy(**kw: Any) -> PolicySnapshot:
    base: dict[str, Any] = dict(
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
        allowed_models=(_ANALYST, _REVIEWER),
        review_provider="deepseek",
        review_model=_REVIEWER,
    )
    base.update(kw)
    return PolicySnapshot(**base)


def _usage(model: str) -> ModelUsage:
    return ModelUsage(
        input_tokens=80,
        output_tokens=4,
        model_name=model,
        latency_ms=9,
        estimated_cost_krw=1,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )


def _gateway(**kw: Any) -> StaticModelGateway:
    base: dict[str, Any] = dict(
        provider=lambda _p: ("근거 있음", _usage(_ANALYST)),
        provider_name="deepseek",
        model_name=_ANALYST,
        review_provider=lambda _p: ("GROUNDED", _usage(_REVIEWER)),
        review_provider_name="deepseek",
        review_model_name=_REVIEWER,
    )
    base.update(kw)
    return StaticModelGateway(**base)


_BUDGET = TokenBudget(max_input_tokens=10_000, max_output_tokens=1_000, max_cost_krw=1_000)


def test_a_review_call_uses_the_review_slot_not_the_identity_model() -> None:
    """🚨 근거 대조는 판정에 쓴 모델이 아니라 review 슬롯으로 간다."""
    seen: list[str] = []

    gateway = _gateway(
        provider=lambda _p: seen.append("analyst") or ("x", _usage(_ANALYST)),  # type: ignore[func-returns-value]
        review_provider=lambda _p: seen.append("review") or ("GROUNDED", _usage(_REVIEWER)),  # type: ignore[func-returns-value]
    )

    result = gateway.complete(_request(), _policy(), _BUDGET)

    assert result.decision is not ModelDecision.BLOCK, result.reason
    assert seen == ["review"]


@pytest.mark.security
def test_a_review_call_is_blocked_when_the_policy_has_no_review_slot() -> None:
    """🔒 review 슬롯이 frozen 정책에 없으면 **차단**한다 — identity로 조용히 되돌아가지 않는다.

    되돌아가면 판정자가 자기 판정을 검토하게 되고, 그게 정확히 막으려던 상태다.
    """
    result = _gateway().complete(
        _request(), _policy(review_provider=None, review_model=None), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK
    # ⚠️ 사유를 **정확히** 고정한다. "BLOCK이면 통과"로 두면 하류 검사가 우연히 막아준
    #    경우와 구분하지 못한다(뮤테이션 M14 실측: 슬롯 검사를 지워도 provider 비교가
    #    대신 막아 테스트가 빠져나갔다).
    assert result.reason == "review route missing from frozen policy"


@pytest.mark.security
def test_a_reviewer_identical_to_the_analyst_is_blocked() -> None:
    """🔒 검토자가 판정자와 같으면 차단한다 — 자기 평가는 통과율만 올린다(설계서 7.1).

    도너는 `Settings` validator로 config 시점에만 막았다. 설정 출처가 둘이면(F-9)
    그 검증을 우회할 수 있으므로 **런타임 경계**에서 막는다.
    """
    result = _gateway(review_model_name=_ANALYST).complete(
        _request(), _policy(review_model=_ANALYST), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "review model must differ from the identity model"


@pytest.mark.security
def test_a_review_model_outside_allowed_models_is_blocked() -> None:
    """🔒 review 슬롯도 `allowed_models`를 지킨다 — 별도 라우트가 정책 우회로가 아니다."""
    result = _gateway().complete(_request(), _policy(allowed_models=(_ANALYST,)), _BUDGET)

    assert result.decision is ModelDecision.BLOCK


@pytest.mark.security
def test_a_review_provider_outside_the_allowlist_is_blocked() -> None:
    """🔒 provider allowlist는 라우트와 무관하게 적용된다."""
    result = _gateway(review_provider_name="other").complete(
        _request(), _policy(review_provider="other"), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK


def test_an_identity_call_still_uses_the_identity_slot() -> None:
    """기존 경로가 그대로다 — 라우트를 늘려도 기본 경로는 변하지 않는다."""
    seen: list[str] = []

    gateway = _gateway(
        provider=lambda _p: seen.append("analyst") or ("판정", _usage(_ANALYST)),  # type: ignore[func-returns-value]
        review_provider=lambda _p: seen.append("review") or ("x", _usage(_REVIEWER)),  # type: ignore[func-returns-value]
    )

    result = gateway.complete(_request(model_route="identity"), _policy(), _BUDGET)

    assert result.decision is not ModelDecision.BLOCK, result.reason
    assert seen == ["analyst"]
