"""에이전트가 **손댈 수 있는 쓰기 도구**의 판정표 (PLAN_60 P3.1 · U3·U6·U7·U8).

## 왜 표가 아니라 **차집합**인가

계획서 P3 는 도구 여섯을 손으로 적어 두었다(`agent_execute` · `sandbox_execute` ·
`schedule_confirm` · `notify_send_staff` · `notify_send` · `commit_grant`).

🔴 **그 표는 스스로를 셀 수 없다.** 실제로 재 보니 에이전트가 닿는 쓰기 도구에
**`mcp_notify` 가 하나 더** 있었다 — mon03 이 선언하는 R2 notify 도구인데 계획서 어디에도
판정이 없다([[sync-list-cannot-count-itself]]).

그래서 이 파일은 목록을 **유도**한다:

    (지시문이 매핑된 capability 들의 tool_names) ∩ (TOOL_SPECS 중 commit·notify)

새 쓰기 도구를 에이전트에 붙이면 아래 판정표에 이름이 없어 빨개진다. 반대로 도달할 수
없게 된 도구의 판정이 남아 있어도 빨개진다 — **낡은 판정은 지켜 주는 척만 한다.**

## 🔒 왜 "선언" 이 곧 "도달" 인가

카탈로그의 `tool_names` 가 그 capability 의 run 에 붙는 도구 목록이고, 지시문 매핑이
있어야 그 run 이 deep agent 로 조립된다. 둘 중 하나만으로는 부족하다:

| 있는 것 | 없는 것 | 결과 |
|---|---|---|
| 선언 | 지시문 | driver 가 fail-closed — 그 capability 는 안 돈다 |
| 지시문 | 선언 | 모델이 도구를 못 본다 |

⚠️ 그래서 `peo01`(`schedule_confirm` 선언)은 **도달 불가**다 — 지시문이 없다. 누가
`peo01` 을 매핑하면 R3 commit 도구가 조용히 열리고, 그 순간 이 파일이 말한다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from src.domain.services.capability_catalog import CAPABILITY_CATALOG
from src.infrastructure.agents.instructions import mapped_capabilities
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

#: 부작용을 내는 범주. `context`·`propose` 는 읽기·제안이라 U3 의 대상이 아니다.
_WRITE_CATEGORIES: Final = frozenset({"commit", "notify"})

OPEN: Final = "open"
GATED: Final = "gated"
# 🔒 `EXCLUDED` 는 두지 않는다 — 제외는 판정표가 아니라 `_MUST_NOT_REACH` 가
#    소유한다. 두 곳에 같은 개념이 있으면 한쪽만 고쳐지고 둘 다 맞아 보인다.

#: 에이전트가 닿는 쓰기 도구마다 **명시 판정**. 근거 없이 이름만 늘리지 않는다.
_VERDICTS: Final = {
    # U3 — 이 제품이 열기로 한 쓰기. 효과는 `ApprovalBoundExecutor` 가 승인 뒤로 미룬다.
    "agent_execute": (OPEN, "U3 개방 — 승인 행만 만들고 효과는 점주 승인 뒤 outbox 가 낸다"),
    # U8 — 알림은 앱 안 알림함만. 외부 채널은 `notifier_seam` 이 outbox 로 돌린다.
    "notify_in_app": (OPEN, "U8 인앱 경로 — 브리핑 카드로 나온다(PLAN_60 P4)"),
    # B2 — 실행 서비스가 아직 없다. 어댑터 부재는 `sandbox_adapter_unavailable` 로 거절.
    "sandbox_execute": (GATED, "B2 게이트 — remote sandbox 실행 서비스 부재"),
    # 🔴 계획서 표에 **없던 것**. MCP 서버가 리뷰·고정되기 전까지 실물이 없다(B1).
    "mcp_notify": (GATED, "B1 게이트 — 리뷰된 MCP 서버가 없어 실행 핸들러가 0건"),
}

#: 영구 제외 — 이 이름들은 **도달 집합에 나타나서는 안 된다**.
_MUST_NOT_REACH: Final = {
    "commit_grant": "U7 — 지원사업 자동 제출은 영구 제외(P0.2 가 고정)",
    "notify_send": "U6·U8 — 외부 발신 채널",
    "notify_send_staff": "U8 — 직원 외부 발신(P3.3 이 조립 지점을 고정)",
    "schedule_confirm": "peo01 이 결정론 경로를 소유한다(의도된 제외)",
}


def _reachable_write_tools() -> dict[str, str]:
    """에이전트가 실제로 쥘 수 있는 쓰기 도구 → 선언한 capability."""
    owners: dict[str, str] = {}
    for capability_id in sorted(mapped_capabilities()):
        for name in CAPABILITY_CATALOG[capability_id].tool_names:
            spec = TOOL_SPECS.get(name)
            if spec is not None and spec.category in _WRITE_CATEGORIES:
                owners.setdefault(name, capability_id)
    return owners


def test_the_verdict_table_covers_exactly_what_the_agent_can_reach() -> None:
    """🚨 **본문** — 판정 없는 쓰기 도구도, 대상 없는 판정도 없다.

    🔴 빨개지는 두 방향이 서로 다른 사고다:

    | 방향 | 무슨 일이 일어난 것 | 해야 할 일 |
    |---|---|---|
    | 판정 없는 도구 | 쓰기 권한이 **판단 없이** 열렸다 | 열지 말지 정하고 근거와 함께 등재 |
    | 대상 없는 판정 | 도구가 도달 불가가 됐다 | 판정을 지운다 — 남으면 지키는 척만 한다 |
    """
    reachable = _reachable_write_tools()
    # 🔒 양성 대조 — 유도가 빗나가 빈 집합이면 아래 비교가 **저절로** 통과한다.
    assert reachable, "도달 가능한 쓰기 도구가 0건이다 — 카탈로그·지시문 경로를 확인하라"

    missing = sorted(set(reachable) - set(_VERDICTS))
    stale = sorted(set(_VERDICTS) - set(reachable))
    assert not missing, (
        f"판정 없는 쓰기 도구: {missing}\n"
        + "\n".join(f"  {name} ← {reachable[name]} 이 선언" for name in missing)
        + "\n\n에이전트가 이 도구로 부작용을 낼 수 있다. 열지 말지 정하고 "
        "`_VERDICTS` 에 근거와 함께 등재하라."
    )
    assert not stale, (
        f"대상 없는 판정: {stale} — 도달 불가가 됐으면 판정을 지운다. "
        "남겨 두면 지키는 척만 하면서 다음 사람에게 '검토했다'로 읽힌다."
    )


def test_the_one_opening_we_made_is_actually_open_and_narrowed() -> None:
    """🔒 양성 대조 겸 U3 본문 — `agent_execute` 는 **정말로** 열려 있다.

    ⚠️ 이게 없으면 위 테스트는 *"아무것도 안 열렸다"* 로도 통과한다 — 전부 닫으면
    차집합이 비기 때문이다. 열린 것이 열려 있는지는 따로 물어야 한다.

    🔒 그리고 **좁혀져 있어야** 한다. `allowed_capabilities` 가 비면 그 R3 commit 도구는
    지시문이 매핑되는 **모든** capability 에서 쥘 수 있게 된다.
    """
    reachable = _reachable_write_tools()
    assert reachable.get("agent_execute") == "exe01", (
        f"`agent_execute` 를 exe01 이 쥐고 있지 않다: {reachable.get('agent_execute')!r}"
    )
    assert _VERDICTS["agent_execute"][0] == OPEN

    spec = TOOL_SPECS["agent_execute"]
    assert spec.allowed_capabilities == ("exe01",), (
        f"집행 도구가 좁혀져 있지 않다: {spec.allowed_capabilities}. "
        "비어 있으면 지시문이 붙는 어느 capability 든 이 R3 도구를 쥔다."
    )


def test_the_permanent_exclusions_are_not_reachable_at_all() -> None:
    """🚨 U6·U7·U8 — 제외한 것은 **선언 단계에서** 닿지 않아야 한다.

    🔴 실행기가 막아 준다는 것에 기대지 않는다. 실행기의 거절은 **런타임에** 일어나고,
    그때쯤이면 모델은 이미 그 도구를 보고 계획을 세운 뒤다 — 사용자에게는 *"하겠다고
    해 놓고 못 했다"* 로 보인다. 아예 못 보게 하는 것이 옳다.
    """
    reachable = _reachable_write_tools()
    leaked = {name: reachable[name] for name in _MUST_NOT_REACH if name in reachable}
    assert not leaked, "제외한 도구가 에이전트에 닿는다:\n" + "\n".join(
        f"  {n} ← {c} 이 선언 ({_MUST_NOT_REACH[n]})" for n, c in leaked.items()
    )


def test_every_excluded_name_is_a_real_tool() -> None:
    """🔒 제외 목록이 **오탈자로 통과**하지 않게.

    ⚠️ `_MUST_NOT_REACH` 의 이름이 틀리면 위 테스트는 영원히 초록이다 — 존재하지 않는
    이름은 어떤 집합에도 없기 때문이다([[existence-check-is-not-correctness]]).
    """
    unknown = sorted(name for name in _MUST_NOT_REACH if name not in TOOL_SPECS)
    assert not unknown, f"제외 목록에 실재하지 않는 도구 이름이 있다: {unknown}"


def test_a_gated_tool_names_a_gate_that_exists() -> None:
    """🥇 **'게이트 뒤' 가 말뿐이면 그것은 개방이다.**

    `GATED` 로 적어 둔 도구는 실행 경로에 **거절하는 코드**가 실재해야 한다. 없으면
    그 도구는 사실상 열려 있으면서 문서상으로만 닫혀 있다.

    🔒 `sandbox_execute` 의 게이트는 `test/unit/kernel/test_sandbox_absence_is_explicit.py`
       (P3.4)가 따로 지킨다 — 여기서는 그 거절 문자열이 살아 있는지만 본다.
    """
    registry = Path("src/infrastructure/runtime/tool_execution.py").read_text(encoding="utf-8")
    gated = {name for name, (verdict, _) in _VERDICTS.items() if verdict == GATED}
    assert gated, "게이트 뒤 도구가 0건이다 — 판정표를 확인하라"

    assert "sandbox_adapter_unavailable" in registry, (
        "샌드박스 부재 거절이 사라졌다 — `sandbox_execute` 가 게이트 없이 열려 있다"
    )
    # 🔴 `mcp_notify` 의 게이트는 **핸들러 부재**다. 등록부에 없으면 `unknown_tool` 로
    #    거절되므로, 누가 핸들러를 더하는 순간 이 단언이 빨개져 판정을 다시 하게 한다.
    handlers = registry.count('"mcp_notify"')
    assert handlers == 0, (
        f"`mcp_notify` 핸들러가 생겼다({handlers}건). B1(리뷰된 MCP 서버)이 열렸다는 "
        "뜻이라면 좋은 소식이지만, 그때 U6(카카오 제외)·U8(앱 안 알림함만)이 이 경로에 "
        "어떻게 걸리는지를 **먼저** 정해야 한다 — 정하고 나서 판정을 GATED 에서 옮겨라."
    )
