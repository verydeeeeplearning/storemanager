"""감사 F-A 회귀: ModelUsage 실측 — provider가 토큰/지연/비용을 실제로 채운다.

기존엔 gateway가 input/output_tokens·latency_ms·estimated_cost_krw를 0으로 하드코딩해
cost 게이트·budget·관측이 무력화됐다. 이 테스트는 (1) pricing 환산, (2) DeepSeek provider가
응답의 usage_metadata를 (text, ModelUsage)로 반환, (3) gateway가 그 usage를 ModelResult에 전달,
(4) str-반환 legacy provider도 정규화(하위호환)됨을 강제한다. 네트워크 0(client 주입).

PLAN_70 Phase 2 P-b: 위 (2)·(3)은 OpenAI 텍스트 provider로 검증했으나
운영 텍스트 provider는 DeepSeek이다. 계측 계약은 같으므로 운영 provider로 다시 썼다.
"""

import logging
from dataclasses import replace
from types import SimpleNamespace

from src.domain.interfaces.ports import (
    ModelBudgetReservation,
    ModelDecision,
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.domain.services.model_pricing import estimate_cost_krw
from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL, make_deepseek_provider
from src.infrastructure.model.gateway import StaticModelGateway


class _Client:
    """ChatDeepSeek 대역. 응답에 provider가 보고한 토큰 수(usage_metadata)를 싣는다."""

    def __init__(self, input_tokens: int, output_tokens: int) -> None:
        self._response = SimpleNamespace(
            content="hi",
            usage_metadata={"input_tokens": input_tokens, "output_tokens": output_tokens},
        )

    def invoke(self, _messages, **_kwargs):
        return self._response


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
        model_name="gpt-4o-mini",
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
        provider_allowlist=("openai",),
        model_policy_version="mp1",
        prompt_ref="pr1",
        raw_payload={"prompt": "안녕"},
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
        provider_allowlist=("openai",),
        delegation_policy_ref="delegation-policy:test-default",
        delegation_policy_version=1,
        delegation_policy_hash="d" * 64,
        compiled_authorization_digest="sha256:" + ("e" * 64),
        revocation_epoch=0,
        allowed_models=("gpt-4o-mini",),
    )


def test_pricing_nonzero_for_known_model():
    cost = estimate_cost_krw("gpt-4o-mini", 1_000_000, 1_000_000)
    assert cost > 0  # 0 하드코딩이 아니라 실제 단가 반영


def test_pricing_unknown_model_not_zero():
    assert estimate_cost_krw("some-future-model", 1_000_000, 0) > 0


def test_nvidia_glm_free_endpoint_still_consumes_resource_budget():
    assert estimate_cost_krw("deepseek-chat", 1_000_000, 1_000_000) > 0
    assert estimate_cost_krw("deepseek-chat", 1, 0) == 1


def test_deepseek_provider_returns_text_and_usage():
    # 현실적 토큰 규모(반올림 KRW가 0이 되지 않는 크기) — pricing은 per-call 정수 반올림.
    client = _Client(input_tokens=120_000, output_tokens=45_000)
    provider = make_deepseek_provider(api_key="sk-test", client=client)
    out = provider({"prompt": "hi"})
    assert isinstance(out, tuple)
    text, usage = out
    assert text == "hi"
    assert usage["input_tokens"] == 120_000
    assert usage["output_tokens"] == 45_000
    assert usage["model_name"] == DEFAULT_MODEL
    assert usage["estimated_cost_krw"] > 0
    assert usage["usage_provenance"] == "measured"
    assert usage["usage_estimator_version"] == "provider-reported"


def _deepseek_gateway(input_tokens: int, output_tokens: int) -> StaticModelGateway:
    provider = make_deepseek_provider(
        api_key="sk-test", client=_Client(input_tokens=input_tokens, output_tokens=output_tokens)
    )
    return StaticModelGateway(provider=provider, provider_name="deepseek", model_name=DEFAULT_MODEL)


def _deepseek_request() -> ModelRequest:
    request = _request()
    return replace(
        request,
        identity=replace(request.identity, model_name=DEFAULT_MODEL),
        provider_allowlist=("deepseek",),
    )


def _deepseek_policy() -> PolicySnapshot:
    return replace(_policy(), provider_allowlist=("deepseek",), allowed_models=(DEFAULT_MODEL,))


