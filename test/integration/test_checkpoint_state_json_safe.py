"""INV-4 — capability state는 JSON refs만(도메인 클래스 직렬화 금지) (PLAN_38 F-D-3).

PolicySnapshot/RunContext 등을 체크포인터에 직렬화하면 클래스 진화 시 parked run 역직렬화
불능·stale snapshot 집행. CapabilityState 주석 + 실제 park된 state의 json 직렬화로 강제한다.
"""

import hashlib
import json
import typing

import pytest
from src.application.capability_tick import CapabilityTickService
from src.domain.interfaces.ports import ContextFact, Observation
from src.domain.services.checkpoint_safety import checkpoint_observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.graph_driver import (
    CapabilityState,
    GraphRunDriver,
    build_capability_graph,
)

from test.builders import make_run_context
from test.fakes import FakeModelGateway, FakeSensor, FakeTenantScope

pytestmark = [pytest.mark.integration]

_FORBIDDEN_TYPES = (
    "PolicySnapshot",
    "RunContext",
    "RuntimeIdentity",
    "DecideResult",
    "ModelResult",
    "ToolDecision",
    "ToolCallEnvelope",
    "RuntimeControlKnobs",
)


class _Resolver:
    def resolve(self, run_id, scope, **claim):
        return make_run_context(
            allowed_tools={"propose_x": "R2"},
            run_id=run_id,
            actor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            actor_role="agent",
            auth_type="platform_service_account",
            **claim,
        )


def _write_graph():
    sensor = FakeSensor(
        Observation(
            capability="mon03",
            summary_ref="s:1",
            signals={
                "source": "state:proposal_inputs",
                "row_count": "1",
                "raw_customer_note": "call 010-1234-5678",
                "credential_ref": "sk-live-secret",
            },
            facts=(
                ContextFact(
                    fact_ref="fact:owner-contact",
                    text="owner phone 010-1234-5678 secret-token",
                    citation_ref="state:owner:contact",
                    data_class="confidential",
                    trust_level="reviewed",
                    contains_pii=True,
                ),
            ),
        )
    )
    service = CapabilityTickService(
        sensor=sensor, model_gateway=FakeModelGateway(), tool_policy=StaticToolPolicyGateway()
    )
    return build_capability_graph(
        service=service,
        ctx_resolver=_Resolver(),
        scope_factory=FakeTenantScope,
        approval_stager=lambda run_id, scope, intent: f"appr:{run_id}",
        nonce_consumer=lambda run_id, approval_request_id, scope: True,
        executor_factory=lambda r, s, i: lambda: "ref",
    )


def test_capability_state_annotations_have_no_domain_classes():
    hints = typing.get_type_hints(CapabilityState)
    for name, hint in hints.items():
        text = str(hint)
        leak = [t for t in _FORBIDDEN_TYPES if t in text]
        assert not leak, f"CapabilityState.{name}이 도메인 클래스 운반(INV-4): {leak}"


def test_parked_state_is_json_serializable():
    graph = _write_graph()
    config = {"configurable": {"thread_id": "t1:run-w"}}
    driver = GraphRunDriver(graph, initial_state={"steps": []}, seed_identity=True)
    driver(
        ClaimedRun(
            run_id="run-w",
            run_version=7,
            status="running",
            lease_owner="worker-secret",
        ),
        FakeTenantScope("t1"),
    )  # gate에서 park
    values = graph.get_state(config).values
    # 도메인 클래스가 state에 새면 json.dumps가 TypeError → INV-4 위반.
    json.dumps(values)
    signals = values["observation"]["signals"]
    assert signals == {"source": "state:proposal_inputs", "row_count": "1"}
    serialized_values = json.dumps(values)
    assert "010-1234-5678" not in serialized_values
    assert "secret-token" not in serialized_values
    checkpoint_fact = values["observation"]["facts"][0]
    assert "text" not in checkpoint_fact
    assert checkpoint_fact["fact_ref"] == "fact:owner-contact"
    assert checkpoint_fact["content_ref"] is None
    assert checkpoint_fact["contains_pii"] is True
    pii_digest = hashlib.sha256(b"owner phone 010-1234-5678 secret-token").hexdigest()
    assert pii_digest not in serialized_values
    saver = graph.checkpointer
    assert pii_digest not in repr(saver.storage)
    assert pii_digest not in repr(saver.writes)
    assert pii_digest not in repr(saver.blobs)
    assert values.get("needs_approval") is True  # write는 승인 대기로 park
    assert "observation" in values  # refs(dict)만 운반
    # Queue claim은 invocation-only Runtime context다. checkpoint config/metadata에 남으면
    # stale worker 권한이 resume history를 통해 재주입될 수 있다.
    for snapshot in graph.get_state_history(config):
        persisted = json.dumps(
            {"config": snapshot.config, "metadata": snapshot.metadata},
            default=str,
        )
        assert '"lease_owner"' not in persisted
        assert '"run_version"' not in persisted
        assert "worker-secret" not in persisted


