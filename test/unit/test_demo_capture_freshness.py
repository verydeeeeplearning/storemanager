"""시연 문서의 화면 캡처가 **현재 제품**인가 (PLAN_56 Phase 8 항목 8.1·8.2).

## 🔴 그림은 깨져도 초록이다

`docs/biz/청솔로9_미팅_20260822/21_화면캡처/` 의 PNG 29장을 **어떤 스위트도 열지 않는다.**
그래서 제품이 재설계돼도 그림은 조용히 낡는다 — 2026-08-25 에 실제로 그랬다:
`03_마진_칠곡점.png` 이 어두운 좌측 레일에 카드 목록이었는데 지금 제품은 밝은 레일에
표다. 시연 자료와 실물이 **다른 제품처럼** 보였고, 사람이 열어 보기 전까지 아무 신호도
없었다(`[[red-gate-hides-defects]]` 계열).

## 🔒 내용이 아니라 **순서**를 검사한다

PNG 를 파싱하지 않는다. 셸을 정의하는 파일(`globals.css`·`AppShell.tsx`)보다 그림이
오래됐으면 실패한다 — 그림이 *"그 셸로 찍힌 것일 수 없다"* 는 뜻이기 때문이다.

⚠️ **이 검사는 "그림이 예쁘다" 를 보증하지 않는다.** 셸을 만진 뒤 다시 찍기만 하면
   통과한다. 그것으로 충분하다 — 재생성을 **강제**하는 것이 이 센서의 일이고, 무엇이
   찍혔는지는 `e2e/demo/capture/screens.spec.ts` 가 정한다.

⚠️ 캡처가 없는 체크아웃(문서 디렉터리를 안 받은 경우)에서는 skip 한다. 없는 것을
   실패로 만들면 이 파일이 **다른 이유로** 빨개지고, 그러면 사람이 센서를 끈다.
"""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_CAPTURES = _ROOT / "docs/biz/청솔로9_미팅_20260822/21_화면캡처"

#: 셸의 **모양**을 정하는 파일들. 이보다 오래된 그림은 그 셸로 찍힌 것일 수 없다.
#:
#: 🔒 화면별 컴포넌트를 여기 넣지 않는다 — 한 화면만 고쳐도 29장 전부가 빨개지면
#:    사람은 그림을 다시 찍는 대신 **센서를 끈다**. 셸은 모든 그림에 함께 나온다.
_SHELL_SOURCES = (
    Path("web/app/globals.css"),
    Path("web/components/AppShell.tsx"),
)

#: 캡처 하네스가 스스로 거는 **시각 게이트**. 정본은 spec 이고 여기서는 읽기만 한다.
_CAPTURE_SPEC = Path("e2e/demo/capture/screens.spec.ts")


def _capture_hours() -> tuple[int, int] | None:
    """`CAPTURE_SEOUL_HOURS = { from: 9, to: 23 }` — 없으면 `None`.

    🔒 숫자를 여기 적지 않는다. 적으면 그 순간 같은 사실이 두 벌이 되고, spec 이 창을
       옮기는 날 이 안내가 **틀린 시각을 자신 있게** 말한다.
    """
    source = _ROOT / _CAPTURE_SPEC
    if not source.is_file():
        return None
    match = re.search(
        r"CAPTURE_SEOUL_HOURS\s*=\s*\{\s*from:\s*(\d+)\s*,\s*to:\s*(\d+)",
        source.read_text(encoding="utf-8"),
    )
    return (int(match.group(1)), int(match.group(2))) if match else None


def _regenerate_hint() -> str:
    """🔴 **재생성 명령만 적으면 절반이다** (실측 2026-08-27).

    이 안내대로 ①②를 그대로 쳤는데 캡처가 거부됐다 — `screens.spec.ts` 가 서울
    9~23시 밖에서는 `beforeAll` 에서 죽인다. 그 시각에는 *확인이 필요한 것* · *기한이
    지난 업무* 가 **정말로 비어** 있어서, 찍힌 그림이 제품을 실제보다 못하게 보여주기
    때문이다. 옳은 가드인데 이 메시지가 그것을 몰라서, 서버를 내리고 시드를 다시 돌린
    뒤에야 알게 됐다. 막는 조건은 **막히기 전에** 말해야 한다.
    """
    window = _capture_hours()
    gate = (
        f"  ⚠️ 캡처는 **서울 {window[0]}~{window[1]}시**에만 된다"
        f"({_CAPTURE_SPEC.as_posix()} 의 `CAPTURE_SEOUL_HOURS`) — 그 밖에서는 거부한다.\n"
        if window
        else ""
    )
    return (
        "시연 캡처가 현재 셸보다 오래됐다 — 문서의 그림이 지금 제품이 아니다.\n"
        "  ① 시연 시드를 넣고  uv run python scripts/seed_cheongsolro9_demo.py\n"
        "  ② 캡처를 다시 찍는다  pnpm run e2e:demo:capture\n"
        f"{gate}"
        "  ⚠️ `pnpm dev` 가 떠 있으면 내려야 한다 — Next 16 은 같은 디렉터리에 dev 서버\n"
        "     둘을 거부한다(하네스는 3200/8200 을 따로 쓰므로 포트 문제가 아니다).\n"
        "낡은 그림: "
    )