def test_gateway_propagates_real_usage():
    gw = _deepseek_gateway(input_tokens=200_000, output_tokens=80_000)
    budget = TokenBudget(max_input_tokens=1_000_000, max_output_tokens=200_000, max_cost_krw=100000)
    result = gw.complete(_deepseek_request(), _deepseek_policy(), budget)
    assert result.output_ref == "hi"
    assert result.usage["input_tokens"] == 200_000
    assert result.usage["output_tokens"] == 80_000
    assert result.usage["estimated_cost_krw"] > 0  # 더 이상 0 하드코딩 아님


def test_gateway_blocks_result_when_reported_usage_exceeds_admitted_budget():
    gw = _deepseek_gateway(input_tokens=200_000, output_tokens=80_000)

    result = gw.complete(
        _deepseek_request(),
        _deepseek_policy(),
        TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000),
    )

    assert result.decision.value == "BLOCK"
    assert result.output_ref is None


def test_gateway_pending_reservation_blocks_duplicate_provider_call():
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        return "unmeasured"

    gateway = StaticModelGateway(
        provider=provider, provider_name="openai", model_name="gpt-4o-mini"
    )
    budget = TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000)

    assert gateway.complete(_request(), _policy(), budget).decision is ModelDecision.BLOCK
    duplicate = gateway.complete(_request(), _policy(), budget)

    assert duplicate.decision is ModelDecision.BLOCK
    assert duplicate.reason == "model budget request already reserved"
    assert calls == 1


class _RecordingLedger:
    def __init__(self) -> None:
        self.reservations = []
        self.settled = []

    def reserve(self, *_args, **_kwargs):
        self.reservations.append(_kwargs)
        return ModelBudgetReservation(True)

    def settle(self, _request, usage):
        self.settled.append(usage)


