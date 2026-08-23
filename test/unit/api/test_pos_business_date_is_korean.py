"""POS 매출의 **영업일**이 한국 달력 날짜인가 (2026-08-23).

## 무엇이 틀려 있었나

`_normalize_sales` 는 CODEF 페이로드에 `resSalesEndDate`/`endDate` 가 없으면 웹훅 이벤트
시각으로 영업일을 대신 잡았다:

    business_date = str(
        normalized_payload.get("resSalesEndDate")
        or normalized_payload.get("endDate")
        or event.occurred_at.date().isoformat()   # 🔴 UTC 날짜
    )

`PosWebhookEvent.occurred_at` 은 **tz-aware 필수**이고(`_aware(...)`), 실제로는 공급자가
보내는 `...Z` 를 파싱한 **UTC** 다. KST = UTC+9 이므로 **KST 00:00~09:00 에 도착한 웹훅은
어제 날짜로 적힌다.**

🔒 **그 결과가 조용하다.** 매출 행은 정상으로 저장되고, 마진 화면은 `seoulToday()` 로
   오늘을 물으므로 그 매출을 **못 찾을 뿐**이다 — 빈 화면은 렌더에 성공한다. 새벽에
   정산을 보내는 POS 라면 매일 그런다.

⚠️ 이 폴백은 페이로드에 날짜가 있을 때는 쓰이지 않는다. 그래서 정상 경로 테스트로는
   영원히 보이지 않는다 — **폴백에만 있는 결함**이다.
"""

from __future__ import annotations

from datetime import UTC, datetime

from src.domain.entities.phase2_foundations import PosWebhookEvent
from src.infrastructure.api.pos_webhooks import _normalize_sales


def _event(occurred_at: datetime) -> PosWebhookEvent:
    return PosWebhookEvent(
        tenant_id="t-1",
        store_id="s-1",
        provider="codef",
        event_id="evt-1",
        occurred_at=occurred_at,
        signature="sig-1",
        raw_payload_ref="payload://pos/evt-1",
    )


#: KST 2026-08-10 00:30 — 한국은 이미 10일, UTC 는 아직 9일.
_JUST_AFTER_KOREAN_MIDNIGHT = datetime(2026, 8, 9, 15, 30, tzinfo=UTC)
#: 같은 날 KST 12:00 — 두 시간대의 날짜가 일치하는 구간.
_MIDDAY = datetime(2026, 8, 9, 3, 0, tzinfo=UTC)

#: 날짜가 없는 CODEF 페이로드 — 폴백이 발동하는 유일한 모양.
_NO_DATE_PAYLOAD = {"data": {"resTotalAmount": "1,500,000"}}


def test_the_fallback_business_date_is_the_korean_day() -> None:
    (sale,) = _normalize_sales(_event(_JUST_AFTER_KOREAN_MIDNIGHT), _NO_DATE_PAYLOAD)

    assert sale.business_date == "2026-08-10", (
        "웹훅 도착 시각을 UTC 날짜로 읽어 영업일이 하루 전으로 적혔다. 매출 행은 "
        "정상으로 저장되고 마진 화면만 조용히 비어 보인다."
    )


def test_the_fallback_agrees_with_utc_during_the_fifteen_hours() -> None:
    """🔒 양성 대조 — 정규화가 *일치 구간*까지 밀면 그건 반대 방향의 결함이다."""

    (sale,) = _normalize_sales(_event(_MIDDAY), _NO_DATE_PAYLOAD)

    assert sale.business_date == "2026-08-09"


def test_the_payload_date_still_wins_over_the_fallback() -> None:
    """🔒 공허 방지 — 폴백만 고치고 우선순위를 뒤집으면 공급자 날짜를 잃는다."""

    payload = {"data": {"resSalesEndDate": "20260607", "resTotalAmount": "1,500,000"}}

    (sale,) = _normalize_sales(_event(_JUST_AFTER_KOREAN_MIDNIGHT), payload)

    assert sale.business_date == "20260607"