def _shell_mtime() -> float:
    return max((_ROOT / path).stat().st_mtime for path in _SHELL_SOURCES)


@pytest.fixture(scope="module")
def captures() -> list[Path]:
    if not _CAPTURES.is_dir():
        pytest.skip(f"시연 캡처 디렉터리가 없다: {_CAPTURES}")
    shots = sorted(_CAPTURES.glob("*.png"))
    # 🔒 **0장이면 아래 단언이 전부 공허하다.** 열거가 비면 통과가 아니라 실패다
    #    (`[[register-gaps-as-sensors]]`: 열거 0건이면 전부 공허 → 양성 대조 필수).
    assert shots, f"{_CAPTURES} 에 PNG 가 하나도 없다 — 아래 검사가 공허해진다"
    return shots


def test_every_shell_source_this_sensor_names_actually_exists() -> None:
    """🔒 **양성 대조 ①.** 경로가 하나라도 사라지면 `max()` 가 죽거나 조용히 좁아진다.

    ⚠️ 이 레포는 *"리팩터가 센서를 실명시킨다"* 를 이미 겪었다 — 로직을 옮기자 그것을
       열거하던 센서가 **실패 0건으로** 좁아졌고, 유일한 흔적은 스위트 수 감소였다.
    """
    missing = [str(path) for path in _SHELL_SOURCES if not (_ROOT / path).is_file()]
    assert missing == [], f"셸 정본 경로가 사라졌다: {missing} — 이 센서가 눈이 먼다"


def test_the_demo_captures_are_not_older_than_the_shell(captures: list[Path]) -> None:
    """🔴 셸보다 오래된 그림은 **그 셸로 찍힌 것일 수 없다.**"""
    shell = _shell_mtime()
    stale = sorted(shot.name for shot in captures if shot.stat().st_mtime < shell)
    assert stale == [], _regenerate_hint() + ", ".join(stale)


def test_no_two_captures_are_the_same_picture(captures: list[Path]) -> None:
    """🔴 **같은 그림이 두 이름으로 실려 있었다** (실측 2026-08-25).

    `26_자동처리_권한_기본.png` 과 `27_자동처리_권한_체크리스트.png` 이 sha256 까지
    같았다. 캡처 spec 의 그 단계가 **세 겹으로 침묵**했기 때문이다 —
    `if (isVisible().catch(false))` · `selectOption().catch(undefined)` · 무조건 `shot()`.
    셋 다 *"안 일어났다"* 를 *"괜찮다"* 로 바꾼다. 그래서 스위트는 늘 초록이었고,
    시연 문서만 같은 그림을 **다른 설명으로 두 번** 실었다.

    🥇 그림 두 장이 바이트까지 같으면 **한 장은 아무 말도 하지 않은 것**이다. 이것은
       내용 판정이 아니라 사실 판정이라 PNG 를 열 필요가 없다.

    ⚠️ 이 검사는 *"각 그림이 옳은 화면인가"* 는 묻지 않는다. 그것은 캡처 spec 의 일이다.
       여기서 잡는 것은 **한 단계가 통째로 헛돈 것**이다.
    """
    seen: dict[str, str] = {}
    twins: list[str] = []
    for shot in captures:
        digest = sha256(shot.read_bytes()).hexdigest()
        if digest in seen:
            twins.append(f"{seen[digest]} == {shot.name}")
        else:
            seen[digest] = shot.name
    assert twins == [], (
        "두 캡처가 픽셀까지 같다 — 그 단계가 화면을 바꾸지 못했는데 조용히 찍었다:\n  "
        + "\n  ".join(twins)
    )


def test_the_twin_probe_can_actually_fail(captures: list[Path]) -> None:
    """🔒 **양성 대조 ③.** 같은 바이트를 넣으면 위 검사가 잡아야 한다.

    파일을 만들지 않는다 — 같은 판정 로직에 **일부러 중복을 먹인다**. 실물 목록을 쓰므로
    캡처가 0장이면 이 대조도 함께 죽는다(`captures` 픽스처가 이미 막는다).
    """
    doubled = [captures[0], captures[0]]
    seen: dict[str, str] = {}
    twins: list[str] = []
    for shot in doubled:
        digest = sha256(shot.read_bytes()).hexdigest()
        if digest in seen:
            twins.append(f"{seen[digest]} == {shot.name}")
        else:
            seen[digest] = shot.name
    assert len(twins) == 1, "중복 탐지가 동작하지 않는다 — 위 검사가 공허하다"


def test_the_freshness_probe_can_actually_fail(captures: list[Path]) -> None:
    """🔒 **양성 대조 ②.** 검사가 살아 있는지 — 미래 시각과 대조하면 전부 낡아야 한다.

    🥇 `[[register-gaps-as-sensors]]`: 열거가 0건이면 위 단언은 공허하게 통과한다.
       실제 파일 목록으로 **거짓이 되는 조건**을 한 번 만들어 보인다.
    """
    future = max(shot.stat().st_mtime for shot in captures) + 1
    stale = [shot.name for shot in captures if shot.stat().st_mtime < future]
    assert len(stale) == len(captures), "탐침이 파일 시각을 읽지 못한다 — 위 검사가 공허하다"
