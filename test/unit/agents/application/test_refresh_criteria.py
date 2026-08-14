"""기준 갱신 제안 — 원장 학습 입력 → 기준 제안.

설계서 Phase 9: `/ledger/` 읽기 → `/store/criteria/` 갱신 경로만. 기각·강등·보류가 학습
입력이다(통과는 이미 옳은 것이라 학습 신호가 아니다). 원장은 수정하지 않는다
(append-only) — 제안은 별도 경로에만 쓴다.
"""

from datetime import UTC, datetime

from src.application.agents.use_cases.refresh_criteria import RefreshCriteriaUseCase
from src.domain.agents.value_objects.criteria_feedback import CriteriaProposal
from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.metrics import AuditRecord


def rec(verdict: Verdict, claim: str, reason: DispositionReason, day: int = 1) -> AuditRecord:
    return AuditRecord(
        verdict=verdict,
        claim=claim,
        decided_at=datetime(2026, 8, day, 9, 0, tzinfo=UTC),
        reason=reason,
    )


class FakeAudit:
    def __init__(self, records: list[AuditRecord]) -> None:
        self._records = records

    def records(self, store_id: str) -> list[AuditRecord]:
        return self._records


class FakeProposals:
    def __init__(self) -> None:
        self.proposed: list[CriteriaProposal] = []

    def propose(self, store_id: str, proposal: CriteriaProposal) -> None:
        self.proposed.append(proposal)


def refresh(records: list[AuditRecord]) -> FakeProposals:
    proposals = FakeProposals()
    RefreshCriteriaUseCase(audit=FakeAudit(records), proposals=proposals).refresh("store-001")
    return proposals


class TestLearningInputsOnly:
    def test_passed_dispositions_are_not_learning_inputs(self) -> None:
        # 통과는 학습 신호가 아니다 — 제안을 만들지 않는다.
        proposals = refresh([rec(Verdict.PASS, "게시 의무", DispositionReason.PASSED)])
        assert proposals.proposed == []

    def test_reject_demote_hold_are_learning_inputs(self) -> None:
        proposals = refresh(
            [
                rec(Verdict.REJECT, "a", DispositionReason.NO_EVIDENCE),
                rec(Verdict.DEMOTE, "b", DispositionReason.BUDGET),
                rec(Verdict.HOLD, "c", DispositionReason.NOT_TIMELY),
            ]
        )
        assert {p.claim for p in proposals.proposed} == {"a", "b", "c"}


class TestGroupsRecurringRejections:
    def test_same_claim_and_reason_is_grouped_with_count(self) -> None:
        proposals = refresh(
            [
                rec(Verdict.REJECT, "게시 의무", DispositionReason.NO_EVIDENCE),
                rec(Verdict.REJECT, "게시  의무", DispositionReason.NO_EVIDENCE),
            ]
        )
        assert len(proposals.proposed) == 1
        assert proposals.proposed[0].occurrences == 2

    def test_different_reasons_are_separate_proposals(self) -> None:
        proposals = refresh(
            [
                rec(Verdict.REJECT, "게시 의무", DispositionReason.NO_EVIDENCE),
                rec(Verdict.REJECT, "게시 의무", DispositionReason.NOT_ELIGIBLE),
            ]
        )
        assert len(proposals.proposed) == 2


class TestLedgerIsNotModified:
    def test_refresh_only_reads_audit_and_writes_proposals(self) -> None:
        # 유스케이스는 원장 쓰기 포트를 갖지 않는다 — 제안 경로에만 쓴다(구조로 보장).
        records = [rec(Verdict.REJECT, "a", DispositionReason.NO_EVIDENCE)]
        proposals = refresh(records)
        # 입력 레코드는 그대로다(복기가 원장을 건드리지 않음).
        assert records == [rec(Verdict.REJECT, "a", DispositionReason.NO_EVIDENCE)]
        assert len(proposals.proposed) == 1
