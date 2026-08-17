"""어느 접합부가 어느 span 을 소유하는가 (PLAN_51 Phase 5c).

## 결정 — `tool.call` 은 **정책 경계**의 것이다

검토가 남긴 5c 질문은 *"도너 도구 경계에 `tool.call` 을 붙일 것인가"* 였다. 답은 **아니다**이고,
근거는 취향이 아니라 **실측된 배선**이다. 접합부 8개 중 `ToolPolicyGateway`(즉
`PolicyBoundExecutor`)를 지나는 것은 **`search_seam` 하나**다(전수 grep).

| 접합부 | 권위 메커니즘 | 대응 span | 소유 |
|---|---|---|---|
| `search_seam` | `ToolPolicyGateway` | **`tool.call`** | Phase 5b ✅ |
| `model_seam` | `ModelGatewayPort` | **`model.turn`** | Phase 5a ✅ |
| `executor_seam` | 승인 → approval-linked outbox | `approval.gate`·`outbox.dispatch` | Phase 4 ✅ |
| `notifier_seam` | 인앱 직접 · 그 외 outbox | `outbox.dispatch` | `record_outbox` ✅ |
| `mcp_seam` | **실행하지 않는다** — job handle 반환 | `outbox.dispatch` | `record_outbox` ✅ |
| `store_seam` | RLS 스코프(권위 아님) | 없음 | — |
| `dossier_draft_seam` · `dossier_link_seam` | 상태 쓰기 | 없음 | — |

## 왜 이 구분이 중요한가

`tool.call` 은 SPEC 어휘에서 **정책 게이트를 지난 도구 발화**다. 승인 대기로 job 을 적재한
것에 `tool.call` 을 붙이면 커버리지 판정이 *"도구를 실행했다"* 로 읽는다 —
`ACTIVE_TRACE_BASELINE` 의 `policy_deny`·`tool_failure`·`interrupt` 가 서로 다른 경로이므로
그 오독은 곧 잘못된 terminal path 판정이다.

즉 **없는 span 을 채우지 않는 것**이 이 Phase 의 결과물이다. 등재된 공백이 아니라 **의도된
부재**이고, 그 의도를 센서로 고정한다 — 다음 사람이 "도구인데 왜 tool.call 이 없지?" 하고
붙이는 것을 막는다.
"""

from __future__ import annotations

from pathlib import Path

SEAMS = Path(__file__).resolve().parents[3] / "src/infrastructure/agents"

#: 정책 경계를 지나는 접합부 — `tool.call` 을 낼 자격이 있는 유일한 곳.
POLICY_BOUND_SEAM = "search_seam.py"

#: 이 어휘는 그 span 을 **소유한 경계**에서만 나온다.
OWNED_ELSEWHERE = ("tool.call", "model.turn")


def _seam_files() -> list[Path]:
    return sorted(SEAMS.glob("*_seam.py"))


def test_the_seam_inventory_is_not_empty() -> None:
    """열거가 비면 아래 센서들이 **공허하게 통과**한다."""
    names = [path.name for path in _seam_files()]

    assert len(names) >= 8, f"접합부 열거가 줄었다 — 센서를 먼저 고쳐라: {names}"
    assert POLICY_BOUND_SEAM in names


def test_only_the_policy_bound_seam_touches_the_tool_policy_gateway() -> None:
    """🔒 실측 근거 — 이 사실이 5c 결정의 전제다.

    다른 접합부가 정책 경계를 쓰기 시작하면 `tool.call` 대상이 늘어난 것이므로 이 결정을
    다시 봐야 한다. 그때 이 센서가 빨개진다.
    """
    users = [
        path.name
        for path in _seam_files()
        if any(
            marker in path.read_text(encoding="utf-8")
            for marker in ("PolicyBoundExecutor", "ToolPolicyGateway")
        )
    ]

    assert users == [POLICY_BOUND_SEAM], (
        f"정책 경계를 지나는 접합부가 바뀌었다 — PLAN_51 §8.7 결정을 재검토하라: {users}"
    )


def test_seams_do_not_emit_spans_they_do_not_own() -> None:
    """접합부가 `tool.call`·`model.turn` 을 직접 내지 않는다.

    그 어휘는 **경계 데코레이터**가 소유한다(`tracing_tools.py`·`tracing_gateway.py`).
    접합부에서 직접 내면 같은 run 에 중복 span 이 생기고, 승인 대기(job 적재)가 실행으로
    읽히는 오독이 시작된다.
    """
    offenders: list[str] = []
    for path in _seam_files():
        body = path.read_text(encoding="utf-8")
        for vocabulary in OWNED_ELSEWHERE:
            # 문서(주석·docstring)의 언급은 배선이 아니다 — 발화는 `record` 호출과 함께 온다.
            if f'"{vocabulary}"' in body and "record" in body:
                offenders.append(f"{path.name}:{vocabulary}")

    assert offenders == [], f"접합부가 소유하지 않은 span 어휘를 발화한다: {offenders}"
