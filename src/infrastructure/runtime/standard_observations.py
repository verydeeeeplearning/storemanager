"""매장마다 *"평소"* 를 갱신한다 (PLAN_61 Phase 6.10).

## ⚠️ 새 진입점을 만들지 않았다

계획서가 6.9 에 적은 경고가 여기에도 그대로 걸린다 — *"새 진입점을 만들면 둘 중 하나만
도는 날이 온다."* 그래서 이 워커는 **관측 투영 Job**(`refresh_agent_observations.py`,
15분마다)에 얹힌다. 둘 다 *"관측을 정리한다"* 이고 주기도 맞는다.

## ⚠️ 0건과 *"입력이 없었다"* 를 가른다

정기 Job 의 로그는 *"0건"* 하나로 끝나기 쉽고, 그러면 *"기준이 다 자랐다"* 와
*"아무도 점검을 안 한다"* 가 같은 문장이 된다([[zero-firings-looks-like-idle]]).
그래서 보고가 셋을 나눈다 — 표본이 있었던 항목 · 새로 쓴 근거 · 하한 미달.

## 🔒 열거는 `app`+RLS, 쓰기는 service-role

`AutomationProvisioner` 와 같은 비대칭이고 이유도 같다 — 행위자 없이 도는 Job 이라
선언·근거 쓰기의 RLS 정책(`f02_has_store_role`)을 만족시킬 주체가 없다. 대신 RLS 가
지켜 주지 않으므로 **질의가 직접** `tenant_id`·`store_id` 를 걸러야 한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from psycopg.rows import dict_row

from src.application.use_cases.derive_observed_grounding import (
    DEFAULT_WINDOW_DAYS,
    derive_with_report,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports import GroundingWriterPort, ObservationSeriesPort

_log = logging.getLogger(__name__)

__all__ = ["StandardObservationReport", "StandardObservationWorker"]

_ACTIVE_STORE_STATE = "STORE_ACTIVE"


@dataclass(frozen=True)
class StandardObservationReport:
    """한 번의 순회 결과. 🔴 **넷을 갈라서 낸다** — 합치면 0의 이유가 사라진다."""

    stores: int
    items_with_samples: int
    """표본이 하나라도 있었던 항목 수. 0이면 **점검 자체가 안 돌고 있다.**"""
    groundings_written: int
    below_floor: int
    """표본은 있으나 하한에 못 미친 항목 수 — *"아직 모른다"* 이지 실패가 아니다."""
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "stores": self.stores,
            "items_with_samples": self.items_with_samples,
            "groundings_written": self.groundings_written,
            "below_floor": self.below_floor,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class StandardObservationWorker:
    """활성 매장마다 `OBSERVED` 근거를 **수렴**시킨다."""

    tenant_ids: Callable[[], Sequence[str]]
    app_factory: Callable[[], Any]
    """테넌트 스코프 커넥션 — 활성 매장을 센다."""
    series: ObservationSeriesPort
    writer: GroundingWriterPort
    scope_for: Callable[[str], Any]
    window_days: int = DEFAULT_WINDOW_DAYS
    now: Callable[[], datetime] = lambda: datetime.now(UTC)

    def run_once(self) -> dict[str, object]:
        moment = self.now()
        stores = 0
        with_samples = 0
        written = 0
        below = 0
        errors: list[str] = []
        for tenant_id in self.tenant_ids():
            try:
                for store_id in self._active_stores(tenant_id):
                    stores += 1
                    report = derive_with_report(
                        tenant_id=tenant_id,
                        store_id=store_id,
                        series=self.series,
                        writer=self.writer,
                        now=moment,
                        window_days=self.window_days,
                    )
                    with_samples += report.items_with_samples
                    written += len(report.groundings_written)
                    below += report.below_floor
            except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 순회를 막지 않게)
                _log.warning(
                    "기준 관측 테넌트 격리 실패(건너뜀) %s — %s", tenant_id, type(exc).__name__
                )
                errors.append(tenant_id)
        return StandardObservationReport(
            stores=stores,
            items_with_samples=with_samples,
            groundings_written=written,
            below_floor=below,
            errors=tuple(errors),
        ).as_dict()

    def _active_stores(self, tenant_id: str) -> list[str]:
        scope = self.scope_for(tenant_id)
        with self.app_factory() as conn:
            # 🔒 `apply` 를 질의 **앞**에 둔다 — 뒤에 두면 첫 질의가 스코프 없이 지나가고,
            #    RLS 가 걸러도 예외가 아니라 **조용한 0행**이라 눈치챌 수 없다.
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    # ⚠️ `stores` 에는 `created_at` 이 없다(0001·0074). 정렬은 id 로 한다.
                    "SELECT id::text AS id FROM stores "
                    "WHERE tenant_id=%s AND onboarding_state=%s ORDER BY id",
                    (tenant_id, _ACTIVE_STORE_STATE),
                )
                return [str(row["id"]) for row in cur.fetchall()]
