"""제품이 **이 엔진을 부른다** — 실 `/tick` 한 바퀴 (PLAN_61 Phase 9.3).

    STORE_OS_LIVE_TESTS=1 uv run --env-file .env pytest test/e2e/test_work_engine_tick_live.py

## 🔴 `test_work_engine_live.py` 와 무엇이 다른가

그 파일은 *"엔진이 실 모델·실 체크포인터로 한 바퀴 돈다"* 까지 말한다. **제품이 그것을
부르는지**는 아무도 말하지 못했다 — 그것이 이 파일이다.

| 조각 | 저기 | 여기 |
|---|---|---|
| 엔진 조립 | 테스트가 손으로 | 🟢 `build_work_engine_supplier` (production) |
| 판정자 | 테스트가 손으로 | 🟢 `standard_check_judge` + `build_standard_judge_model` |
| 선언 | 테스트 객체 | 🟢 `PostgresStandardsWriter.plant` 로 **DB 에 심는다** |
| run | 없음 | 🟢 `PostgresAgentRunFactory.create(workflow=…)` |
| 구동 | `engine.invoke` | 🟢 `run_tick` — 큐 claim · lease · 종료 전이 |

## 🥇 판정은 **화면이 아니라 컬럼으로** 한다

브리핑 화면은 잘 저하되므로 *"기다리는 중"* 과 *"백엔드가 깨졌다"* 가 같은 그림이 된다
([[graceful-degradation-hides-a-500]]). 그래서 `graph_runs.status` ·
`termination_reason` · `graph_checkpoints` 를 직접 되읽는다.

⚠️ **`storeos`(pytest 공유 DB)를 쓰지 않는다** — 다른 세션의 `pg_migrated` 가
`DROP SCHEMA public CASCADE` 를 돌린다.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.interfaces.ports import WorkflowBinding
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.runtime.tick import run_tick

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("DEEPSEEK_API_KEY"), reason="DEEPSEEK_API_KEY가 없습니다"
    ),
]

#: 🔒 **`seed_local_dev.py` 가 심는 그 테넌트**를 쓴다. 새 테넌트를 만들면 `tenant_policies`
#: (예산·허용도구)와 `model_versions` 라우트가 없어 run 생성이 canary 할당에서 죽는다 —
#: 그 실패 문구(*"no unique known-good/candidate route"*)는 원인을 안 닮는다.
_TENANT = "11111111-1111-1111-1111-111111111111"
#: 🔒 **매 실행 새 매장**이다. `operation_templates` 는 `(tenant, store, kind, version)` 이
#: 유일해서 같은 매장에 다시 심으면 `UniqueViolation` 이고, 지우려 해도 근거 표가
#: append-only 다. 새 매장이 가장 싼 재실행 경로다([[suite-writes-block-its-own-rerun]]).
_CAPABILITY = "exe01"

_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos_dev")
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"
)


def _app() -> Any:
    return psycopg.connect(_APP_DSN)


def _admin() -> Any:
    return psycopg.connect(_ADMIN_DSN)


def _plan(template_id: str, store_id: str) -> WorkPlan:
    return WorkPlan(
        template_id=template_id,
        tenant_id=_TENANT,
        store_id=store_id,
        operation_kind="close",
        version=1,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        recurrence=Recurrence.DAILY,
        items=(
            OperationItemDefinition(
                item_id="fridge",
                label="냉장고 온도 확인",
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="critical",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1
                ),
                privacy_class="internal",
                standard_text="냉장고 온도가 5도 이하여야 한다",
                # 🔴 **`provisional=True` 가 있어야 근거가 심긴다.** `plant` 는 임시
                #    기준일 때만 `DEFAULT` 근거를 넣는다 — 없으면 `admitted.is_empty` 라
                #    판정이 **모델을 부르지 않고** 관측만 기록한다. 그 결과도
                #    `needs_confirmation` 이라 **초록이 거짓말을 한다**(실측 2026-09-01).
                provisional=True,
                # 🔒 업종 기본값 → `DEFAULT` 근거 → **M1**. 확인 전이므로 판정은 단정하지
                #    않고 확인 요청까지만 간다 — 그것이 이 run 의 기대 결과다.
                default_source="industry:cafe",
            ),
        ),
        created_by="owner-1",
    )


@pytest.fixture(scope="module")
def seeded() -> tuple[str, str]:
    """선언을 DB 에 심고 `(template_id, store_id)` 를 준다."""
    template_id = str(uuid.uuid4())
    store_id = str(uuid.uuid4())
    with _admin() as conn, conn.transaction():
        # ⚠️ PK 컬럼 이름은 `id` 다(`tenant_id`·`store_id` 가 아니다) — `seed_local_dev.py`
        #    와 같은 모양으로 심는다.
        conn.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
            "VALUES (%s,%s,%s,'STORE_ACTIVE') ON CONFLICT (id) DO NOTHING",
            (store_id, _TENANT, "청솔로 9호점(라이브)"),
        )
    PostgresStandardsWriter(_admin).plant(_plan(template_id, store_id))
    return template_id, store_id


def _binding(template_id: str, store_id: str) -> WorkflowBinding:
    return WorkflowBinding(
        pattern_id="P1",
        declaration_ref=f"template:{template_id}@1",
        subject_ref=f"store:{store_id}",
    )


def test_a_bound_run_is_driven_by_the_work_engine_through_tick(seeded: tuple[str, str]) -> None:
    """🔴 **제품 경로 한 바퀴.** 결속이 있는 run 이 `/tick` 에서 업무 엔진으로 간다.

    🥇 판정은 컬럼으로 한다 — 화면은 저하되면 정상처럼 보인다.
    """
    from src.infrastructure.composition import (
        build_runtime_policy_provider,
        build_runtime_tool_registry,
    )
    from src.infrastructure.kernel.run_queue import PostgresRunQueue
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    template_id, store_id = seeded
    registry = build_runtime_tool_registry()
    factory = PostgresAgentRunFactory(
        _admin, policy_provider=build_runtime_policy_provider(_admin, registry=registry)
    )
    created = factory.create(
        tenant_id=_TENANT,
        store_id=store_id,
        actor_id="owner-1",
        actor_role="owner",
        session_id=str(uuid.uuid4()),
        capability=_CAPABILITY,
        idempotency_key=f"plan61-p93:{uuid.uuid4()}",
        salt_version="live",
        # ⚠️ `authority_kind="product_preparation"` 를 주면 **claim 이 안 된다** —
        #    큐가 `schedule_approval_runtime_links` 행을 요구한다(근무표 준비 전용).
        #    선언 run 은 그 종류가 아니고, 새 종류를 여기서 지어내지 않는다.
        workflow=_binding(template_id, store_id),
    )

    # 🔒 **먼저 결속이 실제로 남았는지 되읽는다.** 안 남으면 아래 run 은 도너로 가고,
    #    그 결과는 *"엔진이 안 돌았다"* 가 아니라 **"정상 완료"** 로 보인다.
    scope = GucTenantScope(_TENANT)
    state = PostgresRunStateStore(_app).load(created.run_id, scope)
    assert state.workflow is not None, "결속이 `graph_runs` 에 안 남았다 — 도너로 갈 run 이다"
    assert state.workflow.declaration_ref == f"template:{template_id}@1"

    report = run_tick(
        queue=PostgresRunQueue(_app),
        run_store=PostgresRunStateStore(_app),
        outbox=_NoOutbox(),
        driver=_driver(),
        dispatcher=lambda _ref: "dispatched",
        scope=scope,
        worker_id="plan61-p93",
        limit=5,
    )

    assert created.run_id in report.claimed, f"run 이 claim 되지 않았다: {report}"
    with _admin() as conn:
        row = conn.execute(
            "SELECT status, termination_reason FROM graph_runs WHERE run_id=%s",
            (created.run_id,),
        ).fetchone()
        events = [
            name
            for (name,) in conn.execute(
                "SELECT event_name FROM graph_checkpoints WHERE run_id=%s ORDER BY created_at",
                (created.run_id,),
            ).fetchall()
        ]
        # 🥇 **모델이 실제로 불렸는가.** 관측 이벤트로 센다.
        #
        # ⚠️ 처음엔 `model_spend_events` 를 봤는데 그 표는 **run 없는 대화 경로**만 쓴다
        #    (`PostgresRunlessSpendLedger`) — tick 은 다른 원장을 탄다. 빈 결과를 보고
        #    *"모델이 안 불렸다"* 로 오독했다(실측 2026-09-01).
        turns = [
            name
            for (name,) in conn.execute(
                "SELECT event_name FROM agent_trajectory_events "
                "WHERE run_id=%s AND event_name='model.turn'",
                (created.run_id,),
            ).fetchall()
        ]
    assert row is not None
    status, reason = row
    # 🔴 M1(업종 기본값) 근거뿐이므로 **단정하지 않는다** — 사람이 기준을 확인해야 한다.
    #    그것이 `completed` 와 **다른 값**으로 적히는 것이 Phase 9.5 의 요점이다.
    assert reason == "needs_confirmation", (
        f"확인 전 기준으로 도는 run 이 {reason!r} 로 끝났다 — "
        "'할 일이 없었다' 와 구별되지 않는 값이면 안 된다"
    )
    assert status == "completed", f"종료 상태가 예상과 다르다: {status}"
    assert events, "체크포인트가 하나도 안 남았다 — 돌긴 돌았나에 답할 수 없다"
    assert turns, (
        "판정 모델 호출이 **관측에 하나도 안 남았다.** 근거가 0건이면 판정은 모델을 부르지 "
        "않고 관측만 기록하는데 그 결과도 `needs_confirmation` 이라, 이 단언이 없으면 "
        "초록이 거짓말을 한다(실측 2026-09-01: `provisional=True` 를 빠뜨려 정확히 그렇게 "
        "통과했다). 이 단언은 **관측 배선**도 함께 지킨다 — run 스코프 래핑을 빠뜨리면 "
        "엔진의 모델 호출이 통째로 관측 밖이다"
    )


def test_an_automation_creates_the_bound_run_and_it_rides_the_engine(
    seeded: tuple[str, str],
) -> None:
    """🔴 **주기 생산자 쪽 끝.** 등록부 한 줄이 결속 run 을 만들고, 그것이 엔진까지 간다.

    위 테스트는 결속 run 을 **손으로** 만들었다. 제품에서 그것을 만드는 것은 자동화이고,
    자동화 run 은 다른 주체(`platform_service_account`)라 **정책 스냅샷이 다르다** —
    도구 집합·예산이 갈리면 엔진 조립이 여기서만 죽는다([[fakes-cannot-say-it-runs]]).

    🥇 그래서 둘 다 필요하다: 저기는 *"엔진이 도는가"*, 여기는 *"제품이 그것을 켜는가"*.
    """
    from datetime import timedelta

    from src.application.automations.create_automation_run import (
        AutomationTriggerEvent,
        create_automation_run,
    )
    from src.infrastructure.composition import (
        build_runtime_policy_provider,
        build_runtime_tool_registry,
    )
    from src.infrastructure.kernel.run_queue import PostgresRunQueue
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.automation_worker import (
        PostgresPlatformServicePrincipalResolver,
    )
    from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

    template_id, store_id = seeded
    automation_id = str(uuid.uuid4())
    with _admin() as conn, conn.transaction():
        # 🔒 **기존 행을 복제한다.** `identity_snapshot`·`policy_snapshot` 을 손으로 지으면
        #    이 테스트가 검증하는 대상(제품이 얼린 정책)이 아니라 내가 지은 것을 검증한다.
        source = conn.execute(
            "SELECT event_name FROM automation_registry WHERE tenant_id=%s AND enabled LIMIT 1",
            (_TENANT,),
        ).fetchone()
        assert source is not None, (
            "seed_local_dev 가 심는 자동화가 없다 — `uv run python scripts/seed/seed_local_dev.py`"
        )
        (event_name,) = source
        conn.execute(
            "INSERT INTO automation_registry("
            "  id,tenant_id,store_id,capability,trigger_kind,cron_expr,event_name,"
            "  max_action_risk_tier,identity_snapshot,policy_snapshot,enabled,"
            "  created_by,updated_by,workflow_template_id,workflow_version) "
            "SELECT %s,tenant_id,%s,capability,trigger_kind,cron_expr,event_name,"
            "  max_action_risk_tier,identity_snapshot,policy_snapshot,true,"
            "  created_by,updated_by,%s,1 "
            "FROM automation_registry WHERE tenant_id=%s AND enabled LIMIT 1",
            (automation_id, store_id, template_id, _TENANT),
        )

    registry = build_runtime_tool_registry()
    created = create_automation_run(
        AutomationTriggerEvent(
            tenant_id=_TENANT,
            automation_id=automation_id,
            trigger_kind="event",
            event_id=f"plan61-producer:{uuid.uuid4()}",
            event_name=event_name,
            occurred_at=datetime.now(UTC),
            observed_at=datetime.now(UTC),
            payload_ref="normalized:plan61:producer",
            payload_hash="sha256:" + ("b" * 64),
        ),
        resolve_principal=PostgresPlatformServicePrincipalResolver(_admin),
        gateway=PostgresAgentRunFactory(
            _admin, policy_provider=build_runtime_policy_provider(_admin, registry=registry)
        ),
        salt_version="live",
        max_event_age=timedelta(minutes=5),
    )

    scope = GucTenantScope(_TENANT)
    state = PostgresRunStateStore(_app).load(created.run_id, scope)
    assert state.workflow is not None, (
        "자동화가 만든 run 에 결속이 없다 — 등록부의 두 칸을 읽지 않았다는 뜻이고, "
        "그러면 이 run 은 도너 그래프로 가면서 **정상 완료**로 보인다"
    )
    assert state.workflow.declaration_ref == f"template:{template_id}@1"

    report = run_tick(
        queue=PostgresRunQueue(_app),
        run_store=PostgresRunStateStore(_app),
        outbox=_NoOutbox(),
        driver=_driver(),
        dispatcher=lambda _ref: "dispatched",
        scope=scope,
        worker_id="plan61-producer",
        limit=5,
    )

    assert created.run_id in report.claimed, (
        f"자동화 run 이 claim 되지 않았다 — 만들어지기만 하고 영원히 안 돈다: {report}"
    )
    with _admin() as conn:
        row = conn.execute(
            "SELECT status, termination_reason FROM graph_runs WHERE run_id=%s",
            (created.run_id,),
        ).fetchone()
        turns = conn.execute(
            "SELECT count(*) FROM agent_trajectory_events "
            "WHERE run_id=%s AND event_name='model.turn'",
            (created.run_id,),
        ).fetchone()
    assert row is not None
    status, reason = row
    assert reason == "needs_confirmation", f"자동화 run 이 {reason!r} 로 끝났다"
    assert status == "completed", f"종료 상태가 예상과 다르다: {status}"
    assert turns and turns[0] > 0, (
        "판정 모델이 한 번도 안 불렸다 — 근거 0건이어도 종료 사유는 같으므로 "
        "이 단언이 없으면 초록이 거짓말을 한다"
    )


class _NoOutbox:
    """🔒 라이브 스모크가 **실 side-effect 를 내지 않는다.** 적재도 발송도 없다."""

    def dispatch(self, _scope: Any, _dispatcher: Any, *, include_failed: bool = False) -> int:
        del include_failed
        return 0


def _driver() -> Any:
    """production 조립 그대로. 🔒 여기서 손으로 엔진을 만들면 이 테스트의 요점이 사라진다."""
    from src.infrastructure.composition import (
        _build_default_agent_driver,
        build_active_runtime_tracer,
    )

    driver = _build_default_agent_driver(
        _app,
        # 🔒 관측도 production 조립이다 — 대역을 끼우면 *"실 tenant run 이 관측 밖으로
        #    나가는가"* 를 이 테스트가 못 본다.
        tracer=build_active_runtime_tracer(_app),
    )
    assert driver is not None, (
        "production driver 가 조립되지 않았다 — DSN·모델 게이트웨이를 확인하라. "
        "여기서 대역으로 대체하면 이 테스트는 아무것도 증명하지 않는다"
    )
    return driver
