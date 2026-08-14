from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from src.infrastructure.evaluation.runtime_eval import (
    GoldenTrajectoryCase,
    TrajectoryGrade,
    _derive_promotion_metrics,
    grade_trajectory,
)
from src.infrastructure.observability.runtime_trace import TrajectoryEventView


def _event(seq: int, name: str, payload_ref: str | None = None) -> TrajectoryEventView:
    return TrajectoryEventView(
        seq,
        name,
        f"span-{seq}",
        payload_ref,
        "cost:1" if name == "model.turn" else None,
        None,
        "g1",
        "p1",
        "a1",
        "deepseek-chat",
        "tr1",
        "mp1",
        "pv1",
    )


def test_server_grader_requires_complete_ordered_ref_only_trajectory() -> None:
    case = GoldenTrajectoryCase(
        "case-1",
        "grant-match",
        "store-1",
        "store:store-1:read",
        "input:1",
        "output:expected",
        ("privacy.policy_decision", "redaction.apply", "model.turn", "trace.persist"),
    )
    events = (
        _event(1, "privacy.policy_decision"),
        _event(2, "redaction.apply"),
        _event(3, "model.turn", "output:expected"),
        _event(4, "trace.persist"),
    )
    grade = grade_trajectory(case, "run-1", events)
    assert grade.passed and grade.trajectory_complete
    assert len(grade.trajectory_digest) == 64

    broken = grade_trajectory(
        case,
        "run-2",
        (events[0], replace(events[2], event_seq=2), replace(events[3], event_seq=4)),
    )
    assert not broken.passed
    assert "non_monotonic_sequence" in broken.failure_codes
    assert "missing_required_event" in broken.failure_codes
    assert not broken.trajectory_complete


class _MetricCursor:
    def __init__(self) -> None:
        self.started_at = datetime(2026, 7, 14, tzinfo=UTC)
        self.ended_at = self.started_at + timedelta(hours=1)
        self.population = (
            {
                "case_id": "c1",
                "case_key": "case-1",
                "input_ref": "sha256:" + "1" * 64,
                "expected_output_ref": "sha256:" + "2" * 64,
                "required_events": ["agent.step", "trace.persist"],
                "store_id": "store-1",
                "input_ref_acl": "store:store-1:read",
            },
            {
                "case_id": "c2",
                "case_key": "case-2",
                "input_ref": "sha256:" + "3" * 64,
                "expected_output_ref": "sha256:" + "4" * 64,
                "required_events": ["agent.step", "trace.persist"],
                "store_id": "store-1",
                "input_ref_acl": "store:store-1:read",
            },
        )
        population_digest = hashlib.sha256(
            json.dumps(
                self.population,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode()
        ).hexdigest()
        self.spec = {
            "id": "experiment-1",
            "spec_digest": "e" * 64,
            "eligible_population_digest": population_digest,
            "observation_started_at": self.started_at,
            "observation_ended_at": self.ended_at,
            "frozen_at": self.started_at,
        }
        self.current: object = None
        self.executions: list[tuple[str, object]] = []

    def execute(self, query: str, params: object) -> None:
        self.executions.append((query, params))
        if "FROM eval_experiment_specs" in query:
            self.current = self.spec
        elif "FROM eval_golden_cases" in query:
            self.current = self.population
        elif "AS scoped" in query and "FROM graph_runs AS r" in query:
            self.current = {"total": 2, "scoped": 2, "run_ids": ["r1", "r2"]}
        elif "JOIN approval_requests" in query:
            assert "a.run_id=ANY(%s::uuid[])" in query
            assert "p.created_at >= %s" in query and "p.decided_at <= %s" in query
            self.current = {
                "successes": 2,
                "total": 3,
                "evidence_ids": ["a1", "a2", "a3"],
            }
        elif "WITH relevant AS" in query:
            assert "source_run_id=ANY(%s::uuid[])" in query
            assert "occurred_at >= %s" in query and "occurred_at < %s" in query
            self.current = {
                "unchanged_successes": 1,
                "unchanged_total": 2,
                "user_corrections": 1,
                "silent_wrong": 1,
                "citation_failures": 1,
                "evidence_digests": ["f1", "f2"],
            }
        elif "runtime_canary_evidence_consumptions" in query:
            assert "=%s::text[]" in query
            self.current = {"total": 1, "evidence_refs": ["canary:rollback"]}
        else:  # pragma: no cover - catches a new unscoped query in this contract fake
            raise AssertionError(f"unexpected metric query: {query}")

    def fetchone(self) -> dict[str, object]:
        assert isinstance(self.current, dict)
        return self.current

    def fetchall(self) -> tuple[dict[str, object], ...]:
        assert isinstance(self.current, tuple)
        return self.current


def test_promotion_metrics_are_derived_from_durable_evidence_rows() -> None:
    grades = (
        TrajectoryGrade("c1", "r1", True, True, (), "a" * 64),
        TrajectoryGrade(
            "c2",
            "r2",
            False,
            True,
            ("citation_faithfulness_failed",),
            "b" * 64,
        ),
    )
    cursor = _MetricCursor()
    metrics, evidence_digest = _derive_promotion_metrics(
        cursor,  # type: ignore[arg-type]
        tenant_id="tenant-a",
        capability="mon03",
        dataset_id="dataset-1",
        candidate_version="candidate:v2",
        grader_version="grader:v1",
        grades=grades,
    )

    assert (
        metrics.adoption_successes,
        metrics.adoption_total,
        metrics.approval_successes,
        metrics.approval_total,
        metrics.unchanged_successes,
        metrics.unchanged_total,
    ) == (1, 2, 2, 3, 1, 2)
    assert metrics.rollback_count == metrics.silent_wrong_count == 1
    assert metrics.citation_failure_count == 2
    assert metrics.user_correction_count == 1
    assert metrics.baseline_user_correction_rate == 0.0
    assert len(evidence_digest) == 64
    serialized_params = repr([params for _, params in cursor.executions])
    assert "outside-run" not in serialized_params
    assert "r1" in serialized_params and "r2" in serialized_params


class _MissingExperimentCursor:
    def execute(self, _query: str, _params: object) -> None:
        return None

    def fetchone(self) -> None:
        return None


def test_promotion_metrics_fail_closed_without_a_frozen_experiment() -> None:
    grade = TrajectoryGrade(
        "c1",
        "r1",
        False,
        True,
        ("citation_faithfulness_failed",),
        "a" * 64,
    )
    metrics, evidence_digest = _derive_promotion_metrics(
        _MissingExperimentCursor(),  # type: ignore[arg-type]
        tenant_id="tenant-a",
        capability="mon03",
        dataset_id="dataset-1",
        candidate_version="candidate:v2",
        grader_version="grader:v1",
        grades=(grade,),
    )

    assert metrics.adoption_total == 1
    assert metrics.approval_total == metrics.unchanged_total == 0
    assert metrics.user_correction_count == metrics.silent_wrong_count == 0
    assert metrics.citation_failure_count == 1
    assert len(evidence_digest) == 64
