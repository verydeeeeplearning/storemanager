"""make_openai_embedder는 (vector, ModelUsage)를 반환해 임베딩 비용을 측정한다 (PLAN_38 F-A-embed).

감사 F-A(부분): embed()가 resp.usage를 버려 pricing의 text-embedding rate가 死코드였다.
호출자 주입 client로 네트워크 없이 검증.
"""

import pytest
from src.domain.interfaces.ports import TokenBudget
from src.domain.services.model_pricing import estimate_cost_krw
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.okf.embedding import make_gateway_embedder, make_openai_embedder

from test.builders import make_identity, make_policy


class _Usage:
    def __init__(self, prompt: int, total: int) -> None:
        self.prompt_tokens = prompt
        self.total_tokens = total


class _Resp:
    def __init__(self, vec: list[float], usage: object | None = None) -> None:
        self.data = [type("D", (), {"embedding": vec})()]
        if usage is not None:
            self.usage = usage


class _Client:
    def __init__(self, resp: _Resp) -> None:
        self.embeddings = self
        self._resp = resp
        self.calls: list[tuple] = []

    def create(self, *, model: str, input: str) -> _Resp:
        self.calls.append((model, input))
        return self._resp


def test_embedder_returns_vector_and_usage():
    client = _Client(_Resp([0.1, 0.2, 0.3], _Usage(prompt=1_000_000, total=1_000_000)))
    embed = make_openai_embedder(api_key="sk-test", model="text-embedding-3-small", client=client)

    vector, usage = embed("질의")

    assert vector == [0.1, 0.2, 0.3]
    assert usage["input_tokens"] == 1_000_000
    assert usage["output_tokens"] == 0
    assert usage["model_name"] == "text-embedding-3-small"
    assert usage["estimated_cost_krw"] > 0  # 死 rate 활성화


def test_embedder_missing_usage_uses_versioned_conservative_estimate():
    client = _Client(_Resp([0.1], usage=None))
    embed = make_openai_embedder(api_key="sk-test", client=client)

    _, usage = embed("q")

    assert usage["input_tokens"] > 0
    assert usage["output_tokens"] == 0
    assert usage["usage_provenance"] == "estimated"
    assert usage["usage_estimator_version"] == "input:utf8-json-bytes-v1"


def test_pricing_embedding_rate_is_live():
    assert estimate_cost_krw("text-embedding-3-small", 1_000_000, 0) > 0
    assert estimate_cost_krw("text-embedding-3-large", 1_000_000, 0) > 0


def test_gateway_embedder_routes_through_model_gateway():
    calls: list[dict] = []
    usage = {
        "input_tokens": 3,
        "output_tokens": 0,
        "model_name": "text-embedding-3-small",
        "latency_ms": 0,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gateway = StaticModelGateway(
        provider=lambda _p: "unused",
        embedding_provider=lambda payload: (calls.append(dict(payload)) or [0.2, 0.4], usage),
        provider_name="deepseek",
        model_name="deepseek-chat",
        embedding_provider_name="openai",
        embedding_model_name="text-embedding-3-small",
    )
    embedder = make_gateway_embedder(
        gateway=gateway,
        policy=make_policy(
            provider_allowlist=("deepseek", "openai"),
            allowed_models=("deepseek-chat",),
            embedding_provider="openai",
            embedding_model="text-embedding-3-small",
        ),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=0, max_cost_krw=1000),
        identity=make_identity(model_name="deepseek-chat"),
        logical_call_id="test:embed:1",
    )

    vector, result_usage = embedder("query text")
    repeated_vector, _ = embedder("query text")

    assert vector == [0.2, 0.4]
    assert repeated_vector == vector
    assert result_usage["input_tokens"] == 3
    assert calls == [{"text": "[REDACTED]"}]
    assert any(event["event"] == "embed.REDACT_AND_EXECUTE" for event in gateway.audit)


def test_gateway_embedder_fails_when_gateway_blocks():
    gateway = StaticModelGateway(
        provider=lambda _p: "unused",
        embedding_provider=lambda _p: [1.0],
        embedding_provider_name="openai",
        embedding_model_name="text-embedding-3-small",
    )
    embedder = make_gateway_embedder(
        gateway=gateway,
        policy=make_policy(
            provider_allowlist=("deepseek",),
            allowed_models=("deepseek-chat",),
            embedding_provider="openai",
            embedding_model="text-embedding-3-small",
        ),
        budget=TokenBudget(max_input_tokens=1000, max_output_tokens=0, max_cost_krw=1000),
        identity=make_identity(model_name="deepseek-chat"),
        logical_call_id="test:embed:blocked",
    )

    with pytest.raises(RuntimeError, match="blocked"):
        embedder("query text")
    assert gateway.audit[0]["event"] == "embed.block"


def test_gateway_embedder_binds_replay_and_distinct_logical_calls():
    calls = []
    usage = {
        "input_tokens": 3,
        "output_tokens": 0,
        "model_name": "text-embedding-3-small",
        "latency_ms": 0,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    gateway = StaticModelGateway(
        provider=lambda _p: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.2], usage),
        embedding_provider_name="openai",
        embedding_model_name="text-embedding-3-small",
    )
    policy = make_policy(
        provider_allowlist=("deepseek", "openai"),
        allowed_models=("deepseek-chat",),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    )
    budget = TokenBudget(max_input_tokens=1000, max_output_tokens=0, max_cost_krw=1000)
    identity = make_identity(model_name="deepseek-chat")

    first = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=budget,
        identity=identity,
        logical_call_id="graph:decide:1",
    )
    retry = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=budget,
        identity=identity,
        logical_call_id="graph:decide:1",
    )
    next_call = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=budget,
        identity=identity,
        logical_call_id="graph:decide:2",
    )

    assert first("same text")[0] == [0.2]
    assert first("other text")[0] == [0.2]
    with pytest.raises(RuntimeError, match="already reserved"):
        retry("same text")
    with pytest.raises(RuntimeError, match="already reserved"):
        retry("other text")
    assert next_call("same text")[0] == [0.2]
    assert len(calls) == 3
