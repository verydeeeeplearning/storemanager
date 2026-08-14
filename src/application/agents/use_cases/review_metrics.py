"""평가 지표 산출 유스케이스 — 순수 집계.

설계서 Phase 9 / §13: 원장을 읽어 처분 분포·오적격률·기각 후 사후 후회건수를 낸다.
원장을 수정하지 않는다(append-only) — 읽기 전용 포트만 쓴다.
"""

from __future__ import annotations

from src.domain.agents.interfaces.audit import LedgerAuditPort
from src.domain.agents.value_objects.enums import Verdict
from src.domain.agents.value_objects.metrics import AuditRecord, ReviewMetrics


class ReviewMetricsUseCase:
    """원장 처분 레코드에서 복기 지표를 계산한다."""

    def __init__(self, *, audit: LedgerAuditPort) -> None:
        self._audit = audit

    def compute(self, store_id: str) -> ReviewMetrics:
        records = self._audit.records(store_id)
        return ReviewMetrics(
            disposition_distribution=_distribution(records),
            rejection_rate=_rejection_rate(records),
            post_rejection_regret=_post_rejection_regret(records),
        )


def _distribution(records: list[AuditRecord]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        key = record.verdict.value
        counts[key] = counts.get(key, 0) + 1
    return counts


def _rejection_rate(records: list[AuditRecord]) -> float:
    if not records:
        return 0.0
    rejects = sum(1 for record in records if record.verdict is Verdict.REJECT)
    return rejects / len(records)


def _post_rejection_regret(records: list[AuditRecord]) -> int:
    """기각한 주장이 **나중에** 통과된 건수. 순서가 중요하다(기각→통과만 후회)."""
    regret = 0
    for index, record in enumerate(records):
        if record.verdict is not Verdict.REJECT:
            continue
        target = _normalize(record.claim)
        later_passed = any(
            other.verdict is Verdict.PASS and _normalize(other.claim) == target
            for other in records[index + 1 :]
        )
        if later_passed:
            regret += 1
    return regret


def _normalize(claim: str) -> str:
    return " ".join(claim.split()).casefold()
