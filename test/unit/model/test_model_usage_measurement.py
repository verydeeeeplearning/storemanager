"""감사 F-A 회귀: ModelUsage 실측 — provider가 토큰/지연/비용을 실제로 채운다.

기존엔 gateway가 input/output_tokens·latency_ms·estimated_cost_krw를 0으로 하드코딩해
cost 게이트·budget·관측이 무력화됐다. 이 테스트는 (1) pricing 환산, (2) openai provider가
resp.usage를 (text, ModelUsage)로 반환, (3) gateway가 그 usage를 ModelResult에 전달,
(4) str-반환 legacy provider도 정규화(하위호환)됨을 강제한다. 네트워크 0(client 주입).
"""

from dataclasses import dataclass, replace

from src.domain.interfaces.ports import (
    ModelRequest,
    PolicySnapshot,
    PrivacyDecision,
    RuntimeIdentity,
    TokenBudget,
)
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.openai_provider import make_openai_provider
from src.infrastructure.model.pricing import estimate_cost_krw


@dataclass
class _Usage:
    prompt_tokens: int
    completion_tokens: int


@dataclass
class _Msg:
    content: str


@dataclass
class _Choice:
    message: _Msg


@dataclass
class _Resp:
    choices: list
    usage: object = None


class _Completions:
    def __init__(self, usage):
        self._usage = usage

    def create(self, *, model, messages, **kwargs):
        self.last_call = {"model": model, "messages": messages, **kwargs}
        return _Resp(choices=[_Choice(_Msg("hi"))], usage=self._usage)


class _Chat:
    def __init__(self, usage):
        self.completions = _Completions(usage)


class _Client:
    def __init__(self, usage):
        self.chat = _Chat(usage)


def _identity() -> RuntimeIdentity:
    return RuntimeIdentity(
        tenant_id="t1", store_id=None, actor_id="a", actor_role="owner",
        session_id="s", thread_id="th", run_id="r", trace_id="tr", event_id="e",
        idempotency_key="ik", graph_version="g1", prompt_version="p1", agent_version="a1",
        model_name="gpt-4o-mini", tool_registry_version="tr1", model_policy_version="mp1",
        policy_version="pv1", okf_commit_sha="", ruleset_version="r1",
    )


def _request() -> ModelRequest:
    return ModelRequest(
        request_id="req1", identity=_identity(), purpose="manual_check",
        data_class="public", pii_categories=(), consent_refs=(), legal_basis="contract",
        redaction_profile="none", trace_policy="metrics_only", eval_sampling_policy="none",
        retention_class="short", provider_allowlist=("openai",), model_policy_version="mp1",
        prompt_ref="pr1", raw_payload={"prompt": "안녕"},
        privacy_decision=PrivacyDecision(
            decision_id="pd1", request_id="req1", purpose="manual_check", data_class="public",
            allowed_provider_transfer=True, redaction_profile="none", trace_policy="metrics_only",
            legal_basis="contract", consent_refs=(), policy_version="pv1",
        ),
    )


def _policy() -> PolicySnapshot:
    return PolicySnapshot(
        tenant_id="t1", snapshot_hash="h", policy_version="pv1", tool_registry_version="tr1",
        model_policy_version="mp1", tool_policy_version="tp1", budget_policy_version="bp1",
        approval_policy_version="ap1", data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1", trace_policy_ref="trp1", provider_allowlist=("openai",),
    )


def test_pricing_nonzero_for_known_model():
    cost = estimate_cost_krw("gpt-4o-mini", 1_000_000, 1_000_000)
    assert cost > 0  # 0 하드코딩이 아니라 실제 단가 반영


def test_pricing_unknown_model_not_zero():
    assert estimate_cost_krw("some-future-model", 1_000_000, 0) > 0


def test_openai_provider_returns_text_and_usage():
    # 현실적 토큰 규모(반올림 KRW가 0이 되지 않는 크기) — pricing은 per-call 정수 반올림.
    client = _Client(_Usage(prompt_tokens=120_000, completion_tokens=45_000))
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)
    out = provider({"prompt": "hi"})
    assert isinstance(out, tuple)
    text, usage = out
    assert text == "hi"
    assert usage["input_tokens"] == 120_000
    assert usage["output_tokens"] == 45_000
    assert usage["model_name"] == "gpt-4o-mini"
    assert usage["estimated_cost_krw"] > 0


def test_gateway_propagates_real_usage():
    client = _Client(_Usage(prompt_tokens=200_000, completion_tokens=80_000))
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)
    gw = StaticModelGateway(provider=provider)
    budget = TokenBudget(max_input_tokens=1_000_000, max_output_tokens=200_000, max_cost_krw=100000)
    result = gw.complete(_request(), _policy(), budget)
    assert result.output_ref == "hi"
    assert result.usage["input_tokens"] == 200_000
    assert result.usage["output_tokens"] == 80_000
    assert result.usage["estimated_cost_krw"] > 0  # 더 이상 0 하드코딩 아님


def test_gateway_normalizes_legacy_str_provider():
    # str만 반환하는 legacy/fake provider도 하위호환(usage=0 채움)으로 동작해야 한다.
    gw = StaticModelGateway(provider=lambda _p: "raw-out")
    budget = TokenBudget(max_input_tokens=10000, max_output_tokens=2000, max_cost_krw=100000)
    result = gw.complete(_request(), _policy(), budget)
    assert result.output_ref == "raw-out"
    assert result.usage["input_tokens"] == 0
    assert result.usage["model_name"] == "gpt-4o-mini"  # identity에서 채움


def test_gateway_embed_uses_embedding_provider_and_usage():
    usage = {
        "input_tokens": 9,
        "output_tokens": 0,
        "model_name": "text-embedding-3-small",
        "latency_ms": 3,
        "estimated_cost_krw": 1,
    }
    gw = StaticModelGateway(
        provider=lambda _p: "unused",
        embedding_provider=lambda payload: ([0.1, 0.2], usage),
    )
    request = _request()
    result = gw.embed(
        request,
        _policy(),
        TokenBudget(max_input_tokens=10000, max_output_tokens=0, max_cost_krw=100000),
    )

    assert result.decision.value == "EXECUTE"
    assert result.vector == (0.1, 0.2)
    assert result.usage["input_tokens"] == 9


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
