from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.openai_provider import make_openai_provider
from test.builders import make_identity, make_model_request, make_model_usage, make_policy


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
    choices: list[_Choice]
    usage: object = None


class _Completions:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create(self, *, model: str, messages: list, **kwargs: object) -> _Resp:
        self.calls.append({"model": model, "messages": messages, **kwargs})
        return _Resp(
            choices=[_Choice(_Msg("hi"))],
            usage=_Usage(prompt_tokens=1000, completion_tokens=1000),
        )


class _Chat:
    def __init__(self) -> None:
        self.completions = _Completions()


class _Client:
    def __init__(self) -> None:
        self.chat = _Chat()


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


def test_gateway_forwards_sampling_envelope_to_openai_provider():
    client = _Client()
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)
    gateway = StaticModelGateway(
        provider=provider,
        provider_name="openai",
        model_name="gpt-4o-mini",
    )
    request = make_model_request(
        identity=make_identity(model_name="gpt-4o-mini"),
        raw_payload={"prompt": "hello"},
        provider_allowlist=("openai",),
        privacy_decision=_privacy(),
        temperature=0.0,
        top_p=1.0,
        seed=42,
        replay_semantics="byte_deterministic",
    )

    result = gateway.complete(
        request,
        make_policy(
            provider_allowlist=("openai",), allowed_models=("gpt-4o-mini",)
        ),
        TokenBudget(max_input_tokens=10000, max_output_tokens=1000, max_cost_krw=1000),
    )

    call = client.chat.completions.calls[0]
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
    provider = make_openai_provider(api_key="sk-test", model="gpt-4o-mini", client=client)
    gateway = StaticModelGateway(
        provider=provider,
        provider_name="openai",
        model_name="gpt-4o-mini",
    )
    request = make_model_request(
        identity=make_identity(model_name="gpt-4o-mini"),
        raw_payload={
            "prompt": "hello",
            "_model_temperature": 0.0,
            "_model_top_p": 0.1,
            "_model_seed": 999,
        },
        provider_allowlist=("openai",),
        privacy_decision=_privacy(),
    )

    result = gateway.complete(
        request,
        make_policy(
            provider_allowlist=("openai",), allowed_models=("gpt-4o-mini",)
        ),
        TokenBudget(max_input_tokens=10000, max_output_tokens=1000, max_cost_krw=1000),
    )

    call = client.chat.completions.calls[0]
    assert result.output_ref == "hi"
    assert "temperature" not in call
    assert "top_p" not in call
    assert "seed" not in call
