"""ModelGateway privacy/routing 결정은 인메모리 list 외에 선택적 AuditSink로도 흘러야 한다.

감사 infra-api-observ-deploy-8 (PLAN_38 audit-persist): audit이 프로세스-로컬 list뿐이라
재시작/scale-to-zero에 휘발. 도메인 AuditSink 포트 + seam을 두어 후속 DB sink를 무변경 주입.
실 DB sink는 후속 — 본 카드는 포트/seam만 materialize.
"""
from src.domain.interfaces import ports
from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.audit_sink import InMemoryAuditSink, NullAuditSink
from src.infrastructure.model.gateway import StaticModelGateway
from test.builders import make_model_request, make_policy

_BUDGET = TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000)


def _privacy(**kw: object) -> PrivacyDecision:
    base: dict = dict(
        decision_id="pd1", request_id="mr-1", purpose="manual_check", data_class="internal",
        allowed_provider_transfer=True, redaction_profile="default",
        trace_policy="metrics_only", legal_basis="contract", consent_refs=("c1",),
        policy_version="pv1",
    )
    base.update(kw)
    return PrivacyDecision(**base)  # type: ignore[arg-type]


def test_audit_sink_protocol_and_adapters():
    assert hasattr(ports, "AuditSink")
    assert hasattr(ports.AuditSink, "record")
    assert isinstance(InMemoryAuditSink(), ports.AuditSink)
    assert isinstance(NullAuditSink(), ports.AuditSink)
    NullAuditSink().record({"event": "x"})  # no-op, 예외 없음


def test_gateway_forwards_each_decision_to_sink():
    sink = InMemoryAuditSink()
    gw = StaticModelGateway(provider=lambda _p: "out:1", audit_sink=sink)
    gw.complete(make_model_request(privacy_decision=_privacy()), make_policy(), _BUDGET)
    assert len(sink.entries) == 1  # EXECUTE 1건
    assert len(gw.audit) == 1  # 인메모리 list도 유지
    gw.complete(make_model_request(privacy_decision=None), make_policy(), _BUDGET)
    assert len(sink.entries) == 2  # BLOCK도 기록


def test_default_sink_none_keeps_inmemory_list():
    gw = StaticModelGateway(provider=lambda _p: "out:1")  # audit_sink 기본 None(하위호환)
    gw.complete(make_model_request(privacy_decision=_privacy()), make_policy(), _BUDGET)
    assert len(gw.audit) == 1


def test_sink_failure_is_isolated_and_does_not_break_call():
    class _BoomSink:
        def record(self, entry: object) -> None:
            raise RuntimeError("sink down")

    gw = StaticModelGateway(provider=lambda _p: "out:1", audit_sink=_BoomSink())
    res = gw.complete(make_model_request(privacy_decision=_privacy()), make_policy(), _BUDGET)
    assert res.decision is ModelDecision.EXECUTE  # sink 예외가 모델콜을 깨지 않음
    assert len(gw.audit) == 1
