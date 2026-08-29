"""집행 도구의 이름은 **하나**여야 한다 (PLAN_58 Phase 6.3).

## 무엇이 갈라져 있었나

| 자리 | 이름 |
|---|---|
| 모델이 부르는 도구 (`tools/execute.py::EXECUTE_TOOL`) | `execute` |
| 승인 봉투가 기록하는 이름 (`executor_seam.stage`) | **`agent_execute`** |
| 도구 실물 등록부 (`TOOL_SPECS`) | *(없음)* |

## 🔴 갈리면 무엇이 깨지나

승인 행은 `tool_name` 으로 무엇이 승인됐는지 되짚는다. 그 이름이 도구 등록부에 없으면
검토함이 **도구를 되짚을 수 없다** — 점주는 승인했는데 무엇을 승인했는지 시스템이
모른다.

그리고 카탈로그(`capability_catalog.tool_names`)는 셋 중 아무 이름이나 적을 수 있다.
2026-08-24 에 실제로 그렇게 깨졌다: 카탈로그가 `"execute"` 를 선언했는데 등록부에는
그 이름이 없어서 **실재하지 않는 도구를 선언한** 상태가 됐다.

## 🔒 왜 import 로 묶지 않고 센서로 묶나

`tools/execute.py` 는 `langchain_core.tools` 를 끌어온다. 이름 하나 때문에 그 의존을
`executor_seam` 으로 옮기면 **파일이 통째로 따라온다**([[import-pulls-the-whole-file]]).
그래서 이름은 각자 두고, **어긋남을 여기서 잡는다.**
"""

from __future__ import annotations

import ast
from pathlib import Path

from src.infrastructure.agents.tools.execute import EXECUTE_TOOL

_ROOT = Path(__file__).resolve().parents[2]
_SEAM = _ROOT / "src" / "infrastructure" / "agents" / "executor_seam.py"

#: 봉투가 이름을 싣는 키들. 🔒 `job_type` 도 센다 — outbox 가 그 이름으로 발신 종류를
#: 가르므로, `tool_name` 만 맞추고 `job_type` 을 놓치면 승인은 되짚히는데 발신이 안 된다.
_NAME_KEYS = ("tool_name", "job_type")


def _envelope_names() -> dict[str, set[str]]:
    """`executor_seam` 이 봉투에 싣는 이름들. 키 → 리터럴 집합.

    🥇 문자열 검색이 아니라 AST 다 — 이 레포의 주석 밀도에서 `grep` 은 설명문에 헛맞고,
       실제로 `executor_seam` 의 주석이 `agent_execute` 를 두 번 더 언급한다.
    """
    tree = ast.parse(_SEAM.read_text(encoding="utf-8"))
    found: dict[str, set[str]] = {key: set() for key in _NAME_KEYS}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if (
                isinstance(key, ast.Constant)
                and key.value in found
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            ):
                found[key.value].add(value.value)
    return found


def test_the_scanner_actually_finds_the_envelope() -> None:
    """🔒 **양성 대조가 먼저다.** 0건이면 아래 단언은 전부 공허하게 통과한다."""
    names = _envelope_names()
    for key in _NAME_KEYS:
        assert names[key], (
            f"`executor_seam` 에서 {key!r} 리터럴을 하나도 못 찾았다 — 스캐너가 고장났거나 "
            "봉투 조립이 다른 모양으로 바뀌었다. 고치기 전에 이 스캐너부터 확인해라."
        )


def test_every_envelope_name_matches_the_tool_constant() -> None:
    """🔒 봉투 이름과 도구 상수가 **같은 하나**여야 한다.

    ⚠️ 갈려도 예외가 나지 않는다 — 승인 행은 만들어지고, 되짚는 쪽만 조용히 실패한다.
    """
    names = _envelope_names()
    mismatched = {
        key: sorted(values - {EXECUTE_TOOL})
        for key, values in names.items()
        if values != {EXECUTE_TOOL}
    }
    assert mismatched == {}, (
        f"봉투가 도구 상수(`EXECUTE_TOOL={EXECUTE_TOOL!r}`)와 다른 이름을 쓴다: {mismatched}. "
        "세 자리(도구 상수 · 봉투 · `TOOL_SPECS`)가 같은 이름이어야 검토함이 도구를 되짚는다."
    )


def test_the_name_is_specific_enough_to_be_searchable() -> None:
    """🔒 `execute` 같은 흔한 낱말이면 소비자를 세는 일이 불가능해진다.

    이 레포는 열거 도구가 만든 오진을 여러 번 겪었다([[grep-shaped-conclusions]]).
    도구 이름은 **그 이름으로 검색했을 때 그것만 나오는** 낱말이어야 한다.
    """
    assert EXECUTE_TOOL not in {"execute", "run", "call", "do"}, (
        f"도구 이름이 {EXECUTE_TOOL!r} 다 — 너무 흔해서 소비자를 셀 수 없다. "
        "봉투가 이미 쓰는 `agent_execute` 로 통일해라."
    )


def test_the_delegation_seal_still_names_the_execute_tool() -> None:
    """🔴 **이름을 바꿨을 때 실제로 뚫렸던 자리다** (2026-08-26).

    `EFFECT_BEARING_TOOLS` 는 자식에게 내려가면 안 되는 도구를 **이름으로** 막는다.
    집행 도구는 `TOOL_SPECS` 등재 전까지 그 이름 차단이 **유일한 방어선**이었고,
    거기 `"execute"` 리터럴이 박혀 있었다. 이름을 통일하는 순간 차단이 빗나갔다 —
    예외 없이, 조용히.

    ⚠️ **기존 테스트는 이것을 못 잡는다.** `test_subagent_authority.py` 가
       `@parametrize(sorted(EFFECT_BEARING_TOOLS))` 로 **이 목록을 따라** 돌기 때문에,
       목록이 틀리면 테스트도 같이 틀린 것을 검사하며 초록이다
       ([[sync-list-cannot-count-itself]]). 목록 밖에서 물어야 한다.
    """
    from src.infrastructure.agents.subagent_authority import EFFECT_BEARING_TOOLS

    assert EXECUTE_TOOL in EFFECT_BEARING_TOOLS, (
        f"집행 도구 {EXECUTE_TOOL!r} 가 위임 차단 목록에서 빠졌다 — 자식 에이전트가 "
        "승인·outbox 경계를 우회해 집행할 수 있다. 목록은 리터럴이 아니라 "
        "`EXECUTE_TOOL` 상수를 참조해야 한다."
    )

    # 🔒 양성 대조 — 목록이 통째로 사라져서 참인 것이 아니다(빈 집합에는 아무것도 없다).
    assert len(EFFECT_BEARING_TOOLS) >= 4, (
        f"위임 차단 목록이 {sorted(EFFECT_BEARING_TOOLS)} 로 줄었다 — 줄인 것이 의도라면 "
        "여기 근거를 적고 숫자를 낮춰라."
    )
