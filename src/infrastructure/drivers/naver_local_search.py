"""네이버 지역검색 → `MapSearchPort` 실 어댑터 (PLAN_54 C4 Phase 3).

## 왜 필요했나 (실측 2026-08-23)

`MapSearchPort` 를 구현하는 것은 `MockMapSearchAdapter` 하나뿐이었고, 그 모의는
`APP_ENV=prod` 에서 **생성 자체가 거부된다**(`onboarding_mock._refuse_in_prod`).
그런데 `build_onboarding_service()` 는 그것을 무조건 조립한다 — 운영에서는 "지도가 안
나온다" 가 아니라 **매장 등록 서비스가 서지 않는다.**

## 왜 `BaseDriver` 를 쓰지 않나

`BaseDriver.call` 은 `PolicySnapshot` 없이는 egress 를 거부한다(fail-closed, 감사 F-I).
그 스냅샷은 **run 이 얼린 것**이라 에이전트 경로에만 있다. 지도 검색은 온보딩이라는
제품 표면에서 run 없이 일어난다. 제품 표면이 직접 나가는 선례는 이미 있다 —
`auth/supabase_jwt.py`·`storage/supabase_storage.py`.

## 🔴 확인하지 못한 것

키가 없어 실제 응답을 받아 본 적이 없다. **좌표계를 확정하지 못했다** — 접근 가능한
출처가 갈린다(구 문서·블로그는 KATECH/TM128, 최근 구현은 WGS84×10^7).

🔒 그래서 **값 자체로 판별하고, 애매하면 좌표를 싣지 않는다.** 두 좌표계는 자릿수가
   자릿수만큼 다르므로(한국 기준 WGS84×10^7 은 12억대, TM128 은 30만대) 숫자만 보고
   구별할 수 있다. 판별되지 않으면 후보는 남기고 좌표만 버린다.

   **틀린 좌표는 좌표 없음보다 나쁘다.** 없으면 점주가 지도에서 직접 찍지만(포트가 그
   경로를 이미 갖고 있다), 틀리면 자기 매장이 거기 있다고 믿는다.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from src.domain.errors import DriverError
from src.domain.interfaces.ports import MapCandidate

NAVER_LOCAL_SEARCH_HOST = "openapi.naver.com"
NAVER_LOCAL_SEARCH_URL = f"https://{NAVER_LOCAL_SEARCH_HOST}/v1/search/local.json"

#: 이 API 가 한 번에 돌려주는 최대 건수(문서값). 넘겨 보내면 400 이다.
MAX_DISPLAY = 5

_TAG = re.compile(r"<[^>]+>")

#: WGS84 × 10^7 판별 경계. 한국 본토는 경도 124~132·위도 33~39 이므로 이 배율에서
#: 각각 12.4억~13.2억 · 3.3억~3.9억 이다. TM128 은 같은 지역에서 10만~70만대라
#: 겹치지 않는다 — 그래서 **값만 보고** 구별할 수 있다.
_WGS84_SCALE = 10_000_000
_LONGITUDE_RANGE = (124.0, 132.0)
_LATITUDE_RANGE = (33.0, 39.0)


def _text(value: Any) -> str:
    return _TAG.sub("", str(value)).strip() if value is not None else ""


def _coordinate(raw: Any, bounds: tuple[float, float]) -> float | None:
    """`mapx`/`mapy` 를 도(degree)로 — **판별되는 경우에만**."""

    try:
        scaled = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    degrees = scaled / _WGS84_SCALE
    low, high = bounds
    return degrees if low <= degrees <= high else None


def _place_ref(name: str, address: str) -> str:
    """장소 참조.

    ⚠️ 이 API 는 **장소 id 를 주지 않는다.** `link` 는 비어 있거나 바뀔 수 있어 기준이 될
       수 없다. 그래서 (상호, 주소)에서 유도한다 — 같은 가게면 같은 값이어야 재검색 뒤에도
       사용자의 확정이 저장된 후보와 맞는다(`stores.map_place_ref`).
    """

    digest = hashlib.sha256(f"{name}\0{address}".encode()).hexdigest()
    return f"naver:{digest[:32]}"


@dataclass
class NaverLocalSearchAdapter:
    """`MapSearchPort` 실 구현."""

    client_id: str
    client_secret: str
    client: Any = None
    timeout_s: float = 5.0
    _owned: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.client_id.strip() or not self.client_secret.strip():
            raise DriverError("네이버 지역검색 자격증명이 비어 있다")
        if self.client is None:
            import httpx

            self.client = httpx.Client(timeout=self.timeout_s)
            self._owned = True

    def search(self, *, query: str, limit: int = 5) -> tuple[MapCandidate, ...]:
        cleaned = query.strip()
        bounded = max(0, min(limit, MAX_DISPLAY))
        if not cleaned or bounded == 0:
            # 🔒 나가지 않는다 — 빈 질의는 한도만 쓰고 아무것도 못 받는다.
            return ()

        try:
            response = self.client.get(
                NAVER_LOCAL_SEARCH_URL,
                params={"query": cleaned, "display": bounded},
                headers={
                    "X-Naver-Client-Id": self.client_id,
                    "X-Naver-Client-Secret": self.client_secret,
                },
            )
        except Exception as exc:  # noqa: BLE001 - 전송 실패는 전부 같은 뜻이다
            raise DriverError(f"네이버 지역검색 호출 실패: {exc}") from exc

        status = int(getattr(response, "status_code", 0))
        if status < 200 or status >= 300:
            # 🔒 장애를 0건으로 접으면 화면이 "후보가 없습니다" 라고 **거짓말**한다.
            raise DriverError(f"네이버 지역검색이 {status} 를 돌려줬다")
        try:
            body = response.json()
        except Exception as exc:  # noqa: BLE001
            raise DriverError("네이버 지역검색 응답이 JSON 이 아니다") from exc
        if not isinstance(body, dict):
            raise DriverError("네이버 지역검색 응답이 객체가 아니다")

        items = body.get("items")
        if not isinstance(items, list):
            raise DriverError("네이버 지역검색 응답에 items 배열이 없다")

        return tuple(
            candidate
            for candidate in (self._candidate(item) for item in items)
            if candidate is not None
        )

    def _candidate(self, raw: Any) -> MapCandidate | None:
        if not isinstance(raw, dict):
            return None
        name = _text(raw.get("title"))
        # 🔒 도로명이 먼저다 — 점주가 입력한 것이 그쪽이라, 지번만 보여 주면 자기 주소를
        #    못 알아본다.
        address = _text(raw.get("roadAddress")) or _text(raw.get("address"))
        if not name or not address:
            # 이름도 주소도 없는 후보는 고를 수가 없다.
            return None
        return MapCandidate(
            place_ref=_place_ref(name, address),
            name=name,
            address=address,
            latitude=_coordinate(raw.get("mapy"), _LATITUDE_RANGE),
            longitude=_coordinate(raw.get("mapx"), _LONGITUDE_RANGE),
        )
