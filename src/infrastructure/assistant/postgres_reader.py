"""대화 표면 read model 어댑터 (PLAN_55 Phase 5.B · SPEC_에이전트_대화표면_v2 §8).

🔴 **계산을 새로 짜지 않는다.** 공헌이익은 `PostgresFinanceService.rate_rows` 하나가
   만든다 — 화면·또래 표준·대화가 같은 함수를 쓴다. 여기서 한 벌 더 쓰면 화면이 말하는
   숫자와 대화가 말하는 숫자가 갈라지고, 그 불일치는 점주가 둘을 나란히 볼 때만 드러난다.
   (`_priced_menus` 가 이미 같은 이유로 한 벌이다.)

🔴 **원가 행이 매장마다 둘일 수 있다.** `menu_costs` 는 테넌트 기본(`store_id IS NULL`)과
   매장 override 를 함께 담는다 — 데모 데이터에서 메뉴 7종이 각각 2행이다. 순진하게
   `JOIN ... USING (menu_id)` 하면 매출이 **두 배**로 세어지고, 그 결과는 그럴듯한 숫자다.
   해소 규칙(`DISTINCT ON` + 매장이 테넌트를 이긴다)은 `_read_inputs` 가 이미 갖고 있다.

🔒 **범위는 멤버십에서 나온다.** `resolve_scope` 가 `active_membership_store_ids` 를 쓰는
   것은 인가 판정을 두 곳에 두지 않기 위해서다.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.assistant import ObservationStatus, QueryScope
from src.domain.interfaces.ports import (
    CaseRef,
    MenuCostLine,
    ReadResult,
    StoreMarginRate,
    StoreRef,
)
from src.infrastructure.api.authz import active_membership_store_ids, is_tenant_wide
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

#: 🔒 *"미해결"* 의 정의를 새로 만들지 않는다 — 이 레포는 이미
#:    `lifecycle NOT IN ('resolved','cancelled')` 로 4곳에서 같은 판정을 한다.
_OPEN_CASE_SQL = "lifecycle NOT IN ('resolved','cancelled')"

#: 한 번의 질문이 훑는 매장 상한. 12개 데모에서는 걸리지 않지만, 프랜차이즈 본사가
#: 붙으면 질문 하나가 수백 매장을 도는 것을 막는다. ⚠️ 잘리면 조용하지 않게 만든다(아래).
_MAX_STORES_PER_QUERY = 60


class PostgresStoreQueryReader:
    """`StoreQueryReaderPort` 의 실 구현. 🔒 **쓰기 메서드가 하나도 없다.**"""

    def __init__(self, conn_factory: Any, identity: ProductIdentity) -> None:
        self._connect = conn_factory
        self._identity = identity
        self._finance = PostgresFinanceService(conn_factory)

    # ── 범위 ─────────────────────────────────────────────────────────────────

    def resolve_scope(self) -> QueryScope:
        """이 호출자가 볼 수 있는 매장. 🔒 인가 판정은 여기 하나뿐이다."""
        identity = self._identity
        with self._session() as cur:
            if is_tenant_wide(identity):
                cur.execute(
                    "SELECT id::text AS id FROM stores WHERE tenant_id=%s ORDER BY id",
                    (identity.tenant_id,),
                )
                store_ids = tuple(str(row["id"]) for row in cur.fetchall())
            else:
                store_ids = active_membership_store_ids(cur, identity)
        return QueryScope(tenant_id=identity.tenant_id, store_ids=store_ids)

    # ── 조회 4종 ─────────────────────────────────────────────────────────────

    def list_stores(self, scope: QueryScope) -> ReadResult[StoreRef]:
        if not scope.store_ids:
            return ReadResult(ObservationStatus.ABSENT, ())
        with self._session() as cur:
            cur.execute(
                "SELECT id::text AS id, name, region FROM stores "
                "WHERE tenant_id=%s AND id = ANY(%s::uuid[]) ORDER BY name, id",
                (scope.tenant_id, list(scope.store_ids)),
            )
            rows = tuple(
                StoreRef(
                    store_id=str(row["id"]),
                    name=str(row["name"] or "이름 없는 매장"),
                    region=row["region"],
                )
                for row in cur.fetchall()
            )
        return ReadResult(_status(rows), rows)

    def margin_rates(
        self, scope: QueryScope, store_ids: tuple[str, ...], business_date: date
    ) -> ReadResult[StoreMarginRate]:
        targets = scope.narrow(store_ids)[:_MAX_STORES_PER_QUERY]
        if not targets:
            return ReadResult(ObservationStatus.ABSENT, ())
        with self._session() as cur:
            names = self._names(cur, scope, targets)
            computed = self._finance.rate_rows(
                cur, self._identity, store_ids=targets, business_date=business_date
            )
        # 🔒 이름은 여기서 붙인다 — `rate_rows` 는 또래 표준도 쓰는데 거기선 이름이
        #    필요 없고, 매장마다 이름을 다시 조회하면 12곳에 12쿼리가 그냥 붙는다.
        rows = tuple(
            StoreMarginRate(
                store_id=row.store_id,
                name=names.get(row.store_id, "이름 없는 매장"),
                revenue_krw=row.revenue_krw,
                direct_cost_krw=row.direct_cost_krw,
                margin_rate=row.margin_rate,
            )
            for row in computed
        )
        return ReadResult(_status(rows), rows)

    def menu_costs(
        self, scope: QueryScope, store_id: str, business_date: date
    ) -> ReadResult[MenuCostLine]:
        if not scope.permits(store_id):
            # 여기 도달하면 유스케이스가 이미 거절했어야 한다 — 2겹째다.
            return ReadResult(ObservationStatus.ABSENT, ())
        with self._session() as cur:
            # 🔴 `_read_inputs` 가 원가 중복(테넌트 기본 vs 매장 override)을 해소한다.
            cost_rows, sales_rows = self._finance._read_inputs(  # noqa: SLF001
                cur, self._identity, store_id, business_date
            )
        units_by_menu, _, _, _, _ = self._finance._normalize_sales(sales_rows)  # noqa: SLF001
        costs_by_menu, _ = self._finance._normalize_costs(cost_rows)  # noqa: SLF001
        rows = tuple(
            MenuCostLine(
                menu_id=menu_id,
                name=str(cost.get("name") or menu_id),
                unit_cost_krw=int(cost["unit_cost_krw"]),
                sell_price_krw=int(cost["sell_price_krw"]),
                units_sold=units_by_menu.get(menu_id, 0),
            )
            for menu_id, cost in sorted(costs_by_menu.items())
        )
        return ReadResult(_status(rows), rows)

    def open_cases(self, scope: QueryScope, store_ids: tuple[str, ...]) -> ReadResult[CaseRef]:
        targets = scope.narrow(store_ids)[:_MAX_STORES_PER_QUERY]
        if not targets:
            return ReadResult(ObservationStatus.ABSENT, ())
        with self._session() as cur:
            cur.execute(
                "SELECT case_id::text AS case_id, store_id::text AS store_id, title, "
                f"severity, lifecycle FROM manager_cases WHERE tenant_id=%s AND {_OPEN_CASE_SQL} "
                "AND (store_id IS NULL OR store_id = ANY(%s::uuid[])) "
                # 🔒 급한 것이 위로. 정렬이 없으면 '지금 볼 일 3건' 의 첫 줄이 임의가 된다.
                "ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 "
                "WHEN 'attention' THEN 2 ELSE 3 END, opened_at DESC LIMIT 20",
                (scope.tenant_id, list(targets)),
            )
            rows = tuple(
                CaseRef(
                    case_id=str(row["case_id"]),
                    store_id=row["store_id"],
                    title=str(row["title"]),
                    severity=str(row["severity"]),
                    lifecycle=str(row["lifecycle"]),
                )
                for row in cur.fetchall()
            )
        return ReadResult(_status(rows), rows)

    # ── 연결 ─────────────────────────────────────────────────────────────────

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """RLS GUC 가 걸린 dict 커서.

        🔴 **`contextmanager` 로 짠다.** 처음에 `__enter__`/`__exit__` 를 손으로 부르는
           클래스로 만들었더니 psycopg 가 `OutOfOrderTransactionNesting` 을 냈고, 그
           예외가 **안쪽의 진짜 오류를 통째로 가렸다**(2026-08-25 실측). 중첩 순서는
           라이브러리가 알고 있다.

        ⚠️ 매 조회가 자기 트랜잭션을 연다 — 대화 한 턴은 읽기 전용이라 일관 스냅샷이
           필요 없다.
        """
        with self._connect() as conn, conn.transaction():
            GucTenantScope(self._identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                yield cur

    @staticmethod
    def _names(cur: Any, scope: QueryScope, store_ids: tuple[str, ...]) -> dict[str, str]:
        cur.execute(
            "SELECT id::text AS id, name FROM stores WHERE tenant_id=%s AND id = ANY(%s::uuid[])",
            (scope.tenant_id, list(store_ids)),
        )
        return {str(row["id"]): str(row["name"] or "이름 없는 매장") for row in cur.fetchall()}


def _status(rows: tuple[Any, ...]) -> ObservationStatus:
    """🔒 **UNKNOWN 을 여기서 만들지 않는다.**

    조회 4종은 전부 전수 확인이 가능하다(DB · 스키마 확정 · `QueryMode.EXHAUSTIVE`).
    그래서 빈 결과는 *"확인 못 했다"* 가 아니라 *"없다"* 이고, 그렇게 말하는 것이 참이다.

    ⚠️ BEST_EFFORT 조회(문서 검색·외부 공고)를 이 포트에 붙이는 날 이 함수가 갈라져야
       한다 — `test_assistant_reader_status.py` 가 지금 상태를 고정하고 있으니, 그 테스트가
       빨개지는 것이 신호다. 여기를 조용히 넓히면 *"없습니다"* 가 거짓말이 된다.
    """
    return ObservationStatus.FOUND if rows else ObservationStatus.ABSENT
