"""ModelGateway는 PrivacyDecision/데이터분류를 강제한다 (PLAN_27 Task 4).

provider 직접 호출 금지, 민감 데이터 redact. in-memory(DB 불요).
"""
import pytest
from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_model_request, make_policy

pytestmark = [pytest.mark.security]

_BUDGET = TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000)


def _privacy(*, allowed_transfer: bool = True, data_class: str = "internal") -> PrivacyDecision:
    return PrivacyDecision(
        decision_id="pd1", request_id="mr-1", purpose="manual_check", data_class=data_class,
        allowed_provider_transfer=allowed_transfer, redaction_profile="default",
        trace_policy="metrics_only", legal_basis="contract", consent_refs=("c1",),
        policy_version="pv1",
    )


def _gateway():
    seen: list[dict] = []

    def provider(payload):
        seen.append(dict(payload))
        return "out:1"

    return StaticModelGateway(provider=provider), seen


@pytest.mark.readiness
def test_model_call_requires_privacy_policy_decision():
    gw, seen = _gateway()
    req = make_model_request(privacy_decision=None)
    res = gw.complete(req, make_policy(), _BUDGET)
    assert res.decision is ModelDecision.BLOCK
    assert seen == []  # provider 미호출


def test_confidential_raw_payload_cannot_be_sent_to_provider():
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential", raw_payload={"ssn": "880101-1234567"},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )
    res = gw.complete(req, make_policy(), _BUDGET)
    assert res.decision is ModelDecision.REDACT_AND_EXECUTE
    assert seen and "880101-1234567" not in str(seen[0])  # 원문 미전송
    assert seen[0]["ssn"] == "[REDACTED]"


def test_confidential_with_explicit_transfer_executes():
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential", raw_payload={"note": "x"},
        privacy_decision=_privacy(allowed_transfer=True, data_class="confidential"),
    )
    assert gw.complete(req, make_policy(), _BUDGET).decision is ModelDecision.EXECUTE


def test_blocks_when_no_allowed_provider():
    gw, seen = _gateway()
    req = make_model_request(provider_allowlist=("openai",), privacy_decision=_privacy())
    res = gw.complete(req, make_policy(provider_allowlist=("anthropic",)), _BUDGET)
    assert res.decision is ModelDecision.BLOCK
    assert seen == []
