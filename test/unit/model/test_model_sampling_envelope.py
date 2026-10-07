from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.deepseek_provider import DEFAULT_MODEL, make_deepseek_provider
from src.infrastructure.model.gateway import StaticModelGateway
from test.builders import make_identity, make_model_request, make_model_usage, make_policy


class _Client:
    """ChatDeepSeek 대역. 네트워크 없이 `invoke` 에 전달된 호출 옵션을 기록한다."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[dict[str, str]], dict[str, Any]]] = []

    def invoke(self, messages: list[dict[str, str]], **kwargs: Any) -> object:
        self.calls.append((messages, kwargs))
        return SimpleNamespace(
            content="hi",
            usage_metadata={"input_tokens": 1000, "output_tokens": 1000},
        )


def _privacy() -> PrivacyDecision:
    return PrivacyDecision(
        decision_id="pd1",
        request_id="mr-1",
        purpose="manual_check",
        data_class="internal",
        allowed_provider_transfer=True,
        redaction_profile="default",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version="pv1",
        data_classification_row_id="DCM-001",
        data_classification_policy_ref="dc1",
    )


def test_gateway_forwards_sampling_envelope_to_deepseek_provider():
    client = _Client()
    provider = make_deepseek_provider(api_key="sk-test", client=client)
    gateway = StaticModelGateway(
        provider=provider,
        provider_name="deepseek",
        model_name=DEFAULT_MODEL,
    )
    request = make_model_request(
        identity=make_identity(model_name=DEFAULT_MODEL),
        raw_payload={"prompt": "hello"},
        provider_allowlist=("deepseek",),
        privacy_decision=_privacy(),
        temperature=0.0,
        top_p=1.0,
        seed=42,
        replay_semantics="byte_deterministic",
    )

    result = gateway.complete(
        request,
        make_policy(provider_allowlist=("deepseek",), allowed_models=(DEFAULT_MODEL,)),
        TokenBudget(max_input_tokens=10000, max_output_tokens=1000, max_cost_krw=1000),
    )

    _messages, call = client.calls[0]
    assert result.output_ref == "hi"
    assert call["temperature"] == 0.0
    assert call["top_p"] == 1.0
    assert call["seed"] == 42


def test_gateway_forwards_output_budget_as_provider_cap():
    seen: list[dict] = []
    gateway = StaticModelGateway(
        provider=lambda payload: (
            seen.append(dict(payload)) or "ok",
            make_model_usage(),
        ),
        provider_name="openai",
        model_name="claude",
    )
    request = make_model_request(
        raw_payload={"prompt": "hello"},
        provider_allowlist=("openai",),
        privacy_decision=_privacy(),
    )

    gateway.complete(
        request,
        make_policy(provider_allowlist=("openai",)),
        TokenBudget(max_input_tokens=10000, max_output_tokens=512, max_cost_krw=1000),
    )

    assert seen[0]["_model_max_tokens"] == 512


def test_byte_deterministic_request_without_seed_is_blocked():
    gateway = StaticModelGateway(
        provider=lambda _payload: ("never", make_model_usage()),
        provider_name="openai",
        model_name="claude",
    )
    request = make_model_request(
        provider_allowlist=("openai",),
        privacy_decision=_privacy(),
        replay_semantics="byte_deterministic",
        seed=None,
    )

    result = gateway.complete(
        request,
        make_policy(provider_allowlist=("openai",)),
        TokenBudget(max_input_tokens=10000, max_output_tokens=1000, max_cost_krw=1000),
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.output_ref is None
    assert result.reason == "byte_deterministic replay requires seed"


def test_raw_payload_cannot_inject_reserved_sampling_keys():
    client = _Client()
    provider = make_deepseek_provider(api_key="sk-test", client=client)
    gateway = StaticModelGateway(
        provider=provider,
        provider_name="deepseek",
        model_name=DEFAULT_MODEL,
    )
    request = make_model_request(
        identity=make_identity(model_name=DEFAULT_MODEL),
        raw_payload={
            "prompt": "hello",
            "_model_temperature": 0.0,
            "_model_top_p": 0.1,
            "_model_seed": 999,
        },
        provider_allowlist=("deepseek",),
        privacy_decision=_privacy(),
    )

    result = gateway.complete(
        request,
        make_policy(provider_allowlist=("deepseek",), allowed_models=(DEFAULT_MODEL,)),
        TokenBudget(max_input_tokens=10000, max_output_tokens=1000, max_cost_krw=1000),
    )

    _messages, call = client.calls[0]
    assert result.output_ref == "hi"
    assert "temperature" not in call
    assert "top_p" not in call
    assert "seed" not in call
