"""네이버 지역검색 실 어댑터 (PLAN_54 C4 Phase 3).

## 무엇이 있었나 (실측 2026-08-23)

`MapSearchPort` 를 구현하는 것은 `MockMapSearchAdapter` **하나뿐**이고, 그 모의는
`APP_ENV=prod` 에서 **생성 자체가 거부된다**. 그런데 `build_onboarding_service()` 는 그것을
무조건 조립한다 — 즉 운영에서는 매장 등록 서비스 조립이 통째로 죽는다. "지도가 안 나온다"
가 아니라 **등록이 서지 않는다.**

## 🔴 확인하지 못한 것을 확인한 척하지 않는다

키가 없어 실제 응답을 받아 본 적이 없다. 그래서 **확신하는 것만** 고정한다:

  · endpoint · 인증 헤더 · 질의 파라미터 — 공식 문서와 다수 구현이 일치한다.
  · `title` 에 `<b>` 강조 태그가 섞여 온다 — 그대로 화면에 쓰면 태그가 노출된다.
  · 좌표(`mapx`·`mapy`)의 **좌표계는 확정하지 못했다.** 접근 가능한 출처가 갈린다
    (구 문서·블로그는 KATECH/TM128, 최근 구현은 WGS84×10^7). 그래서 **값 자체로**
    판별하고, 판별되지 않으면 좌표를 싣지 않는다.

🔒 **틀린 좌표는 좌표 없음보다 나쁘다.** 없으면 점주가 지도에서 직접 찍지만(포트가 그
   경로를 이미 갖고 있다), 틀리면 **자기 매장이 거기 있다고 믿는다.** 그래서 애매하면
   버린다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.naver_local_search import (
    NAVER_LOCAL_SEARCH_HOST,
    NaverLocalSearchAdapter,
)


class _Response:
    def __init__(self, status: int, payload: Any) -> None:
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload) if isinstance(payload, (dict, list)) else str(payload)

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _Client:
    """호출을 기록하는 httpx 대역."""

    def __init__(self, response: _Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, *, params: Any = None, headers: Any = None, **_: Any) -> _Response:
        self.calls.append(
            {"url": url, "params": dict(params or {}), "headers": dict(headers or {})}
        )
        return self.response


def _item(**overrides: Any) -> dict[str, Any]:
    base = {
        "title": "<b>수성</b>커피 성수점",
        "link": "https://map.naver.com/p/1",
        "category": "음식점>카페",
        "description": "",
        "telephone": "",
        "address": "서울특별시 성동구 성수동1가 1",
        "roadAddress": "서울특별시 성동구 아차산로 1",
        "mapx": "1270432000",
        "mapy": "375445000",
    }
    base.update(overrides)
    return base


def _adapter(response: _Response) -> tuple[NaverLocalSearchAdapter, _Client]:
    client = _Client(response)
    return (
        NaverLocalSearchAdapter(client_id="id-1", client_secret="secret-1", client=client),
        client,
    )


def test_it_calls_the_documented_endpoint_with_the_credential_headers() -> None:
    adapter, client = _adapter(_Response(200, {"items": [_item()]}))

    adapter.search(query="서울특별시 성동구 아차산로 1", limit=3)

    call = client.calls[0]
    assert NAVER_LOCAL_SEARCH_HOST in call["url"]
    assert call["headers"]["X-Naver-Client-Id"] == "id-1"
    assert call["headers"]["X-Naver-Client-Secret"] == "secret-1"
    assert call["params"]["query"] == "서울특별시 성동구 아차산로 1"
    assert call["params"]["display"] == 3


def test_the_emphasis_tags_never_reach_the_screen() -> None:
    """🔴 `title` 은 검색어를 `<b>` 로 감싼 채 온다 — 그대로 쓰면 태그가 보인다."""

    adapter, _ = _adapter(_Response(200, {"items": [_item()]}))

    candidate = adapter.search(query="수성커피")[0]

    assert candidate.name == "수성커피 성수점"
    assert "<" not in candidate.name


def test_the_road_address_wins_because_that_is_what_the_owner_typed() -> None:
    """지번(`address`)만 보여 주면 점주가 자기 주소를 못 알아본다."""

    adapter, _ = _adapter(_Response(200, {"items": [_item()]}))

    assert adapter.search(query="x")[0].address == "서울특별시 성동구 아차산로 1"

    adapter, _ = _adapter(_Response(200, {"items": [_item(roadAddress="")]}))
    assert adapter.search(query="x")[0].address == "서울특별시 성동구 성수동1가 1"


def test_the_place_ref_is_stable_across_searches() -> None:
    """🔒 `place_ref` 는 확정 시 `stores.map_place_ref` 에 박힌다.

    ⚠️ 이 API 는 **장소 id 를 주지 않는다.** 그래서 (상호, 도로명주소)에서 유도한다 —
       같은 가게면 같은 값이어야 사용자의 선택이 저장된 후보와 맞는다.
    """

    adapter, _ = _adapter(_Response(200, {"items": [_item()]}))
    first = adapter.search(query="x")[0].place_ref

    adapter, _ = _adapter(_Response(200, {"items": [_item(link="https://other")]}))
    assert adapter.search(query="y")[0].place_ref == first, (
        "링크가 달라졌다고 다른 장소가 되면, 재검색 뒤 사용자의 확정이 고아가 된다"
    )

    adapter, _ = _adapter(_Response(200, {"items": [_item(roadAddress="다른 주소")]}))
    assert adapter.search(query="z")[0].place_ref != first


def test_wgs84_scaled_coordinates_are_converted() -> None:
    """WGS84×10^7 로 판별되는 값만 좌표로 싣는다."""

    adapter, _ = _adapter(_Response(200, {"items": [_item()]}))

    candidate = adapter.search(query="x")[0]

    assert candidate.longitude == pytest.approx(127.0432, abs=1e-4)
    assert candidate.latitude == pytest.approx(37.5445, abs=1e-4)


def test_katech_coordinates_are_dropped_rather_than_guessed() -> None:
    """🔴 **틀린 좌표는 좌표 없음보다 나쁘다.**

    없으면 점주가 지도에서 직접 찍는다(포트가 그 경로를 갖고 있다). 틀리면 **자기 매장이
    거기 있다고 믿는다.** 좌표계를 확정하지 못했으므로 판별되지 않는 값은 버린다.
    """

    adapter, _ = _adapter(_Response(200, {"items": [_item(mapx="310123", mapy="552123")]}))

    candidate = adapter.search(query="x")[0]

    assert candidate.latitude is None and candidate.longitude is None
    # 🔒 후보 자체는 버리지 않는다 — 상호·주소만으로도 고를 수 있다.
    assert candidate.name and candidate.address


def test_no_results_is_not_an_error() -> None:
    """포트 계약 — 신축·미등록 상가가 실제로 있다."""

    adapter, _ = _adapter(_Response(200, {"items": []}))

    assert adapter.search(query="없는 주소") == ()


def test_an_api_failure_is_an_error_not_an_empty_result() -> None:
    """🔒 장애를 0건으로 접으면 화면은 *"후보가 없습니다"* 라고 **거짓말**한다.

    호출자(`run_map_suggestion`)는 예외를 잡아 로그에 남기고 `MATCH_PENDING` 으로 둔다 —
    그래야 사용자가 직접 검색할 수 있고, 로그에는 원인이 남는다.
    """

    for response in (
        _Response(401, {"errorMessage": "Not Exist Client ID"}),
        _Response(429, {"errorMessage": "Rate limit"}),
        _Response(200, ValueError("not json")),
    ):
        adapter, _ = _adapter(response)
        with pytest.raises(DriverError):
            adapter.search(query="x")


def test_a_blank_query_never_leaves_the_process() -> None:
    """빈 질의로 나가면 한도만 쓰고 아무것도 못 받는다."""

    adapter, client = _adapter(_Response(200, {"items": [_item()]}))

    assert adapter.search(query="   ") == ()
    assert client.calls == []


# ─────────────────────────────────────────────────────────────────────────────
# 조립 — 실 어댑터가 실제로 꽂히는가
# ─────────────────────────────────────────────────────────────────────────────
def test_the_real_adapter_is_used_when_credentials_exist() -> None:
    """🔴 빌더만 있고 조립이 없으면 운영은 여전히 모의를 부른다.

    🔒 자격증명을 **넘긴 env 에서** 읽는다. 프로세스 env 를 몰래 보면 호출자가 준 맥락과
       판정 근거가 갈라지고, 테스트는 그 갈라짐을 보지 못한다(내가 처음에 그렇게 썼고
       이 테스트가 그것을 잡았다).
    """

    from src.infrastructure.composition import build_map_search_adapter

    adapter = build_map_search_adapter(
        {"APP_ENV": "dev", "NAVER_CLIENT_ID": "id-1", "NAVER_CLIENT_SECRET": "secret-1"}
    )

    assert isinstance(adapter, NaverLocalSearchAdapter)


def test_production_refuses_to_start_without_map_credentials() -> None:
    """🔴 지금은 운영에서 **매장 등록 서비스 조립 자체가 죽는다.**

    모의가 `APP_ENV=prod` 에서 생성을 거부하는데 조립이 그것을 무조건 부르기 때문이다.
    그 죽음은 "지도가 없다" 가 아니라 "등록이 서지 않는다" 이고, 오류 문구도 모의 이름을
    가리켜 원인을 오독하기 쉽다.

    🔒 그래서 **무엇이 없는지 말하고** 죽는다.
    """

    from src.infrastructure.composition import build_map_search_adapter

    with pytest.raises(RuntimeError, match="NAVER_CLIENT_ID"):
        build_map_search_adapter({"APP_ENV": "prod"})


def test_development_without_credentials_still_gets_the_mock() -> None:
    """🔒 로컬에서 키 없이도 등록 화면이 돌아야 한다 — 그것이 모의가 있는 이유다."""

    from src.infrastructure.composition import build_map_search_adapter
    from src.infrastructure.drivers.onboarding_mock import MockMapSearchAdapter

    assert isinstance(build_map_search_adapter({"APP_ENV": "dev"}), MockMapSearchAdapter)
