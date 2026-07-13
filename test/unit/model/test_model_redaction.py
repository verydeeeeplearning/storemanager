"""Field-aware ModelGateway redaction and privacy-policy admission."""

from dataclasses import replace

from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.gateway import StaticModelGateway
from test.builders import make_model_request, make_model_usage, make_policy

_BUDGET = TokenBudget(max_input_tokens=10_000, max_output_tokens=1_000, max_cost_krw=1_000)


def _privacy(**overrides: object) -> PrivacyDecision:
    values: dict[str, object] = {
        "decision_id": "pd-1",
        "request_id": "mr-1",
        "purpose": "manual_check",
        "data_class": "internal",
        "allowed_provider_transfer": True,
        "redaction_profile": "default",
        "trace_policy": "metrics_only",
        "legal_basis": "contract",
        "consent_refs": (),
        "policy_version": "pv1",
        "data_classification_row_id": "DCM-001",
        "data_classification_policy_ref": "dc1",
    }
    values.update(overrides)
    return PrivacyDecision(**values)  # type: ignore[arg-type]


def test_selective_redaction_preserves_safe_projection_and_removes_pii_and_secrets():
    seen: list[dict] = []
    gateway = StaticModelGateway(
        provider=lambda payload: (
            seen.append(dict(payload)) or "out",
            make_model_usage(input_tokens=32, output_tokens=4, estimated_cost_krw=2),
        ),
        provider_name="anthropic",
        model_name="claude",
    )
    request = make_model_request(
        raw_payload={
            "input": {
                "observation_summary": "마포구 카페 매출 점검",
                "facts": {
                    "store_type": "cafe",
                    "district": "Mapo",
                    "owner_phone": "010-1234-5678",
                },
                "citations": [{"citation_ref": "okf:grant:1", "title": "소상공인 지원"}],
            },
            "messages": [
                {
                    "role": "user",
                    "content": "Mapo cafe, email owner@example.com, phone 010-9876-5432",
                }
            ],
            "api_key": "nvapi-secret-value",
        },
        privacy_decision=_privacy(),
    )

    result = gateway.complete(request, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    payload = seen[0]
    assert payload["input"]["observation_summary"] == "마포구 카페 매출 점검"
    assert payload["input"]["facts"]["store_type"] == "cafe"
    assert payload["input"]["facts"]["district"] == "Mapo"
    assert payload["input"]["citations"][0]["citation_ref"] == "okf:grant:1"
    assert payload["messages"][0]["role"] == "user"
    assert "Mapo cafe" in payload["messages"][0]["content"]
    serialized = str(payload)
    assert "010-1234-5678" not in serialized
    assert "010-9876-5432" not in serialized
    assert "owner@example.com" not in serialized
    assert "nvapi-secret-value" not in serialized


def test_unknown_redaction_profile_is_blocked_before_provider():
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        return "out", make_model_usage()

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
    )
    privacy = _privacy(redaction_profile="unregistered-profile")
    request = make_model_request(
        redaction_profile="unregistered-profile",
        raw_payload={"prompt": "hello"},
        privacy_decision=privacy,
    )

    result = gateway.complete(request, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "unsupported redaction profile"
    assert calls == 0


def test_empty_legal_basis_is_blocked_before_provider():
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        return "out", make_model_usage()

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
    )
    request = make_model_request(
        legal_basis="",
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(legal_basis=""),
    )

    result = gateway.complete(request, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "legal basis missing"
    assert calls == 0


def test_consent_legal_basis_requires_a_bound_consent_reference():
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        return "out", make_model_usage()

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
    )
    request = make_model_request(
        legal_basis="consent",
        consent_refs=(),
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(legal_basis="consent", consent_refs=()),
    )

    result = gateway.complete(request, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "consent legal basis requires consent refs"
    assert calls == 0


def test_unknown_pii_category_is_blocked_before_provider():
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        return "out", make_model_usage()

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
    )
    request = make_model_request(
        pii_categories=("new-unreviewed-category",),
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(),
    )

    result = gateway.complete(request, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "unsupported PII category"
    assert calls == 0


def test_privacy_binding_still_rejects_only_one_side_changing():
    """Keep the request/decision tuple binding explicit around profile enforcement."""
    gateway = StaticModelGateway(
        provider=lambda _payload: ("out", make_model_usage()),
        provider_name="anthropic",
        model_name="claude",
    )
    request = make_model_request(
        raw_payload={"prompt": "hello"},
        privacy_decision=replace(_privacy(), legal_basis="consent"),
    )

    assert gateway.complete(request, make_policy(), _BUDGET).decision is ModelDecision.BLOCK
