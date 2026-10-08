"""하루 1회 지원사업 마감 점검 use case (PLAN_04 Phase 4 · SPEC §9.4 · PLAN_70 Phase 3 D-03).

`/tick` 이 테넌트마다 이 점검을 부른다. 점검은 매장마다 후보 공고를 읽고, 마감까지 정확히
7일 또는 3일 남은 공고에 대해 앱 안 알림을 한 번씩 만든다.

## 순서와 멱등성

1. 한국 시각 오전 9시 전이면 아무것도 읽지 않고 끝낸다(`before_start_hour`).
2. 오늘 점검이 이미 끝났다고 기록돼 있으면 아무것도 읽지 않고 끝낸다(`already_swept`).
3. 후보를 읽고, 알림 날인 공고마다 `deliver_once` 를 부른다. 같은 매장, 같은 공고, 같은 기준일의
   알림은 기록 쪽이 한 번만 만든다. 점검 표식이 없어도(동시에 두 worker 가 돌았거나 표식을 남기기
   전에 중단됐다) 알림은 중복되지 않는다.
4. 모든 알림이 끝난 **뒤에만** 점검 완료를 기록한다. 중간에 실패하면 완료를 기록하지 않으므로 다음
   `/tick` 이 다시 시도하고, 이미 만든 알림은 기록 때문에 다시 만들어지지 않는다.

## 하지 않는 것

앱 안 알림까지만이다. 카카오, 문자 같은 외부 채널 발송과 자격 확정, 신청서 제출 경로는 이 모듈에
없다(T3 · SPEC §9.4). 2026-10-08 이전에 있던 `notify_deadlines`(호출처 없음)와 만료 전이
(`expire_status`)는 지웠다. 마감이 지난 공고는 목록 화면이 읽을 때 걸러내므로 만료 상태를 저장할
필요가 없다.

이 모듈은 도메인과 표준 라이브러리에만 의존한다. 후보 읽기와 알림 기록은 아래 포트로 받는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

from src.domain.services.grant_deadline_alert import (
    DEADLINE_ALERT_DAYS,
    alert_days_left,
    is_sweep_due,
    sweep_date,
)
from src.domain.services.grant_match import parse_apply_end

Eligibility = Literal["pass", "unknown"]
"""후보의 적격 판정. fail 인 공고는 후보가 아니고, 모르는 항목이 있으면 unknown 이다."""

SkippedReason = Literal["before_start_hour", "already_swept"]


@dataclass(frozen=True)
class DeadlineCandidate:
    """한 매장이 받을 수 있는 공고 하나.

    ⚠️ 마감일 형식은 하나가 아니다 - 실 공고는 `2026-08-28` 도 쓴다. 해석은
       `grant_match.parse_apply_end` 하나가 한다(PLAN_54 C9 Phase 1).
    """

    store_id: str
    grant_id: str
    title: str
    apply_end: str | None
    eligibility: Eligibility


@dataclass(frozen=True)
class DeadlineAlert:
    """만들 알림 하나. `alert_date` 는 한국 달력의 점검 기준일이다."""

    store_id: str
    grant_id: str
    title: str
    apply_end: date
    days_left: int
    alert_date: date
    eligibility: Eligibility


@dataclass(frozen=True)
class AlertOutcome:
    """`deliver_once` 의 결과. `recorded` 가 거짓이면 이미 만든 알림이라 새로 만들지 않았다."""

    recorded: bool
    recipients: int


class DeadlineCandidates(Protocol):
    """매장별 후보 공고를 읽는 포트. 구현은 테넌트 격리(RLS) 안에서 읽어야 한다."""

    def candidates(self, tenant_id: str, *, today: date) -> Sequence[DeadlineCandidate]: ...


class DeadlineAlertLog(Protocol):
    """알림 기록과 점검 표식을 다루는 포트."""

    def sweep_done(self, tenant_id: str, *, sweep_date: date) -> bool: ...

    def deliver_once(self, tenant_id: str, alert: DeadlineAlert) -> AlertOutcome: ...

    def mark_sweep_done(self, tenant_id: str, *, sweep_date: date, alerts: int) -> None: ...


@dataclass(frozen=True)
class DeadlineSweepResult:
    skipped_reason: SkippedReason | None
    candidates: int = 0
    alerts: int = 0
    deduplicated: int = 0


def sweep_grant_deadlines(
    *,
    tenant_id: str,
    now: datetime,
    candidates: DeadlineCandidates,
    log: DeadlineAlertLog,
    alert_days: tuple[int, ...] = DEADLINE_ALERT_DAYS,
) -> DeadlineSweepResult:
    """한 테넌트의 오늘 마감 점검을 한 번 수행한다. 순서와 멱등성은 모듈 설명을 따른다."""
    today = sweep_date(now)  # tz 없는 시각은 여기서 거부된다.
    if not is_sweep_due(now):
        return DeadlineSweepResult(skipped_reason="before_start_hour")
    if log.sweep_done(tenant_id, sweep_date=today):
        return DeadlineSweepResult(skipped_reason="already_swept")

    rows = tuple(candidates.candidates(tenant_id, today=today))
    recorded = 0
    deduplicated = 0
    for row in rows:
        days_left = alert_days_left(row.apply_end, today=today, alert_days=alert_days)
        deadline = parse_apply_end(row.apply_end)
        if days_left is None or deadline is None:
            continue
        outcome = log.deliver_once(
            tenant_id,
            DeadlineAlert(
                store_id=row.store_id,
                grant_id=row.grant_id,
                title=row.title,
                apply_end=deadline,
                days_left=days_left,
                alert_date=today,
                eligibility=row.eligibility,
            ),
        )
        if outcome.recorded:
            recorded += 1
        else:
            deduplicated += 1
    log.mark_sweep_done(tenant_id, sweep_date=today, alerts=recorded)
    return DeadlineSweepResult(
        skipped_reason=None,
        candidates=len(rows),
        alerts=recorded,
        deduplicated=deduplicated,
    )
