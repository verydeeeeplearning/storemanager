"""매장별 지식 문서 상한 — 보유량과 흐름 (PLAN_32 §3 step1 · 결정 c 2026-08-18).

⚠️ 이 순수 함수들은 그동안 **통합 경로로만** 닿았다(업로드 API 테스트). 경계 규칙은
정확히 off-by-one 이 나는 자리라 여기서 직접 고정한다.
"""

import pytest
from src.domain.errors import InvalidValue, RateLimited
from src.domain.services.knowledge_quota import (
    DEFAULT_MAX_DOCUMENTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DEFAULT_MAX_UPLOADS_PER_HOUR,
    TenantCorpusUsage,
    check_within_quota,
    check_within_rate_limit,
)


def test_the_last_slot_is_usable() -> None:
    """상한 직전 한 칸은 들어간다 — 여기서 막으면 상한이 실제로는 N-1 이다."""
    check_within_quota(TenantCorpusUsage(documents=199, total_bytes=0), incoming_bytes=1)


def test_one_past_the_limit_is_refused() -> None:
    """🔒 **더한 뒤**로 판정한다. 지금 값이 상한 미만인지 묻는 것과는 다르다 —
    전자는 마지막 한 건이 상한을 **넘겨서** 들어온다."""
    with pytest.raises(InvalidValue, match="보유 상한"):
        check_within_quota(TenantCorpusUsage(documents=200, total_bytes=0), incoming_bytes=1)


def test_bytes_are_judged_after_adding_the_incoming_document() -> None:
    usage = TenantCorpusUsage(documents=0, total_bytes=DEFAULT_MAX_TOTAL_BYTES)
    check_within_quota(usage, incoming_bytes=0)  # 딱 맞는 것은 통과

    with pytest.raises(InvalidValue, match="용량 상한"):
        check_within_quota(usage, incoming_bytes=1)


def test_a_zero_limit_closes_the_door_it_does_not_open_it() -> None:
    """🔒 **0 은 무제한이 아니다.** 인입 지출 상한이 같은 방향으로 정해져 있어서, 한 레포
    안에서 0 이 두 뜻이면 설정 실수가 정반대로 난다."""
    with pytest.raises(InvalidValue):
        check_within_quota(TenantCorpusUsage(0, 0), incoming_bytes=0, max_documents=0)


def test_the_rate_limit_uses_the_same_boundary_rule() -> None:
    check_within_rate_limit(DEFAULT_MAX_UPLOADS_PER_HOUR - 1)

    with pytest.raises(RateLimited, match="속도 상한"):
        check_within_rate_limit(DEFAULT_MAX_UPLOADS_PER_HOUR)


def test_the_rate_limit_is_not_an_input_error() -> None:
    """🔴 **호출자가 할 일이 다르다.**

    잘못된 입력은 파일을 바꿔야 풀리고, 보유량 초과는 지워야 풀리지만, 속도 초과는
    **기다리면** 풀린다. 셋을 한 타입으로 묶으면 화면이 *"잠시 후 다시"* 를 언제
    말할지 알 수 없다 — 이 레포가 반대 방향으로 이미 겪은 결함이다.
    """
    with pytest.raises(RateLimited) as caught:
        check_within_rate_limit(DEFAULT_MAX_UPLOADS_PER_HOUR)

    assert not isinstance(caught.value, InvalidValue), (
        "속도 상한이 입력 오류로 접혔다 — 422 와 429 가 다시 한 코드가 된다"
    )


def test_holding_and_flow_are_different_questions() -> None:
    """🔴 **churn 은 보유량 상한을 통과한다** — 그것이 흐름 상한이 따로 있는 이유다.

    지웠다 올리기를 반복하면 재고는 제자리(0건)라 `check_within_quota` 는 언제나 통과한다.
    그런데 가공비는 매번 든다. 흐름만 그것을 본다.
    """
    empty = TenantCorpusUsage(documents=0, total_bytes=0)
    check_within_quota(empty, incoming_bytes=1)  # 몇 번을 반복해도 통과한다

    with pytest.raises(RateLimited):
        check_within_rate_limit(DEFAULT_MAX_UPLOADS_PER_HOUR + 100)


def test_the_defaults_are_generous_enough_for_a_real_shop() -> None:
    """양성 대조 — 기본값이 정상 사용을 막으면 상한이 아니라 고장이다."""
    assert DEFAULT_MAX_DOCUMENTS >= 100
    assert DEFAULT_MAX_TOTAL_BYTES >= 100 * 1024 * 1024
    assert DEFAULT_MAX_UPLOADS_PER_HOUR >= 20
