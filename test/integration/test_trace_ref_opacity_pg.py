"""DB 가 두 번째 벽인가 — trace ref CHECK 실검증 (PLAN_51 Phase 0 · P0.2).

파이썬 층(`_safe_ref`)은 위반을 **변환**한다(해싱, fail-safe). 그 경로를 우회하는 writer 가
생기면 막을 것이 없으므로 DB 가 **거부**한다(fail-loud). 두 층이 같은 규칙을 보는지는
`test/security/test_trace_ref_opacity.py` 의 parity 센서가 지키고, *실제로 거부하는지*는
여기서 실 Postgres 로 확인한다.
"""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore

from test.builders import make_identity, make_policy
from test.conftest import DB_TENANT_A

pytestmark = [pytest.mark.integration, pytest.mark.security]

BASELINE_REF = "trace-baseline:ref-opacity-test"

#: 콜론 있음 + 공백 없음 = **구 CHECK 를 통과했던** 값들.
LEAKING_REFS = (
    pytest.param('{"name":"hong","phone":"01012345678"}', id="compact-json"),
    pytest.param("hong@example.com:010-1234-5678", id="contact-pair"),
    pytest.param("결론:매출이늘었다", id="korean-prose"),
    pytest.param("Payload:UPPERCASE-NAMESPACE", id="uppercase-namespace"),
)


def _envelope(identity, policy, *, payload_ref: str | None) -> ObservabilityEnvelope:
    return ObservabilityEnvelope(
        trace_id=identity.trace_id,
        span_id="span-1",
        parent_span_id=None,
        traceparent=None,
        run_id=identity.run_id,
        session_id=identity.session_id,
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        actor_id=identity.actor_id,
        actor_role=identity.actor_role,
        capability="mon03",
        event_seq=1,
        event_name="agent.run",
        span_kind="agent.run",
        started_at="2026-08-17T00:00:00+00:00",
        ended_at=None,
        service_name="store-os",
        service_version="1",
        deployment_env="test",
        graph_version=identity.graph_version,
        prompt_version=identity.prompt_version,
        agent_version=identity.agent_version,
        model_name=identity.model_name,
        tool_registry_version=identity.tool_registry_version,
        model_policy_version=identity.model_policy_version,
        policy_snapshot_hash=policy.snapshot_hash,
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref=policy.redaction_policy_ref,
        trace_policy_ref=policy.trace_policy_ref,
        retention_class="trace_standard",
        payload_ref=payload_ref,
        payload_ref_acl="tenant:read" if payload_ref else None,
        cost_ref=None,
        eval_ref=None,
    )


def _prepared(run_store, scope_a, app_conn_factory):
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
    )
    run_store.create(identity, policy, scope_a, capability="mon03")
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref=BASELINE_REF,
        revision=1,
        required_events_by_path={"no_action": ("agent.run", "trace.persist")},
    )
    return trajectory, identity, policy


@pytest.mark.parametrize("leaking", LEAKING_REFS)
def test_db_rejects_original_text_shaped_as_a_ref(
    leaking, seed_tenants, run_store, scope_a, app_conn_factory
):
    trajectory, identity, policy = _prepared(run_store, scope_a, app_conn_factory)

    with pytest.raises(psycopg.errors.CheckViolation) as raised:
        trajectory.append_next(
            _envelope(identity, policy, payload_ref=leaking),
            identity,
            policy,
            baseline_ref=BASELINE_REF,
        )

    assert "payload_ref_opaque" in str(raised.value)


def test_db_accepts_production_ref_shapes(seed_tenants, run_store, scope_a, app_conn_factory):
    trajectory, identity, policy = _prepared(run_store, scope_a, app_conn_factory)
    template = _envelope(identity, policy, payload_ref="sha256:" + "a" * 64)

    created, stored = trajectory.append_next(template, identity, policy, baseline_ref=BASELINE_REF)
    hierarchical, hierarchical_event = trajectory.append_next(
        replace(
            template,
            span_id="span-2",
            event_name="trace.persist",
            payload_ref="payload:notify:" + "b" * 64,
        ),
        identity,
        policy,
        baseline_ref=BASELINE_REF,
    )

    assert created.created and hierarchical.created
    assert stored.payload_ref == "sha256:" + "a" * 64
    assert hierarchical_event.payload_ref == "payload:notify:" + "b" * 64


def test_narrowed_constraints_are_present_by_name(pg_admin):
    """이름으로 고정한다 — 이름 없이 두면 이후 마이그레이션이 조용히 되돌릴 수 있다."""
    expected = {
        "agent_trajectory_events_payload_ref_opaque",
        "agent_trajectory_events_payload_ref_acl_opaque",
        "agent_trajectory_events_cost_ref_opaque",
        "agent_trajectory_events_eval_ref_opaque",
        "agent_trajectory_events_baseline_ref_opaque",
        "agent_trace_baselines_baseline_ref_opaque",
    }

    rows = pg_admin.execute(
        "SELECT conname FROM pg_constraint WHERE conname = ANY(%s)", (sorted(expected),)
    ).fetchall()

    assert {row["conname"] for row in rows} == expected
