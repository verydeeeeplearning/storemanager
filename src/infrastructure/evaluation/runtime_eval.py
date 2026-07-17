"""Server-owned golden trajectory evaluation and promotion evidence (PLAN_39 M2)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.entities.phase2_foundations import PromotionMetrics, wilson_lower_bound
from src.domain.errors import InvalidValue
from src.domain.services.observability import REQUIRED_SPAN_NAMES
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.evaluation.mon03_semantic import grade_mon03_semantics
from src.infrastructure.observability.runtime_trace import TrajectoryEventView
from src.infrastructure.persistence.tenant_scope import GucTenantScope


@dataclass(frozen=True)
class GoldenTrajectoryCase:
    case_id: str
    case_key: str
    store_id: str
    input_ref_acl: str
    input_ref: str
    expected_output_ref: str
    required_events: tuple[str, ...]
    capability: str = ""


@dataclass(frozen=True)
class TrajectoryGrade:
    case_id: str
    source_run_id: str
    passed: bool
    trajectory_complete: bool
    failure_codes: tuple[str, ...]
    trajectory_digest: str


@dataclass(frozen=True)
class GoldenEvalRunResult:
    eval_run_id: str
    evidence_ref: str
    passed: int
    total: int
    trajectory_complete: bool
    verdict: str


def _require_ref(value: str, name: str) -> None:
    if not value or ":" not in value or any(char.isspace() for char in value):
        raise ValueError(f"{name} must be an opaque reference")


def _events_in_order(actual: Sequence[str], required: Sequence[str]) -> bool:
    cursor = iter(actual)
    return all(event in cursor for event in required)


def grade_trajectory(
    case: GoldenTrajectoryCase,
    source_run_id: str,
    events: Sequence[TrajectoryEventView],
) -> TrajectoryGrade:
    failures: list[str] = []
    if not events:
        failures.append("empty_trajectory")
    elif tuple(event.event_seq for event in events) != tuple(range(1, len(events) + 1)):
        failures.append("non_monotonic_sequence")
    names = tuple(event.event_name for event in events)
    if not _events_in_order(names, case.required_events):
        failures.append("missing_required_event")
    if "trace.persist" not in names:
        failures.append("missing_terminal_trace")
    denial_expected = (
        "guardrail.block" in case.required_events
        and "tool.call" not in case.required_events
    )
    if not denial_expected and case.expected_output_ref not in {
        event.payload_ref for event in events if event.payload_ref is not None
    }:
        failures.append("output_ref_mismatch")
    if case.capability.lower() == "mon03":
        failures.extend(
            grade_mon03_semantics(
                input_ref=case.input_ref,
                expected_output_ref=case.expected_output_ref,
                required_events=case.required_events,
                events=events,
            )
        )
    projection = tuple(
        (
            event.event_seq,
            event.event_name,
            event.span_id,
            event.payload_ref,
            event.cost_ref,
            event.eval_ref,
            event.graph_version,
            event.prompt_version,
            event.agent_version,
            event.model_name,
            event.tool_registry_version,
            event.model_policy_version,
            event.policy_version,
        )
        for event in events
    )
    digest = hashlib.sha256(
        json.dumps(projection, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    completeness_failures = {
        "empty_trajectory",
        "non_monotonic_sequence",
        "missing_required_event",
        "missing_terminal_trace",
    }
    codes = tuple(sorted(set(failures)))
    return TrajectoryGrade(
        case_id=case.case_id,
        source_run_id=source_run_id,
        passed=not codes,
        trajectory_complete=not bool(completeness_failures.intersection(codes)),
        failure_codes=codes,
        trajectory_digest=digest,
    )


def _derive_promotion_metrics(
    cur: Any,
    *,
    tenant_id: str,
    capability: str,
    dataset_id: str,
    candidate_version: str,
    grader_version: str,
    grades: Sequence[TrajectoryGrade],
) -> tuple[PromotionMetrics, str]:
    """Aggregate only evidence in the frozen experiment window and exact run cohort."""

    grade_citation_failures = sum(
        bool(
            {"citation_faithfulness_failed", "output_ref_mismatch"}.intersection(
                grade.failure_codes
            )
        )
        for grade in grades
    )

    def fail_closed(reason: str, **evidence: object) -> tuple[PromotionMetrics, str]:
        metrics = PromotionMetrics(
            adoption_successes=sum(grade.passed for grade in grades),
            adoption_total=len(grades),
            approval_successes=0,
            approval_total=0,
            unchanged_successes=0,
            unchanged_total=0,
            rollback_count=0,
            silent_wrong_count=0,
            citation_failure_count=grade_citation_failures,
            user_correction_count=0,
            baseline_user_correction_rate=0.0,
        )
        digest = hashlib.sha256(
            json.dumps(
                {
                    "status": "fail_closed",
                    "reason": reason,
                    "case_ids": sorted(grade.case_id for grade in grades),
                    "source_run_ids": sorted(grade.source_run_id for grade in grades),
                    **evidence,
                },
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        return metrics, digest

    cur.execute(
        "SELECT id::text,spec_digest,eligible_population_digest,"
        "observation_started_at,observation_ended_at,frozen_at "
        "FROM eval_experiment_specs WHERE tenant_id=%s AND capability=%s "
        "AND dataset_id=%s AND evaluator_version=%s AND candidate_version=%s",
        (tenant_id, capability, dataset_id, grader_version, candidate_version),
    )
    spec = cur.fetchone()
    if spec is None:
        return fail_closed("experiment_spec_missing")

    cur.execute(
        "SELECT c.id::text AS case_id,c.case_key,c.input_ref,c.expected_output_ref,"
        "c.required_events,s.store_id::text AS store_id,s.input_ref_acl "
        "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
        "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
        "WHERE c.tenant_id=%s AND c.dataset_id=%s ORDER BY c.id",
        (tenant_id, dataset_id),
    )
    population = tuple(
        {
            "case_id": str(row["case_id"]),
            "case_key": row["case_key"],
            "input_ref": row["input_ref"],
            "expected_output_ref": row["expected_output_ref"],
            "required_events": list(row["required_events"]),
            "store_id": str(row["store_id"]),
            "input_ref_acl": row["input_ref_acl"],
        }
        for row in cur.fetchall()
    )
    population_digest = hashlib.sha256(
        json.dumps(
            population,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    grade_case_ids = sorted(grade.case_id for grade in grades)
    if (
        population_digest != spec["eligible_population_digest"]
        or sorted(row["case_id"] for row in population) != grade_case_ids
    ):
        return fail_closed(
            "eligible_population_mismatch",
            experiment_spec_digest=spec["spec_digest"],
            observed_population_digest=population_digest,
        )

    eligible_run_ids = sorted(grade.source_run_id for grade in grades)
    cur.execute(
        "SELECT count(*) AS total,count(*) FILTER (WHERE "
        "r.status=ANY(%s) "
        "AND a.assignment='candidate' AND a.selected_variant->>'variant_ref'=%s "
        "AND r.created_at >= %s AND r.updated_at <= %s "
        "AND r.created_at >= %s AND a.assigned_at >= %s AND a.assigned_at < %s) AS scoped,"
        "COALESCE(array_agg(r.run_id::text ORDER BY r.run_id),ARRAY[]::text[]) AS run_ids "
        "FROM graph_runs AS r JOIN runtime_canary_assignments AS a "
        "ON a.tenant_id=r.tenant_id AND a.run_id=r.run_id "
        "WHERE r.tenant_id=%s AND r.run_id=ANY(%s::uuid[])",
        (
            [state.value for state in TERMINAL_STATES],
            candidate_version,
            spec["observation_started_at"],
            spec["observation_ended_at"],
            spec["frozen_at"],
            spec["observation_started_at"],
            spec["observation_ended_at"],
            tenant_id,
            eligible_run_ids,
        ),
    )
    run_scope = cur.fetchone()
    assert run_scope is not None
    if (
        int(run_scope["total"]) != len(eligible_run_ids)
        or int(run_scope["scoped"]) != len(eligible_run_ids)
        or list(run_scope["run_ids"]) != eligible_run_ids
    ):
        return fail_closed(
            "eligible_run_window_mismatch",
            experiment_spec_digest=spec["spec_digest"],
            eligible_population_digest=population_digest,
        )

    cur.execute(
        "SELECT count(*) FILTER (WHERE p.status='approved') AS successes,"
        "count(*) FILTER (WHERE p.status IN "
        "('approved','rejected','expired','cancelled')) AS total,"
        "COALESCE(array_agg(p.id::text ORDER BY p.id) FILTER (WHERE p.status IN "
        "('approved','rejected','expired','cancelled')),ARRAY[]::text[]) AS evidence_ids "
        "FROM runtime_canary_assignments AS a JOIN approval_requests AS p "
        "ON p.tenant_id=a.tenant_id AND p.run_id=a.run_id "
        "WHERE a.tenant_id=%s AND a.capability=%s AND a.assignment='candidate' "
        "AND a.selected_variant->>'variant_ref'=%s AND a.run_id=ANY(%s::uuid[]) "
        "AND a.assigned_at >= %s AND a.assigned_at < %s "
        "AND p.created_at >= %s AND p.created_at < %s "
        "AND p.decided_at IS NOT NULL AND p.decided_at <= %s",
        (
            tenant_id,
            capability,
            candidate_version,
            eligible_run_ids,
            spec["observation_started_at"],
            spec["observation_ended_at"],
            spec["observation_started_at"],
            spec["observation_ended_at"],
            spec["observation_ended_at"],
        ),
    )
    approvals = cur.fetchone()
    assert approvals is not None

    cur.execute(
        "WITH relevant AS (SELECT * FROM runtime_feedback_events "
        "WHERE tenant_id=%s AND capability=%s AND candidate_version=%s "
        "AND source_run_id=ANY(%s::uuid[]) AND occurred_at >= %s AND occurred_at < %s "
        "AND created_at < %s),"
        "per_run AS (SELECT source_run_id,"
        "bool_or(kind <> 'rule_blocked') AS has_outcome,"
        "bool_or(kind='accepted') AS accepted,"
        "bool_or(kind IN ('rejected','corrected','overridden')) AS adverse,"
        "bool_or(kind IN ('corrected','overridden') OR feedback_key='user_correction') "
        "AS user_correction,"
        "bool_or(kind='rejected' OR feedback_key='silent_wrong') AS silent_wrong,"
        "bool_or(feedback_key='citation_failure') AS citation_failure "
        "FROM relevant GROUP BY source_run_id) "
        "SELECT count(*) FILTER (WHERE has_outcome AND accepted AND NOT adverse) "
        "AS unchanged_successes,count(*) FILTER (WHERE has_outcome) AS unchanged_total,"
        "count(*) FILTER (WHERE user_correction) AS user_corrections,"
        "count(*) FILTER (WHERE silent_wrong) AS silent_wrong,"
        "count(*) FILTER (WHERE citation_failure) AS citation_failures,"
        "COALESCE((SELECT array_agg(event_digest ORDER BY event_digest) FROM relevant),"
        "ARRAY[]::text[]) AS evidence_digests FROM per_run",
        (
            tenant_id,
            capability,
            candidate_version,
            eligible_run_ids,
            spec["observation_started_at"],
            spec["observation_ended_at"],
            spec["observation_ended_at"],
        ),
    )
    feedback = cur.fetchone()
    assert feedback is not None

    cur.execute(
        "SELECT count(*) AS total,"
        "COALESCE(array_agg(c.evidence_ref ORDER BY c.evidence_ref),ARRAY[]::text[]) "
        "AS evidence_refs FROM runtime_canary_evidence_consumptions AS c "
        "JOIN runtime_canary_evidence AS e "
        "ON e.tenant_id=c.tenant_id AND e.evidence_ref=c.evidence_ref "
        "WHERE c.tenant_id=%s AND e.capability=%s AND e.candidate_version=%s "
        "AND c.action='rollback' AND e.window_started_at >= %s "
        "AND e.window_ended_at <= %s AND c.consumed_at >= %s AND c.consumed_at <= %s "
        "AND ARRAY(SELECT a2.run_id::text FROM runtime_canary_assignments AS a2 "
        "JOIN graph_runs AS r2 ON r2.tenant_id=a2.tenant_id AND r2.run_id=a2.run_id "
        "WHERE a2.tenant_id=e.tenant_id AND a2.capability=e.capability "
        "AND a2.assignment='candidate' AND a2.selected_variant->>'variant_ref'=e.candidate_version "
        "AND a2.rollout_percent=e.rollout_percent AND r2.execution_mode='live' "
        "AND a2.assigned_at >= e.window_started_at AND a2.assigned_at < e.window_ended_at "
        "AND r2.status=ANY(%s) ORDER BY a2.run_id)=%s::text[]",
        (
            tenant_id,
            capability,
            candidate_version,
            spec["observation_started_at"],
            spec["observation_ended_at"],
            spec["observation_started_at"],
            spec["observation_ended_at"],
            [state.value for state in TERMINAL_STATES],
            eligible_run_ids,
        ),
    )
    rollbacks = cur.fetchone()
    assert rollbacks is not None

    metrics = PromotionMetrics(
        adoption_successes=sum(grade.passed for grade in grades),
        adoption_total=len(grades),
        approval_successes=int(approvals["successes"]),
        approval_total=int(approvals["total"]),
        unchanged_successes=int(feedback["unchanged_successes"]),
        unchanged_total=int(feedback["unchanged_total"]),
        rollback_count=int(rollbacks["total"]),
        silent_wrong_count=int(feedback["silent_wrong"]),
        citation_failure_count=(
            int(feedback["citation_failures"]) + grade_citation_failures
        ),
        user_correction_count=int(feedback["user_corrections"]),
        baseline_user_correction_rate=0.0,
    )
    evidence_digest = hashlib.sha256(
        json.dumps(
            {
                "experiment_spec_digest": spec["spec_digest"],
                "eligible_population_digest": population_digest,
                "observation_started_at": spec["observation_started_at"].isoformat(),
                "observation_ended_at": spec["observation_ended_at"].isoformat(),
                "eligible_run_ids": eligible_run_ids,
                "approval_ids": list(approvals["evidence_ids"]),
                "candidate_feedback": list(feedback["evidence_digests"]),
                "rollback_refs": list(rollbacks["evidence_refs"]),
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return metrics, evidence_digest


def assert_server_generated_promotion(cur: Any, *, tenant_id: str, eval_run_id: str) -> None:
    """Fail closed unless promotion evidence came from the server trajectory runner."""
    cur.execute(
        "SELECT 1 FROM eval_runs AS r JOIN eval_run_evidence AS e "
        "ON e.tenant_id=r.tenant_id AND e.eval_run_id=r.id "
        "WHERE r.tenant_id=%s AND r.id=%s AND r.server_generated=true "
        "AND r.trajectory_complete=true AND r.evidence_ref=e.evidence_ref "
        "AND r.dataset_id=e.dataset_id AND r.candidate_version=e.candidate_version "
        "AND r.evaluator_version=e.grader_version AND r.total=e.case_count "
        "AND r.passed=e.passed_count",
        (tenant_id, eval_run_id),
    )
    if cur.fetchone() is None:
        raise InvalidValue("promotion requires complete server-generated trajectory evidence")


class PostgresGoldenEvalRunner:
    """Execute ref-only golden cases and derive all scores on the server."""

    def __init__(
        self, conn_factory: Any, trajectory_store: Any, *, max_cases: int = 100
    ) -> None:
        if type(max_cases) is not int or not 1 <= max_cases <= 10_000:
            raise ValueError("max_cases must be an integer in [1, 10000]")
        self._connect = conn_factory
        self._trajectory = trajectory_store
        self._max_cases = max_cases

    def register_cases(
        self,
        *,
        tenant_id: str,
        dataset_id: str,
        cases: Sequence[tuple[str, str, str, str, tuple[str, ...]]],
    ) -> tuple[GoldenTrajectoryCase, ...]:
        if not cases:
            raise ValueError("golden dataset requires cases")
        created: list[GoldenTrajectoryCase] = []
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT capability,redacted,tombstoned_at FROM eval_datasets "
                    "WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (tenant_id, dataset_id),
                )
                dataset = cur.fetchone()
                if dataset is None or not dataset["redacted"] or dataset["tombstoned_at"]:
                    raise ValueError("golden cases require an active redacted dataset")
                for case_key, store_id, input_ref, expected_ref, required_events in cases:
                    _require_ref(input_ref, "input_ref")
                    _require_ref(expected_ref, "expected_output_ref")
                    if (
                        not case_key
                        or not store_id
                        or not required_events
                        or any(event not in REQUIRED_SPAN_NAMES for event in required_events)
                    ):
                        raise ValueError("invalid golden trajectory case")
                    cur.execute(
                        "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                        (tenant_id, store_id),
                    )
                    if cur.fetchone() is None:
                        raise ValueError("golden case store is outside the tenant scope")
                    case_id = str(
                        uuid5(
                            NAMESPACE_URL,
                            f"store-os:golden:{tenant_id}:{dataset_id}:{case_key}",
                        )
                    )
                    cur.execute(
                        "INSERT INTO eval_golden_cases("
                        "id,tenant_id,dataset_id,case_key,input_ref,expected_output_ref,"
                        "required_events) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (tenant_id,dataset_id,case_key) DO NOTHING",
                        (
                            case_id,
                            tenant_id,
                            dataset_id,
                            case_key,
                            input_ref,
                            expected_ref,
                            list(required_events),
                        ),
                    )
                    cur.execute(
                        "SELECT input_ref,expected_output_ref,required_events "
                        "FROM eval_golden_cases WHERE tenant_id=%s AND dataset_id=%s "
                        "AND case_key=%s",
                        (tenant_id, dataset_id, case_key),
                    )
                    frozen = cur.fetchone()
                    assert frozen is not None
                    if (
                        frozen["input_ref"] != input_ref
                        or frozen["expected_output_ref"] != expected_ref
                        or tuple(frozen["required_events"]) != required_events
                    ):
                        raise ValueError("golden case key is already frozen to different refs")
                    input_ref_acl = f"store:{store_id}:read"
                    cur.execute(
                        "INSERT INTO eval_golden_case_scopes("
                        "tenant_id,golden_case_id,store_id,input_ref_acl) "
                        "VALUES (%s,%s,%s,%s) ON CONFLICT (tenant_id,golden_case_id) DO NOTHING",
                        (tenant_id, case_id, store_id, input_ref_acl),
                    )
                    cur.execute(
                        "SELECT store_id::text,input_ref_acl FROM eval_golden_case_scopes "
                        "WHERE tenant_id=%s AND golden_case_id=%s",
                        (tenant_id, case_id),
                    )
                    scope = cur.fetchone()
                    if scope is None or (
                        scope["store_id"] != store_id
                        or scope["input_ref_acl"] != input_ref_acl
                    ):
                        raise ValueError("golden case key is frozen to a different store scope")
                    created.append(
                        GoldenTrajectoryCase(
                            case_id,
                            case_key,
                            store_id,
                            input_ref_acl,
                            input_ref,
                            expected_ref,
                            required_events,
                            str(dataset["capability"]),
                        )
                    )
        return tuple(created)

    def _load_cases(self, *, tenant_id: str, dataset_id: str) -> tuple[GoldenTrajectoryCase, ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT count(*) AS total, count(s.golden_case_id) AS scoped "
                    "FROM eval_golden_cases AS c LEFT JOIN eval_golden_case_scopes AS s "
                    "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
                    "WHERE c.tenant_id=%s AND c.dataset_id=%s",
                    (tenant_id, dataset_id),
                )
                counts = cur.fetchone()
                assert counts is not None
                if int(counts["total"]) != int(counts["scoped"]):
                    raise ValueError("golden dataset contains a legacy unscoped case")
                cur.execute(
                    "SELECT c.id,c.case_key,s.store_id::text,s.input_ref_acl,c.input_ref,"
                    "c.expected_output_ref,c.required_events,d.capability "
                    "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
                    "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
                    "JOIN eval_datasets AS d ON d.tenant_id=c.tenant_id AND d.id=c.dataset_id "
                    "WHERE c.tenant_id=%s AND c.dataset_id=%s "
                    "ORDER BY c.case_key,c.id LIMIT %s",
                    (tenant_id, dataset_id, self._max_cases + 1),
                )
                rows = cur.fetchall()
                if len(rows) > self._max_cases:
                    raise ValueError("golden dataset exceeds the bounded case limit")
                return tuple(
                    GoldenTrajectoryCase(
                        case_id=str(row["id"]),
                        case_key=row["case_key"],
                        store_id=row["store_id"],
                        input_ref_acl=row["input_ref_acl"],
                        input_ref=row["input_ref"],
                        expected_output_ref=row["expected_output_ref"],
                        required_events=tuple(row["required_events"]),
                        capability=str(row["capability"]),
                    )
                    for row in rows
                )

    def _existing_result(
        self,
        *,
        tenant_id: str,
        eval_run_id: str,
        dataset_id: str,
        candidate_version: str,
        grader_version: str,
    ) -> GoldenEvalRunResult | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id::text,evidence_ref,passed,total,trajectory_complete,verdict,"
                    "dataset_id::text,candidate_version,evaluator_version "
                    "FROM eval_runs WHERE tenant_id=%s AND id=%s AND server_generated=true",
                    (tenant_id, eval_run_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                if (
                    row["dataset_id"] != dataset_id
                    or row["candidate_version"] != candidate_version
                    or row["evaluator_version"] != grader_version
                    or not row["evidence_ref"]
                ):
                    raise ValueError("golden eval replay changed immutable execution input")
                return GoldenEvalRunResult(
                    row["id"],
                    row["evidence_ref"],
                    int(row["passed"]),
                    int(row["total"]),
                    bool(row["trajectory_complete"]),
                    row["verdict"],
                )

    def run(
        self,
        *,
        tenant_id: str,
        dataset_id: str,
        candidate_version: str,
        grader_version: str,
        execute_case: Callable[[GoldenTrajectoryCase], str],
        execution_id: str | None = None,
    ) -> GoldenEvalRunResult:
        if not candidate_version or not grader_version:
            raise ValueError("candidate and grader versions are required")
        eval_run_id = (
            str(
                uuid5(
                    NAMESPACE_URL,
                    f"store-os:golden-eval-run:{tenant_id}:{execution_id}",
                )
            )
            if execution_id is not None
            else str(uuid4())
        )
        if execution_id is not None:
            existing = self._existing_result(
                tenant_id=tenant_id,
                eval_run_id=eval_run_id,
                dataset_id=dataset_id,
                candidate_version=candidate_version,
                grader_version=grader_version,
            )
            if existing is not None:
                return existing
        cases = self._load_cases(tenant_id=tenant_id, dataset_id=dataset_id)
        if not cases:
            raise ValueError("golden dataset has no server cases")
        grades: list[TrajectoryGrade] = []
        source_run_ids: set[str] = set()
        for case in cases:
            run_id = execute_case(case)
            if not run_id:
                raise ValueError("case executor must return a durable run_id")
            if run_id in source_run_ids:
                raise ValueError("each golden case requires a distinct durable run")
            source_run_ids.add(run_id)
            events = self._trajectory.list_run(tenant_id=tenant_id, run_id=run_id)
            grades.append(grade_trajectory(case, run_id, events))

        passed = sum(grade.passed for grade in grades)
        complete = all(grade.trajectory_complete for grade in grades)
        lower = wilson_lower_bound(passed, len(grades))
        verdict = "go" if complete and passed == len(grades) and lower >= 0.90 else "no_go"
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT capability,tombstoned_at FROM eval_datasets "
                    "WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (tenant_id, dataset_id),
                )
                dataset = cur.fetchone()
                if dataset is None or dataset["tombstoned_at"] is not None:
                    raise ValueError("eval dataset is unavailable")
                cur.execute(
                    "SELECT status FROM model_versions WHERE tenant_id=%s AND capability=%s "
                    "AND version=%s FOR SHARE",
                    (tenant_id, dataset["capability"], candidate_version),
                )
                version = cur.fetchone()
                if version is None or version["status"] != "candidate":
                    raise ValueError("eval requires a registered candidate version")
                for case, grade in zip(cases, grades, strict=True):
                    cur.execute(
                        "SELECT 1 FROM runtime_canary_assignments AS a JOIN graph_runs AS r "
                        "ON r.tenant_id=a.tenant_id AND r.run_id=a.run_id "
                        "WHERE a.tenant_id=%s AND a.run_id=%s AND a.capability=%s "
                        "AND r.store_id=%s "
                        "AND a.assignment='candidate' "
                        "AND a.selected_variant->>'variant_ref'=%s AND r.status=ANY(%s)",
                        (
                            tenant_id,
                            grade.source_run_id,
                            dataset["capability"],
                            case.store_id,
                            candidate_version,
                            [state.value for state in TERMINAL_STATES],
                        ),
                    )
                    if cur.fetchone() is None:
                        raise ValueError("eval trajectory is not frozen to the candidate variant")
                metrics, metric_evidence_digest = _derive_promotion_metrics(
                    cur,
                    tenant_id=tenant_id,
                    capability=str(dataset["capability"]),
                    dataset_id=dataset_id,
                    candidate_version=candidate_version,
                    grader_version=grader_version,
                    grades=grades,
                )
                combined_digest = hashlib.sha256(
                    json.dumps(
                        {
                            "tenant_id": tenant_id,
                            "dataset_id": dataset_id,
                            "candidate_version": candidate_version,
                            "grader_version": grader_version,
                            "trajectory_digests": [
                                grade.trajectory_digest for grade in grades
                            ],
                            "promotion_metrics": asdict(metrics),
                            "metric_evidence_digest": metric_evidence_digest,
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                evidence_ref = f"eval-evidence:{combined_digest}"
                cur.execute(
                    "SELECT r.id::text,r.evidence_ref,r.passed,r.total,"
                    "r.trajectory_complete,r.verdict FROM eval_run_evidence AS e "
                    "JOIN eval_runs AS r ON r.tenant_id=e.tenant_id AND r.id=e.eval_run_id "
                    "WHERE e.tenant_id=%s AND e.evidence_ref=%s AND e.dataset_id=%s "
                    "AND e.candidate_version=%s AND e.grader_version=%s "
                    "AND e.trajectory_digest=%s AND r.server_generated=true",
                    (
                        tenant_id,
                        evidence_ref,
                        dataset_id,
                        candidate_version,
                        grader_version,
                        combined_digest,
                    ),
                )
                duplicate_evidence = cur.fetchone()
                if duplicate_evidence is not None:
                    return GoldenEvalRunResult(
                        duplicate_evidence["id"],
                        duplicate_evidence["evidence_ref"],
                        int(duplicate_evidence["passed"]),
                        int(duplicate_evidence["total"]),
                        bool(duplicate_evidence["trajectory_complete"]),
                        duplicate_evidence["verdict"],
                    )
                cur.execute(
                    "INSERT INTO eval_runs("
                    "id,tenant_id,capability,candidate_version,dataset_id,passed,total,"
                    "lower_bound,verdict,evaluator_version,promotion_metrics,server_generated,"
                    "trajectory_complete,evidence_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s,%s) "
                    "ON CONFLICT (id) DO NOTHING RETURNING id",
                    (
                        eval_run_id,
                        tenant_id,
                        dataset["capability"],
                        candidate_version,
                        dataset_id,
                        passed,
                        len(grades),
                        lower,
                        verdict,
                        grader_version,
                        Jsonb(asdict(metrics)),
                        complete,
                        evidence_ref,
                    ),
                )
                if cur.fetchone() is None:
                    cur.execute(
                        "SELECT id::text,evidence_ref,passed,total,trajectory_complete,"
                        "verdict,dataset_id::text,candidate_version,evaluator_version "
                        "FROM eval_runs WHERE tenant_id=%s AND id=%s AND server_generated=true",
                        (tenant_id, eval_run_id),
                    )
                    replay = cur.fetchone()
                    if replay is None or (
                        replay["dataset_id"] != dataset_id
                        or replay["candidate_version"] != candidate_version
                        or replay["evaluator_version"] != grader_version
                        or replay["evidence_ref"] != evidence_ref
                    ):
                        raise ValueError("golden eval replay changed derived evidence")
                    return GoldenEvalRunResult(
                        replay["id"],
                        replay["evidence_ref"],
                        int(replay["passed"]),
                        int(replay["total"]),
                        bool(replay["trajectory_complete"]),
                        replay["verdict"],
                    )
                for grade in grades:
                    cur.execute(
                        "INSERT INTO eval_case_results("
                        "id,tenant_id,eval_run_id,golden_case_id,source_run_id,passed,"
                        "failure_codes,trajectory_digest,grader_version) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            tenant_id,
                            eval_run_id,
                            grade.case_id,
                            grade.source_run_id,
                            grade.passed,
                            list(grade.failure_codes),
                            grade.trajectory_digest,
                            grader_version,
                        ),
                    )
                cur.execute(
                    "INSERT INTO eval_run_evidence("
                    "id,tenant_id,eval_run_id,dataset_id,candidate_version,grader_version,"
                    "case_count,passed_count,trajectory_digest,evidence_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        str(uuid4()),
                        tenant_id,
                        eval_run_id,
                        dataset_id,
                        candidate_version,
                        grader_version,
                        len(grades),
                        passed,
                        combined_digest,
                        evidence_ref,
                    ),
                )
        return GoldenEvalRunResult(
            eval_run_id, evidence_ref, passed, len(grades), complete, verdict
        )
