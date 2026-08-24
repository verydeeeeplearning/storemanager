"""mon03 run 생성→interrupt→승인→resume 완주를 실 PG 로 잇는다 (PLAN_54 M4① · 2026-08-24).

## 🔴 왜 `executes=True` 를 test 안에서 강제하는가

실측(이 세션): `EXECUTING_CAPABILITIES == frozenset()`(`agents/instructions.py:64`)이라
mon03 은 **production 배선에서 절대 interrupt 하지 않는다** — `executor_for(ctx, scope) if
executes(ctx.capability) else None`(`composition.py:2631`)가 늘 `None`을 골라 patrol 로
떨어진다. 그 사실 자체가 `test_approval_queue_producer.py`의 센서로 고정돼 있다.

이 테스트는 그 게이트를 **의도적으로** 넘겨 "만약 이 capability가 집행을 켠다면, 그
아래 메커니즘(run 생성→interrupt→승인 행→검토함 노출→승인→resume→완주)이 실 Postgres
위에서 실제로 도는가"를 증명한다. **지금 mon03이 이렇게 동작한다는 주장이 아니다** —
그 구분을 흐리지 않으려고 이 파일 이름에 "mon03"을 남기되(도너 지시 매핑이 mon03뿐이라
그것으로 그래프를 태웠을 뿐이다), 아래 각 지점에 실제/의도적 override를 명시한다.

## 🔴 왜 test-only "다리"가 하나 더 필요한가

`ApprovalBoundExecutor.execute()`(승인 행을 만드는 유일한 지점, `executor_seam.py:96`)는
도너 `HumanInTheLoopMiddleware`가 **승인 후에만** 부른다 — 실측(이 세션, 계측된 실행):
interrupt가 뜬 시점에 executor 호출 0회. `HumanInTheLoopMiddleware(interrupt_on=...)`는
모델이 요청한 tool call을 **막아 세우고** 사람 결정 전까지 그 tool을 부르지 않는다.

그런데 재개 신호(`AgentGraphDriver.resume_for`)는 `approval_requests`를 읽는다
(`PostgresApprovalDecisionReader.decision_for_run`) — 그 행을 만드는 것이 바로
`execute()`/`stage()`인데, `execute()`는 **결정이 있어야** 불린다. 이것은 순환이다:
결정이 있어야 승인 행이 생기고, 승인 행이 있어야 결정이 난다. production 코드 어디에도
이 루프를 끊는 다리가 없다 — interrupt payload(`snapshot.interrupts[0].value
["action_requests"][0]`)는 tool 인자(action·detail)를 이미 들고 있는데(이 세션에서 실제
계측 확인: `{'name': 'execute', 'args': {...}}`), 그것을 읽어 승인 행을 만드는 production
코드가 0곳이다.

이 다리는 **테스트 파일 안에서만** 놓는다: 1차 tick이 interrupt로 멈추면, 그 그래프
체크포인트에서 `action_requests`를 직접 읽어 **같은 executor 인스턴스의 진짜
`.stage()`**(payload_hash·idempotency_key·preview 조립 — production 코드 그대로)를
부른다. "언제 다리를 놓을지"만 테스트 코드이고, "승인 행에 무엇을 적을지"는 여전히
production 코드다.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.core import Actor
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.agents.apps import build_concierge_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalDecisionReader,
    PostgresApprovalOutboxRef,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
    PostgresApprovalStatusReader,
)
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import DB_TENANT_A
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration


def test_mon03_run_walks_create_interrupt_approve_resume_to_completion_over_real_pg(
    seed_tenants, app_conn_factory, pg_admin, scope_a
) -> None:
    """실 PG 로 create→interrupt→승인 행→검토함 노출→승인→resuming→완주를 한 흐름으로 잇는다.

    각 상태 전이는 화면 문구가 아니라 `graph_runs`/`approval_requests`/`outbox` 컬럼으로
    확인한다(이 스위트 전체의 규칙). 승인은 `PostgresApprovalProcessor`(production 서비스
    클래스)로, 검토함 노출은 `PostgresProductApprovalService.list_pending`(production BFF
    서비스 클래스)으로 확인한다 — 둘 다 실제로 점주 화면이 부르는 바로 그 클래스다.
    """
    run_id = str(uuid4())
    reviewer_actor_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    policy = StaticPolicyProvider(hitl_approval_timeout_ms=60_000).snapshot_for(identity)

    # ── ① run 생성 — 실 PG (`graph_runs` INSERT, status='created').
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, scope_a, status=RunStatus.CREATED, capability="mon03"
    )
    created = pg_admin.execute(
        "SELECT status, execution_mode FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert (created["status"], created["execution_mode"]) == ("created", "live")

    resolver = RunContextResolver(run_store=PostgresRunStateStore(app_conn_factory))
    ctx = resolver.resolve(run_id, scope_a, run_version=0)

    executor = ApprovalBoundExecutor(
        ctx=ctx,
        scope=scope_a,
        stage_approval=PostgresApprovalStager(app_conn_factory),
        approval_status=PostgresApprovalStatusReader(app_conn_factory),
        outbox_ref=PostgresApprovalOutboxRef(app_conn_factory),
    )
    # 🔴 **의도적 override.** 실 production 은 model_seam.GatewayBoundModelFactory 로 실
    #    ModelGateway 를 태우지만, 이 테스트는 "interrupt→승인→resume 배선"을 재는 것이지
    #    모델의 도구 선택 판단력을 재는 것이 아니다 — 그래서 스크립트 모델로 결정론화한다
    #    (`test_tick_driver.py:test_the_donor_hitl_graph_actually_resumes_and_rejects`와
    #    같은 패턴).
    graph = build_concierge_agent(
        build_container(),
        model=ScriptedChatModel(
            responses=[
                tool_call_message(
                    "execute",
                    {
                        "store_id": "ignored",
                        "action": "공고 게시",
                        "detail": "지원금 공고를 올린다",
                    },
                ),
                final_message("done"),
            ]
        ),
        executor=executor,
        checkpointer=InMemorySaver(),
    )
    decisions = PostgresApprovalDecisionReader(app_conn_factory)
    driver = AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId("store-1")),
        initial_input=lambda _c, _s: {"messages": [{"role": "user", "content": "집행해줘"}]},
        resume_for=lambda c, s: decisions.decision_for_run(c.run_id, s),
    )

    def tick_runner():
        # 🔴 `build_tick_runtime`(운영 조립)이 아니라 `run_tick`을 직접 좁혀 부른다 —
        #    canary·golden-eval·incident·aggregate-saga 등은 이 테스트가 재는 대상이
        #    아니고, 그것들을 갖추는 것 자체가 별도의 다중일 작업이다. `/tick` 라우트가
        #    요구하는 `GraphDriver` 계약(`ClaimedRun, scope -> DriveOutcome`)은 그대로
        #    실 PG 위에서 만족시킨다.
        return run_tick(
            queue=PostgresRunQueue(app_conn_factory),
            run_store=PostgresRunStateStore(app_conn_factory),
            outbox=OutboxService(app_conn_factory),
            driver=driver,
            dispatcher=lambda _payload_ref: "ok",
            scope=scope_a,
            worker_id="test-worker",
        )

    # ── ② 1차 tick — 실 PG 에서 claim 하고, 모델이 execute 를 요청해 interrupt 로 멈춘다.
    report1 = tick_runner()
    assert run_id in report1.driven
    assert run_id not in report1.completed
    parked = pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
    assert parked["status"] == "waiting_approval"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM approval_requests WHERE run_id=%s", (run_id,)
        ).fetchone()["n"]
        == 0
    ), "다리를 놓기 전엔 승인 행이 아직 없어야 한다 — 있으면 이 테스트의 전제가 틀렸다"

    # ── ③ test-only 다리 (모듈 docstring 참조) — interrupt payload 를 읽어 **진짜**
    #    executor.stage() 를 부른다. 필드 조립은 여전히 production 코드다.
    snapshot = graph.get_state({"configurable": {"thread_id": f"{DB_TENANT_A}:{run_id}"}})
    assert snapshot.interrupts, "interrupt 가 없다 — 다리를 놓을 것이 없다"
    action_request = snapshot.interrupts[0].value["action_requests"][0]
    assert action_request["name"] == "execute"
    receipt = executor.stage(
        action=action_request["args"]["action"],
        detail=action_request["args"]["detail"],
    )
    approval_id = receipt.removeprefix("approval:")
    staged = pg_admin.execute(
        "SELECT status, run_id::text AS run_id FROM approval_requests WHERE id=%s",
        (approval_id,),
    ).fetchone()
    assert (staged["status"], staged["run_id"]) == ("pending", run_id)

    # ── ④ 검토함 노출 — production BFF 서비스 클래스로 확인한다.
    from src.application.use_cases.product_actions import ProductIdentity

    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,NULL,'owner','active')",
        (str(uuid4()), DB_TENANT_A, reviewer_actor_id),
    )
    reviewer = ProductIdentity(DB_TENANT_A, reviewer_actor_id, "owner", None)
    pending = PostgresProductApprovalService(app_conn_factory).list_pending(reviewer)
    assert f"approval:{approval_id}" in {item["id"] for item in pending}, (
        "승인 행이 생겼는데 검토함에 노출되지 않는다"
    )

    # ── ⑤ 승인 — production 서비스 클래스로. maker(agent run)와 checker(reviewer)가
    #    다른 actor 여야 한다(이 세션 앞서 확인한 maker-checker 이중 시행).
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope_a,
        approver=Actor(id=reviewer_actor_id, role="tenant", tenant_id=DB_TENANT_A),
    )
    resumed = pg_admin.execute(
        "SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert resumed["status"] == "resuming"
    outbox_row = pg_admin.execute(
        "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()
    assert outbox_row["n"] == 1, "승인·outbox insert 가 한 트랜잭션이라는 불변식이 깨졌다"

    # ── ⑥ 2차 tick — resuming 을 이어받아 그래프를 재개하고, 승인 결과를 반영해 완주한다.
    report2 = tick_runner()
    assert run_id in report2.completed
    final = pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert (final["status"], final["termination_reason"]) == ("completed", "completed")
