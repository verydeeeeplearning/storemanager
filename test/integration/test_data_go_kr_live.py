"""data.go.kr 계열 4개 원천 라이브 스모크 - 실 API 호출 (DATA_GO_KR_API_KEY 필요).

기본 실행에서는 건너뛴다. `live` 마커는 `STORE_OS_LIVE_TESTS=1` 이 없으면 자동 skip 이고,
키가 없으면 `skipif` 로 한 번 더 건너뛴다. 실행 명령(통합 담당)::

    set -a; . ./.env; set +a      # DATA_GO_KR_API_KEY 만 환경에 올린다. 값은 출력하지 않는다.
    STORE_OS_LIVE_TESTS=1 uv run --frozen --no-sync \
        pytest test/integration/test_data_go_kr_live.py --tb=short

## 무엇을 확정하는가

드라이버의 요청 파라미터와 응답 필드 이름 일부는 공식 명세 전체를 읽지 못해 추정이다.
이 시험이 실패하면 단언 메시지의 `needs_review` 와 `unreadable_rows` 로 어느 필드가
어긋났는지 본다. 단언은 일부러 느슨하다(항목 존재, 핵심 필드 하나). 상류 데이터가 날마다
달라지기 때문이다.

## 활용신청 승인 상태

원천별로 data.go.kr 활용신청이 따로 필요하다. 승인 전 호출은 `OpenDataBlockedError`
(코드 20 또는 30)로 끝난다. 이것은 코드 결함이 아니라 승인 대기이므로, 이 시험은 그 경우를
실패가 아니라 skip 으로 보고한다(`_skip_if_not_approved`).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from src.domain.errors.open_data import OpenDataBlockedError
from src.domain.services.short_forecast_base import latest_short_forecast_base
from src.infrastructure.composition.open_data import (
    build_data_go_kr_base_driver,
    build_data_go_kr_egress_policy,
)
from src.infrastructure.drivers.data_go_kr import DATA_GO_KR_CRED_REF
from src.infrastructure.drivers.kma_forecast import KmaForecastDriver
from src.infrastructure.drivers.kstartup import KStartupDriver
from src.infrastructure.drivers.molit_trade import MolitTradeDriver
from src.infrastructure.drivers.semas_stores import SemasStoreDriver

pytestmark = [
    pytest.mark.integration,
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DATA_GO_KR_API_KEY"),
        reason="DATA_GO_KR_API_KEY 미설정 - 라이브 스모크 skip",
    ),
]

_KST = timezone(timedelta(hours=9))
_NOT_APPROVED = {"key_not_registered", "access_denied", "key_expired", "ip_not_registered"}


def _skip_if_not_approved[T](call: Callable[[], T], dataset: str) -> T:
    try:
        return call()
    except OpenDataBlockedError as exc:
        if exc.reason in _NOT_APPROVED:
            pytest.skip(f"{dataset} 활용신청 승인 전이거나 키 문제: {exc.code} {exc.reason}")
        raise


def _policy() -> Any:
    return build_data_go_kr_egress_policy()


def test_kstartup_live_announcements() -> None:
    driver = KStartupDriver(base=build_data_go_kr_base_driver())
    page = _skip_if_not_approved(
        lambda: driver.fetch_page(
            credential_ref=DATA_GO_KR_CRED_REF, page=1, rows=3, policy=_policy()
        ),
        "K-Startup 15125364",
    )
    assert page.total_count > 0
    assert page.items, f"공고 0건 unreadable_rows={page.unreadable_rows}"
    first = page.items[0]
    assert first.title, f"title 매핑 실패 needs_review={first.needs_review}"
    assert first.announcement_id, f"id 매핑 실패 needs_review={first.needs_review}"
    assert first.to_grant_catalog(source_url="https://apis.data.go.kr").tenant_id is None


def test_semas_live_stores_in_radius() -> None:
    driver = SemasStoreDriver(base=build_data_go_kr_base_driver())
    page = _skip_if_not_approved(
        lambda: driver.fetch_in_radius(
            credential_ref=DATA_GO_KR_CRED_REF,
            cx=127.0276,  # 강남역 부근
            cy=37.4979,
            radius_m=300,
            page=1,
            rows=5,
            policy=_policy(),
        ),
        "소진공 상가정보 15012005",
    )
    assert page.total_count > 0
    assert page.items, f"상가 0건 unreadable_rows={page.unreadable_rows}"
    first = page.items[0]
    assert first.name, f"name 매핑 실패 needs_review={first.needs_review}"
    assert first.longitude is not None and first.latitude is not None, first.needs_review


def test_molit_live_commercial_trades() -> None:
    driver = MolitTradeDriver(base=build_data_go_kr_base_driver())
    today = datetime.now(_KST)
    # 신고 지연이 있어 직전 달은 비어 있을 수 있다. 석 달 전 달을 쓴다.
    deal_ym = (today.replace(day=1) - timedelta(days=75)).strftime("%Y%m")
    page = _skip_if_not_approved(
        lambda: driver.fetch_page(
            credential_ref=DATA_GO_KR_CRED_REF,
            lawd_code="11680",  # 서울 강남구
            deal_ym=deal_ym,
            page=1,
            rows=5,
            policy=_policy(),
        ),
        "국토부 상업업무용 실거래가",
    )
    assert page.items, f"실거래 0건 deal_ym={deal_ym} unreadable_rows={page.unreadable_rows}"
    first = page.items[0]
    assert first.deal_amount_man_won is not None, first.needs_review
    assert first.deal_date is not None, first.needs_review


def test_kma_live_short_forecast() -> None:
    driver = KmaForecastDriver(base=build_data_go_kr_base_driver())
    base_date, base_time = latest_short_forecast_base(datetime.now(_KST))
    forecast = _skip_if_not_approved(
        lambda: driver.fetch_forecast(
            credential_ref=DATA_GO_KR_CRED_REF,
            nx=60,  # 서울 종로구 격자
            ny=127,
            base_date=base_date,
            base_time=base_time,
            policy=_policy(),
        ),
        "기상청 단기예보 15084084",
    )
    assert forecast.slots, f"예보 슬롯 0건 base={base_date} {base_time}"
    assert any(s.temperature_c is not None for s in forecast.slots)