@pytest.mark.parametrize(
    ("summary_ref", "fact_ref", "citation_ref"),
    [
        ("summary:010-1234-5678", "fact:safe", "source:safe"),
        ("summary:safe", "fact:secret token", "source:safe"),
        ("summary:safe", "fact:safe", "source:nvapi-ABCDEFGH12345678"),
    ],
)
def test_checkpoint_rejects_non_opaque_or_sensitive_refs(
    summary_ref: str,
    fact_ref: str,
    citation_ref: str,
) -> None:
    observation = Observation(
        capability="mon03",
        summary_ref=summary_ref,
        signals={"source": "state:grants", "row_count": "1"},
        facts=(
            ContextFact(
                fact_ref=fact_ref,
                text="safe text",
                citation_ref=citation_ref,
                data_class="public",
                trust_level="reviewed",
            ),
        ),
    )

    with pytest.raises(ValueError, match="bounded opaque reference"):
        checkpoint_observation(observation)


@pytest.mark.parametrize(
    "signals",
    [
        {"source": "state:nvapi-ABCDEFGH12345678", "row_count": "1"},
        {"source": "state:grants", "row_count": "01"},
        {"source": "state:grants", "row_count": "1", "data_class": "secret"},
    ],
)
def test_checkpoint_rejects_sensitive_or_noncanonical_signals(signals: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="checkpoint (?:signal|signal source)"):
        checkpoint_observation(
            Observation(
                capability="mon03",
                summary_ref="summary:safe",
                signals=signals,
            )
        )


def test_checkpoint_fact_count_and_text_are_bounded() -> None:
    def fact(index: int, text: str = "safe") -> ContextFact:
        return ContextFact(
            fact_ref=f"fact:{index}",
            text=text,
            citation_ref=f"source:{index}",
            data_class="public",
            trust_level="reviewed",
        )

    with pytest.raises(ValueError, match="facts exceed the bounded input limit"):
        checkpoint_observation(
            Observation(
                capability="mon03",
                summary_ref="summary:too-many",
                facts=tuple(fact(index) for index in range(21)),
            )
        )
    with pytest.raises(ValueError, match="fact text exceeds the bounded input limit"):
        checkpoint_observation(
            Observation(
                capability="mon03",
                summary_ref="summary:too-large",
                facts=(fact(1, "x" * 4_001),),
            )
        )


def test_checkpoint_detector_omits_unflagged_sensitive_fact_digest() -> None:
    text = "owner phone 010-9876-5432"
    checkpoint = checkpoint_observation(
        Observation(
            capability="mon03",
            summary_ref="summary:detected-pii",
            facts=(
                ContextFact(
                    fact_ref="fact:owner-contact-unflagged",
                    text=text,
                    citation_ref="source:owner-contact-unflagged",
                    data_class="confidential",
                    trust_level="reviewed",
                    contains_pii=False,
                ),
            ),
        )
    )

    fact = checkpoint["facts"][0]
    assert fact["contains_pii"] is True
    assert fact["content_ref"] is None
    assert hashlib.sha256(text.encode()).hexdigest() not in json.dumps(checkpoint)
