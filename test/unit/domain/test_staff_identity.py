"""직원 동일인 판정이 무엇을 잡고 무엇을 안 잡는가 (PLAN_47 1.8 · [D4]).

## 🔒 이 파일이 지키는 것

- **표기 차이가 사람을 갈라놓지 않는다** — `010-1234-5678` 과 `+821012345678` 은 같은
  사람이다. 여기가 새면 근태 원장이 사번으로 갈라져 **주휴수당이 빠진다**.
- **pepper 가 실제로 참여한다** — pepper 를 바꿨는데 해시가 같다면 keyed hash 가 아니고,
  10^8 전수로 원문이 복원된다. 그러면 "원문 미저장"이 공허해진다.
- **오타가 동일인이 되지 않는다** — 정규화 실패를 조용히 빈 문자열로 흘리면 서로 남남인
  두 사람이 같은 해시로 붙는다. 그건 미검출보다 나쁘다.
- **감지하되 차단하지 않는다** — 후보를 만들 뿐, 예외를 던지지 않는다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.staff_identity import (
    SamePersonCandidate,
    hash_phone,
    normalize_phone,
    same_person_candidates,
)

_PEPPER = "pepper-that-is-long-enough"
_OTHER_PEPPER = "a-completely-different-pepper"


class TestNormalization:
    @pytest.mark.parametrize(
        "written",
        [
            "01012345678",
            "010-1234-5678",
            "010 1234 5678",
            "+82 10-1234-5678",
            "+821012345678",
            "(010) 1234-5678",
        ],
    )
    def test_the_same_number_written_differently_normalizes_the_same(self, written: str) -> None:
        # 🔒 여기가 새면 같은 사람이 두 사번으로 남고 주휴수당이 빠진다.
        assert normalize_phone(written) == "01012345678"

    def test_different_numbers_stay_different(self) -> None:
        """공허한 통과 방지 — 전부 같은 값으로 뭉개는 정규화도 위 테스트를 통과한다."""
        assert normalize_phone("010-1234-5678") != normalize_phone("010-1234-5679")

    @pytest.mark.parametrize("garbage", ["", "   ", "번호없음", "-", "1234", "0101234567890"])
    def test_a_non_number_is_rejected_rather_than_flattened(self, garbage: str) -> None:
        # 조용히 ""를 돌려주면 오타 둘이 같은 해시가 되어 남남이 동일인으로 붙는다.
        with pytest.raises(InvalidValue):
            normalize_phone(garbage)


class TestHashing:
    def test_the_same_person_gets_the_same_hash_across_notations(self) -> None:
        assert hash_phone("010-1234-5678", pepper=_PEPPER) == hash_phone(
            "+821012345678", pepper=_PEPPER
        )

    def test_different_people_get_different_hashes(self) -> None:
        assert hash_phone("010-1234-5678", pepper=_PEPPER) != hash_phone(
            "010-1234-5679", pepper=_PEPPER
        )

    def test_the_pepper_actually_participates(self) -> None:
        """🔒 pepper 를 바꿔도 같은 해시라면 keyed hash 가 아니다 — 10^8 전수로 복원된다."""
        assert hash_phone("010-1234-5678", pepper=_PEPPER) != hash_phone(
            "010-1234-5678", pepper=_OTHER_PEPPER
        )

    def test_the_result_is_a_digest_rather_than_the_number(self) -> None:
        """통과시키는 것은 **형태**다 — 번호를 그대로 흘리는 구현을 여기서 잡는다."""
        digest = hash_phone("010-1234-5678", pepper=_PEPPER)
        assert len(digest) == 64
        assert all(character in "0123456789abcdef" for character in digest)
        assert "01012345678" not in digest

    @pytest.mark.parametrize("weak", ["", "   ", "short", "x" * 15])
    def test_a_weak_pepper_is_refused_rather_than_defaulted(self, weak: str) -> None:
        # 🔒 기본값을 주면 "설정 깜빡함"이 조용히 무보호가 된다.
        with pytest.raises(InvalidValue):
            hash_phone("010-1234-5678", pepper=weak)

    def test_a_pepper_at_the_boundary_is_accepted(self) -> None:
        """공허한 통과 방지 — 전부 거부하는 구현도 위 테스트를 통과한다."""
        assert hash_phone("010-1234-5678", pepper="x" * 16)


class TestCandidates:
    def test_two_staff_ids_sharing_a_hash_become_one_candidate(self) -> None:
        candidates = same_person_candidates({"B01": "h1", "A01": "h1"})
        assert candidates == (SamePersonCandidate(phone_hash="h1", staff_ids=("A01", "B01")),)

    def test_a_lone_staff_id_is_not_a_candidate(self) -> None:
        assert same_person_candidates({"A01": "h1", "B01": "h2"}) == ()

    def test_missing_hashes_do_not_group_together(self) -> None:
        # 🔒 "해시 없음"끼리 묶이면 번호 미입력 직원 전원이 동일인 후보가 된다.
        assert same_person_candidates({"A01": "", "B01": "", "C01": "h1"}) == ()

    def test_the_output_is_deterministic(self) -> None:
        """순서가 흔들리면 같은 상황에서 화면 문구가 매번 달라진다."""
        first = same_person_candidates({"B01": "h2", "A01": "h1", "C01": "h2", "D01": "h1"})
        second = same_person_candidates({"D01": "h1", "C01": "h2", "A01": "h1", "B01": "h2"})
        assert first == second
        assert [candidate.staff_ids for candidate in first] == [("A01", "D01"), ("B01", "C01")]

    def test_detection_never_raises(self) -> None:
        """🔒 감지는 차단이 아니다 — 가족·부부가 한 번호를 쓰는 경우가 실제로 있다."""
        assert len(same_person_candidates({"A01": "h1", "B01": "h1", "C01": "h1"})) == 1

    def test_a_candidate_needs_at_least_two_ids(self) -> None:
        with pytest.raises(InvalidValue):
            SamePersonCandidate(phone_hash="h1", staff_ids=("A01",))
