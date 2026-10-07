"""알림 채널 어댑터 계약 (Test 5.5).

초기 채널은 콘솔이다(파일 채널은 2026-10-07 PLAN_70 B3 에서 지웠다).
실채널(카카오·문자 등)은 후속. 어느 채널이든 계약은 같다 — 매장·케이스·claim이 채널에 도달한다.
"""

import io

import pytest
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import NotifierError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.external.notifier import ConsoleNotifier

STORE = StoreId("store-001")
CASE = CaseId("case-0042")

CANDIDATE = JudgmentCandidate(
    judgment_type=JudgmentType.ELIGIBILITY,
    criterion_source=CriterionSource.STATUTORY,
    claim="영업시간 게시 의무 대상이다",
    evidence=(Evidence(source_uri="https://law.go.kr/x", anchor="제3조", quote="게시하여야 한다"),),
    impact_score=0.8,
)


class TestConsoleNotifier:
    def test_writes_the_claim_to_the_stream(self) -> None:
        stream = io.StringIO()
        ConsoleNotifier(stream=stream).send(STORE, CASE, CANDIDATE)
        assert "영업시간 게시 의무 대상이다" in stream.getvalue()

    def test_writes_the_case_id_so_the_owner_can_reply_in_thread(self) -> None:
        stream = io.StringIO()
        ConsoleNotifier(stream=stream).send(STORE, CASE, CANDIDATE)
        assert "case-0042" in stream.getvalue()


class _BrokenStream:
    def write(self, _text: str) -> int:
        raise OSError("broken pipe")

    def flush(self) -> None:
        return None


class TestChannelFailuresBecomeNotifierError:
    def test_console_io_error_is_wrapped(self) -> None:
        # I/O 오류를 조용히 삼키지 않는다 — NotifierError로 올려 발송 유스케이스가 안다.
        with pytest.raises(NotifierError):
            ConsoleNotifier(stream=_BrokenStream()).send(STORE, CASE, CANDIDATE)  # type: ignore[arg-type]
