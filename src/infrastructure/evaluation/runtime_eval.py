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
    if case.expected_output_ref not in {
        event.payload_ref for event in events if event.payload_ref is not None
    }:
        failures.append("output_ref_mismatch")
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
                    "SELECT redacted,tombstoned_at FROM eval_datasets "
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
                    "c.expected_output_ref,c.required_events "
                    "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
                    "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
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
        combined_digest = hashlib.sha256(
            json.dumps(
                {
                    "tenant_id": tenant_id,
                    "dataset_id": dataset_id,
                    "candidate_version": candidate_version,
                    "grader_version": grader_version,
                    "trajectory_digests": [grade.trajectory_digest for grade in grades],
                },
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        evidence_ref = f"eval-evidence:{combined_digest}"
        metrics = PromotionMetrics(
            adoption_successes=passed,
            adoption_total=len(grades),
            approval_successes=0,
            approval_total=0,
            unchanged_successes=0,
            unchanged_total=0,
            rollback_count=0,
            silent_wrong_count=len(grades) - passed,
            citation_failure_count=sum(
                "missing_required_event" in grade.failure_codes for grade in grades
            ),
            user_correction_count=0,
            baseline_user_correction_rate=0.0,
        )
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
                for grade in grades:
                    cur.execute(
                        "SELECT 1 FROM runtime_canary_assignments AS a JOIN graph_runs AS r "
                        "ON r.tenant_id=a.tenant_id AND r.run_id=a.run_id "
                        "WHERE a.tenant_id=%s AND a.run_id=%s AND a.capability=%s "
                        "AND a.assignment='candidate' "
                        "AND a.selected_variant->>'variant_ref'=%s AND r.status=ANY(%s)",
                        (
                            tenant_id,
                            grade.source_run_id,
                            dataset["capability"],
                            candidate_version,
                            [state.value for state in TERMINAL_STATES],
                        ),
                    )
                    if cur.fetchone() is None:
                        raise ValueError("eval trajectory is not frozen to the candidate variant")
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
