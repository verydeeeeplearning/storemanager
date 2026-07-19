"""지원금 소스 모드 가드 (진단 #21 위생 항목).

`opportunity`의 매칭 루프에는 `if source_mode is not DataSourceMode.LIVE: raise ...`
재검사가 있었으나 **도달 불가능한 죽은 코드**였다 — `_source_mode`는 fixture/mock/sample
이면 raise하고 그 외에는 무조건 LIVE를 반환하므로 다른 값이 나올 경로가 없다. 게다가
그 검사는 item을 이미 결과에 append한 뒤에 실행돼 방어 순서마저 뒤집혀 있었다.

죽은 분기는 지웠지만 **`_source_mode(row)` 호출 자체는 가드다** — fixture 소스를 거부하는
실제 규칙이 여기 있다. 이 테스트가 그 구분을 고정한다: 분기 삭제가 가드 삭제로
번지지 않게.
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import DataSourceMode
from src.infrastructure.api.grants import _source_mode


class TestFixtureSourcesAreRejected:
    """prod에 테스트 데이터가 판정 근거로 섞이는 것을 막는 규칙."""

    @pytest.mark.parametrize("source", ["fixture", "mock", "sample"])
    def test_synthetic_sources_raise(self, source: str) -> None:
        with pytest.raises(InvalidValue):
            _source_mode({"source": source})

    @pytest.mark.parametrize("source", ["FIXTURE", "Mock", "  sample  "])
    def test_the_guard_is_case_and_whitespace_insensitive(self, source: str) -> None:
        """대소문자·공백으로 우회할 수 없어야 한다."""
        with pytest.raises(InvalidValue):
            _source_mode({"source": source})


class TestEverythingElseIsLive:
    @pytest.mark.parametrize("source", ["bizinfo", "k-startup", "", None])
    def test_real_sources_are_live(self, source: object) -> None:
        assert _source_mode({"source": source}) is DataSourceMode.LIVE

    def test_a_missing_source_key_is_live(self) -> None:
        assert _source_mode({}) is DataSourceMode.LIVE

    def test_live_is_the_only_reachable_return(self) -> None:
        """삭제한 재검사 분기가 왜 죽은 코드였는지를 고정한다.

        통과하는 모든 입력이 LIVE를 반환하므로 `is not LIVE` 검사는 도달할 수 없다.
        """
        for source in ["bizinfo", "k-startup", "", None, "  ", "anything-else"]:
            assert _source_mode({"source": source}) is DataSourceMode.LIVE
