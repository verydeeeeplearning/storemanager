"""확인 카드의 재료를 모은다 (PLAN_61 Phase 6.4).

🔒 **고르는 것은 여기서 하지 않는다.** 이 어댑터는 *"물어볼 만한 항목 전부"* 를 주고,
어느 한 장을 낼지는 도메인(`confirmation_cards.next_card`)이 정한다. 정렬과 쿨다운을
SQL 에 넣으면 *"왜 이 카드가 먼저 나왔나"* 를 테스트로 물을 수 없고, 화면이 늘 때마다
규칙이 갈라진다.

## 🔴 네 조각을 한 항목에 모은다

    선언 항목      label · severity · default_source   (operation_template_items)
    관측           가장 최근 `observed` 근거            (work_item_groundings)
    확인 상태      최근 confirm/withdraw               (standard_confirmations)
    거절 시각      최근 decline                        (standard_confirmations)
    누락 횟수      최근 창에서 `missing` 인 회차 수      (operation_session_items)

⚠️ **확인과 거절을 같은 표에서 따로 뽑는다.** 하나로 접으면 카드를 한 번 넘긴 것이
*"확인 취소"* 로 읽힌다 — 거절은 철회가 아니다(`0104`).

## ⚠️ 질의가 **스스로** `tenant_id`·`store_id` 를 건다

역할이 둘이기 때문이다 — 제품 표면은 `app`(RLS 적용), 배치·워커는 service-role(RLS 우회).
service-role 로 열리면 술어가 유일한 격리이고, `app` 으로 열리면 술어는 중복이지만 **해가
없다**. 반대로 술어를 빼면 service-role 경로에서 조용히 전 테넌트를 읽는다.

🔴 **`app` 으로 열 때는 호출자가 GUC 를 걸어 준 연결을 줘야 한다.** `GucTenantScope` 는
트랜잭션 로컬이라, 범위를 다른 연결에 걸어 두고 여기서 새 연결을 열면 RLS 가 fail-closed
로 **0행**을 주고 화면에는 *"확인할 기준이 없습니다"* 로 보인다 — 정상 상태와 같은
문장이다. `StandardCardService._scoped` 가 그 계약을 지키고
`test/integration/test_standards_api_pg.py` 가 그것을 잰다.

그리고 **브랜드 선언은 제외**한다 — 매장의 확인이 브랜드 층위에 붙으면 다른 매장이
그것을 상속한다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.services.confirmation_cards import CardCandidate

ConnFactory = Callable[[], Connection]

#: 누락 횟수를 세는 창. 🔒 *"자주 걸리는 항목"* 은 최근의 이야기여야 한다 — 창이 없으면
#: 한 해 전에 자주 걸렸던 항목이 영원히 맨 앞에 선다.
MISS_WINDOW_DAYS = 60

_SQL = """
WITH current_plan AS (
    SELECT DISTINCT ON (operation_kind) template_id, version, operation_kind
    FROM operation_templates
    WHERE tenant_id = %(tenant)s
      AND store_id = %(store)s          -- 🔴 브랜드 선언(NULL)은 제외한다
      AND effective_from <= %(now)s
    ORDER BY operation_kind, version DESC
),
item AS (
    SELECT plan.template_id, plan.version, plan.operation_kind,
           it.item_id, it.label, it.severity_on_miss, it.default_source
    FROM current_plan plan
    JOIN operation_template_items it
      ON it.tenant_id = %(tenant)s
     AND it.template_id = plan.template_id
     AND it.template_version = plan.version
),
observed AS (
    SELECT DISTINCT ON (item_id)
           item_id, observed_lo, observed_hi, observed_n, observed_window_days, observed_metric
    FROM work_item_groundings
    WHERE tenant_id = %(tenant)s AND kind = 'observed'
    ORDER BY item_id, created_at DESC, grounding_id DESC
),
decided AS (
    SELECT DISTINCT ON (item_id) item_id, event
    FROM standard_confirmations
    WHERE tenant_id = %(tenant)s AND event IN ('confirm','withdraw')
    ORDER BY item_id, decided_at DESC, created_at DESC
),
declined AS (
    SELECT DISTINCT ON (item_id) item_id, decided_at
    FROM standard_confirmations
    WHERE tenant_id = %(tenant)s AND event = 'decline'
    ORDER BY item_id, decided_at DESC, created_at DESC
),
misses AS (
    SELECT si.item_id, count(*) AS n
    FROM operation_session_items si
    JOIN operation_sessions op
      ON op.tenant_id = si.tenant_id
     AND op.store_id = si.store_id
     AND op.session_id = si.session_id
    WHERE si.tenant_id = %(tenant)s
      AND si.store_id = %(store)s
      AND si.status = 'missing'
      AND op.due_at > %(since)s
      AND op.due_at <= %(now)s
    GROUP BY si.item_id
)
SELECT item.template_id::text AS template_id,
       item.version           AS template_version,
       item.item_id, item.label, item.severity_on_miss, item.default_source,
       observed.observed_lo, observed.observed_hi, observed.observed_n,
       observed.observed_window_days, observed.observed_metric,
       decided.event          AS decided_event,
       declined.decided_at    AS declined_at,
       coalesce(misses.n, 0)  AS miss_count
FROM item
LEFT JOIN observed  ON observed.item_id = item.item_id
LEFT JOIN decided   ON decided.item_id = item.item_id
LEFT JOIN declined  ON declined.item_id = item.item_id
LEFT JOIN misses    ON misses.item_id = item.item_id
ORDER BY item.item_id
"""


class PostgresConfirmationCandidates:
    """`ConfirmationCandidatesPort` 구현."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def pending(self, *, tenant_id: str, store_id: str, now: datetime) -> tuple[CardCandidate, ...]:
        params = {
            "tenant": tenant_id,
            "store": store_id,
            "now": now,
            "since": now - timedelta(days=MISS_WINDOW_DAYS),
        }
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL, params)
            rows = cur.fetchall()
        # 🔒 보여 줄 것이 없는 항목은 **후보가 아니다** — 도메인 생성자가 거부하므로
        #    여기서 먼저 걸러야 한다. 그것이 곧 *"빈 폼을 만들지 않는다"* 다.
        return tuple(
            _candidate(row)
            for row in rows
            if row["default_source"] or row["observed_lo"] is not None
        )


def _candidate(row: dict[str, Any]) -> CardCandidate:
    return CardCandidate(
        template_id=str(row["template_id"]),
        template_version=int(row["template_version"]),
        item_id=str(row["item_id"]),
        label=str(row["label"]),
        severity_on_miss=str(row["severity_on_miss"]),
        miss_count=int(row["miss_count"]),
        observation=_observation(row),
        default_source=row["default_source"],
        confirmed=row["decided_event"] == "confirm",
        declined_at=row["declined_at"],
    )


def _observation(row: dict[str, Any]) -> Grounding | None:
    if row["observed_lo"] is None:
        return None
    return Grounding(
        kind=GroundingKind.OBSERVED,
        # ⚠️ `numeric` 은 `Decimal` 로 온다 — 도메인은 float 로 센다.
        observed_lo=float(row["observed_lo"]),
        observed_hi=float(row["observed_hi"]),
        observed_n=int(row["observed_n"]),
        observed_window_days=int(row["observed_window_days"]),
        observed_metric=ObservedMetric(row["observed_metric"]),
    )
