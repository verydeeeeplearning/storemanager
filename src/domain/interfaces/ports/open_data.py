"""공공데이터포털(data.go.kr) 원천 포트 - 드라이버 계약 (연동 백로그 L6).

소비자(공고 수집, 상권 분석, 수요 예측)는 이 포트에만 의존하고 HTTP, 키, 응답 형식을 모른다. 구현은
`src/infrastructure/drivers/` 의 드라이버이며 조립은 composition 에서 한다.

## 오류 계약

모든 메서드는 실패 시 `OpenDataTransientError`(기다리면 풀림) 또는 `OpenDataBlockedError`(운영자가
고쳐야 풀림)를 올린다. 둘 다 `DriverError` 의 하위 형이다. 호출자는 일시 장애를 다음 주기에
재시도하고, 영구 차단은 재시도하지 않고 운영자에게 알려야 한다.

## 결과 계약

- 결과가 없으면 빈 `items` 이며 오류가 아니다.
- 응답 필드가 빠진 행은 버리지 않고 `needs_review` 에 필드 이름을 담는다.
- `degraded=True` 는 상류가 실패해 낡은 캐시로 대신했다는 뜻이다. 신선한 데이터처럼 쓰지 않는다.
- 객체가 아니어서 읽지 못한 행 수는 `unreadable_rows` 로 남는다.
- 서비스 키는 `credential_ref` 로만 넘긴다. 실제 값은 composition 이 transport 에 주입한다.

값 객체는 실행 시점에 import 하지 않는다(`test_domain_import_order` 의 방향 규칙).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.interfaces.ports import PolicySnapshot
    from src.domain.value_objects.open_data import (
        CommercialStore,
        CommercialTrade,
        KStartupAnnouncement,
        OpenDataPage,
        ShortForecast,
    )


class GrantAnnouncementSourcePort(Protocol):
    """지원사업 공고 원천(K-Startup). 전역 카탈로그 수집(F030)이 쓴다."""

    def fetch_page(
        self,
        *,
        credential_ref: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> OpenDataPage[KStartupAnnouncement]: ...

    def fetch_all(
        self,
        *,
        credential_ref: str,
        rows: int = 100,
        max_pages: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[KStartupAnnouncement]: ...


class CommercialStoreSourcePort(Protocol):
    """상권 내 상가업소 원천(소진공). 상권 분석(F042)이 쓴다."""

    def fetch_in_radius(
        self,
        *,
        credential_ref: str,
        cx: float,
        cy: float,
        radius_m: int,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[CommercialStore]: ...

    def fetch_in_dong(
        self,
        *,
        credential_ref: str,
        dong_code: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[CommercialStore]: ...


class CommercialTradeSourcePort(Protocol):
    """상업업무용 부동산 매매 실거래 원천(국토부). 상권 분석(F042)이 쓴다."""

    def fetch_page(
        self,
        *,
        credential_ref: str,
        lawd_code: str,
        deal_ym: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[CommercialTrade]: ...


class ShortForecastSourcePort(Protocol):
    """단기예보 원천(기상청). 수요 예측(F033)의 선택 입력이다."""

    def fetch_forecast(
        self,
        *,
        credential_ref: str,
        nx: int,
        ny: int,
        base_date: str,
        base_time: str,
        rows: int = 1000,
        policy: PolicySnapshot | None = None,
    ) -> ShortForecast: ...
