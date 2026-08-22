"""초대 수락의 날짜 판정은 **서울 기준**이다 (PLAN_54 C4 Phase 6에서 발견).

## 🔴 무엇이 있었나 (실측 2026-08-23 07:23 KST)

`AcceptInvitationBody` 가 미래 날짜를 막는 방법이 이랬다:

    if value > datetime.now(UTC).date():

그런데 수락 폼의 `max` 는 **서울 날짜**다. 서버가 UTC 로 도는 한 이 둘은 **하루 중 9시간
동안 다른 날**을 가리킨다 — KST 00:00~09:00 사이에는 UTC 가 아직 어제다.

그 시간대에 합류하는 사람은:

  · 폼이 허용하는 오늘(서울)을 입력하고
  · `422` 를 받고
  · *"입력한 내용을 다시 확인해 주세요"* 를 본다 — **맞게 적었는데도.**

🔒 **카페·식당의 오전 근무가 정확히 그 시간대다.** 아침에 합류하는 사람이 못 들어온다.

⚠️ 그리고 이 결함은 **오후에 테스트하면 영원히 보이지 않는다.** C4 Phase 2b 의 live E2E 는
   통과했었고, 같은 스위트가 오늘 아침 실패해서 드러났다.

## 이 레포는 이미 같은 방어를 두 곳에서 한다

`grace_period` 와 `manager_case` 가 각각 *"KST 00:00~09:00 사이에는 UTC 날짜가 하루
뒤처진다"* 를 주석으로 적고 방어한다. 초대 수락만 빠져 있었다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError
from src.domain.services.grace_period import kst_date
from src.infrastructure.api import invitations
from src.infrastructure.api.invitations import AcceptInvitationBody


def _AT_0723_KST() -> datetime:
    """2026-08-22 22:23 UTC = 2026-08-23 07:23 KST — 실제로 실패했던 그 순간."""

    return datetime(2026, 8, 22, 22, 23, tzinfo=UTC)


def _body(hire: str, birth: str = "1996-04-11") -> AcceptInvitationBody:
    return AcceptInvitationBody.model_validate(
        {
            "name": "라이브 직원",
            "selfConsentRef": "consent://live",
            "birthDate": birth,
            "hireDate": hire,
        }
    )


def test_the_business_day_is_seoul_not_utc() -> None:
    """순수 판정 — 이 한 줄이 결함의 전부다."""

    # 2026-08-22 22:23 UTC = 2026-08-23 07:23 KST. 실제로 실패했던 그 순간이다.
    assert kst_date(datetime(2026, 8, 22, 22, 23, tzinfo=UTC)) == date(2026, 8, 23)
    # 🔒 양성 대조 — 낮에는 둘이 같다. 그래서 오후 테스트로는 이 결함이 안 보인다.
    assert kst_date(datetime(2026, 8, 22, 4, 0, tzinfo=UTC)) == date(2026, 8, 22)


def test_today_in_seoul_is_accepted_while_utc_is_still_yesterday(monkeypatch) -> None:
    """🔴 이것이 실제로 사람을 막던 경로다.

    🔒 **시계를 끊는다 — 판정 결과를 끊지 않는다.** `_business_today` 를 통째로 대역으로
       바꾸면 그 안의 KST 변환이 한 번도 실행되지 않아, UTC 로 되돌려도 테스트가 통과한다
       (실제로 4/4 통과했다). 시계에서 끊어야 검증자→KST 사슬 전체가 검사된다.
    """

    monkeypatch.setattr(invitations, "_now", _AT_0723_KST)

    assert _body("2026-08-23").hire_date == date(2026, 8, 23)


def test_a_genuinely_future_date_is_still_rejected(monkeypatch) -> None:
    """🔒 양성 대조 — 경계를 하루 미룬 것이지 없앤 것이 아니다.

    미래 입사일은 계속근로기간을 음수로 만들고 `payroll.py` 가 그것을 예외로 올린다.
    """

    monkeypatch.setattr(invitations, "_now", _AT_0723_KST)

    with pytest.raises(ValidationError):
        _body("2026-08-24")
    with pytest.raises(ValidationError):
        _body("2026-08-23", birth="2026-08-24")


def test_the_business_day_follows_the_clock_source(monkeypatch) -> None:
    """🔒 이 검사가 UTC 회귀를 죽인다.

    위 두 테스트만으로는 부족하다 — 그것들은 검증자가 경계를 **쓰는지**를 보고, 이것은
    경계가 **어떻게 계산되는지**를 본다.
    """

    monkeypatch.setattr(invitations, "_now", _AT_0723_KST)
    assert invitations._business_today() == date(2026, 8, 23)

    # 🔒 양성 대조 — 낮에는 UTC 와 같은 날이다. 경계를 하루 미룬 것이 아니라 **옮긴** 것이다.
    monkeypatch.setattr(invitations, "_now", lambda: datetime(2026, 8, 22, 4, 0, tzinfo=UTC))
    assert invitations._business_today() == date(2026, 8, 22)
