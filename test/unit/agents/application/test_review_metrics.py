"""평가 지표 — 원장 복기.

설계서 Phase 9 / §13: 원장이 학습 입력이 되는 루프. 처분 분포·오적격률·기각 후 사후
후회건수를 산출한다. 순수 집계이므로 LLM 없이 결정론으로 검증한다.
"""

from datetime import UTC, datetime

from src.application.agents.use_cases.review_metrics import ReviewMetricsUseCase
from src.domain.agents.value_objects.enums import Verdict
from src.domain.agents.value_objects.metrics import AuditRecord


def rec(verdict: Verdict, claim: str, day: int) -> AuditRecord:
    return AuditRecord(
        verdict=verdict, claim=claim, decided_at=datetime(2026, 8, day, 9, 0, tzinfo=UTC)
    )


class FakeAudit:
    def __init__(self, records: list[AuditRecord]) -> None:
        self._records = records

    def records(self, store_id: str) -> list[AuditRecord]:
        return self._records


def metrics_for(records: list[AuditRecord]):  # type: ignore[no-untyped-def]
    return ReviewMetricsUseCase(audit=FakeAudit(records)).compute("store-001")


class TestDispositionDistribution:
    def test_counts_each_verdict(self) -> None:
        m = metrics_for(
            [
                rec(Verdict.PASS, "a", 1),
                rec(Verdict.PASS, "b", 1),
                rec(Verdict.REJECT, "c", 1),
                rec(Verdict.HOLD, "d", 1),
            ]
        )
        assert m.disposition_distribution == {"pass": 2, "reject": 1, "hold": 1}

    def test_empty_ledger_has_empty_distribution(self) -> None:
        m = metrics_for([])
        assert m.disposition_distribution == {}


class TestRejectionRate:
    def test_rate_is_rejects_over_total(self) -> None:
        m = metrics_for([rec(Verdict.PASS, "a", 1), rec(Verdict.REJECT, "b", 1)])
        assert m.rejection_rate == 0.5

    def test_empty_ledger_rate_is_zero(self) -> None:
        assert metrics_for([]).rejection_rate == 0.0


class TestPostRejectionRegret:
    def test_rejected_then_later_passed_is_regret(self) -> None:
        # 같은 주장을 기각했다가 나중에 통과시켰다면 그 기각은 후회다.
        m = metrics_for([rec(Verdict.REJECT, "게시 의무", 1), rec(Verdict.PASS, "게시 의무", 5)])
        assert m.post_rejection_regret == 1

    def test_passed_then_rejected_is_not_regret(self) -> None:
        # 통과 후 기각은 후회가 아니다 — 순서가 중요하다.
        m = metrics_for([rec(Verdict.PASS, "게시 의무", 1), rec(Verdict.REJECT, "게시 의무", 5)])
        assert m.post_rejection_regret == 0

    def test_rejected_but_never_passed_is_not_regret(self) -> None:
        m = metrics_for([rec(Verdict.REJECT, "게시 의무", 1)])
        assert m.post_rejection_regret == 0

    def test_claim_match_ignores_whitespace_and_case(self) -> None:
        m = metrics_for([rec(Verdict.REJECT, "게시  의무", 1), rec(Verdict.PASS, "게시 의무", 5)])
        assert m.post_rejection_regret == 1