def test_gateway_settles_measured_overage_before_blocking_output():
    usage = {
        "input_tokens": 10,
        "output_tokens": 101,
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    ledger = _RecordingLedger()
    gateway = StaticModelGateway(
        provider=lambda _payload: ("charged-output", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
        budget_ledger=ledger,
    )

    result = gateway.complete(
        _request(),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=100, max_cost_krw=100),
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.output_ref is None
    assert ledger.reservations[0]["estimator_version"] == "utf8-json-bytes-v1"
    assert ledger.settled == [usage]


def test_gateway_blocks_legacy_unmeasured_provider():
    gw = StaticModelGateway(
        provider=lambda _p: "raw-out", provider_name="openai", model_name="gpt-4o-mini"
    )
    budget = TokenBudget(max_input_tokens=10000, max_output_tokens=2000, max_cost_krw=100000)
    result = gw.complete(_request(), _policy(), budget)
    assert result.decision is ModelDecision.BLOCK
    assert result.output_ref is None
    assert result.reason == "provider did not return measured usage"


def test_gateway_blocks_negative_provider_usage():
    usage = {
        "input_tokens": -1,
        "output_tokens": 1,
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gw = StaticModelGateway(
        provider=lambda _p: ("raw-out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gw.complete(
        _request(),
        _policy(),
        TokenBudget(max_input_tokens=10000, max_output_tokens=2000, max_cost_krw=100000),
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "provider usage contains invalid counters"


def test_gateway_requires_usage_provenance_and_estimator_evidence() -> None:
    usage = {
        "input_tokens": 10,
        "output_tokens": 1,
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
    }
    gateway = StaticModelGateway(
        provider=lambda _payload: ("out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gateway.complete(
        _request(),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=100, max_cost_krw=100),
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "provider usage is incomplete"


def test_gateway_rejects_zero_input_and_nonempty_measured_zero_output() -> None:
    budget = TokenBudget(max_input_tokens=10_000, max_output_tokens=100, max_cost_krw=100)
    base = {
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    zero_input = StaticModelGateway(
        provider=lambda _payload: ("out", {**base, "input_tokens": 0, "output_tokens": 1}),
        provider_name="openai",
        model_name="gpt-4o-mini",
    ).complete(_request(), _policy(), budget)
    zero_output = StaticModelGateway(
        provider=lambda _payload: ("out", {**base, "input_tokens": 1, "output_tokens": 0}),
        provider_name="openai",
        model_name="gpt-4o-mini",
    ).complete(_request(), _policy(), budget)

    assert zero_input.reason == "provider usage input tokens missing"
    assert zero_output.reason == ("provider measured zero output tokens for a nonempty completion")


def test_gateway_rejects_provider_cost_that_does_not_match_frozen_pricing() -> None:
    usage = {
        "input_tokens": 10,
        "output_tokens": 10,
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 0,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gateway = StaticModelGateway(
        provider=lambda _payload: ("out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gateway.complete(
        _request(),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=100, max_cost_krw=100),
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "provider usage cost mismatch"


def test_gateway_emits_soft_cap_warning(caplog):
    usage = {
        "input_tokens": 10,
        "output_tokens": 10,
        "model_name": "gpt-4o-mini",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gw = StaticModelGateway(
        provider=lambda _p: ("out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    with caplog.at_level(logging.WARNING):
        result = gw.complete(
            _request(),
            _policy(),
            TokenBudget(
                max_input_tokens=10000,
                max_output_tokens=10,
                max_cost_krw=1,
                warning_threshold_pct=80,
            ),
        )

    assert result.decision is ModelDecision.EXECUTE
    assert "soft-cap warning" in caplog.text


def test_gateway_audit_contains_measured_cost_without_model_payload():
    usage = {
        "input_tokens": 12,
        "output_tokens": 7,
        "model_name": "gpt-4o-mini",
        "latency_ms": 9,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gateway = StaticModelGateway(
        provider=lambda _payload: ("out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )
    request = replace(
        _request(),
        raw_payload={"prompt": "safe projection", "api_key": "secret-never-audited"},
    )

    result = gateway.complete(
        request,
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000),
    )

    assert result.decision is ModelDecision.EXECUTE
    assert gateway.audit[-1] == {
        "event": "EXECUTE",
        "request": "req1",
        "tenant_id": "t1",
        "actor_id": "a",
        "run_id": "r",
        "decision": "EXECUTE",
        "data_class": "public",
        "redaction_profile": "none",
        "estimator_version": "utf8-json-bytes-v1",
        "reserved_input_tokens": gateway.audit[-1]["reserved_input_tokens"],
        "reserved_output_tokens": "2000",
        "reserved_cost_krw": gateway.audit[-1]["reserved_cost_krw"],
        "usage_status": "measured",
        "input_tokens": "12",
        "output_tokens": "7",
        "model_name": "gpt-4o-mini",
        "latency_ms": "9",
        "estimated_cost_krw": "1",
        "input_estimation_error": gateway.audit[-1]["input_estimation_error"],
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    assert "safe projection" not in str(gateway.audit[-1])
    assert "secret-never-audited" not in str(gateway.audit[-1])


def test_gateway_audit_emits_estimated_usage_evidence():
    usage = {
        "input_tokens": 12,
        "output_tokens": 7,
        "model_name": "gpt-4o-mini",
        "latency_ms": 9,
        "estimated_cost_krw": 1,
        "usage_provenance": "estimated",
        "usage_estimator_version": "input:utf8-json-bytes-v1",
    }
    gateway = StaticModelGateway(
        provider=lambda _payload: ("out", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gateway.complete(
        _request(),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000),
    )

    assert result.decision is ModelDecision.EXECUTE
    assert gateway.audit[-1]["usage_status"] == "estimated"
    assert gateway.audit[-1]["usage_provenance"] == "estimated"
    assert gateway.audit[-1]["usage_estimator_version"] == "input:utf8-json-bytes-v1"


def test_gateway_embed_uses_embedding_provider_and_usage():
    usage = {
        "input_tokens": 9,
        "output_tokens": 0,
        "model_name": "text-embedding-3-small",
        "latency_ms": 3,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    ledger = _RecordingLedger()
    gw = StaticModelGateway(
        provider=lambda _p: "unused",
        embedding_provider=lambda payload: ([0.1, 0.2], usage),
        embedding_provider_name="openai",
        embedding_model_name="text-embedding-3-small",
        budget_ledger=ledger,
    )
    request = replace(
        _request(),
        model_route="embedding",
        raw_payload={"text": "안녕"},
    )
    result = gw.embed(
        request,
        replace(
            _policy(),
            embedding_provider="openai",
            embedding_model="text-embedding-3-small",
        ),
        TokenBudget(max_input_tokens=10000, max_output_tokens=0, max_cost_krw=100000),
    )

    assert result.decision.value == "EXECUTE"
    assert result.vector == (0.1, 0.2)
    assert result.usage["input_tokens"] == 9
    assert ledger.reservations[0]["estimator_version"] == "utf8-json-bytes-v1"
    assert ledger.reservations[0]["reserved_output_tokens"] == 0


def test_gateway_embed_blocks_without_privacy():
    gw = StaticModelGateway(provider=lambda _p: "unused", embedding_provider=lambda _p: [1.0])
    request = replace(_request(), privacy_decision=None)

    result = gw.embed(
        request,
        _policy(),
        TokenBudget(max_input_tokens=10000, max_output_tokens=0, max_cost_krw=100000),
    )

    assert result.decision.value == "BLOCK"
    assert result.vector is None


def test_gateway_validates_agent_decision_and_keeps_only_hash_reference():
    usage = {
        "input_tokens": 10,
        "output_tokens": 12,
        "model_name": "gpt-4o-mini",
        "latency_ms": 4,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    raw = (
        '{"action":"USE_TOOL","tool_name":"okf_search",'
        '"arguments":{"query":"grant"},"evidence_refs":["fact:1"],'
        '"reason":"search catalog","uncertainty":"low"}'
    )
    gateway = StaticModelGateway(
        provider=lambda _payload: (raw, usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gateway.complete(
        replace(_request(), output_schema_ref="agent-decision.v2"),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000),
    )

    assert result.decision == ModelDecision.EXECUTE
    assert result.structured_output is not None
    assert result.structured_output.tool_name == "okf_search"
    assert result.output_ref is not None and result.output_ref.startswith("sha256:")
    assert raw not in result.output_ref


def test_gateway_blocks_invalid_typed_output_after_measured_usage():
    usage = {
        "input_tokens": 10,
        "output_tokens": 3,
        "model_name": "gpt-4o-mini",
        "latency_ms": 4,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gateway = StaticModelGateway(
        provider=lambda _payload: ("not-json", usage),
        provider_name="openai",
        model_name="gpt-4o-mini",
    )

    result = gateway.complete(
        replace(_request(), output_schema_ref="agent-decision.v2"),
        _policy(),
        TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000),
    )

    assert result.decision == ModelDecision.BLOCK
    assert result.structured_output is None
    assert result.output_ref is None
    assert result.usage == usage
    assert result.reason is not None and "invalid agent decision" in result.reason


# ── provider 가 터진 것과 계약을 어긴 것은 다르다 (PLAN_52 Phase 3 · 실측 2026-08-19) ──
#
# 🔴 잘못 설정된 API 키가 `UnicodeEncodeError`(= `ValueError` 하위형)를 던졌는데,
#    게이트웨이가 그것을 "did not return measured usage" 로 바꿔 보고했다. 원인을
#    임베딩 계약에서 찾다가 프로브를 하나 더 태우고서야 인증 헤더가 범인인 걸 알았다.
#    **봉쇄는 옳았고 이름이 틀렸다.**


def test_a_provider_that_raises_is_not_reported_as_a_usage_contract_violation():
    def exploding(_payload):
        raise ValueError("boom")

    gw = StaticModelGateway(provider=exploding, provider_name="openai", model_name="gpt-4o-mini")
    budget = TokenBudget(max_input_tokens=10_000, max_output_tokens=2_000, max_cost_krw=100_000)

    result = gw.complete(_request(), _policy(), budget)

    assert result.decision is ModelDecision.BLOCK, "봉쇄는 그대로여야 한다 — fail-closed"
    assert "ValueError" in (result.reason or ""), (
        f"사유가 원인을 가리키지 않는다: {result.reason!r}"
    )
    assert "did not return measured usage" not in (result.reason or ""), (
        "호출이 터진 것을 반환 계약 위반이라 부르고 있다 — 진단이 엉뚱한 데를 가리킨다"
    )


def test_an_embedding_provider_that_raises_names_the_cause_too():
    def exploding(_payload):
        raise ValueError("boom")

    gw = StaticModelGateway(
        provider=lambda _p: None,
        embedding_provider=exploding,
        provider_name="openai",
        embedding_provider_name="openai",
        model_name="gpt-4o-mini",
        embedding_model_name="text-embedding-3-small",
    )
    budget = TokenBudget(max_input_tokens=10_000, max_output_tokens=0, max_cost_krw=100_000)

    from dataclasses import replace

    # 🔒 embed 경로는 **동결된 임베딩 route** 를 요구한다 — provider/model 이 정책에
    #    박혀 있어야 한다. 없으면 provider 를 부르기도 전에 다른 이유로 막힌다.
    policy = replace(
        _policy(),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
        allowed_models=("gpt-4o-mini", "text-embedding-3-small"),
    )
    result = gw.embed(replace(_request(), model_route="embedding"), policy, budget)

    assert result.decision is ModelDecision.BLOCK
    assert "ValueError" in (result.reason or ""), (
        f"임베딩 쪽 사유가 원인을 가리키지 않는다: {result.reason!r}"
    )
