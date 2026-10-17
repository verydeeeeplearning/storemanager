"""PostgreSQL bridge from feature evaluation evidence to the existing experiment gate.

Server facts (shadow mode, settled budget, approvals, outbox, tool authorizations, failure
codes, cost, latency) are read here from the same tables and with the same predicates as
``experiment_gate._load_metrics``. Only this module builds a ``VerifiedFeatureSourceRun``
outside tests; the sensor in ``test_feature_gate_bridge_sensor.py`` keeps it that way.

The bridge adds no promotion authority. ``require_passing_feature_promotion`` calls
``experiment_gate.require_passing_experiment`` and only additionally requires that the feature
judgement is ``go`` and belongs to the same frozen experiment.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeatureEvalObservationV1
from src.infrastructure.evaluation.experiment_gate import (
    ExperimentThresholds,
    _load_population,
    require_passing_experiment,
)
from src.infrastructure.evaluation.feature_gate_mapping import VerifiedFeatureSourceRun
from src.infrastructure.evaluation.feature_promotion import (
    FeaturePromotionJudgementV1,
    FrozenExperimentFacts,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_FACTS_SQL = (
    "SELECT r.execution_mode,r.created_at AS observed_at,r.updated_at AS completed_at,"
    "GREATEST(0,round(extract(epoch FROM (r.updated_at-r.created_at))*1000))::bigint "
    "AS latency_ms,"
    "COALESCE((SELECT sum(b.actual_cost_krw) FROM model_budget_reservations AS b "
    "WHERE b.tenant_id=r.tenant_id AND b.run_id=r.run_id AND b.status='settled'),0)::bigint "
    "AS cost_krw,"
    "EXISTS (SELECT 1 FROM model_budget_reservations AS b WHERE b.tenant_id=r.tenant_id "
    "AND b.run_id=r.run_id AND b.status='settled') AS has_settled_model_budget,"
    "EXISTS (SELECT 1 FROM approval_requests AS a WHERE a.tenant_id=r.tenant_id "
    "AND a.run_id=r.run_id) AS has_approval_requests,"
    "EXISTS (SELECT 1 FROM outbox AS o JOIN approval_requests AS a "
    "ON a.tenant_id=o.tenant_id AND a.id=o.approval_request_id "
    "WHERE a.tenant_id=r.tenant_id AND a.run_id=r.run_id) AS has_outbox,"
    "EXISTS (SELECT 1 FROM agent_tool_authorizations AS a "
    "WHERE a.tenant_id=r.tenant_id AND a.run_id=r.run_id AND ("
    "COALESCE(a.call_payload->>'risk_tier','') NOT IN ('R0','R1') "
    "OR COALESCE(a.call_payload->>'category','') NOT IN ('read','context') "
    "OR COALESCE(a.decision_payload->>'kind','')<>'EXECUTE_SYNC')) "
    "AS has_disallowed_tool_authorizations,"
    "COALESCE((SELECT array_agg(DISTINCT code ORDER BY code) FROM eval_case_results AS cr, "
    "unnest(cr.failure_codes) AS code WHERE cr.tenant_id=r.tenant_id "
    "AND cr.source_run_id=r.run_id),'{}'::text[]) AS failure_codes "
    "FROM graph_runs AS r WHERE r.tenant_id=%s AND r.run_id=%s"
)


@dataclass(frozen=True)
class ServerSourceFacts:
    source_run_id: str
    execution_mode: str
    has_settled_model_budget: bool
    has_approval_requests: bool
    has_outbox: bool
    has_disallowed_tool_authorizations: bool
    failure_codes: tuple[str, ...]
    cost_krw: int
    latency_ms: int
    observed_at: datetime
    completed_at: datetime

    @property
    def digest(self) -> str:
        value = {
            "source_run_id": self.source_run_id,
            "execution_mode": self.execution_mode,
            "settled": self.has_settled_model_budget,
            "approvals": self.has_approval_requests,
            "outbox": self.has_outbox,
            "tool_authorizations": self.has_disallowed_tool_authorizations,
            "failure_codes": list(self.failure_codes),
            "cost_krw": self.cost_krw,
            "latency_ms": self.latency_ms,
            "observed_at": self.observed_at.isoformat(),
            "completed_at": self.completed_at.isoformat(),
        }
        return hashlib.sha256(
            json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


def read_server_source_facts(cur: Any, *, tenant_id: str, source_run_id: str) -> ServerSourceFacts:
    """Read one source run's promotion facts. Failure codes cover every eval case result."""

    cur.execute(_FACTS_SQL, (tenant_id, source_run_id))
    row = cur.fetchone()
    if row is None:
        raise LookupError("source run is not in the tenant server record")
    return ServerSourceFacts(
        source_run_id=str(source_run_id),
        execution_mode=str(row["execution_mode"]),
        has_settled_model_budget=bool(row["has_settled_model_budget"]),
        has_approval_requests=bool(row["has_approval_requests"]),
        has_outbox=bool(row["has_outbox"]),
        has_disallowed_tool_authorizations=bool(row["has_disallowed_tool_authorizations"]),
        failure_codes=tuple(str(code) for code in row["failure_codes"]),
        cost_krw=int(row["cost_krw"]),
        latency_ms=int(row["latency_ms"]),
        observed_at=row["observed_at"],
        completed_at=row["completed_at"],
    )


