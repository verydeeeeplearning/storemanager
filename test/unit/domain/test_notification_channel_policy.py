"""알림 종류 → 채널 정책 — 사람 게이트 뒤에 비어 있던 코드 게이트 (감사 §5, 2026-08-18).

## 🔴 무엇이 없었나

`PLAN_37 §3`은 파일럿 개방 범위를 확정해 두었다 — *"근무 알림 · 출퇴근 알림 · 업무 지시
알림만 카카오. 나머지는 인앱."* 그런데 **그것을 코드로 표현한 곳이 `src/`에 0건이었다.**

지금은 무해하다. `KakaoNotifyDriver.send`가 `NotImplementedError`라 아무것도 못 나간다.
🔒 **문제는 `send()`를 구현하는 순간이다.** 심사·크레덴셜만 갖춰지면 *어떤* 알림 타입이든
카카오로 나갈 수 있는 상태로 설계돼 있고, 그것을 막을 코드가 없었다. 사람 대기 항목
(채널·템플릿 심사) 뒤에 **코드 대기 항목이 숨어 있는** 형태다.

그래서 심사 결과와 무관하게 지금 만든다. 심사가 통과하면 `send()`만 붙이면 된다.

## 🔒 어휘를 발명하지 않았다

주제 목록은 `0081_notification_preferences.sql`의 `CHECK`와 `E5e` 설정 화면이 이미 쓰고
있다. 새 이름을 지으면 같은 개념이 두 벌이 된다 — 이 레포가 반복해 겪은 실패 모양이다.
아래 parity 테스트가 세 곳(도메인·DB·API 재수출)을 한 벌로 묶는다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.errors import DriverError
from src.domain.services.notification_channel_policy import (
    IN_APP_CHANNEL,
    KAKAO_CHANNEL,
    KAKAO_PILOT_TOPICS,
    NOTIFICATION_CHANNELS,
    NOTIFICATION_TOPICS,
    allowed_channels,
    channel_allowed,
    require_channel_allowed,
)

_MIGRATION = Path("src/infrastructure/persistence/migrations/0081_notification_preferences.sql")


# ── 파일럿 범위 — PLAN_37 §3 ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "topic",
    ["schedule_published", "shift_reminder", "attendance_decision", "task_assigned"],
)
def test_pilot_topics_may_use_kakao(topic: str) -> None:
    """근무(확정·리마인더) · 출퇴근 · 업무지시 — `PLAN_37 §3`이 연 넷."""
    assert channel_allowed(topic, KAKAO_CHANNEL)


def test_incident_is_not_in_the_pilot_and_must_not_reach_kakao() -> None:
    """🚨 **정본 RED.** 사고 알림은 파일럿 범위 밖인데 저장 스키마는 카카오 행을 허용한다.

    `0081`의 `channel CHECK (channel IN ('inapp','kakao'))`은 주제와 무관하게 카카오를
    받는다. 즉 저장 계층은 *"사고 알림을 카카오로"* 를 표현할 수 있는데 정책 계층이
    없으면 `send()`가 붙는 순간 그대로 나간다.
    """
    assert "incident_opened" in NOTIFICATION_TOPICS
    assert not channel_allowed("incident_opened", KAKAO_CHANNEL)
    assert channel_allowed("incident_opened", IN_APP_CHANNEL), (
        "사고 알림을 카카오에서 막는 것이지 **알림 자체를 막는 것이 아니다** — "
        "인앱까지 닫히면 직원이 사고 접수 결과를 영영 모른다"
    )


def test_unknown_topic_fails_closed_to_in_app() -> None:
    """🔒 모르는 주제는 **인앱만**이다.

    새 알림 종류가 생겼는데 이 파일을 안 고치면 그것은 카카오로 나가면 안 된다.
    허용 쪽으로 틀리면 심사 범위 밖 발송이 되고, 그건 채널 정지 사유다.
    """
    assert allowed_channels("something_we_have_not_defined_yet") == frozenset({IN_APP_CHANNEL})
    assert not channel_allowed("", KAKAO_CHANNEL)


def test_in_app_is_open_to_every_registered_topic() -> None:
    """양성 대조 — 정책이 "전부 거부"로 굳으면 위 단언들이 공허해진다."""
    for topic in NOTIFICATION_TOPICS:
        assert channel_allowed(topic, IN_APP_CHANNEL), topic


def test_unknown_channel_is_refused_even_for_pilot_topics() -> None:
    """채널 allowlist도 fail-closed — sms·email 같은 미승인 채널이 조용히 열리지 않는다."""
    assert not channel_allowed("schedule_published", "sms")


def test_this_policy_speaks_preference_channels_not_transport_channels() -> None:
    """🔴 **채널 이름이 레포에 두 벌 있다** — 그 경계를 여기서 못박는다.

    수신 설정은 `inapp`·`kakao`(사용자가 고르는 갈래)이고, 인앱 드라이버의 전송 수단은
    `web`·`app`·`magiclink`(꽂는 방법)다. 두 벌이 우연히 비슷하게 생겨서 섞기 쉽다.

    ⚠️ 그래서 `channel_allowed(topic, "app")` 이 `False` 인 것은 **결함이 아니라 경계**다.
    이 단언이 사라지면 다음 사람이 그것을 버그로 읽고 전송 수단을 이쪽에 합칠 텐데,
    그 순간 *누가 받을 자격이 있는가*와 *어떻게 꽂는가*가 한 함수에 얽힌다.
    """
    from src.infrastructure.drivers.notify import _INAPP_CHANNELS

    # 양성 대조 — 비어 있으면 아래 교집합·루프가 **둘 다** 공허하게 통과한다.
    assert _INAPP_CHANNELS, "전송 수단 목록이 비었다 — 이 테스트가 아무것도 검사하지 못한다"

    assert not (set(NOTIFICATION_CHANNELS) & _INAPP_CHANNELS), (
        "두 채널 어휘가 겹치기 시작했다. 겹치면 한쪽 의미로 쓴 값이 다른 쪽 검사를 "
        "통과해 버린다 — 어느 축인지 이름으로 구별되게 유지하라"
    )
    for transport in sorted(_INAPP_CHANNELS):
        assert not channel_allowed("schedule_published", transport), transport


def test_require_raises_and_names_both_sides() -> None:
    """거부 사유는 **무엇을 어디로** 보내려 했는지 말해야 한다 — 로그만 보고 고칠 수 있게."""
    require_channel_allowed("task_assigned", KAKAO_CHANNEL)  # 통과(예외 없음)

    with pytest.raises(DriverError) as ei:
        require_channel_allowed("incident_opened", KAKAO_CHANNEL)
    assert "incident_opened" in str(ei.value)
    assert KAKAO_CHANNEL in str(ei.value)


# ── 어휘 parity — 한 벌인가 ────────────────────────────────────────────────


def test_pilot_set_is_a_subset_of_registered_topics() -> None:
    """🔒 오타가 허용을 **공허하게** 만들지 않도록.

    `KAKAO_PILOT_TOPICS`에 없는 이름을 적으면 그 주제는 아무 데도 안 걸리고 조용히
    인앱 전용이 된다 — 거부 방향이라 사고는 안 나지만, 열었다고 믿은 것이 안 열린다.
    """
    unknown = KAKAO_PILOT_TOPICS - set(NOTIFICATION_TOPICS)
    assert not unknown, f"{sorted(unknown)} 가 주제 목록에 없다 — 파일럿 허용이 공허해진다"


def test_domain_topics_match_the_database_check() -> None:
    """🔒 도메인 목록과 DB `CHECK`가 어긋나면 화면이 고른 값이 저장에서 거부된다."""
    sql = _MIGRATION.read_text(encoding="utf-8")
    block = re.search(r"topic text NOT NULL CHECK \(topic IN \((.*?)\)\)", sql, re.DOTALL)
    assert block, "0081 마이그레이션에서 topic CHECK 블록을 찾지 못했다 — 파일을 잘못 짚었다"

    in_db = set(re.findall(r"'([a-z_]+)'", block.group(1)))
    assert in_db, "양성 대조 — CHECK 안에서 값을 하나도 못 뽑았다면 아래 비교는 공허하다"
    assert in_db == set(NOTIFICATION_TOPICS), (
        f"DB CHECK={sorted(in_db)} · 도메인={sorted(NOTIFICATION_TOPICS)} — "
        "한쪽만 늘리면 저장 실패나 사각지대가 생긴다"
    )


def test_the_api_module_reexports_the_same_vocabulary_not_a_copy() -> None:
    """🔒 **같은 객체여야 한다.** 복사본이면 한쪽만 늘어나도 아무도 못 본다."""
    from src.domain.services.notification_channel_policy import (
        NOTIFICATION_CHANNELS as domain_channels,
    )
    from src.infrastructure.api.notification_preferences import (
        NOTIFICATION_CHANNELS as api_channels,
    )
    from src.infrastructure.api.notification_preferences import (
        NOTIFICATION_TOPICS as api_topics,
    )

    assert api_topics is NOTIFICATION_TOPICS
    assert api_channels is domain_channels
