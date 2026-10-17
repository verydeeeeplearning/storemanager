"""기상청 단기예보 드라이버 계약 (연동 백로그 L6 / F033).

`category`/`fcstValue` 행 구조와 카테고리 코드(TMP, POP, SKY, PTY)는 삭제된 옛 매퍼
(`drivers/weather.py`, PLAN_70 B7h)와 기상청 공개 설명에서 가져왔다. 라이브 시험이 확정한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from src.domain.errors import InvalidValue
from src.domain.services.short_forecast_base import latest_short_forecast_base
from src.infrastructure.drivers.kma_forecast import (
    KMA_FORECAST_PATH,
    KmaForecastDriver,
    map_forecast_rows,
)

from test.support.data_go_kr_fakes import (
    CRED,
    POLICY,
    Recorder,
    envelope_json,
    json_response,
    make_base,
)

_KST = timezone(timedelta(hours=9))


def _row(category: str, value: str, *, date: str = "20261010", time: str = "1200") -> dict:
    return {
        "baseDate": "20261010",
        "baseTime": "0500",
        "category": category,
        "fcstDate": date,
        "fcstTime": time,
        "fcstValue": value,
        "nx": 60,
        "ny": 127,
    }


def _slot_rows(date: str = "20261010", time: str = "1200") -> list[dict]:
    return [
        _row("TMP", "21", date=date, time=time),
        _row("POP", "30", date=date, time=time),
        _row("SKY", "3", date=date, time=time),
        _row("PTY", "0", date=date, time=time),
        _row("REH", "55", date=date, time=time),
    ]


def _driver(handler, rec: Recorder | None = None) -> KmaForecastDriver:
    return KmaForecastDriver(base=make_base(handler, rec or Recorder()))


def _forecast(driver: KmaForecastDriver, **kw):
    args = {"nx": 60, "ny": 127, "base_date": "20261010", "base_time": "0500", "rows": 1000}
    args.update(kw)
    return driver.fetch_forecast(credential_ref=CRED, policy=POLICY, **args)


def test_rows_group_into_one_slot_per_forecast_time() -> None:
    slots = map_forecast_rows(_slot_rows("20261010", "1200") + _slot_rows("20261010", "1500"))
    assert [(s.fcst_date, s.fcst_time) for s in slots] == [
        ("20261010", "1200"),
        ("20261010", "1500"),
    ]
    first = slots[0]
    assert first.temperature_c == 21.0
    assert first.precipitation_prob_pct == 30
    assert first.sky == "구름많음"
    assert first.precipitation_type == "없음"
    assert first.needs_review == ()


def test_slots_are_sorted_even_if_rows_arrive_out_of_order() -> None:
    rows = _slot_rows("20261011", "0000") + _slot_rows("20261010", "2300")
    assert [s.fcst_date for s in map_forecast_rows(rows)] == ["20261010", "20261011"]


@pytest.mark.parametrize(("code", "label"), [("1", "맑음"), ("3", "구름많음"), ("4", "흐림")])
def test_sky_codes(code: str, label: str) -> None:
    rows = [r for r in _slot_rows() if r["category"] != "SKY"] + [_row("SKY", code)]
    assert map_forecast_rows(rows)[0].sky == label


@pytest.mark.parametrize(
    ("code", "label"),
    [("0", "없음"), ("1", "비"), ("2", "비/눈"), ("3", "눈"), ("4", "소나기")],
)
def test_precipitation_type_codes(code: str, label: str) -> None:
    rows = [r for r in _slot_rows() if r["category"] != "PTY"] + [_row("PTY", code)]
    assert map_forecast_rows(rows)[0].precipitation_type == label


def test_missing_category_keeps_the_slot_and_flags_it() -> None:
    rows = [r for r in _slot_rows() if r["category"] != "SKY"]
    (slot,) = map_forecast_rows(rows)
    assert slot.sky is None
    assert slot.needs_review == ("sky",)
    assert slot.temperature_c == 21.0


@pytest.mark.parametrize("value", ["", "-", "abc", None])
def test_unreadable_numbers_are_none_with_review(value: object) -> None:
    rows = [r for r in _slot_rows() if r["category"] != "TMP"] + [_row("TMP", value)]  # type: ignore[arg-type]
    (slot,) = map_forecast_rows(rows)
    assert slot.temperature_c is None
    assert "temperature_c" in slot.needs_review


def test_unknown_sky_code_is_not_guessed() -> None:
    rows = [r for r in _slot_rows() if r["category"] != "SKY"] + [_row("SKY", "9")]
    (slot,) = map_forecast_rows(rows)
    assert slot.sky is None
    assert "sky" in slot.needs_review


def test_rows_without_a_forecast_time_are_not_invented_into_slots() -> None:
    assert map_forecast_rows([{"category": "TMP", "fcstValue": "20"}, "junk", None]) == ()


def test_request_shape() -> None:
    rec = Recorder()
    driver = _driver(
        lambda _r: json_response(envelope_json({"item": _slot_rows()}, total=5, rows=1000)), rec
    )
    _forecast(driver)
    assert rec.requests[0].url.path == KMA_FORECAST_PATH
    assert rec.params() == {
        "base_date": "20261010",
        "base_time": "0500",
        "nx": "60",
        "ny": "127",
        "numOfRows": "1000",
        "pageNo": "1",
        "dataType": "JSON",
    }


def test_forecast_collects_all_pages_before_grouping() -> None:
    all_rows = _slot_rows("20261010", "1200") + _slot_rows("20261010", "1500")  # 10행

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["pageNo"])
        chunk = all_rows[(page - 1) * 4 : page * 4]  # 한 쪽 4행: 슬롯이 쪽 경계에서 갈린다
        return json_response(envelope_json({"item": chunk}, total=10, page=page, rows=4))

    rec = Recorder()
    forecast = _forecast(_driver(handler, rec), rows=4)
    assert rec.calls == 3
    assert len(forecast.slots) == 2
    assert all(slot.needs_review == () for slot in forecast.slots)  # 경계에서 갈린 값도 합쳐졌다
    assert (forecast.nx, forecast.ny) == (60, 127)
    assert (forecast.base_date, forecast.base_time) == ("20261010", "0500")


def test_no_data_returns_an_empty_forecast_not_an_error() -> None:
    body = {"response": {"header": {"resultCode": "03", "resultMsg": "NODATA_ERROR"}}}
    forecast = _forecast(_driver(lambda _r: json_response(body)))
    assert forecast.slots == ()


def test_unreadable_rows_are_counted() -> None:
    rows = _slot_rows() + [None, "junk"]  # type: ignore[list-item]
    driver = _driver(lambda _r: json_response(envelope_json({"item": rows}, total=7)))
    forecast = _forecast(driver)
    assert forecast.unreadable_rows == 2
    assert len(forecast.slots) == 1


@pytest.mark.parametrize(
    "kw",
    [
        {"base_time": "0600"},
        {"base_time": "5"},
        {"base_date": "2026-10-10"},
        {"nx": 0},
        {"nx": 150},
        {"ny": 254},
        {"rows": 0},
    ],
)
def test_invalid_arguments_are_rejected_before_the_network(kw: dict) -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([], total=0)), rec)
    with pytest.raises(InvalidValue):
        _forecast(driver, **kw)
    assert rec.calls == 0


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 10, 10, 5, 9, tzinfo=_KST), ("20261010", "0200")),
        (datetime(2026, 10, 10, 5, 10, tzinfo=_KST), ("20261010", "0500")),
        (datetime(2026, 10, 10, 2, 10, tzinfo=_KST), ("20261010", "0200")),
        (datetime(2026, 10, 10, 2, 9, tzinfo=_KST), ("20261009", "2300")),
        (datetime(2026, 10, 10, 0, 30, tzinfo=_KST), ("20261009", "2300")),
        (datetime(2026, 10, 10, 23, 59, tzinfo=_KST), ("20261010", "2300")),
        # 다른 시간대로 와도 KST 로 바꿔 판단한다: UTC 2026-10-09 20:10 = KST 2026-10-10 05:10
        (datetime(2026, 10, 9, 20, 10, tzinfo=UTC), ("20261010", "0500")),
    ],
)
def test_latest_published_base_time(now: datetime, expected: tuple[str, str]) -> None:
    assert latest_short_forecast_base(now) == expected


def test_latest_base_time_requires_an_aware_datetime() -> None:
    with pytest.raises(InvalidValue):
        latest_short_forecast_base(datetime(2026, 10, 10, 5, 10))
