"""등록부가 선언을 가리키면 **결속을 실은 run** 이 만들어진다 (PLAN_61 Phase 4.6 완결).

## 🔴 4.6 은 칸만 만들고 끝나 있었다

마이그레이션 `0100` 이 `automation_registry` 에 `workflow_template_id`·`workflow_version`
을 더하며 이렇게 적었다 — *"등록부가 capability 대신 워크플로 인스턴스를 가리킬 수 있다."*
그런데 그 두 칸을 **읽는 production 코드가 0건**이었다(실측). 즉 선언을 가리키도록 등록해도
run 은 여전히 도너 그래프로 갔고, 화면상 그것은 정상 실행과 구별되지 않는다
([[readers-without-a-writer]] · [[zero-firings-looks-like-idle]]).

## ⚠️ `trigger_kind` 가 **두 개**다 — 서로 다른 것을 말한다

    automation_registry.trigger_kind   'schedule' | 'event'      ← 무엇이 자동화를 깨우나
    operation_templates.trigger_kind   'schedule' | 'deadline' … ← 선언이 어떤 패턴인가

둘을 겹쳐 읽으면 이벤트 자동화가 전부 P1 이 된다. 아래 P2 케이스가 그 혼동을 고정한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.application.automations.create_automation_run import (
    AutomationTriggerEvent,
    PlatformServicePrincipal,
    create_automation_run,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue
from src.infrastructure.api.automation import PostgresAutomationService
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

pytestmark = pytest.mark.integration

_OWNER = "bound-automation-owner"
_PRINCIPAL = "88888888-8888-8888-8888-888888888888"
_NOW = datetime(2026, 9, 1, 12, tzinfo=UTC)


def _bundle() -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": "sha256:" + ("2" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


class _Bed:
    """이 파일이 쓰는 어휘. 🔒 SQL 을 테스트마다 반복하면 절반만 고쳐진다."""

    def __init__(
        self,
        tenant_id: str,
        store_id: str,
        service: Any,
        factory: Any,
        principal: PlatformServicePrincipal,
        pg: Any,
        app_conn_factory: Any,
    ) -> None:
        self.tenant_id = tenant_id
        self.store_id = store_id
        self.service = service
        self.factory = factory
        self.principal = principal
        self.pg = pg
        self.app_conn_factory = app_conn_factory

    def declare(
        self,
        *,
        trigger_kind: str = "schedule",
        anchor: str = "forward",
        depends_on: list[str] | None = None,
        operation_kind: str = "open",
    ) -> tuple[str, int]:
        """선언 한 벌을 심는다. 반환 = `(template_id, version)`.

        ⚠️ 한 매장에 둘을 심으려면 `operation_kind` 를 갈라야 한다 —
        `operation_templates_store_kind_version_uq` 가 `(tenant, store, kind, version)` 이다.
        """
        template_id, version = str(uuid4()), 1
        self.pg.execute(
            "INSERT INTO operation_templates(tenant_id,store_id,template_id,version,"
            "operation_kind,effective_from,timezone,calendar_rule,content_sha256,created_by,"
            "trigger_kind,anchor) "
            "VALUES (%s,%s,%s,%s,%s,%s,'Asia/Seoul','none',%s,%s,%s,%s)",
            (
                self.tenant_id,
                self.store_id,
                template_id,
                version,
                operation_kind,
                _NOW,
                "3" * 64,  # ⚠️ 이 칸은 `sha256:` 접두사를 **안 받는다**(CHECK 는 순수 hex 64)
                _OWNER,
                trigger_kind,
                anchor,
            ),
        )
        self.pg.execute(
            "INSERT INTO operation_template_items(tenant_id,store_id,template_id,"
            "template_version,item_id,label,required_role,due_offset_minutes,severity_on_miss,"
            "allowed_evidence_kinds,minimum_evidence_count,privacy_class,depends_on) "
            "VALUES (%s,%s,%s,%s,'item-1','냉장고 온도','staff',0,'warning',%s,1,'internal',%s)",
            (
                self.tenant_id,
                self.store_id,
                template_id,
                version,
                ["photo"],
                depends_on or [],
            ),
        )
        return template_id, version

    def automate(
        self, *, template: tuple[str, int] | None = None, store_scoped: bool = True
    ) -> str:
        automation = self.service.create(
            ProductIdentity(self.tenant_id, _OWNER, "owner", self.store_id),
            capability="mon03",
            trigger_kind="event",
            cron_expr=None,
            event_name="grant.deadline_near",
            max_action_risk_tier="R3",
            store_id=self.store_id,
        )
        automation_id = str(automation["id"])
        if template is not None:
            self.pg.execute(
                "UPDATE automation_registry SET workflow_template_id=%s,workflow_version=%s "
                "WHERE tenant_id=%s AND id=%s",
                (template[0], template[1], self.tenant_id, automation_id),
            )
        if not store_scoped:
            self.pg.execute(
                "UPDATE automation_registry SET store_id=NULL WHERE tenant_id=%s AND id=%s",
                (self.tenant_id, automation_id),
            )
        return automation_id

    def fire(
        self,
        automation_id: str,
        *,
        allow_tenant_wide: bool = False,
        event_id: str | None = None,
    ) -> Any:
        # 🔒 같은 `event_id` 로 다시 부르면 **같은 run** 이다(멱등 키가 그것으로 만들어진다).
        event = AutomationTriggerEvent(
            tenant_id=self.tenant_id,
            automation_id=automation_id,
            trigger_kind="event",
            event_id=event_id or f"evt:{uuid4()}",
            event_name="grant.deadline_near",
            occurred_at=_NOW - timedelta(minutes=1),
            observed_at=_NOW,
            payload_ref="normalized:grant:1",
            payload_hash="sha256:" + ("a" * 64),
        )
        return create_automation_run(
            event,
            resolve_principal=lambda _tenant: self.principal,
            gateway=self.factory,
            salt_version="routing-v1",
            max_event_age=timedelta(minutes=5),
            allow_tenant_wide=allow_tenant_wide,
        )

    def binding_of(self, run_id: str) -> dict[str, Any]:
        row = self.pg.execute(
            "SELECT workflow_pattern_id,workflow_declaration_ref,workflow_subject_ref,"
            "workflow_standard_refs FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
            (self.tenant_id, run_id),
        ).fetchone()
        assert row is not None, "run 이 만들어지지 않았다"
        return dict(row)


@pytest.fixture
def bed(seed_tenants: Any, pg_admin: Any, app_conn_factory: Any) -> _Bed:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
        (tenant_id, _OWNER, store_id),
    )
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["deepseek-chat"]', '["draft_grant_match"]'),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,'mon03','known-v1',"
        "'known_good',100,%s,'deepseek-chat')",
        (tenant_id, Jsonb(_bundle())),
    )
    pg_admin.execute(
        "INSERT INTO proactive_service_principals("
        "tenant_id,principal_id,credential_version,revocation_epoch,active,change_reason_ref) "
        "VALUES (%s,%s,'scheduler-2026-09',4,true,'audit://bootstrap/plan61-p4')",
        (tenant_id, _PRINCIPAL),
    )
    return _Bed(
        tenant_id,
        store_id,
        PostgresAutomationService(app_conn_factory),
        PostgresAgentRunFactory(
            app_conn_factory,
            policy_provider=PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()),
        ),
        PlatformServicePrincipal(
            tenant_id=tenant_id,
            principal_id=_PRINCIPAL,
            credential_version="scheduler-2026-09",
            revocation_epoch=4,
            active=True,
        ),
        pg_admin,
        app_conn_factory,
    )


def test_a_registry_row_naming_a_declaration_makes_a_bound_run(bed: _Bed) -> None:
    """🔴 **이 파일의 이유.** 여기가 빨간 동안 업무 엔진은 제품에서 한 번도 안 돈다."""
    template = bed.declare(trigger_kind="schedule")

    created = bed.fire(bed.automate(template=template))

    binding = bed.binding_of(created.run_id)
    assert binding["workflow_pattern_id"] == "P1"
    assert binding["workflow_declaration_ref"] == f"template:{template[0]}@{template[1]}"
    assert binding["workflow_subject_ref"] == f"store:{bed.store_id}"
    # Phase 5 가 채운다 — 지금 비어 있는 것이 계약이다(`ports/workflow.py` 참조).
    assert binding["workflow_standard_refs"] in ([], None)


def test_the_pattern_comes_from_the_declaration_not_the_automation(bed: _Bed) -> None:
    """⚠️ 자동화는 `trigger_kind='event'` 인데 선언은 `deadline` 이다 → **P2** 여야 한다.

    둘을 겹쳐 읽으면 여기서 P1 이 나온다. 그 오류는 실행이 성공하므로 안 터진다.
    """
    created = bed.fire(bed.automate(template=bed.declare(trigger_kind="deadline")))

    assert bed.binding_of(created.run_id)["workflow_pattern_id"] == "P2"


def test_a_staged_declaration_is_p3(bed: _Bed) -> None:
    created = bed.fire(bed.automate(template=bed.declare(anchor="backward")))

    assert bed.binding_of(created.run_id)["workflow_pattern_id"] == "P3"


def test_an_automation_without_a_declaration_stays_unbound(bed: _Bed) -> None:
    """🥇 **대조군.** 없으면 이 변경이 *"모든 자동화를 결속시킨다"* 여도 위 셋은 초록이다.

    그리고 그것은 조용한 사고다 — 기존 `exe01`·`mon03` 자동화가 전부 업무 엔진으로
    방향을 튼다([[grep-shaped-conclusions]] 의 반대 얼굴: 넓게 잡은 변경).
    """
    created = bed.fire(bed.automate(template=None))

    binding = bed.binding_of(created.run_id)
    assert binding["workflow_pattern_id"] is None
    assert binding["workflow_declaration_ref"] is None


def test_a_tenant_wide_automation_cannot_be_bound(bed: _Bed) -> None:
    """🔒 결속은 **무엇에 대해 도는가**(`subject_ref`)를 요구한다. 매장이 없으면 그것이 없다.

    빈 문자열로 메우면 `WorkflowBinding` 생성자가 거부하는데, 그 거부는 run 생성 한복판에서
    나므로 *"자동화가 깨졌다"* 로 보인다. 여기서 먼저, 이름을 대며 막는다.
    """
    automation_id = bed.automate(template=bed.declare(), store_scoped=False)

    with pytest.raises(InvalidValue, match="store"):
        bed.fire(automation_id, allow_tenant_wide=True)


def test_repointing_the_registry_does_not_rebind_a_live_run(bed: _Bed) -> None:
    """🔒 **결속은 시작 시점에 언다** — 등록부를 다시 겨눠도 도는 run 은 안 따라간다.

    `WorkflowBinding` 이 버전까지 얼리는 이유가 이것이다: 점주가 오후에 항목을 더하면
    오전에 시작해 승인 대기 중인 run 이 **없던 항목으로 판정**된다. 사람은 자기가 보고
    승인한 것과 다른 것이 집행됐다는 사실을 알 방법이 없다.

    ⚠️ 이 파일은 결속을 **만드는** 쪽을 검증하는데, 만드는 코드가 재실행 경로에도 있으므로
    *"두 번째 발화가 덮어쓰지 않는가"* 를 함께 물어야 한다. 안 물으면 얼린다는 말이
    첫 실행에만 참인 상태가 된다.
    """
    first = bed.declare(trigger_kind="schedule")
    automation_id = bed.automate(template=first)
    event_id = "evt:replay-probe"
    created = bed.fire(automation_id, event_id=event_id)
    assert bed.binding_of(created.run_id)["workflow_pattern_id"] == "P1"

    # 같은 자동화를 **다른 선언**으로 다시 겨눈 뒤, 같은 run 을 만드는 사건을 재생한다.
    # ⚠️ 같은 매장의 두 번째 선언이라 `operation_kind` 를 갈라야 한다(위 uq).
    second = bed.declare(anchor="backward", operation_kind="close")  # P3
    bed.pg.execute(
        "UPDATE automation_registry SET workflow_template_id=%s,workflow_version=%s "
        "WHERE tenant_id=%s AND id=%s",
        (second[0], second[1], bed.tenant_id, automation_id),
    )
    replayed = bed.fire(automation_id, event_id=event_id)

    binding = bed.binding_of(replayed.run_id)
    assert replayed.run_id == created.run_id, "멱등 재생이 아니라 새 run 이 생겼다"
    assert binding["workflow_declaration_ref"] == f"template:{first[0]}@{first[1]}", (
        "도는 run 의 결속이 등록부를 따라 움직였다 — 사람이 승인한 것과 다른 선언으로 "
        "집행될 수 있다"
    )
    assert binding["workflow_pattern_id"] == "P1"

    # 🥇 **양성 대조 — 없으면 이 테스트는 공허하다.** 위 UPDATE 가 아무 행도 안 바꿨어도
    #    단언은 그대로 통과한다. 겨냥이 실제로 옮겨졌다는 것은 **새 사건**이 증명한다.
    fresh = bed.fire(automation_id, event_id="evt:after-repoint")
    assert fresh.run_id != created.run_id
    assert bed.binding_of(fresh.run_id)["workflow_pattern_id"] == "P3", (
        "재겨냥이 반영되지 않았다 — 그렇다면 위의 '얼었다' 는 얼어서가 아니라 "
        "**바뀐 것이 없어서** 참이었다"
    )


def test_the_bound_run_is_claimable_by_the_tick_queue(bed: _Bed) -> None:
    """🔴 **run 을 만드는 것과 그것이 돌아가는 것은 다른 질문이다.**

    큐의 claim 술어는 `authority_kind` 를 본다 — `product_preparation` 이면
    `schedule_approval_runtime_links` 행을 요구한다(`run_queue.py:103`). 자율 run 의
    권한 종류는 `automation` 이라 그 조건에 안 걸리는데, 그것은 **읽어서 안 것**이지
    확인한 것이 아니었다. 여기서 확인한다.

    ⚠️ 안 걸리면 증상이 원인을 안 닮는다: run 은 `graph_runs` 에 멀쩡히 있고 아무도
    집지 않아 **영원히 대기**한다 — 화면에는 *"자동 처리 중 0"* 한 문장이다
    ([[zero-firings-looks-like-idle]]).
    """
    from src.infrastructure.kernel.run_queue import PostgresRunQueue
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    created = bed.fire(bed.automate(template=bed.declare()))

    claimed = PostgresRunQueue(bed.app_conn_factory).claim_due(
        "plan61-claim-probe", GucTenantScope(bed.tenant_id), limit=10
    )

    assert created.run_id in {run.run_id for run in claimed}, (
        f"결속 run 이 claim 되지 않았다 — 만들어지기만 하고 영원히 안 돈다: {claimed}"
    )


def test_pointing_at_a_missing_declaration_is_refused(bed: _Bed) -> None:
    """⚠️ 선언이 지워졌는데 등록부가 계속 가리키면 — 엔진이 **빈 계획**으로 돌 뻔한다.

    `build_work_engine_supplier` 가 나중에 거부하지만 그때는 run 이 이미 생겨 있고, 그
    실패는 매 주기 반복된다. 만들지 않는 쪽이 싸다.
    """
    automation_id = bed.automate(template=(str(uuid4()), 1))

    with pytest.raises(InvalidValue, match="declaration"):
        bed.fire(automation_id)
