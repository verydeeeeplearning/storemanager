"""등록부를 **채우는 쪽** — 매장이 서면 기본 자동화가 선다 (PLAN_60 P2.4 · 진단 A3).

## 🔴 큐를 채우는 코드가 없었다

P2.7 이 스케줄러를 만들면서 `automation_registry.cron_expr` 를 **읽는 쪽**이 처음 생겼다.
그런데 그 표에 행을 넣는 production 경로는 `POST /v1/automations` 하나이고, 웹 BFF 에
그것을 부르는 라우트가 **0건**이다. 그리고 `proactive_service_principals` 에 행을 넣는
production 경로는 **아예 없었다**(시연 시드뿐). 그래서:

> 스케줄러·워커·run 팩토리·`/tick` 이 전부 서 있는데 **에이전트가 한 번도 돌지 않았다.**

⚠️ 그 부재의 증상은 오류가 아니라 *"발화 0건"* 이라, **한가한 분과 구별되지 않는다.**

## 🔒 권한이 둘로 갈린다 — 그래서 커넥션도 둘이다

| 표 | 권한 | 이유 |
|---|---|---|
| `proactive_service_principals` | **service role** | `app` 에는 SELECT 만 있다(0069) |
| `automation_registry` | `app` + RLS scope | 테넌트 격리가 걸린 정상 쓰기 표 |

🔴 그 비대칭은 실수가 아니라 **설계**다. 앱 역할이 서비스 주체를 만들 수 있으면, 앱을
뚫은 사람이 *"사람이 아닌 주체"* 를 스스로 발급해 승인 직무분리를 우회할 수 있다.
그래서 여기서 `app` 커넥션으로 주체를 만들지 **않는다** — 만들려 해도 권한이 없다.

## 🔒 주체 id 는 **되읽는다**, 계산한 값을 믿지 않는다

`ON CONFLICT (tenant_id) DO NOTHING` 이므로 이미 다른 id 로 주체가 있으면 내 값은 조용히
버려진다. 그 상태에서 계산값을 `identity_snapshot.actor_id` 에 실으면 **실재하지 않는
주체를 가리키는 등록부 행**이 된다. 시연 테넌트가 정확히 그 경우다(시드가 자기 uuid5 로
이미 만들어 뒀다).

## ⚠️ 매 sweep 마다 다시 돈다 — 그래서 **수렴적**이어야 한다

id 가 `default_automation_id` 로 고정돼 있고 전부 `ON CONFLICT DO NOTHING` 이다. 매분
도는 Job 이 등록부를 자라게 하면 같은 일을 하는 run 이 분마다 하나씩 생긴다.

🔒 **비활성화한 것을 되살리지 않는다.** 점주가 자동화를 끄면 `enabled=false` 가 되는데,
`DO UPDATE SET enabled=true` 였다면 다음 분에 **저절로 켜진다** — 사용자의 선택을 Job 이
매분 되돌리는 것이고, 그 사실은 어디에도 안 보인다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.bootstrap_standards import bootstrap_standards
from src.domain.interfaces.ports import (
    IndustryDefaultsPort,
    TriggerKind,
    WorkPlanWriterPort,
)
from src.domain.services.default_automations import (
    DEFAULT_AUTOMATIONS,
    DefaultAutomation,
    default_automation_id,
    validate_default_automations,
)
from src.infrastructure.runtime.automation_snapshots import frozen_automation_snapshots

_log = logging.getLogger(__name__)

__all__ = ["AutomationProvisioner", "ProvisioningReport", "service_principal_id"]

_ACTIVE_STORE_STATE = "STORE_ACTIVE"
_PROVISIONED_BY = "provisioner:default-automations"


def service_principal_id(tenant_id: str) -> str:
    """이 테넌트의 서비스 주체 id (결정론).

    🔒 **사람 id 와 겹치면 안 된다.** `app.lock_proactive_service_principal` 이
    `human_membership is False` 를 요구하므로, 겹치는 순간 자율 run 이 통째로
    `PermissionDenied` 가 된다. uuid5 는 Supabase 사용자 id 공간과 겹치지 않는다.
    """

    return str(uuid5(NAMESPACE_URL, f"store-os:service-principal:{tenant_id}"))


@dataclass(frozen=True)
class ProvisioningReport:
    """한 번의 순회 결과.

    🔒 **새로 만든 수와 이미 있던 수를 가르지 않는다** — 대신 *새로 만든 것*만 센다.
    정상 상태에서 이 값은 0 이고, 0 이 아니면 *"방금 매장이 하나 섰다"* 는 뜻이다.
    """

    tenants: int
    principals: int
    automations: int
    #: 이번 순회에 심은 **기준 항목** 수 (PLAN_61 P6.9).
    standards: int
    #: 🔴 업종을 모르는 활성 매장 수. **0 이 아닌 것이 정상**이다 — 등록 폼이 업종을
    #: 받지 않으므로(`onboarding.create_store` 실측) 제품으로 만든 매장은 전부 여기 센다.
    #: 이 숫자를 안 내면 *"기준 0건"* 과 *"심을 대상이 없었다"* 가 같은 로그가 된다
    #: ([[zero-firings-looks-like-idle]]).
    stores_without_industry: int
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "tenants": self.tenants,
            "principals": self.principals,
            "automations": self.automations,
            "standards": self.standards,
            "stores_without_industry": self.stores_without_industry,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class AutomationProvisioner:
    """활성 매장마다 기본 자동화가 서 있도록 **수렴**시킨다."""

    tenant_ids: Callable[[], Sequence[str]]
    app_factory: Callable[[], Any]
    """테넌트 스코프 커넥션 — `automation_registry` 를 쓴다."""
    admin_factory: Callable[[], Any]
    """service-role 커넥션 — `proactive_service_principals` 를 쓴다."""
    scope_for: Callable[[str], Any]
    credential_version: str
    catalog: IndustryDefaultsPort
    """업종 기본값 카탈로그 (PLAN_61 P6.9)."""
    standards_writer: WorkPlanWriterPort
    """선언·근거를 심는 쪽. 🔒 **service-role 커넥션이다** — 부트스트랩에는 행위자가 없다."""
    defaults: tuple[DefaultAutomation, ...] = DEFAULT_AUTOMATIONS

    def provision_once(self) -> dict[str, object]:
        validate_default_automations(self.defaults)
        tenants = list(self.tenant_ids())
        principals = 0
        automations = 0
        standards = 0
        blind = 0
        errors: list[str] = []
        for tenant_id in tenants:
            try:
                made_principal, principal_id = self._ensure_principal(tenant_id)
                principals += made_principal
                automations += self._ensure_automations(tenant_id, principal_id)
                planted, unknown = self._ensure_standards(tenant_id)
                standards += planted
                blind += unknown
            except Exception as exc:  # noqa: BLE001 — 테넌트 격리(부분 실패가 순회를 막지 않게)
                _log.warning(
                    "자동화 프로비저닝 테넌트 격리 실패(건너뜀) %s — %s",
                    tenant_id,
                    type(exc).__name__,
                )
                errors.append(tenant_id)
        return ProvisioningReport(
            tenants=len(tenants),
            principals=principals,
            automations=automations,
            standards=standards,
            stores_without_industry=blind,
            errors=tuple(errors),
        ).as_dict()

    def _ensure_principal(self, tenant_id: str) -> tuple[int, str]:
        """서비스 주체 하나를 보장하고 **실제로 있는** id 를 돌려준다."""

        with self.admin_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "INSERT INTO proactive_service_principals"
                "(tenant_id, principal_id, credential_version, revocation_epoch, active,"
                " change_reason_ref) VALUES (%s,%s,%s,0,true,%s) "
                "ON CONFLICT (tenant_id) DO NOTHING",
                (
                    tenant_id,
                    service_principal_id(tenant_id),
                    self.credential_version,
                    _PROVISIONED_BY,
                ),
            )
            made = int(cur.rowcount or 0)
            cur.execute(
                "SELECT principal_id::text AS principal_id FROM proactive_service_principals "
                "WHERE tenant_id=%s AND active",
                (tenant_id,),
            )
            row = cur.fetchone()
        if row is None:
            # 주체가 폐기된 테넌트다. 자동화를 등록하면 run 생성에서 거부되므로 여기서 멈춘다.
            raise RuntimeError("tenant has no active platform service principal")
        return made, str(row["principal_id"])

    def _ensure_automations(self, tenant_id: str, principal_id: str) -> int:
        scope = self.scope_for(tenant_id)
        made = 0
        with self.app_factory() as conn:
            # 🔒 `apply` 를 질의 **앞**에 둔다 — 뒤에 두면 첫 질의가 스코프 없이 지나가고,
            #    RLS 가 걸러도 예외가 아니라 **조용한 0행**이라 눈치챌 수 없다.
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    # ⚠️ `stores` 에는 `created_at` 이 없다(0001·0074). 정렬은 id 로 한다 —
                    #    없는 컬럼으로 정렬하면 `UndefinedColumn` 이 테넌트 격리에 먹혀
                    #    **조용한 errors 한 줄**이 된다.
                    "SELECT id::text AS id FROM stores "
                    "WHERE tenant_id=%s AND onboarding_state=%s ORDER BY id",
                    (tenant_id, _ACTIVE_STORE_STATE),
                )
                store_ids = [str(row["id"]) for row in cur.fetchall()]
                for store_id in store_ids:
                    for default in self.defaults:
                        made += self._insert_default(
                            cur,
                            tenant_id=tenant_id,
                            store_id=store_id,
                            principal_id=principal_id,
                            default=default,
                        )
        return made

    def _ensure_standards(self, tenant_id: str) -> tuple[int, int]:
        """활성 매장마다 업종 기본값을 **수렴**시킨다 (PLAN_61 P6.9).

        반환 = (심은 항목 수, 업종을 모르는 매장 수).

        🔴 **둘째 값을 함께 돌려주는 이유.** 등록 폼은 업종을 받지 않는다
        (`onboarding.create_store` 는 이름·주소만 쓴다 — 2026-08-31 실측). 그래서 제품으로
        만든 매장은 `biz_type` 이 NULL 이고 심을 것이 없다. 그 상태에서 *"기준 0건"* 만
        내면 *"심을 대상이 없었다"* 와 구별되지 않는다([[zero-firings-looks-like-idle]]).

        ⚠️ **열거는 `app`+RLS, 쓰기는 service-role 이다.** `_ensure_principal` 과 같은
        비대칭이고 이유도 같다 — 선언 INSERT 정책은 행위자를 요구하는데 여기엔 없다.
        """
        scope = self.scope_for(tenant_id)
        with self.app_factory() as conn:
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id::text AS id, biz_type FROM stores "
                    "WHERE tenant_id=%s AND onboarding_state=%s ORDER BY id",
                    (tenant_id, _ACTIVE_STORE_STATE),
                )
                stores = [(str(row["id"]), row["biz_type"]) for row in cur.fetchall()]

        planted = 0
        unknown = 0
        for store_id, biz_type in stores:
            items = (
                bootstrap_standards(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    industry=biz_type,
                    catalog=self.catalog,
                    writer=self.standards_writer,
                )
                if biz_type
                else ()
            )
            planted += len(items)
            unknown += 0 if items else 1
        if unknown:
            _log.info(
                "업종 기본값: 활성 매장 %d 중 %d 곳은 업종을 몰라 건너뛴다 (tenant=%s)",
                len(stores),
                unknown,
                tenant_id,
            )
        return planted, unknown

    @staticmethod
    def _insert_default(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        principal_id: str,
        default: DefaultAutomation,
    ) -> int:
        automation_id = default_automation_id(tenant_id, store_id, default.capability)
        runtime, policy = frozen_automation_snapshots(
            tenant_id=tenant_id,
            # 🔒 자율 run 의 주인은 사람이 아니라 **서비스 주체**다. 여기 점주를 실으면
            #    그 run 의 승인 요청이 검토함에서 제외된다(자기 요청을 자기가 승인 불가).
            actor_id=principal_id,
            actor_role="platform_service_account",
            automation_id=automation_id,
            store_id=store_id,
            trigger_kind=TriggerKind.SCHEDULE,
        )
        cur.execute(
            "INSERT INTO automation_registry("
            "id, tenant_id, store_id, capability, trigger_kind, cron_expr, event_name, "
            "max_action_risk_tier, identity_snapshot, policy_snapshot, created_by, updated_by) "
            "VALUES (%s,%s,%s,%s,'schedule',%s,NULL,%s,%s,%s,%s,%s) "
            "ON CONFLICT (id) DO NOTHING",
            (
                automation_id,
                tenant_id,
                store_id,
                default.capability,
                default.cron_expr,
                default.max_action_risk_tier.value,
                Jsonb(asdict(runtime)),
                Jsonb(asdict(policy)),
                _PROVISIONED_BY,
                _PROVISIONED_BY,
            ),
        )
        return int(cur.rowcount or 0)
