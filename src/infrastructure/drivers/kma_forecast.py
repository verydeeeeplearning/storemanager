"""기상청 단기예보 어댑터 - getVilageFcst 응답 → ShortForecast (연동 백로그 L6 / F033).

기상청 단기예보 조회서비스(data.go.kr 15084084)를 `BaseDriver` 위에 올린다. 응답은 카테고리별
행(`category`, `fcstValue`, `fcstDate`, `fcstTime`)이며, 같은 예보 시각의 행을 한
`ForecastSlot` 으로 모은다. PLAN_70 B7h 에서 지운 옛 매퍼(`drivers/weather.py`)와 달리 한 시각이
아니라 전 시각을 모은다.

## 확인한 것과 추정한 것

- 확인: 경로 `https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst`, 요청
  파라미터 `base_date`, `base_time`, `nx`, `ny`, `dataType`, `pageNo`, `numOfRows`, 발표
  시각표(02, 05, 08, 11, 14, 17, 20, 23시), 격자 범위(149 x 253)(기상청 공개 설명과 제3자
  클라이언트 문서).
- 옛 매퍼에서 가져옴: 카테고리 `TMP`(기온), `POP`(강수확률), `SKY`(1 맑음, 3 구름많음, 4 흐림),
  `PTY`.
- 추정: `PTY` 코드 뜻(0 없음, 1 비, 2 비/눈, 3 눈, 4 소나기)과 한 번에 받을 수 있는 최대 행 수.
  `getVilageFcst` 의 단기예보 PTY 는 위 코드가 일반적이지만 공식 표를 읽지 못했다.
  라이브 시험이 확정한다.

## 쪽 경계

한 예보는 보통 800행이 넘고 쪽당 최대 행 수에 걸리면 같은 예보 시각의 행이 두 쪽으로 갈라진다.
그래서 모든 쪽의 행을 모은 뒤에 시각별로 묶는다. 쪽마다 묶으면 경계의 슬롯이 반쪽짜리가 된다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.interfaces.ports.open_data import ShortForecastSourcePort
from src.domain.services.short_forecast_base import BASE_TIMES
from src.domain.value_objects.open_data import ForecastSlot, ShortForecast
from src.infrastructure.drivers.data_go_kr import (
    MAX_FORECAST_PAGES,
    DataGoKrDriverBase,
    clean_text,
    find_items,
    find_total,
    require_date,
    require_positive,
    rows_from,
    to_float,
    to_int,
)

KMA_FORECAST_PATH = "/1360000/VilageFcstInfoService_2.0/getVilageFcst"

_SKY = {"1": "맑음", "3": "구름많음", "4": "흐림"}
_PTY = {"0": "없음", "1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}
_NX_MAX = 149
_NY_MAX = 253


def is_attributable(row: Any) -> bool:
    """예보 시각을 알 수 있는 행인가. 아니면 어느 슬롯에도 넣을 수 없다."""
    return (
        isinstance(row, Mapping)
        and clean_text(row.get("fcstDate")) is not None
        and clean_text(row.get("fcstTime")) is not None
    )


def map_forecast_rows(rows: Sequence[Any]) -> tuple[ForecastSlot, ...]:
    """카테고리별 행을 예보 시각별 슬롯으로 묶는다. 시각이 오름차순이다."""
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        if not is_attributable(row):
            continue
        key = (str(clean_text(row["fcstDate"])), str(clean_text(row["fcstTime"])))
        category = clean_text(row.get("category"))
        if category is None:
            continue
        grouped.setdefault(key, {}).setdefault(category, row.get("fcstValue"))
    slots: list[ForecastSlot] = []
    for (fcst_date, fcst_time), values in sorted(grouped.items()):
        sky_code = clean_text(values.get("SKY"))
        pty_code = clean_text(values.get("PTY"))
        slots.append(
            ForecastSlot(
                fcst_date=fcst_date,
                fcst_time=fcst_time,
                temperature_c=to_float(values.get("TMP")),
                precipitation_prob_pct=to_int(values.get("POP")),
                sky=_SKY.get(sky_code) if sky_code is not None else None,
                precipitation_type=_PTY.get(pty_code) if pty_code is not None else None,
            )
        )
    return tuple(slots)


def _page_normalizer(body: Any) -> tuple[list[Any], int | None]:
    return rows_from(find_items(body)), find_total(body)


@dataclass
class KmaForecastDriver(DataGoKrDriverBase, ShortForecastSourcePort):
    """단기예보 수집. 서비스 키는 credential_ref 로만 받는다."""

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
        trace_id: str = "",
        span_id: str = "",
    ) -> ShortForecast:
        """한 격자의 단기예보. 모든 쪽의 행을 모은 뒤 예보 시각별로 묶는다."""
        require_date("base_date", base_date)
        if base_time not in BASE_TIMES:
            raise InvalidValue("base_time must be one of the published forecast times")
        if not 1 <= nx <= _NX_MAX or not 1 <= ny <= _NY_MAX:
            raise InvalidValue("nx/ny is outside the forecast grid")
        require_positive("rows", rows)

        collected: list[Any] = []
        degraded = False
        for page in range(1, MAX_FORECAST_PAGES + 1):
            request = self._request(
                KMA_FORECAST_PATH,
                {
                    "base_date": base_date,
                    "base_time": base_time,
                    "nx": str(nx),
                    "ny": str(ny),
                    "numOfRows": str(rows),
                    "pageNo": str(page),
                    "dataType": "JSON",
                },
                credential_ref,
            )
            result = self._call(
                request,
                cache_key=f"kma:fcst:{base_date}:{base_time}:{nx}:{ny}:p{page}:r{rows}",
                normalizer=_page_normalizer,
                policy=policy,
                trace_id=trace_id,
                span_id=span_id,
            )
            page_rows, total = result.normalized
            degraded = degraded or result.degraded
            collected.extend(page_rows)
            if not page_rows or total is None or len(collected) >= total:
                break
        unreadable = sum(1 for row in collected if not is_attributable(row))
        return ShortForecast(
            base_date=base_date,
            base_time=base_time,
            nx=nx,
            ny=ny,
            slots=map_forecast_rows(collected),
            degraded=degraded,
            unreadable_rows=unreadable,
        )
