from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from src.application.mon03_dossier import Mon03DossierDispatcher
from src.domain.interfaces.ports import (
    AgentContextProjection,
    ContextFact,
    Observation,
    PrivacyDecision,
)

from test.builders import make_model_request, make_run_context
from test.fakes import FakeTenantScope


class _Queue:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def enqueue(self, **kwargs):
        self.calls.append(kwargs)
        return str(uuid4())


def _inputs(*, capability: str = "mon03", selected: bool = True):
    ctx = make_run_context(
        capability=capability,
        lease_owner="outer-worker",
        run_version=3,
    )
    fact = ContextFact(
        fact_ref="grant:2026-1",
        text="Reviewed public grant closes on 2026-08-01.",
        citation_ref="source:bizinfo:2026-1",
        data_class="public",
        trust_level="reviewed",
    )
    projection = AgentContextProjection(
        capability=capability,
        summary_ref=f"sensor:{capability}:1",
        facts=(fact,) if selected else (),
        citation_refs=(fact.citation_ref,) if selected else (),
        candidate_tools=(),
        selected_refs=(fact.fact_ref,) if selected else (),
        dropped_refs=(),
        blocked_count=0,
        estimated_input_tokens=40,
        estimator_version="utf8-json-bytes-v1",
    )
    privacy = PrivacyDecision(
        decision_id="privacy:mon03:base",
        request_id="mr-1",
        purpose="grant_match",
        data_class="internal",
        allowed_provider_transfer=True,
        redaction_profile="default",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version=ctx.policy.policy_version,
        data_classification_row_id="DCM-001",
        data_classification_policy_ref=ctx.policy.data_classification_policy_ref,
    )
    request = make_model_request(
        identity=ctx.identity,
        purpose="grant_match",
        provider_allowlist=ctx.policy.provider_allowlist,
        model_policy_version=ctx.policy.model_policy_version,
        context_projection=projection,
        privacy_decision=privacy,
        raw_payload={"messages": [{"role": "user", "content": "unsafe duplicate"}]},
        output_schema_ref="agent-decision.v2",
        lease_owner=ctx.lease_owner,
        run_version=ctx.run_version,
    )
    observation = Observation(
        capability=capability,
        summary_ref=projection.summary_ref,
        signals={"source": "state:grants_catalog", "row_count": "1"},
        facts=projection.facts,
    )
    return ctx, observation, request, projection


def test_dispatcher_freezes_ref_only_dossier_job_under_parent_claim():
    queue = _Queue()
    dispatcher = Mon03DossierDispatcher(queue)
    ctx, observation, request, projection = _inputs()

    job_ref = dispatcher.enqueue(
        ctx=ctx,
        observation=observation,
        request=request,
        scope=FakeTenantScope(ctx.identity.tenant_id),
        parent_step_id="capability:enqueue-dossier",
    )

    assert job_ref is not None and job_ref.startswith("deep-agent-job:")
    assert len(queue.calls) == 1
    submitted = queue.calls[0]
    frozen = submitted["request"]
    assert frozen.purpose == "grant_draft"
    assert frozen.raw_payload == {}
    assert frozen.output_schema_ref is None
    assert frozen.payload_refs == (
        projection.summary_ref,
        *projection.selected_refs,
        *projection.citation_refs,
    )
    assert frozen.privacy_decision is not None
    assert frozen.privacy_decision.request_id == frozen.request_id
    assert frozen.privacy_decision.purpose == "grant_draft"
    assert submitted["idempotency_key"] == f"deep-agent:{ctx.identity.run_id}:dossier:v1"
    assert submitted["timeout_seconds"] == 240
    assert submitted["max_attempts"] == 3


def test_dispatcher_is_selective_and_never_enqueues_without_admitted_mon03_evidence():
    queue = _Queue()
    dispatcher = Mon03DossierDispatcher(queue)
    for capability, selected in (("exe01", True), ("mon03", False)):
        ctx, observation, request, _ = _inputs(capability=capability, selected=selected)
        request = replace(request, identity=ctx.identity)
        assert (
            dispatcher.enqueue(
                ctx=ctx,
                observation=observation,
                request=request,
                scope=FakeTenantScope(ctx.identity.tenant_id),
                parent_step_id="capability:enqueue-dossier",
            )
            is None
        )
    assert queue.calls == []
