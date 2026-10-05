"""승인 항목이 **무엇이 나가는지** 말하는가 (PLAN_54 C3 Phase 6).

## 무엇이 있었나 (실측 2026-08-22)

도너 집행 계약은 `execute(store_id, action, detail)` 이다 — `action` 은 *"발주 확정"*,
`detail` 은 *"수성점 우유 12L 발주를 확정합니다."* 처럼 **사람이 읽을 문장**이다.
그런데 `ApprovalBoundExecutor.stage` 는 그 둘을 sha256 으로 접어 `payload_hash` 만 남기고
**본문을 버렸다.** `approval_requests` 에는 텍스트를 담을 칸 자체가 없었다.

그 결과 검토함 질의(`product_approvals.list_pending`)는 런타임 승인 갈래에서

    approval.target_kind AS action_preview        -- 즉 `agent_execute`

를 내보낸다. 점주는 *"agent_execute"* 와 64자리 16진수를 보고 승인 여부를 정하게 된다.

🔴 **같은 목록의 다른 갈래는 멀쩡하다.** 제안 갈래는 `diff->>'action'` 으로 진짜 내용을
   싣는다. 한 `UNION` 안에서 **보증이 약한 쪽으로 떨어지는** 이 레포의 반복 패턴이다
   (`[[ui-capability-vs-backend-authority]]`) — 두 갈래가 같은 필드명을 쓰기 때문에
   계약을 읽어서는 차이가 보이지 않는다.

## 이 파일이 고정하는 것

1. 집행 의도가 **읽을 수 있는 문장**을 싣는다.
2. 그 문장이 **`preview_hash` 에 묶인다** — 화면이 보여 준 것과 승인된 것이 갈라질 수 없다.
   묶지 않으면 나중에 요약만 바꿔치기할 수 있고, 그건 승인을 무의미하게 만든다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor


class _Identity:
    run_id = "11111111-1111-4111-8111-111111111111"
    actor_id = "22222222-2222-4222-8222-222222222222"
    actor_role = "owner"
    auth_type = "on_behalf_of"
    caller_actor_id = actor_id
    store_id = None


class _Ctx:
    run_id = _Identity.run_id
    identity = _Identity()


def _executor(captured: list[dict[str, Any]]) -> ApprovalBoundExecutor:
    def stage(run_id: str, scope: Any, intent: dict[str, Any]) -> str:
        captured.append(intent)
        return "33333333-3333-4333-8333-333333333333"

    return ApprovalBoundExecutor(
        ctx=_Ctx(),
        scope=object(),
        stage_approval=stage,
        approval_status=lambda *_a, **_k: None,
        outbox_ref=lambda *_a, **_k: None,
    )


def test_the_staged_intent_carries_a_readable_sentence() -> None:
    """🔴 점주가 읽을 것이 `agent_execute` 와 해시뿐이면 승인은 형식일 뿐이다."""

    captured: list[dict[str, Any]] = []
    _executor(captured).execute(None, "발주 확정", "수성점 우유 12L 발주를 확정합니다.")

    assert captured, "stage 가 호출되지 않았다"
    preview = captured[0].get("action_preview")
    assert isinstance(preview, str) and preview, (
        "집행 의도에 사람이 읽을 요약이 없다 — 검토함은 도구 이름만 보여 주게 된다."
    )
    assert "발주 확정" in preview and "수성점 우유 12L" in preview, (
        f"요약이 원문을 잃었다: {preview!r}. action 과 detail 은 각각 *무엇을* 과 *무엇에* 를 "
        f"답하므로 하나만 남기면 점주가 결정할 수 없다."
    )


def test_the_sentence_is_bound_to_the_payload_not_merely_attached() -> None:
    """🔒 요약이 payload 와 함께 움직여야 한다.

    따로 놀면 *보여 준 것*과 *승인된 것*이 갈라질 수 있고, 그러면 승인 화면은 장식이다.
    """

    first: list[dict[str, Any]] = []
    second: list[dict[str, Any]] = []
    _executor(first).execute(None, "발주 확정", "우유 12L")
    _executor(second).execute(None, "발주 확정", "우유 120L")

    assert first[0]["action_preview"] != second[0]["action_preview"]
    assert first[0]["payload_ref"] != second[0]["payload_ref"], (
        "detail 이 달라졌는데 payload 결속이 같다 — 승인 후 내용 교체가 가능해진다."
    )


@pytest.mark.parametrize("action,detail", [("", "x"), ("x", ""), (" ", "y")])
def test_an_empty_description_is_refused_rather_than_shown_as_blank(
    action: str, detail: str
) -> None:
    """⚠️ 빈 요약은 *"보낼 것이 없다"* 가 아니라 **말하지 않은 것**이다.

    화면에서 둘은 구별되지 않으므로 여기서 막는다.
    """

    captured: list[dict[str, Any]] = []
    with pytest.raises(InvalidValue):
        _executor(captured).execute(None, action, detail)
    assert captured == []
