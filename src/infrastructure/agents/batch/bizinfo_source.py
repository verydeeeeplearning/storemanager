"""기업마당 `WatchSourcePort` 어댑터 — 목록·ID만 노출한다 (PLAN_46 Phase 6.2a).

도너 `DetectChangesUseCase`가 받는 `WatchSourcePort`와, Store OS가 실제로 가진
`BizinfoDriver`(→ `GrantCatalog`) 사이의 유일한 접합부다. 드라이버를 직접 참조하지 않고
`fetch` 콜러블만 받는다 — 크레덴셜·정책·페이지네이션은 composition root의 몫이고,
여기는 **형태 변환**만 한다(Clean Arch: 어댑터는 조립을 소유하지 않는다).

## 왜 파싱 실패에 예외를 던지나

`apply_end`는 `"20260730"` 문자열이고 `should_promote`는 `date`를 받는다. 파싱을 조용히
`None`으로 흘리면 마감 D-1 공고가 `promote=False`가 되어 다음 주기까지 미뤄진다.
아무 로그도, 아무 실패도 남지 않는다 — 상류 스키마가 바뀐 날부터 승격이 조용히 멎는다.

그래서 시끄럽게 실패한다. 러너가 예외를 받으면 성공 시각을 기록하지 못하고(`record_success`
미호출), 소스는 stale이 되고, `check_source_health`가 SLO 위반으로 집어낸다.
**조용한 저하가 관측 가능한 멈춤으로 바뀐다** — 헬스 축이 존재하는 이유가 이것이다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from src.domain.agents.value_objects.detection import WatchedItem
from src.domain.errors import DriverError
from src.domain.services.grant_match import GRANT_DEADLINE_FORMATS
from src.domain.services.grant_revision import catalog_content, content_fingerprint
from src.domain.value_objects.driver_data import GrantCatalog

CatalogFetch = Callable[[], Sequence[GrantCatalog]]
"""공고 카탈로그 수집기. 드라이버·크레덴셜·페이지 수는 조립 쪽이 닫아서 넘긴다."""

_DEADLINE_FORMATS = GRANT_DEADLINE_FORMATS
"""상류가 실제로 쓰는 마감 형식들 — **정본은 도메인**(`grant_match`)이다.

🚨 처음엔 `("%Y%m%d",)` 하나였고, 그 가정은 **틀렸다**. 실 키로 기업마당을 처음 호출한
날(2026-08-16) 첫 공고에서 바로 깨졌다 — `reqstBeginEndDe`가 `2026-08-01 ~ 2026-08-28`
처럼 **하이픈**을 쓴다. 대역(stub)으로는 영원히 못 보는 종류의 오류다.

🔴 **그때 여기만 고쳤다.** 읽기 경로 세 곳은 `YYYYMMDD` 가정을 그대로 들고 있어서 같은
값이 세 증상을 냈다(목록 전체 422 · 조용한 마감일 누락 · 500). 사본을 없애고 도메인
정본을 가리킨다(PLAN_54 C9 Phase 1) — 센서: `test_grant_deadline_formats.py`.

여러 형식을 받되 **모르는 형식은 여전히 예외**다. 관대해지는 것과 삼키는 것은 다르다 —
`None`으로 흘리면 마감 임박 공고가 조용히 미승격된다(아래 §왜 예외를 던지나).
"""


@dataclass(frozen=True)
class BizinfoWatchSource:
    """`WatchSourcePort` 구현. 카탈로그 한 페이지 묶음을 감지 단위로 옮긴다."""

    source_id: str
    fetch: CatalogFetch

    def list_items(self) -> tuple[WatchedItem, ...]:
        """목록을 **한 번만** 받아 전부 변환한다. 항목별 상세 조회는 하지 않는다."""
        return tuple(self._to_item(catalog) for catalog in self.fetch())

    def _to_item(self, catalog: GrantCatalog) -> WatchedItem:
        item_id = catalog.external_id.strip()
        if not item_id:
            msg = (
                f"{self.source_id} 공고에 external_id가 없습니다(빈 값). "
                "빈 id는 감지 큐에서 서로 같아 보여 중복 판정을 무너뜨립니다."
            )
            raise DriverError(msg)
        return WatchedItem(
            item_id=item_id,
            deadline=self._deadline(item_id, catalog.apply_end),
            # 수집이 저장하는 내용과 같은 규칙의 지문이다. 감시가 본 개정과 카탈로그가
            # 반영한 개정이 어긋나지 않는다(`domain/services/grant_revision`).
            fingerprint=content_fingerprint(catalog_content(catalog)),
        )

    def _deadline(self, item_id: str, raw: str | None) -> date | None:
        if raw is None or not raw.strip():
            return None  # 상시 모집 공고는 마감이 없다 — 정상이다.
        text = raw.strip()
        for fmt in _DEADLINE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        msg = (
            f"{self.source_id} 공고 {item_id}의 마감 형식을 해석할 수 없습니다: {text} "
            f"(아는 형식 {', '.join(_DEADLINE_FORMATS)}). 상류 스키마가 바뀌었을 수 있습니다 — "
            "None으로 삼키면 마감 임박 공고가 조용히 미승격됩니다."
        )
        raise DriverError(msg)
