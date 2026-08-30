"""카카오 발신 게이트 — **`send()` 앞에 서 있는가** (감사 §5, 2026-08-18).

앞 파일(`test_kakao_template_injection.py`)은 *"승인된 템플릿인가 · 파라미터가 안전한가"*
를 묻는다. 여기서 묻는 것은 그보다 한 겹 앞이다 — **이 종류의 알림이 애초에 카카오로 나갈
수 있는 것인가.**

🔒 **순서가 이 파일의 요점이다.** 게이트가 `NotImplementedError` 뒤에 있으면 지금은 똑같이
안 나가지만, 심사가 끝나 `send()` 본문이 채워지는 순간 **게이트가 사라진 것과 같다.** 그래서
"막힌다"가 아니라 **"막히는 지점이 send 본문보다 앞"** 을 단언한다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.notify import KakaoNotifyDriver

pytestmark = [pytest.mark.security]


def _driver() -> KakaoNotifyDriver:
    return KakaoNotifyDriver(
        approved_templates=frozenset({"attend_v1", "schedule_v1"}), api_key="kakao-secret-xyz"
    )


def test_non_pilot_topic_is_refused_before_send_is_even_attempted() -> None:
    """🚨 **정본 RED.** 사고 알림을 카카오로 보내려 하면 정책이 먼저 거부한다.

    ⚠️ `NotImplementedError`가 아니라 `DriverError`여야 한다 — 전자가 나오면 게이트가
    본문 뒤에 있다는 뜻이고, 본문이 채워지는 날 조용히 통과한다.
    """
    with pytest.raises(DriverError) as ei:
        _driver().send({"id": "u1"}, {"topic": "incident_opened", "text": "x"}, "kakao")
    assert "incident_opened" in str(ei.value)


def test_a_message_without_a_topic_cannot_use_kakao() -> None:
    """🔒 fail-closed — 주제를 말하지 않은 발신은 "아무 주제나"가 아니라 **거부**다.

    발신 지점이 주제를 실어 보내기 시작해야 카카오가 열린다. 기본값을 두면 그 기본값이
    파일럿 범위를 우회하는 통로가 된다.
    """
    with pytest.raises(DriverError):
        _driver().send({"id": "u1"}, {"text": "주제 없음"}, "kakao")


def test_the_former_pilot_topic_is_now_refused_too() -> None:
    """🔴 **방향이 뒤집혔다 — U6(2026-08-27)** (PLAN_60 P0.9).

    ## 이 테스트가 무엇이었나

    전에는 **양성 대조**였다. 파일럿 주제 하나가 정책을 통과해 `NotImplementedError`
    (원래의 벽)에 닿는 것을 확인해서, 게이트가 *전부*를 막는 게 아님을 증명했다.

    ⚠️ **U6 이후 그 대조는 카카오에서 성립할 수 없다** — 이제 게이트가 정말로 전부를
    막는 것이 옳은 동작이다. 그러면 위의 거부 단언들이 *"이 조합이 막힌다"* 인지
    *"무엇이든 막힌다"* 인지 구별되지 않는 문제가 남는다.

    🔒 **그 대조는 사라지지 않고 옮겨갔다** — 아래 형제 테스트
    (`..._is_not_this_driver_s_business`)가 `"app"` 채널로 `NotImplementedError` 에
    닿는다. 즉 드라이버는 여전히 살아 있고 막고 있는 것은 **카카오 정책**이다.
    아래 단언이 그 둘을 한 자리에서 확인한다.
    """
    # ① 옛 파일럿 주제가 이제 정책에서 거부된다 — `NotImplementedError` 가 아니라 `DriverError`.
    #    이 구별이 중요하다: 전자면 게이트가 send 본문 뒤에 있다는 뜻이다.
    with pytest.raises(DriverError) as ei:
        _driver().send({"id": "u1"}, {"topic": "task_assigned", "text": "청소"}, "kakao")
    assert "task_assigned" in str(ei.value)
    assert "U6" in str(ei.value), f"거부 사유가 근거를 말하지 않는다: {ei.value}"

    # ② 🔒 양성 대조가 살아 있다 — 드라이버 자체는 죽지 않았다. 같은 주제·같은 드라이버를
    #    카카오가 **아닌** 채널로 보내면 원래의 벽에 닿는다. 이게 없으면 ①은
    #    *"드라이버가 통째로 고장났다"* 와 구별되지 않는다.
    with pytest.raises(NotImplementedError):
        _driver().send({"id": "u1"}, {"topic": "task_assigned", "text": "청소"}, "app")


def test_the_gate_does_not_leak_the_api_key() -> None:
    """거부 경로도 시크릿을 흘리지 않는다 — 이쪽은 새로 생긴 예외 경로다."""
    with pytest.raises(DriverError) as ei:
        _driver().send({"id": "u1"}, {"topic": "incident_opened"}, "kakao")
    assert "kakao-secret-xyz" not in str(ei.value)


def test_a_non_kakao_channel_is_not_this_driver_s_business() -> None:
    """채널이 카카오가 아니면 이 드라이버가 주제 정책을 다시 판단하지 않는다.

    인앱 정책은 `InAppNotifyDriver`의 allowlist가 소유한다. 두 곳에서 같은 판단을 하면
    한쪽만 고쳤을 때 어긋난다 — 그 형태를 이 레포에서 이미 겪었다.
    """
    with pytest.raises(NotImplementedError):
        _driver().send({"id": "u1"}, {"topic": "incident_opened"}, "app")


def test_the_kakao_driver_still_has_no_production_wiring() -> None:
    """🔒 **공백을 센서로 등재한다** — 게이트를 만든 것과 배선된 것은 다르다.

    `composition.py` 어디에서도 이 드라이버를 조립하지 않는다(실측 2026-08-18). 그 상태가
    바뀌는 순간 여기가 빨개지며 **발신 지점이 `message["topic"]`을 싣는지** 함께 확인하라고
    말한다 — 안 실으면 위 fail-closed 때문에 카카오 발신이 **전부** 거부된다.
    """
    import ast
    from pathlib import Path

    names: set[str] = set()
    for path in Path("src").rglob("*.py"):
        if path.name == "notify.py" and path.parent.name == "drivers":
            continue  # 정의 파일 자신
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "KakaoNotifyDriver":
                names.add(str(path))
            elif isinstance(node, ast.Attribute) and node.attr == "KakaoNotifyDriver":
                names.add(str(path))

    assert not names, (
        f"{sorted(names)} 가 카카오 드라이버를 조립한다. 이제 확인할 것: "
        "(1) 발신 use case 가 `message['topic']` 을 싣는가 — 안 실으면 전량 거부된다, "
        "(2) `notification_preferences` 의 카카오 수신거부를 발신 경로가 읽는가"
        "(`_inapp_opt_out` 은 인앱만 읽는다), "
        "(3) 알림톡 템플릿 심사 결과가 `approved_templates` 와 일치하는가. — PLAN_37 §3"
    )
