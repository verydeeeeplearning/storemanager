"""사람이 기준을 확인하고, 되돌린다 (PLAN_61 Phase 6.5/6.11).

🔴 **✓ 하나가 차단 권한을 만든다.** `CONFIRMED` 근거는 M2 이고 M2 부터 `BLOCK` 게이트가
강등되지 않는다(Q5). 그러니 이 use case 는 *"저장한다"* 가 아니라 **권한을 발급한다**.

## 🔒 철회가 없으면 확인은 되돌릴 수 없는 결정이다

점주가 잘못 누른 ✓ 하나가 영업을 막고, 그 상태를 풀 방법이 제품에 없다. 그래서 확인과
철회는 **같은 크기의 기능**이고 같은 권한을 요구한다 — 느슨하면 직원이 점주의 확인을
지워 차단을 스스로 풀고, 더 조이면 잘못 누른 ✓ 를 되돌릴 사람이 없다
([[ui-capability-vs-backend-authority]]).

## ⚠️ 두 겹으로 막고, 여기가 **첫 겹**이다

    ① 여기        역할 allowlist — API·스크립트·워커 어디서 불러도 걸린다
    ② RLS         `0103` 의 `WITH CHECK` — use case 를 우회한 SQL 도 막는다

한 겹만 두면 다른 쪽이 조용히 열려도 초록이다.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from src.domain.errors import InvalidValue, PermissionDenied

if TYPE_CHECKING:
    from src.domain.interfaces.ports import StandardConfirmationPort, WorkItemRef

#: 🔒 이 레포의 기존 **쓰기** 경계와 같다(`0062` 의 정책 12곳). 여기서만 다르면 같은
#: 사람이 화면마다 다른 권한을 갖는다. `auditor` 는 읽는 사람이고,
#: `platform_service_account` 는 자율 run 의 주체다 — Q3: 권한은 사람이다.
CONFIRMING_ROLES = frozenset({"owner", "hq_admin", "store_manager"})

CONFIRM = "confirm"
WITHDRAW = "withdraw"
DECLINE = "decline"


def _guard(actor_id: str, actor_role: str, at: datetime) -> None:
    if actor_role not in CONFIRMING_ROLES:
        raise PermissionDenied(
            f"'{actor_role}' 는 기준을 확인할 수 없다 — 확인은 차단 권한을 만든다"
            f" (허용: {sorted(CONFIRMING_ROLES)})"
        )
    if not actor_id.strip():
        # 🔒 M2 는 차단 권한이라 **익명 확인은 없다.** 나중에 *"누가 이걸 켰나"* 를 물을 때
        #    답할 수 없으면 그 확인은 근거가 아니다.
        raise InvalidValue("확인에는 누가 눌렀는지가 있어야 한다")
    if at.tzinfo is None:
        # 🔴 naive 는 서버 UTC 로 읽혀 KST 00~09시에 하루가 밀린다. 그 결함은 **낮에
        #    확인하면 영원히 정상으로 보인다**([[timezone-boundary-defects]]).
        raise InvalidValue("확인 시각은 tz-aware 여야 한다")


def confirm_standard(
    *,
    tenant_id: str,
    store_id: str | None,
    ref: WorkItemRef,
    actor_id: str,
    actor_role: str,
    at: datetime,
    confirmations: StandardConfirmationPort,
) -> None:
    """이 항목의 기준을 확인한다 — M1 → **M2**(차단 가능)."""
    _guard(actor_id, actor_role, at)
    confirmations.record(
        tenant_id=tenant_id,
        store_id=store_id,
        ref=ref,
        event=CONFIRM,
        actor_id=actor_id,
        actor_role=actor_role,
        at=at,
    )


def withdraw_standard(
    *,
    tenant_id: str,
    store_id: str | None,
    ref: WorkItemRef,
    actor_id: str,
    actor_role: str,
    at: datetime,
    confirmations: StandardConfirmationPort,
    reason_ref: str | None = None,
) -> None:
    """확인을 되돌린다 — M2 아래로 내려가고 **차단도 함께 닫힌다.**

    🔒 행을 지우지 않는다. *"언제 켜졌다 언제 꺼졌는지"* 가 분쟁 자료다.
    ⚠️ `reason_ref` 는 원문이 아니라 **정제 참조**다(PLAN_50) — 사유에 사람 이름이 온다.
    """
    _guard(actor_id, actor_role, at)
    confirmations.record(
        tenant_id=tenant_id,
        store_id=store_id,
        ref=ref,
        event=WITHDRAW,
        actor_id=actor_id,
        actor_role=actor_role,
        at=at,
        reason_ref=reason_ref,
    )


def decline_standard(
    *,
    tenant_id: str,
    store_id: str | None,
    ref: WorkItemRef,
    actor_id: str,
    actor_role: str,
    at: datetime,
    confirmations: StandardConfirmationPort,
) -> None:
    """이번엔 확인하지 않는다 — *"우리 매장과 안 맞는다"*.

    🔴 **철회가 아니다.** 성숙도는 그대로다. 바뀌는 것은 *"언제 다시 묻는가"* 뿐이고,
    읽는 쪽은 이 사건을 세지 않는다(`grounding_repository._SQL_LATEST_EVENT`).

    🔒 권한은 확인과 같다 — 느슨하면 직원이 점주에게 갈 카드를 대신 넘긴다.
    """
    _guard(actor_id, actor_role, at)
    confirmations.record(
        tenant_id=tenant_id,
        store_id=store_id,
        ref=ref,
        event=DECLINE,
        actor_id=actor_id,
        actor_role=actor_role,
        at=at,
    )
