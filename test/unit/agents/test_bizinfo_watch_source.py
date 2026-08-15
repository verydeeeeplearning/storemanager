"""기업마당 WatchSource 어댑터 — `GrantCatalog` → `WatchedItem` (PLAN_46 Phase 6.2a).

도너 `DetectChangesUseCase`는 `WatchSourcePort`(목록·ID만)를 받는데, Store OS가 실제로
가진 소스는 `BizinfoDriver`가 내는 `GrantCatalog`다. 그 사이를 잇는 유일한 어댑터다.

**마감 파싱이 이 어댑터의 위험 지점이다.** `apply_end`는 `"20260730"` 문자열이고,
`should_promote`는 `date`를 받는다. 파싱이 조용히 실패해 `None`으로 떨어지면 마감 D-1
공고가 `promote=False`가 되어 **다음 주기까지 조용히 미뤄진다** — 아무도 모른다.

그래서 형식이 깨지면 `DriverError`로 시끄럽게 실패한다. 그러면 러너가 성공 시각을
기록하지 못하고, 소스는 stale이 되고, `check_source_health`가 SLO 위반으로 잡는다.
조용한 저하 대신 **관측 가능한 멈춤**으로 바뀐다 — 그러라고 헬스 축이 있다.
"""

from __future__ import annotations

from datetime import date

import pytest
from src.domain.errors import DriverError
from src.domain.value_objects.driver_data import GrantCatalog
from src.infrastructure.agents.batch.bizinfo_source import BizinfoWatchSource

SOURCE_ID = "bizinfo"


def _catalog(external_id: str, apply_end: str | None) -> GrantCatalog:
    return GrantCatalog(
        external_id=external_id,
        title="지원 공고",
        field="창업",
        apply_start="20260701",
        apply_end=apply_end,
        supervising_inst=None,
        operating_inst=None,
        receiving_inst=None,
        registered_at=None,
        detail_url=None,
        source_url="https://www.bizinfo.go.kr/x",
        tenant_id=None,
    )


class _FakeFetch:
    """`fetch_all`만 흉내내는 최소 대역. 호출 횟수를 세어 지연 수집을 고정한다."""

    def __init__(self, catalogs: list[GrantCatalog]) -> None:
        self._catalogs = catalogs
        self.calls = 0

    def __call__(self) -> list[GrantCatalog]:
        self.calls += 1
        return self._catalogs


class TestIdentityAndDeadline:
    def test_external_id_becomes_the_item_id(self) -> None:
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("PBLN-1", None)])
        )
        assert [item.item_id for item in source.list_items()] == ["PBLN-1"]

    def test_apply_end_becomes_the_deadline(self) -> None:
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("PBLN-1", "20260730")])
        )
        assert source.list_items()[0].deadline == date(2026, 7, 30)

    def test_missing_apply_end_is_a_null_deadline(self) -> None:
        # 마감이 아예 없는 공고는 정상이다 — 상시 모집이 있다.
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("PBLN-1", None)])
        )
        assert source.list_items()[0].deadline is None


class TestMalformedDeadlineIsLoud:
    """🚨 형식 깨짐을 `None`으로 삼키지 않는다 — 그것이 조용한 미승격을 만든다."""

    @pytest.mark.parametrize("bad", ["2026-07-30", "20260732", "곧마감", "202607"])
    def test_unparseable_deadline_raises(self, bad: str) -> None:
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("PBLN-1", bad)])
        )
        with pytest.raises(DriverError, match="PBLN-1"):
            source.list_items()

    def test_the_error_names_the_source_and_the_value(self) -> None:
        """실패 메시지가 무엇을 고쳐야 하는지 말한다 — 상류 스키마가 바뀌었다는 신호다."""
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("PBLN-9", "2026/07/30")])
        )
        with pytest.raises(DriverError) as caught:
            source.list_items()
        message = str(caught.value)
        assert SOURCE_ID in message
        assert "2026/07/30" in message


class TestEmptyIdIsRejected:
    def test_blank_external_id_raises(self) -> None:
        """빈 id는 감지 큐의 중복 판정을 무너뜨린다 — 모든 빈 id가 서로 같아 보인다."""
        source = BizinfoWatchSource(
            source_id=SOURCE_ID, fetch=_FakeFetch([_catalog("", "20260730")])
        )
        with pytest.raises(DriverError, match="external_id"):
            source.list_items()


class TestNoContentFetch:
    def test_list_items_does_not_fetch_more_than_once(self) -> None:
        """Watcher는 목록만 본다. 항목마다 상세를 다시 받으면 설계가 무너진다."""
        fetch = _FakeFetch([_catalog("A", None), _catalog("B", None)])
        BizinfoWatchSource(source_id=SOURCE_ID, fetch=fetch).list_items()
        assert fetch.calls == 1

    def test_source_id_is_exposed_for_health_records(self) -> None:
        source = BizinfoWatchSource(source_id=SOURCE_ID, fetch=_FakeFetch([]))
        assert source.source_id == SOURCE_ID
