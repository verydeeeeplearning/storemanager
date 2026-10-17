"""공공데이터포털(data.go.kr) 계열 응답 DTO - 순수 도메인 (연동 백로그 L6).

공고(K-Startup), 상가(소진공), 상업업무용 실거래가(국토부), 단기예보(기상청)를 다룬다.
모두 frozen 이며 stdlib 만 쓴다.

## 데이터 분류

네 원천은 모두 공공 데이터이며 `docs/specs/data-classification.md` 의 DCM-000(`public`)에 해당한다.
어느 테넌트나 매장의 것도 아니므로 DTO 에 `tenant_id`, `store_id` 같은 매장 식별 열을 두지 않는다.
매장 데이터와 같은 저장소 행에 섞이지 않게 하는 구조적 장치이며, 시험이 열 이름을 검사한다.
소진공의 상가업소번호는 `business_id` 라고 부른다. `store_id` 라고 부르면 우리 테넌트의 매장
식별자와 혼동되고, 위 검사도 통과하지 못한다.

## 확인 필요

응답 필드가 빠지면 행을 버리지 않는다. 값은 `None` 으로 두고 `needs_review` 에 필드 이름을 적는다.
`needs_review` 가 비어 있지 않은 행은 사람이 원문을 확인하기 전까지 의사결정 근거로 쓰지 않는다.
없는 값을 기본값으로 채우지 않는다. 마감일이 없는 공고를 상시 모집으로 읽으면 마감 임박 공고가
조용히 놓치기 때문이다.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from src.domain.value_objects.driver_data import GrantCatalog

OPEN_DATA_CLASSIFICATION_ROW = "DCM-000"
"""`docs/specs/data-classification.md` 의 공공 데이터 행."""

_MAN_WON = 10_000


def _missing(*checks: tuple[str, object]) -> tuple[str, ...]:
    return tuple(name for name, value in checks if value is None)


@dataclass(frozen=True)
class OpenDataPage[T]:
    """한 쪽 또는 여러 쪽을 모은 조회 결과.

    `degraded` 는 상류 호출이 실패해 낡은 캐시로 대신했다는 뜻이다. `unreadable_rows` 는 객체가
    아니어서 읽지 못하고 건너뛴 행 수다. 둘 다 호출자가 알 수 있게 남긴다.
    """

    items: tuple[T, ...]
    total_count: int
    page_no: int
    num_of_rows: int
    degraded: bool = False
    unreadable_rows: int = 0

    @property
    def has_more(self) -> bool:
        return self.page_no * self.num_of_rows < self.total_count


@dataclass(frozen=True)
class KStartupAnnouncement:
    """K-Startup 사업 공고 1건. 날짜는 상류 형식(`YYYYMMDD`)을 그대로 둔다."""

    announcement_id: str | None
    title: str | None
    apply_start: str | None
    apply_end: str | None
    region: str | None
    support_category: str | None
    target: str | None
    detail_url: str | None
    recruiting: bool | None
    organization: str | None = None

    @property
    def needs_review(self) -> tuple[str, ...]:
        return _missing(
            ("announcement_id", self.announcement_id),
            ("title", self.title),
            ("apply_end", self.apply_end),
            ("detail_url", self.detail_url),
        )

    def to_grant_catalog(self, *, source_url: str) -> GrantCatalog:
        """전역 공고 카탈로그 행으로 옮긴다. 읽지 않은 자격 요건은 지어내지 않는다.

        공고 번호가 없으면 제목, 접수 기간, 상세 주소로 만든 안정적인 임시 번호를 쓴다. 같은
        내용을 다시 받아도 같은 번호이므로 재수집이 중복 행을 만들지 않는다.
        """
        return GrantCatalog(
            external_id=self._catalog_id(),
            title=self.title or "",
            field=self.support_category or "",
            apply_start=self.apply_start,
            apply_end=self.apply_end,
            supervising_inst=None,
            operating_inst=self.organization,
            receiving_inst=None,
            registered_at=None,
            detail_url=self.detail_url,
            source_url=source_url,
            tenant_id=None,
        )

    def _catalog_id(self) -> str:
        """카탈로그 `external_id`.

        전역 카탈로그는 원천 사이에 번호 공간을 공유하므로 원천 접두를 붙인다.
        """
        if self.announcement_id:
            return f"kstartup-{self.announcement_id}"
        return self._unkeyed_id()

    def _unkeyed_id(self) -> str:
        basis = "|".join(
            part or "" for part in (self.title, self.apply_start, self.apply_end, self.detail_url)
        )
        return "kstartup-unkeyed-" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class CommercialStore:
    """소진공 상가업소 1건.

    `business_id` 는 소진공의 상가업소번호이며 우리 테넌트의 매장이 아니다.
    """

    business_id: str | None
    name: str | None
    industry_large: str | None
    industry_medium: str | None
    industry_small: str | None
    longitude: float | None
    latitude: float | None
    sigungu_code: str | None
    road_address: str | None

    @property
    def needs_review(self) -> tuple[str, ...]:
        return _missing(
            ("business_id", self.business_id),
            ("name", self.name),
            ("industry_large", self.industry_large),
            ("longitude", self.longitude),
            ("latitude", self.latitude),
        )


@dataclass(frozen=True)
class CommercialTrade:
    """국토부 상업업무용 부동산 매매 신고 1건. 거래 당사자 구분은 최소 수집 원칙으로 담지 않는다."""

    lawd_code: str | None
    legal_dong: str | None
    jibun: str | None
    land_use: str | None
    building_use: str | None
    building_type: str | None
    build_year: int | None
    deal_date: str | None
    floor: int | None
    land_area_m2: float | None
    building_area_m2: float | None
    deal_amount_man_won: int | None
    canceled: bool

    @property
    def deal_amount_krw(self) -> int | None:
        if self.deal_amount_man_won is None:
            return None
        return self.deal_amount_man_won * _MAN_WON

    @property
    def needs_review(self) -> tuple[str, ...]:
        return _missing(
            ("lawd_code", self.lawd_code),
            ("deal_date", self.deal_date),
            ("building_area_m2", self.building_area_m2),
            ("deal_amount_man_won", self.deal_amount_man_won),
        )


@dataclass(frozen=True)
class ForecastSlot:
    """한 예보 시각의 기온, 강수확률, 하늘 상태, 강수 형태."""

    fcst_date: str
    fcst_time: str
    temperature_c: float | None
    precipitation_prob_pct: int | None
    sky: str | None
    precipitation_type: str | None

    @property
    def needs_review(self) -> tuple[str, ...]:
        return _missing(
            ("temperature_c", self.temperature_c),
            ("precipitation_prob_pct", self.precipitation_prob_pct),
            ("sky", self.sky),
        )


@dataclass(frozen=True)
class ShortForecast:
    """한 격자(nx, ny)의 단기예보. 예보 시각이 오름차순이다."""

    base_date: str
    base_time: str
    nx: int
    ny: int
    slots: tuple[ForecastSlot, ...]
    degraded: bool = False
    unreadable_rows: int = 0
