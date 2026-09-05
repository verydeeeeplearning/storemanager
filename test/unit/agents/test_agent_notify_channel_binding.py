"""에이전트 알림은 **앱 안 알림함으로만** 나간다 — 결선 센서 (결정 U8 · PLAN_60 P3.3).

## 여기가 형제 파일과 다른 질문에 답한다

`test_notifier_seam.py`(11 tests)는 *"채널이 주어졌을 때 어떻게 갈라지는가"* 를 이미
촘촘히 본다 — 인앱은 직접 전달, 외부는 outbox, 거부되면 유실 없이 durable 경로로.

🔴 **그런데 "그래서 production 은 어느 채널을 넘기는가" 를 묻는 테스트가 0건이었다.**
답은 `build_agent_notifier(..., channel: str = "app")` 의 **기본값**이고, 유일한 호출
지점(`notifier_for=lambda ...`)은 `channel=` 을 **넘기지 않는다.** 즉 U8("알림은 앱 안
알림함만")이 오늘 지켜지는 이유는 정책도 가드도 아니라 **아무도 채우지 않는 기본 인자**다
([[hard-fail-default-needs-a-supplier]]).

⚠️ 그 상태의 위험은 조용함이다. 누가 호출 지점에 `channel="kakao"` 한 줄을 더하면
외부 발신이 열리는데, 형제 파일의 11 tests 는 **전부 그대로 초록**이다 — 그것들은
채널을 인자로 받기 때문이다.

## 🔴 그리고 그 외부 갈래에는 아직 **도착지가 없다**

`_enqueue` 는 `job_type="agent_notify"` 로 outbox 행을 만든다. 그런데 이 레포에서 그
job type 을 **알림으로 되돌리는 코드는 0건**이다(실측 2026-08-29):

| | 실측 |
|---|---|
| `agent_notify` 를 **만드는** 곳 | `notifier_seam.py` 1곳 |
| 그 job type 을 **분기하는** dispatcher | **0곳** (`aggregate_saga` 만 특별 취급) |
| 최종 목적지 | 범용 서명 HTTPS 릴레이 — `payload_ref` 만 넘긴다(job type 무관) |

즉 외부 채널을 열면 알림이 **outbox 에 쌓이고 범용 엔드포인트로 던져진다.** 그 너머가
카카오를 보낼 줄 아는지는 이 레포가 말하지 않는다. U8 이 풀릴 때 함께 만들어야 하는
것이 바로 그 조각이고, 이 파일이 그 부재를 **등재**한다([[register-gaps-as-sensors]]).

🔒 **봉인은 코드를 지우는 것이 아니다.** 외부 갈래(outbox 경유)는 남겨 둔다 — 그것이
승인·감사·재시도 경계이고, 지우면 나중에 여는 사람이 **직접 발신**을 새로 짤 것이다.
막는 대신 **바뀌면 말하게** 한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

from src.infrastructure.agents.notifier_seam import INAPP_CHANNELS, OUTBOX_JOB_TYPE

from test.support.composition_source import called_name

_COMPOSITION = Path("src/infrastructure/composition/parts.py")
_SEAM = Path("src/infrastructure/agents/notifier_seam.py")
_BUILDER = "build_agent_notifier"

#: 🔴 **아직 열려 있는 공백** — `agent_notify` outbox 행을 알림으로 되돌리는 코드가 없다.
#: 여기 적힌 파일들만이 그 이름을 알아도 된다. 늘어나면 누가 도착지를 만든 것이고,
#: 그때 U8 을 함께 다시 판단해야 한다.
_AGENT_NOTIFY_KNOWERS = {"src/infrastructure/agents/notifier_seam.py"}


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _builder_def() -> ast.FunctionDef:
    for node in ast.walk(_tree(_COMPOSITION)):
        if isinstance(node, ast.FunctionDef) and node.name == _BUILDER:
            return node
    raise AssertionError(
        f"`{_BUILDER}` 를 못 찾았다 — 이름이 바뀌었다면 이 센서를 함께 고쳐라. "
        "그러지 않으면 이 파일이 **아무것도 검사하지 않으면서 초록**이 된다."
    )


def _calls_in(tree: ast.Module) -> list[ast.Call]:
    """🔒 `f(...)` 와 `mod.f(...)` 를 같게 센다.

    composition 조각끼리는 모듈 객체로 참조하므로(ARCH-5) 조각을 가로지르는 호출은
    `parts.build_agent_notifier(...)` 모양이다. 이름만 보면 그 호출이 안 보이고,
    안 보이는 것은 *"호출이 없다"* 와 같은 초록이다.
    """
    return [node for node in ast.walk(tree) if called_name(node) == _BUILDER]


def _builder_calls() -> list[ast.Call]:
    calls: list[ast.Call] = []
    for path in Path("src").rglob("*.py"):
        calls.extend(_calls_in(_tree(path)))
    return calls


def _external_channel_bindings(calls: list[ast.Call]) -> list[str]:
    """인앱 밖 채널을 넘기는 호출을 고른다.

    🔒 **본문과 대조군이 이 함수 하나를 공유한다.** 대조군이 로직을 복제하면 대조가
    아니다([[list-agreement-is-not-correctness]] 와 같은 모양이 테스트 안에서 일어난다).
    """
    opened: list[str] = []
    for call in calls:
        for kw in call.keywords:
            if kw.arg != "channel":
                continue
            literal = kw.value.value if isinstance(kw.value, ast.Constant) else None
            if literal not in INAPP_CHANNELS:
                opened.append(f"line {call.lineno}: channel={ast.unparse(kw.value)}")
    return opened


def _channel_default(fn: ast.FunctionDef) -> str:
    names = [arg.arg for arg in fn.args.kwonlyargs]
    assert "channel" in names, (
        f"`{_BUILDER}` 에 `channel` 키워드 인자가 없다: {names}\n"
        "인자가 사라졌다면 채널 결정이 **다른 곳으로 옮겨간 것**이다 — 그 자리를 이 "
        "센서가 보게 고쳐라."
    )
    default = fn.args.kw_defaults[names.index("channel")]
    assert isinstance(default, ast.Constant) and isinstance(default.value, str), (
        f"`channel` 기본값이 리터럴이 아니다: {ast.dump(default) if default else None}\n"
        "계산된 기본값이면 이 센서가 실제 동작을 못 본다."
    )
    return default.value


def test_the_default_channel_is_in_app() -> None:
    """🚨 **본문 ①** — 아무도 채우지 않는 그 기본값이 U8 의 실질이다.

    🥇 이것이 빨개졌다면 기본 발신 경로가 앱 밖으로 나간 것이다. U8 을 뒤집는 결정은
    사용자 것이다 — 코드로 먼저 바꾸지 마라.
    """
    default = _channel_default(_builder_def())
    assert default in INAPP_CHANNELS, (
        f"`{_BUILDER}` 의 기본 채널이 인앱이 아니다: {default!r}\n"
        f"인앱 채널: {sorted(INAPP_CHANNELS)}\n"
        "결정 U8(2026-08-27) — 알림은 **앱 안 알림함만**이다."
    )


def test_no_production_call_site_opens_an_external_channel() -> None:
    """🚨 **본문 ②** — 기본값이 인앱이어도 호출 지점이 덮어쓰면 소용없다.

    ⚠️ 형제 파일(`test_notifier_seam.py`)의 11 tests 는 채널을 **인자로 받으므로**
    여기가 바뀌어도 전부 초록이다. 조립을 보는 눈이 따로 있어야 한다.
    """
    calls = _builder_calls()
    # 🔒 양성 대조 — 호출을 하나도 못 찾으면 아래 반복문이 공허하다.
    assert calls, (
        f"`{_BUILDER}` 호출을 `src/` 에서 하나도 못 찾았다 — 조립이 옮겨갔거나 스캐너가 "
        "빗나갔다. 어느 쪽이든 이 센서는 지금 아무것도 지키지 않는다."
    )

    opened = _external_channel_bindings(calls)

    assert opened == [], (
        "production 조립이 인앱 밖 채널을 넘긴다:\n  " + "\n  ".join(opened) + "\n\n"
        "🔴 결정 U8 은 **앱 안 알림함만**이다. 그리고 외부 갈래에는 아직 도착지가 없다 — "
        f"`{OUTBOX_JOB_TYPE}` 행을 알림으로 되돌리는 코드가 이 레포에 0건이다."
    )


def test_the_call_site_check_can_actually_fail() -> None:
    """🔒 음성 대조 — 위 검사가 *"어떤 `channel=` 도 통과"* 가 아님을 보인다.

    합성 호출을 **본문이 쓰는 바로 그 함수**에 먹인다. 판정 로직을 여기서 다시 쓰면
    그것은 대조가 아니라 두 번째 구현이고, 둘이 같이 틀려도 둘 다 초록이다.

    ⚠️ 소스 파일은 건드리지 않는다 — 문자열을 파싱할 뿐이다.
    """
    calls = _calls_in(ast.parse("build_agent_notifier(ctx=c, scope=s, channel='kakao')"))
    assert len(calls) == 1, "합성 호출을 못 찾았다 — 대조가 성립하지 않는다"

    caught = _external_channel_bindings(calls)
    assert caught, "`channel='kakao'` 를 넘기는 호출을 검사가 잡아내지 못했다 — 본문 ②가 공허하다."

    # 🔒 그리고 인앱 채널은 잡지 **않는다** — 무엇이든 빨개지는 검사도 쓸모없다.
    inapp_call = _calls_in(ast.parse("build_agent_notifier(ctx=c, channel='app')"))
    assert _external_channel_bindings(inapp_call) == [], (
        "인앱 채널까지 잡아낸다 — 본문 ②는 항상 빨간 게이트가 된다"
    )


def test_nothing_turns_an_agent_notify_row_back_into_a_notification() -> None:
    """🔴 **아직 없는 것을 등재한다** — 외부 갈래의 도착지.

    🥇 이것이 빨개지면 누군가 `agent_notify` 를 다루는 코드를 만들었다는 뜻이다. 그때 할 일:

      1. 그 코드가 **어느 채널**로 보내는지 확인하고, U8 이 아직 유효한지 사용자에게 묻는다.
      2. 이 등재를 지우고, 대신 **그 도착지를 지키는 테스트**를 남긴다 — 승인 없이 나가지
         않는가, 중복이 두 번 가지 않는가.

    ⚠️ 등재만 지우고 그 테스트를 안 남기면, 도착지가 나중에 무력화돼도 조용하다.
    """
    knowers = {
        path.as_posix()
        for path in Path("src").rglob("*.py")
        if OUTBOX_JOB_TYPE in path.read_text(encoding="utf-8", errors="replace")
    }
    # 🔒 양성 대조 — 스캐너가 실제로 그 이름을 찾아낸다(오타면 빈 집합이 되어 공허하다).
    assert _SEAM.as_posix() in knowers, (
        f"만드는 쪽({_SEAM}) 조차 못 찾았다 — 스캐너나 상수({OUTBOX_JOB_TYPE!r})를 확인하라"
    )
    assert knowers == _AGENT_NOTIFY_KNOWERS, (
        f"`{OUTBOX_JOB_TYPE}` 를 아는 `src/` 파일 집합이 바뀌었다: {sorted(knowers)}\n"
        f"등재된 것: {sorted(_AGENT_NOTIFY_KNOWERS)}\n"
        "늘었다면 외부 갈래의 도착지가 생긴 것이다 — docstring 의 2단계를 따르라."
    )
