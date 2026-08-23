"""`TESTING.md` 가 가리키는 테스트 파일이 **실재하는가** (PLAN_54 x7).

## 왜 이 센서인가

`TESTING.md` 는 "무엇이 무엇을 검증하는가" 의 정본이고, 다음 사람이 *어디를 봐야 하는지*
알아내는 첫 문서다. 그런데 이 레포는 계획이 바뀔 때 테스트를 지우거나 옮긴다
(PLAN_44 가 에이전트 실행 층을 통째로 들어냈고, PLAN_45 가 다시 넣었다).

**없는 파일을 가리키는 줄은 조용하다.** 문서는 렌더되고, 링크가 아니라 백틱이라 아무도
클릭하지 않으며, 그것을 읽은 사람은 *"그 테스트가 있는데 내가 못 찾는다"* 로 해석한다.
이 레포가 등재한 [[existence-check-is-not-correctness]] 의 문서판이다.

## 무엇을 검사하고 무엇을 안 하는가

- 백틱 안의 **구체 경로**(`test/…`·`web/…`·`e2e/…`·`scripts/…`)만 본다.
- `*`·`{a,b}` 가 든 **묶음 표기**는 건너뛴다 — 사람이 읽으라고 적은 것이다.
- `~~…~~` 로 **취소선이 그어진 것**은 건너뛴다. 그것은 *"예전에 있었고 지금은 없다"* 를
  일부러 남긴 기록이므로, 사라진 것이 정상이다.

🔒 **이 센서는 "그 파일이 그 일을 하는가" 는 묻지 않는다.** 실재만 본다 — 존재 검사는
   정확성 검사가 아니다. 다만 실재하지 않는 것은 **확실히** 틀렸다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_DOC = _ROOT / "TESTING.md"

#: 백틱 안의 레포 상대 경로.
_PATH = re.compile(r"`((?:test|web|e2e|scripts|src)/[^`\s]+?\.(?:py|ts|tsx|mjs|yml|sql))`")
#: 취소선 구간 — `~~`…`~~`. 지운 것을 일부러 남긴 기록이다.
_STRUCK = re.compile(r"~~.*?~~", re.S)
#: 사람이 읽으라고 적은 묶음 표기.
_GLOBBY = ("*", "{", "}", "<", ">")


def _referenced_paths() -> tuple[str, ...]:
    text = _DOC.read_text(encoding="utf-8")
    # 🔒 취소선을 **먼저** 지운다. 안 지우면 "지웠다고 적어 둔 것" 까지 실재를 요구하게 된다.
    text = _STRUCK.sub("", text)
    return tuple(sorted({p for p in _PATH.findall(text) if not any(ch in p for ch in _GLOBBY)}))


def test_the_inventory_is_not_empty() -> None:
    """🔒 열거가 비면 아래 대조가 **공허하게** 통과한다."""

    paths = _referenced_paths()
    assert len(paths) >= 100, (
        f"TESTING.md 가 가리키는 구체 경로가 {len(paths)}건이다 — 추출을 의심하라"
    )


def test_the_struck_through_paths_are_actually_gone() -> None:
    """🔒 양성 대조 — 취소선 예외가 **실제로 없어진 것**에만 쓰이는가.

    취소선을 만능 면제로 쓰기 시작하면 이 센서가 조용히 무력해진다. 그래서 취소선이
    그어진 경로 중 **아직 살아 있는 것**을 찾아 보고한다 — 살아 있다면 취소선이 거짓이다.
    """

    text = _DOC.read_text(encoding="utf-8")
    struck = {
        p
        for chunk in _STRUCK.findall(text)
        for p in _PATH.findall(chunk)
        if not any(ch in p for ch in _GLOBBY)
    }
    assert struck, "취소선 표기가 하나도 없다 — 이 예외 경로가 죽었는지 확인하라"
    alive = sorted(p for p in struck if (_ROOT / p).exists())
    assert alive == [], (
        f"취소선이 그어졌는데 파일은 살아 있다: {alive}. 취소선을 지우고 표에 되살리거나, "
        "파일을 정말 지워라 — 둘 중 하나가 거짓이다."
    )


def test_every_referenced_test_file_exists() -> None:
    """없는 파일을 가리키는 줄은 **조용하다** — 그래서 여기서 소리를 낸다."""

    missing = sorted(p for p in _referenced_paths() if not (_ROOT / p).exists())
    assert missing == [], (
        "TESTING.md 가 없는 파일을 가리킨다:\n  "
        + "\n  ".join(missing)
        + "\n\n지웠거나 옮겼다면 표를 고치고, 일부러 남긴 기록이면 `~~…~~` 로 취소선을 그어라."
    )
