"""처분 불변식.

처분마다 딸려야 할 정보가 다르다. 병합인데 대상이 없으면 추적이 끊기고,
보류인데 다시 볼 시각이 없으면 영원히 보류된다 — 둘 다 원장 기록을 무용하게 만든다.
"""

from datetime import UTC, datetime

import pytest
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.errors import IncoherentDispositionError
from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.ids import CaseId

LATER = datetime(2026, 12, 1, tzinfo=UTC)


class TestConstructors:
    def test_passed(self) -> None:
        disposition = Disposition.passed()
        assert disposition.verdict is Verdict.PASS
        assert disposition.reason is DispositionReason.PASSED
        assert disposition.allows_emission is True

    def test_rejected_carries_its_reason(self) -> None:
        disposition = Disposition.rejected(DispositionReason.NO_EVIDENCE)
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.NO_EVIDENCE
        assert disposition.allows_emission is False

    def test_merged_carries_the_target_case(self) -> None:
        disposition = Disposition.merged(into=CaseId("case-1"))
        assert disposition.merged_into == CaseId("case-1")
        assert disposition.reason is DispositionReason.DUPLICATE

    def test_held_carries_the_next_review_time(self) -> None:
        disposition = Disposition.held(until=LATER)
        assert disposition.next_review_at == LATER
        assert disposition.reason is DispositionReason.NOT_TIMELY

    def test_demoted(self) -> None:
        disposition = Disposition.demoted()
        assert disposition.verdict is Verdict.DEMOTE
        assert disposition.reason is DispositionReason.BUDGET


class TestOnlyPassEmits:
    @pytest.mark.parametrize(
        "verdict", [Verdict.REJECT, Verdict.DEMOTE, Verdict.HOLD, Verdict.MERGE]
    )
    def test_non_pass_verdicts_do_not_emit(self, verdict: Verdict) -> None:
        assert verdict.allows_emission is False

    def test_pass_emits(self) -> None:
        assert Verdict.PASS.allows_emission is True


class TestIncoherentCombinationsAreRejected:
    def test_merge_without_a_target_case(self) -> None:
        with pytest.raises(IncoherentDispositionError, match="case_id"):
            Disposition(verdict=Verdict.MERGE, reason=DispositionReason.DUPLICATE)

    def test_hold_without_a_next_review_time(self) -> None:
        with pytest.raises(IncoherentDispositionError, match="next_review_at"):
            Disposition(verdict=Verdict.HOLD, reason=DispositionReason.NOT_TIMELY)

    def test_pass_with_a_non_pass_reason(self) -> None:
        with pytest.raises(IncoherentDispositionError):
            Disposition(verdict=Verdict.PASS, reason=DispositionReason.BUDGET)

    def test_non_pass_verdict_with_the_passed_reason(self) -> None:
        with pytest.raises(IncoherentDispositionError):
            Disposition(verdict=Verdict.REJECT, reason=DispositionReason.PASSED)

    def test_is_immutable(self) -> None:
        disposition = Disposition.passed()
        with pytest.raises(AttributeError):
            disposition.verdict = Verdict.REJECT  # type: ignore[misc]
