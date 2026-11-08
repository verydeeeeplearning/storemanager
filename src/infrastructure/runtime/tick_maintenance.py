"""테넌트별 유지보수 스윕 조율 — `/tick` 한 패스 (진단 #22: composition root에서 추출).

승인 만료와 비공개 기록 보존 스윕은 각각 주입된 컴포넌트가 수행한다.
여기는 이들을 **같은 규율로 돌리는 조율 계층**이다: 미구성이면 건너뛰고, 실패해도 tick
전체를 중단시키지 않으며(스윕은 관측 대상이지 실행 권위가 아니다), 실패 사실은 반드시
집계에 남긴다 — 조용히 삼키면 백로그가 쌓이는 걸 아무도 모른다.

composition root의 runner 클로저 안에서 `nonlocal` 카운터로 흩어져 있던 것을 명시적
누산기(MaintenanceSweepTotals)로 바꿔, 개별 단위 테스트가 가능해졌다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

_log = logging.getLogger("storeos.runtime.tick_maintenance")


@dataclass
class MaintenanceSweepTotals:
    """tick 한 패스의 유지보수 스윕 집계 — 리포트 필드와 1:1 대응."""

    hitl_approvals_timed_out: int = 0
    hitl_expiry_invalid_policy_runs: int = 0
    hitl_orphan_runs_requeued: int = 0
    checkpoint_threads_pruned: int = 0
    soft_memory_expired: int = 0
    manager_memory_expired: int = 0
    manager_output_expired: int = 0
    manager_note_expired: int = 0
    manager_attestation_expired: int = 0
    manager_interaction_expired: int = 0
    hitl_expiry_errors: list[str] = field(default_factory=list)
    hitl_expiry_backlog_tenants: list[str] = field(default_factory=list)
    checkpoint_retention_errors: list[str] = field(default_factory=list)
    checkpoint_retention_backlog_tenants: list[str] = field(default_factory=list)
    soft_memory_errors: list[str] = field(default_factory=list)
    manager_memory_errors: list[str] = field(default_factory=list)
    manager_output_errors: list[str] = field(default_factory=list)
    manager_note_errors: list[str] = field(default_factory=list)
    manager_attestation_errors: list[str] = field(default_factory=list)
    manager_interaction_errors: list[str] = field(default_factory=list)


def run_maintenance_sweeps(
    tenant_id: str,
    *,
    hitl_expiry: Any | None,
    checkpoint_retention: Any | None,
    retention_sweeper: Any | None,
    totals: MaintenanceSweepTotals,
    error_sink: list[str],
    manager_memory_retention: Callable[[str], int] | None = None,
    manager_output_retention: Callable[[str], int] | None = None,
    manager_note_retention: Callable[[str], int] | None = None,
    manager_attestation_retention: Callable[[str], int] | None = None,
    manager_interaction_retention: Callable[[str], int] | None = None,
) -> None:
    """한 테넌트의 유지보수 스윕을 돌리고 결과를 누산한다.

    각 스윕은 독립적으로 실패할 수 있고, 하나가 실패해도 나머지는 계속 돈다.
    `error_sink`는 tick 전체의 오류 목록으로, 스윕별 목록과 함께 이중 기록된다
    (전체 tick 성공 여부 판정용 + 어느 스윕이 문제인지 진단용).
    """
    if hitl_expiry is not None:
        try:
            expiry_report = hitl_expiry.sweep(tenant_id)
            totals.hitl_approvals_timed_out += int(expiry_report.timed_out_runs)
            totals.hitl_expiry_invalid_policy_runs += int(expiry_report.invalid_policy_runs)
            totals.hitl_orphan_runs_requeued += int(expiry_report.orphan_requeued_runs)
            if expiry_report.backlog_may_remain:
                totals.hitl_expiry_backlog_tenants.append(tenant_id)
        except Exception as exc:
            _log.warning("HITL approval expiry failed %s: %s", tenant_id, type(exc).__name__)
            totals.hitl_expiry_errors.append(tenant_id)
            error_sink.append(f"hitl-expiry:{tenant_id}")

    if checkpoint_retention is not None:
        try:
            checkpoint_report = checkpoint_retention.sweep(tenant_id)
            totals.checkpoint_threads_pruned += int(checkpoint_report.deleted_threads)
            if checkpoint_report.backlog_may_remain:
                totals.checkpoint_retention_backlog_tenants.append(tenant_id)
        except Exception as exc:
            _log.warning("checkpoint retention sweep failed %s: %s", tenant_id, type(exc).__name__)
            totals.checkpoint_retention_errors.append(tenant_id)
            error_sink.append(f"checkpoint-retention:{tenant_id}")

    if retention_sweeper is not None:
        try:
            totals.soft_memory_expired += int(retention_sweeper.sweep_expired(tenant_id))
        except Exception as exc:  # cleanup is observable but never run authority
            code = type(exc).__name__
            _log.warning("soft-memory retention sweep failed %s: %s", tenant_id, code)
            totals.soft_memory_errors.append(tenant_id)
            error_sink.append(f"soft-memory-retention:{tenant_id}")
            _record_soft_memory_failure(retention_sweeper, tenant_id, code)

    if manager_memory_retention is not None:
        try:
            totals.manager_memory_expired += int(manager_memory_retention(tenant_id))
        except Exception as exc:
            _log.warning("manager-memory retention failed %s: %s", tenant_id, type(exc).__name__)
            totals.manager_memory_errors.append(tenant_id)
            error_sink.append(f"manager-memory-retention:{tenant_id}")

    totals.manager_output_expired += _purge_private_records(
        tenant_id,
        manager_output_retention,
        name="output",
        errors=totals.manager_output_errors,
        error_sink=error_sink,
    )
    totals.manager_note_expired += _purge_private_records(
        tenant_id,
        manager_note_retention,
        name="note",
        errors=totals.manager_note_errors,
        error_sink=error_sink,
    )
    totals.manager_interaction_expired += _purge_private_records(
        tenant_id,
        manager_interaction_retention,
        name="interaction",
        errors=totals.manager_interaction_errors,
        error_sink=error_sink,
    )
    totals.manager_attestation_expired += _purge_private_records(
        tenant_id,
        manager_attestation_retention,
        name="attestation",
        errors=totals.manager_attestation_errors,
        error_sink=error_sink,
    )


def _purge_private_records(
    tenant_id: str,
    purge: Callable[[str], int] | None,
    *,
    name: str,
    errors: list[str],
    error_sink: list[str],
) -> int:
    if purge is None:
        return 0
    try:
        return int(purge(tenant_id))
    except Exception as exc:
        _log.warning("manager-%s retention failed %s: %s", name, tenant_id, type(exc).__name__)
        errors.append(tenant_id)
        error_sink.append(f"manager-{name}-retention:{tenant_id}")
        return 0


def _record_soft_memory_failure(retention_sweeper: Any, tenant_id: str, code: str) -> None:
    """실패 증거를 영속화한다 — DB 장애면 증거 기록도 막히므로 그것까지 fail-safe."""
    record_failure = getattr(retention_sweeper, "record_retention_failure", None)
    if not callable(record_failure):
        return
    try:
        record_failure(tenant_id, code)
    except Exception as record_exc:  # DB outage may block evidence too.
        _log.warning(
            "soft-memory retention failure evidence unavailable %s: %s",
            tenant_id,
            type(record_exc).__name__,
        )
