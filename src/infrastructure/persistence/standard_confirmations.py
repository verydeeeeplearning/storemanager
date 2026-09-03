"""사람의 확인·철회를 남기는 어댑터 (PLAN_61 Phase 6.11).

🔴 **`PostgresStandardsWriter` 와 다른 클래스인 것이 설계다.** 저 어댑터는 사람 없이 도는
Job 이 쥐고, `test_standards_writer_pg.py` 가 *"그 소스에 M2 이상 종류가 나오면 안 된다"*
를 센서로 잡는다. 여기에 `confirmed` 를 쓰는 코드가 있어야 그 경계가 유지된다.

## 🔒 두 쓰기가 한 트랜잭션이다

확인은 **사건**(`standard_confirmations`)과 **근거**(`work_item_groundings`) 를 함께
남긴다. 갈라 쓰면 사건은 있는데 근거가 없는 상태가 생기고, 그 항목은 화면에 *"확인됨"*
으로 보이면서 판정에는 M1 로 들어간다 — 증상이 원인과 안 닮는다.

⚠️ 철회는 **사건만** 남긴다. `work_item_groundings` 가 `REVOKE UPDATE, DELETE` 라
근거 행을 못 지우기 때문이고, 그래서 *"지금 확인 상태인가"* 는 읽는 쪽
(`PostgresGroundingRepository`)이 사건 이력으로 판단한다.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from psycopg import Connection

if TYPE_CHECKING:
    from src.domain.interfaces.ports import WorkItemRef

ConnFactory = Callable[[], Connection]

_CONFIRM = "confirm"

#: 🔒 `PostgresStandardsWriter._GROUNDING_NAMESPACE` 와 다른 값이다. 같으면 같은 항목의
#: 자동 근거와 사람 근거가 같은 씨앗에서 충돌할 수 있고, 그 증상은 *"확인했는데 근거가
#: 안 생긴다"* 로 보인다.
_CONFIRMED_NAMESPACE = uuid.UUID("6b1f0d3a-0000-4000-8000-0000000061c0")

_INSERT_EVENT = (
    "INSERT INTO standard_confirmations("
    "tenant_id, confirmation_id, store_id, template_id, template_version, item_id, "
    "event, actor_id, actor_role, decided_at, reason_ref) "
    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
)

_INSERT_CONFIRMED_GROUNDING = (
    "INSERT INTO work_item_groundings("
    "tenant_id, grounding_id, template_id, template_version, item_id, kind, "
    "confirmed_by, confirmed_at) "
    "VALUES (%s,%s,%s,%s,%s,'confirmed',%s,%s) "
    "ON CONFLICT (tenant_id, grounding_id) DO NOTHING"
)


class PostgresStandardConfirmations:
    """`StandardConfirmationPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def record(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        ref: WorkItemRef,
        event: str,
        actor_id: str,
        actor_role: str,
        at: datetime,
        reason_ref: str | None = None,
    ) -> None:
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                _INSERT_EVENT,
                (
                    tenant_id,
                    str(uuid.uuid4()),
                    store_id,
                    ref.template_id,
                    ref.template_version,
                    ref.item_id,
                    event,
                    actor_id,
                    actor_role,
                    at,
                    reason_ref,
                ),
            )
            if event == _CONFIRM:
                cur.execute(
                    _INSERT_CONFIRMED_GROUNDING,
                    self._grounding_row(tenant_id, ref, actor_id, at),
                )

    @staticmethod
    def _grounding_row(
        tenant_id: str, ref: WorkItemRef, actor_id: str, at: datetime
    ) -> tuple[Any, ...]:
        # 🥇 id 를 **값에서** 파생시킨다 — 같은 사람이 같은 순간에 두 번 눌러도 행이
        #    하나다. 시각이 씨앗에 들어 있으므로 철회 뒤 재확인은 **새 행**이 된다.
        seed = (
            f"{tenant_id}:{ref.template_id}:{ref.template_version}:{ref.item_id}"
            f":confirmed:{actor_id}:{at.isoformat()}"
        )
        return (
            tenant_id,
            str(uuid.uuid5(_CONFIRMED_NAMESPACE, seed)),
            ref.template_id,
            ref.template_version,
            ref.item_id,
            actor_id,
            at,
        )
