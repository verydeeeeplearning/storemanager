"""점검이 **언제** 이뤄졌나 — 항목별 기한 대비 분 (PLAN_61 Phase 6.10).

🔴 **제품이 실제로 쌓는 항목별 수치 계열은 이것뿐이다**(2026-08-31 실측).
`operation_item_evidence` 에는 값 컬럼이 없어 온도 같은 값 계열은 넣을 자리가 없다 —
그 공백은 `test/harness/test_numeric_readings_have_nowhere_to_land.py` 가 등재한다.

## 🔒 근거는 **현재 매장 선언**에 붙는다 — 회차의 옛 버전이 아니다

표본은 지난 회차들에서 오지만, 근거가 붙는 곳은 *지금 발효 중인* 선언이다. 회차가 들고
있던 옛 `template_version` 에 붙이면 새 버전이 나오는 순간 관측이 통째로 고아가 된다.

🔴 **브랜드 선언에는 절대 안 붙인다.** FK 는 `store_id` 를 안 보므로 붙이는 것이 *가능*
하지만, 그러면 매장 A 의 *"평소"* 가 브랜드의 것이 되어 **매장 B 가 그것을 상속한다.**
질의가 `store_id IS NOT NULL` 로 스스로 막는다.

## ⚠️ service-role 이라 RLS 가 지켜 주지 않는다

부트스트랩과 같은 이유로 행위자 없이 도는 Job 이다. 그러니 `tenant_id`·`store_id` 를
**질의가 직접** 걸러야 한다 — 빠뜨리면 조용히 남의 매장을 본다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.interfaces.ports import WorkItemRef

ConnFactory = Callable[[], Connection]

#: 🔒 `done` 만 센다. `waived`(면제)·`rejected` 는 *"언제 하는가"* 의 표본이 아니고,
#: `waived` 는 `submitted_at` 이 있으면서도 실제로 한 것이 아니다.
_DONE = "done"

_SQL = """
WITH current_plan AS (
    SELECT DISTINCT ON (operation_kind) template_id, version, operation_kind
    FROM operation_templates
    WHERE tenant_id = %(tenant)s
      AND store_id = %(store)s          -- 🔴 브랜드 선언(NULL)에는 붙이지 않는다
      AND effective_from <= %(now)s
    ORDER BY operation_kind, version DESC
)
SELECT
    plan.template_id::text AS template_id,
    plan.version           AS template_version,
    item.item_id           AS item_id,
    EXTRACT(
        EPOCH FROM (
            session_item.submitted_at
            - (op.due_at + make_interval(mins => session_item.due_offset_minutes))
        )
    ) / 60.0 AS minutes
FROM current_plan plan
JOIN operation_template_items item
  ON item.tenant_id = %(tenant)s
 AND item.template_id = plan.template_id
 AND item.template_version = plan.version
JOIN operation_sessions op
  ON op.tenant_id = %(tenant)s
 AND op.store_id = %(store)s
 AND op.operation_kind = plan.operation_kind
 AND op.due_at > %(since)s
 AND op.due_at <= %(now)s
JOIN operation_session_items session_item
  ON session_item.tenant_id = op.tenant_id
 AND session_item.store_id = op.store_id
 AND session_item.session_id = op.session_id
 AND session_item.item_id = item.item_id
WHERE session_item.submitted_at IS NOT NULL
  AND session_item.status = %(done)s
ORDER BY item.item_id, op.due_at
"""


class PostgresObservationSeries:
    """`ObservationSeriesPort` 구현 — 한 매장의 항목별 표본을 **한 번의 질의**로 모은다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def minutes_from_due(
        self, *, tenant_id: str, store_id: str, window_days: int, now: datetime
    ) -> dict[WorkItemRef, tuple[float, ...]]:
        params: dict[str, Any] = {
            "tenant": tenant_id,
            "store": store_id,
            "now": now,
            "since": now - timedelta(days=window_days),
            "done": _DONE,
        }
        out: dict[WorkItemRef, list[float]] = {}
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL, params)
            for row in cur.fetchall():
                ref = WorkItemRef(
                    template_id=str(row["template_id"]),
                    template_version=int(row["template_version"]),
                    item_id=str(row["item_id"]),
                )
                # ⚠️ `EXTRACT`/`numeric` 은 `Decimal` 로 온다. 도메인은 float 로 센다 —
                #    여기서 안 바꾸면 `Decimal` 과 `float` 이 섞여 비교가 조용히 어긋난다.
                out.setdefault(ref, []).append(float(row["minutes"]))
        return {ref: tuple(values) for ref, values in out.items()}
