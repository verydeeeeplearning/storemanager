"""기준 갱신 유스케이스 — 원장 학습 입력 → 기준 제안.

설계서 Phase 9: 기각·강등·보류를 (주장, 사유)로 묶어 반복 패턴을 제안으로 낸다. 통과는
학습 신호가 아니다. 원장은 읽기만 하고(append-only), 제안은 별도 경로에만 쓴다 —
그래서 이 유스케이스는 원장 쓰기 포트를 아예 갖지 않는다.
"""

from __future__ import annotations

from src.domain.agents.interfaces.audit import LedgerAuditPort
from src.domain.agents.interfaces.criteria import CriteriaProposalPort
from src.domain.agents.value_objects.criteria_feedback import CriteriaProposal
from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.metrics import AuditRecord

# 학습 신호가 되는 처분. 통과(PASS)·병합(MERGE)은 학습 입력이 아니다.
_LEARNING_VERDICTS = frozenset({Verdict.REJECT, Verdict.DEMOTE, Verdict.HOLD})


class RefreshCriteriaUseCase:
    """원장의 학습 입력을 모아 기준 갱신 제안을 만든다."""

    def __init__(self, *, audit: LedgerAuditPort, proposals: CriteriaProposalPort) -> None:
        self._audit = audit
        self._proposals = proposals

    def refresh(self, store_id: str) -> None:
        counts: dict[tuple[str, DispositionReason], int] = {}
        display: dict[tuple[str, DispositionReason], AuditRecord] = {}

        for record in self._audit.records(store_id):
            if record.verdict not in _LEARNING_VERDICTS:
                continue
            # 주장·사유로 묶는다 — 같은 주장이 다른 사유로 걸리면 별개 제안이다.
            key = (_normalize(record.claim), record.reason)
            counts[key] = counts.get(key, 0) + 1
            display.setdefault(key, record)

        for key, occurrences in counts.items():
            sample = display[key]
            self._proposals.propose(
                store_id,
                CriteriaProposal(claim=sample.claim, reason=sample.reason, occurrences=occurrences),
            )


def _normalize(claim: str) -> str:
    return " ".join(claim.split()).casefold()
