"""원장 복기 어댑터 — 원장 dict를 AuditRecord로.

원장에 처분을 남기고(StoreLedger) 복기 어댑터로 읽어, 결정 순서로 정렬돼 나오는지와
지표 계산으로 이어지는지를 InMemory로 hermetic하게 본다.
"""

from __future__ import annotations

from datetime import UTC, datetime

from langgraph.store.memory import InMemoryStore
from src.application.agents.use_cases.review_metrics import ReviewMetricsUseCase
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import (
    CriterionSource,
    DispositionReason,
    JudgmentType,
    Verdict,
)
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.persistence.audit_repo import StoreLedgerAudit
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger

STORE = StoreId("store-001")


def _candidate(claim: str) -> JudgmentCandidate:
    return JudgmentCandidate(
        judgment_type=JudgmentType.ELIGIBILITY,
        criterion_source=CriterionSource.STATUTORY,
        claim=claim,
        evidence=(Evidence(source_uri="https://law.go.kr/x", anchor="제3조", quote="게시"),),
        impact_score=0.5,
    )


def _disposition(verdict: Verdict) -> Disposition:
    if verdict is Verdict.PASS:
        return Disposition.passed()
    return Disposition.rejected(DispositionReason.NO_EVIDENCE)


def _write(ledger: StoreLedger, verdict: Verdict, claim: str, day: int) -> None:
    ledger.record(
        LedgerEntry(
            store_id=STORE,
            case_id=CaseId(f"case-{day}"),
            decided_at=datetime(2026, 8, day, 9, 0, tzinfo=UTC),
            disposition=_disposition(verdict),
            candidate=_candidate(claim),
        )
    )


def test_audit_reads_dispositions_in_decision_order() -> None:
    store = InMemoryStore()
    ledger = StoreLedger(store)
    _write(ledger, Verdict.PASS, "b 주장", 5)
    _write(ledger, Verdict.REJECT, "a 주장", 1)

    records = StoreLedgerAudit(store).records("store-001")
    assert [r.decided_at.day for r in records] == [1, 5]
    assert [r.verdict for r in records] == [Verdict.REJECT, Verdict.PASS]


def test_metrics_compute_over_the_real_ledger() -> None:
    store = InMemoryStore()
    ledger = StoreLedger(store)
    _write(ledger, Verdict.REJECT, "게시 의무", 1)
    _write(ledger, Verdict.PASS, "게시 의무", 5)

    metrics = ReviewMetricsUseCase(audit=StoreLedgerAudit(store)).compute("store-001")
    assert metrics.disposition_distribution == {"reject": 1, "pass": 1}
    assert metrics.rejection_rate == 0.5
    assert metrics.post_rejection_regret == 1
