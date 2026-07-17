"""CapabilityTickService 페이크 계약 (PLAN_38 F-D-1 US-19). DB 불요 단위."""

from src.domain.interfaces import ports
from src.domain.interfaces.ports import ModelDecision, Observation, PrivacyDecision

from test.builders import make_identity, make_model_request, make_policy
from test.fakes import FakeModelGateway, FakeOutbox, FakeSensor


def _privacy() -> PrivacyDecision:
    return PrivacyDecision(
        decision_id="pd-1",
        request_id="req-1",
        purpose="grant_match",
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


def test_fake_sensor_is_sensor_port():
    sensor = FakeSensor(Observation(capability="mon03", summary_ref="s:1"))
    assert isinstance(sensor, ports.SensorPort)
    obs = sensor.observe(make_identity(), object())
    assert obs.capability == "mon03"
    assert sensor.calls == 1


def test_fake_model_gateway_is_gateway_port():
    assert isinstance(FakeModelGateway(), ports.ModelGatewayPort)


def test_fake_gateway_blocks_when_privacy_absent():
    gw = FakeModelGateway()
    req = make_model_request()  # privacy_decision 기본 None
    result = gw.complete(req, make_policy(), budget=object())
    assert result.decision == ModelDecision.BLOCK
    assert gw.calls == 1
    assert gw.last_request is req


def test_fake_gateway_executes_when_privacy_present():
    gw = FakeModelGateway()
    req = make_model_request(privacy_decision=_privacy())
    result = gw.complete(req, make_policy(), budget=object())
    assert result.decision == ModelDecision.EXECUTE
    assert result.output_ref


def test_fake_gateway_forced_decision_overrides():
    gw = FakeModelGateway(forced=ModelDecision.BLOCK)
    result = gw.complete(make_model_request(privacy_decision=_privacy()), make_policy(), object())
    assert result.decision == ModelDecision.BLOCK


def test_fake_outbox_records_and_returns_ref():
    outbox = FakeOutbox()
    ref1, ref2 = outbox(), outbox()
    assert ref1 != ref2
    assert outbox.calls == [ref1, ref2]
