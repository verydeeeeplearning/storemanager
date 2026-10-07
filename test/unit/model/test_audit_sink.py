"""ModelGateway privacy/routing 결정은 인메모리 list 외에 선택적 AuditSink로도 흘러야 한다.

감사 infra-api-observ-deploy-8 (PLAN_38 audit-persist): audit이 프로세스-로컬 list뿐이라
재시작/scale-to-zero에 휘발. 도메인 AuditSink 포트 + seam을 두어 후속 DB sink를 무변경 주입.
실 DB sink는 후속 — 본 카드는 포트/seam만 materialize.
"""

from src.domain.interfaces import ports
from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.infrastructure.model.audit_sink import RepositoryAuditSink
from src.infrastructure.model.gateway import StaticModelGateway
from test.builders import make_model_request, make_model_usage, make_policy
from test.support.audit_sinks import InMemoryAuditSink, NullAuditSink

_BUDGET = TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000)


def _privacy(**kw: object) -> PrivacyDecision:
    base: dict = dict(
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
    gw = StaticModelGateway(
        provider=lambda _p: ("out:1", make_model_usage()),
        provider_name="anthropic",
        model_name="claude",
        audit_sink=sink,
    )
    gw.complete(
        make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=_privacy()),
        make_policy(),
        _BUDGET,
    )
    assert len(sink.entries) == 1  # EXECUTE 1건
    assert len(gw.audit) == 1  # 인메모리 list도 유지
    gw.complete(make_model_request(privacy_decision=None), make_policy(), _BUDGET)
    assert len(sink.entries) == 2  # BLOCK도 기록


def test_default_sink_none_keeps_inmemory_list():
    gw = StaticModelGateway(
        provider=lambda _p: ("out:1", make_model_usage()),
        provider_name="anthropic",
        model_name="claude",
    )
    gw.complete(
        make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=_privacy()),
        make_policy(),
        _BUDGET,
    )
    assert len(gw.audit) == 1


def test_sink_failure_is_isolated_and_does_not_break_call():
    class _BoomSink:
        def record(self, entry: object) -> None:
            raise RuntimeError("sink down")

    gw = StaticModelGateway(
        provider=lambda _p: ("out:1", make_model_usage()),
        provider_name="anthropic",
        model_name="claude",
        audit_sink=_BoomSink(),
    )
    res = gw.complete(
        make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=_privacy()),
        make_policy(),
        _BUDGET,
    )
    assert res.decision is ModelDecision.REDACT_AND_EXECUTE  # sink 예외가 모델콜을 깨지 않음
    assert len(gw.audit) == 1


def test_repository_audit_sink_writes_privacy_safe_entry_to_existing_audit_log():
    class _Repo:
        def __init__(self) -> None:
            self.calls = []

        def insert(self, entity, row, scope):
            self.calls.append((entity, row, scope))
            return row

    repo = _Repo()
    sink = RepositoryAuditSink(repo)  # type: ignore[arg-type]

    sink.record(
        {
            "event": "EXECUTE",
            "request": "req-1",
            "tenant_id": "11111111-1111-1111-1111-111111111111",
            "actor_id": "22222222-2222-2222-2222-222222222222",
            "run_id": "run-1",
            "input_tokens": "12",
            "output_tokens": "7",
            "estimated_cost_krw": "3",
            "usage_provenance": "estimated",
            "usage_estimator_version": "input:utf8-json-bytes-v1",
        }
    )

    entity, row, scope = repo.calls[0]
    assert entity == "audit_log"
    assert row["tenant_id"] == scope.tenant_id
    assert row["action"] == "model_gateway.EXECUTE"
    assert row["target"] == "req-1"
    assert '"input_tokens":"12"' in row["diff_ref"]
    assert '"usage_provenance":"estimated"' in row["diff_ref"]
    assert '"usage_estimator_version":"input:utf8-json-bytes-v1"' in row["diff_ref"]


def test_repository_audit_sink_requires_tenant_and_request_binding():
    class _Repo:
        def insert(self, *_args):
            raise AssertionError("must not write")

    sink = RepositoryAuditSink(_Repo())  # type: ignore[arg-type]

    for entry in ({"request": "req"}, {"tenant_id": "tenant"}):
        try:
            sink.record(entry)
        except ValueError:
            pass
        else:
            raise AssertionError("missing audit binding must fail closed")