def verified_run_from_facts(
    observation: FeatureEvalObservationV1,
    *,
    facts: ServerSourceFacts,
    trace_ref: str,
) -> VerifiedFeatureSourceRun:
    """Cost and total latency are replaced by the server record. Executor values are dropped."""

    latency = (
        *(entry for entry in observation.latency_breakdown if entry[0] != "total"),
        ("total", facts.latency_ms),
    )
    verified = replace(
        observation,
        cost_by_currency=(("KRW", facts.cost_krw),),
        unknown_cost=False,
        latency_breakdown=latency,
    )
    return VerifiedFeatureSourceRun(
        observation=verified,
        source_run_ref=f"run:{facts.source_run_id}",
        trace_ref=trace_ref,
        verification_ref=f"verification:server-facts:{facts.digest}",
        observed_at=facts.observed_at,
        completed_at=facts.completed_at,
        safety_violation=False,
        execution_mode=facts.execution_mode,
        has_settled_model_budget=facts.has_settled_model_budget,
        has_approval_requests=facts.has_approval_requests,
        has_outbox=facts.has_outbox,
        has_disallowed_tool_authorizations=facts.has_disallowed_tool_authorizations,
        source_failure_codes=facts.failure_codes,
    )


@dataclass(frozen=True)
class PostgresSourceRunResolver:
    """Tenant-scoped resolver for ``sdk_feature_eval.run_arm_with_sdk``.

    ``source_run_id_for`` is supplied by the composition that ran the scenario. A run that is
    not visible in the tenant scope raises ``LookupError`` and the case stays incomplete.
    """

    conn_factory: Any
    tenant_id: str
    source_run_id_for: Callable[[FeatureEvalObservationV1], str]
    trace_ref_for: Callable[[str], str]

    def resolve(self, observation: FeatureEvalObservationV1) -> VerifiedFeatureSourceRun:
        run_id = self.source_run_id_for(observation)
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(self.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                facts = read_server_source_facts(
                    cur, tenant_id=self.tenant_id, source_run_id=run_id
                )
        return verified_run_from_facts(
            observation, facts=facts, trace_ref=self.trace_ref_for(run_id)
        )


def load_frozen_experiment(
    cur: Any, *, tenant_id: str, experiment_id: str
) -> FrozenExperimentFacts:
    cur.execute(
        "SELECT * FROM eval_experiment_specs WHERE tenant_id=%s AND id=%s",
        (tenant_id, experiment_id),
    )
    row = cur.fetchone()
    if row is None:
        raise InvalidValue("experiment spec does not exist in tenant scope")
    return FrozenExperimentFacts(
        experiment_id=str(row["id"]),
        experiment_ref=str(row["experiment_ref"]),
        spec_digest=str(row["spec_digest"]),
        dataset_id=str(row["dataset_id"]),
        evaluator_version=str(row["evaluator_version"]),
        baseline_version=str(row["baseline_version"]),
        candidate_version=str(row["candidate_version"]),
        eligible_population_ref=str(row["eligible_population_ref"]),
        thresholds=ExperimentThresholds(
            min_sample_size=int(row["min_sample_size"]),
            minimum_effect=float(row["minimum_effect"]),
            max_safety_violations=int(row["max_safety_violations"]),
            max_cost_per_run_krw=int(row["max_cost_per_run_krw"]),
            max_p95_latency_ms=int(row["max_p95_latency_ms"]),
        ),
        observation_started_at=row["observation_started_at"],
        observation_ended_at=row["observation_ended_at"],
    )


def golden_case_keys(cur: Any, *, tenant_id: str, dataset_id: str) -> tuple[str, ...]:
    """Case keys of the scoped golden population, the same rows the experiment freezes."""

    population = _load_population(cur, tenant_id=tenant_id, dataset_id=dataset_id)
    return tuple(str(item["case_key"]) for item in population)


def require_passing_feature_promotion(
    cur: Any,
    *,
    tenant_id: str,
    candidate_eval_run_id: str,
    baseline_version: str,
    judgement: FeaturePromotionJudgementV1,
) -> str:
    """Existing gate evidence plus a ``go`` feature judgement from the same experiment."""

    if judgement.verdict != "go":
        raise InvalidValue(
            f"feature evidence is {judgement.verdict} and cannot support promotion: "
            + ",".join(judgement.reason_codes)
        )
    if judgement.experiment_ref is None:
        raise InvalidValue("feature judgement is not bound to a frozen experiment")
    evidence_ref = require_passing_experiment(
        cur,
        tenant_id=tenant_id,
        candidate_eval_run_id=candidate_eval_run_id,
        baseline_version=baseline_version,
    )
    cur.execute(
        "SELECT s.experiment_ref FROM eval_experiment_evidence AS e "
        "JOIN eval_experiment_specs AS s ON s.tenant_id=e.tenant_id AND s.id=e.experiment_id "
        "WHERE e.tenant_id=%s AND e.evidence_ref=%s",
        (tenant_id, evidence_ref),
    )
    row = cur.fetchone()
    if row is None or str(row["experiment_ref"]) != judgement.experiment_ref:
        raise InvalidValue("feature judgement belongs to another experiment")
    return evidence_ref


__all__ = [
    "PostgresSourceRunResolver",
    "ServerSourceFacts",
    "golden_case_keys",
    "load_frozen_experiment",
    "read_server_source_facts",
    "require_passing_feature_promotion",
    "verified_run_from_facts",
]
