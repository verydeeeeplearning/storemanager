"""위임 사슬을 **조립 지점으로만** 한 번에 통과시킨다 (PLAN_54 C3 Phase 7).

## 왜 이 테스트인가

C3 의 여섯 Phase 는 각각 자기 조각을 초록으로 만들었다. 그런데 이 레포가 반복해 겪은 실패는
*조각이 빨간 것*이 아니라 **조각끼리 이어지지 않은 것**이었다 —

  · `PostgresApprovalStager` 는 구현돼 있었고 테스트도 있었는데 `src/` 호출자가 0건이었다.
  · `build_product_workflow_gateway()` 는 배선돼 있었는데 설정이 없어 `None` 이었다.
  · 승인 행은 문장을 담을 칸이 없어 화면이 도구 이름을 "내용" 이라 부르고 있었다.

셋 다 **각자의 단위 테스트는 통과하는 상태**에서 벌어졌다. 그래서 여기서는 손조립을 한 번도
하지 않는다. 정책·run·승인·outbox 를 전부 `composition` 의 빌더로만 만든다.

## 사슬

    위임 정책(금지 목록)
      → build_product_workflow_gateway() → graph_runs + **얼어붙은 스냅샷**
      → StaticToolPolicyGateway 가 그 스냅샷으로 금지 도구를 막는다
      → build_run_executor() → approval_requests + **읽을 수 있는 문장**
      → 다른 행위자의 승인 → outbox job
      → executor 가 그 job 을 **읽어** 영수증을 돌려준다(새로 만들지 않는다)

## production 이 이 사슬에 **들어오는** 지점 (PLAN_58 Phase 7)

오랫동안 여기에는 부재가 적혀 있었다 — *"이 사슬은 손이 executor 를 부를 때만 흐른다"*.
2026-08-26 에 `exe01` 집행이 열리며 그 문장이 거짓이 됐다. 그래서 ④ 를 손조립에서
**driver 진입**으로 바꿨다: HITL 은 도구가 실행되기 **전에** 멈추므로, 승인 행을 만드는
것은 도구가 아니라 driver 의 다리(`AgentGraphDriver.stage_for`)다.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
)
from src.infrastructure.agents.executor_seam import OUTBOX_RECEIPT_PREFIX
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.kernel.policy_hook import (
    TOOL_SPECS,
    StaticToolPolicyGateway,
)
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifact_manifest import render_manifest_from_env
from src.infrastructure.runtime.executable_digest import current_executable_digest

from test.builders import make_tool_call
from test.conftest import _APP_DSN
from test.support import interrupts

pytestmark = [pytest.mark.integration]

_CAPABILITY = "peo01"
_FEATURE = "F03"
_FORBIDDEN = "schedule_confirm"
# 🔒 양성 대조는 **R0 읽기**로 둔다. 상위 티어는 durable quota enforcer 를 요구하므로
#    그것을 안 붙이면 "막혔다" 가 정책이 아니라 조립 부족을 뜻하게 된다.
_ALLOWED = "state_query"
_REQUESTER = "44444444-4444-4444-4444-444444444444"
_APPROVER = "55555555-5555-5555-5555-555555555555"
_DEPLOY = "c3-chain"
_ACTION = "근무표 확정"
_DETAIL = "다음 주 성수점 근무표를 직원에게 확정 통보합니다."
# 검토함이 보여 주는 문장 — 점주가 읽고 누르는 그것이다.
_SENTENCE = f"{_ACTION} — {_DETAIL}"

_ARGUMENTS: dict[str, dict[str, object]] = {
    _FORBIDDEN: {"preparation_ref": "prep:c3-chain"},
    _ALLOWED: {},
}


def _bundle(digest: str) -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": digest,
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _seed(pg_admin: Any, *, tenant_id: str, store_id: str, digest: str) -> None:
    """생산자가 돌기 위한 최소 상태 — 라우트·예산·멤버십.

    ⚠️ `allowed_tools` 는 **런타임 레지스트리가 아는 이름**만 담아야 한다. 모르는 이름
       하나에 run 생성 전체가 거부된다(PLAN_54 C3 Phase 5 에서 실측).
    """

    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, json.dumps(["deepseek-chat"]), json.dumps([_FORBIDDEN, _ALLOWED])),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,%s,'chain-v1',"
        "'known_good',100,%s,'deepseek-chat')",
        (tenant_id, _CAPABILITY, Jsonb(_bundle(digest))),
    )
    for actor in (_REQUESTER, _APPROVER):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
            (tenant_id, actor, store_id),
        )


def _forbid(app_conn_factory: Any, *, tenant_id: str) -> None:
    """점주가 화면에서 "절대 금지" 로 적는 그 경로 — 도메인 팩토리 + 실 저장소."""

    repository = PostgresDelegationPolicyRepository(app_conn_factory)
    policy = create_delegation_policy_version(
        policy_id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        scope_kind=DelegationScope.FEATURE,
        store_id=None,
        feature_id=_FEATURE,
        version=1,
        goal="근무표 위임",
        thresholds={"alert_krw": 100_000},
        digest_schedule=("08:00+09:00",),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits={"recipients": 100},
        forbidden_actions=(_FORBIDDEN,),
        retention_days=30,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=None,
        created_by=_REQUESTER,
        # ⚠️ 컬럼이 NOT NULL 이다 — 위임은 **승인된 것만** 저장된다.
        approved_by=_APPROVER,
        supersedes_version=None,
    )
    repository.create_version(
        policy,
        expected_version=0,
        idempotency_key=f"c3-chain-{tenant_id}",
        request_hash=hashlib.sha256(b"c3-chain").hexdigest(),
        scope=GucTenantScope(tenant_id),
    )


def _call(tool_name: str, identity: Any):
    """run 이 얼린 신원으로 묶인 호출 — 버전 결속이 스냅샷과 어긋나면 게이트가 그것부터 막는다."""

    spec = TOOL_SPECS[tool_name]
    return make_tool_call(
        tool_name,
        category=spec.category,
        tier=spec.action_risk_tier,
        identity=identity,
        policy_version=identity.policy_version,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        # 🔒 **인자까지 유효하게 만든다.** 금지 호출이 인자 때문에 막히면 그 DENY 는
        #    위임 집행의 증거가 아니다 — 아래에서 이유 문자열을 확인하는 것도 같은 이유다.
        arguments=dict(_ARGUMENTS[tool_name]),
    )


class _Ctx:
    def __init__(self, run_id: str, store_id: str) -> None:
        self.run_id = run_id
        self.identity = _Identity(run_id, store_id)


class _Identity:
    def __init__(self, run_id: str, store_id: str) -> None:
        self.run_id = run_id
        self.actor_id = _REQUESTER
        self.actor_role = "owner"
        self.store_id = store_id


def test_the_delegation_chain_runs_end_to_end_through_the_assembled_builders(
    seed_tenants, pg_admin, app_conn_factory, monkeypatch
):
    from src.infrastructure.composition import (
        build_product_workflow_gateway,
        build_run_executor,
    )

    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    digest = current_executable_digest()
    _seed(pg_admin, tenant_id=tenant_id, store_id=store_id, digest=digest)
    _forbid(app_conn_factory, tenant_id=tenant_id)

    manifest = render_manifest_from_env(
        {
            "RUNTIME_ARTIFACTS_JSON": json.dumps(
                [
                    {
                        "artifact_ref": "chain-v1",
                        "capability": _CAPABILITY,
                        "model_name": "deepseek-chat",
                        **{k: v for k, v in _bundle(digest).items() if k != "executable_digest"},
                    }
                ]
            ),
            "SERVICE_VERSION": _DEPLOY,
        },
        executable_digest=digest,
    )
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    monkeypatch.setenv("RUNTIME_ARTIFACT_MANIFEST_JSON", manifest)
    monkeypatch.setenv("SERVICE_VERSION", _DEPLOY)
    monkeypatch.setenv("RUNTIME_CANARY_SALT_VERSION", _DEPLOY)
    monkeypatch.setenv("RUNTIME_REQUIRED_CAPABILITIES", _CAPABILITY)

    scope = GucTenantScope(tenant_id)

    # ── ① run 생산자 (Phase 5) ────────────────────────────────────────────────
    created = build_product_workflow_gateway().create_product_workflow(
        ProductIdentity(tenant_id, _REQUESTER, "owner", store_id),
        capability=_CAPABILITY,
        store_id=store_id,
        session_id="c3:chain",
        idempotency_key="c3:chain",
        authority_context={"authority_kind": "scheduled"},
    )
    run_id = str(created["run_id"])
    assert created["created"] is True

    # ── ② 스냅샷이 금지 목록을 **얼렸다** (Phase 2) ──────────────────────────
    # 🔒 run 이 실제로 얼린 (identity, policy) **쌍**을 그대로 꺼낸다. 여기서 둘 중
    #    하나라도 손으로 만들면 검사가 "얼린 것" 이 아니라 "내가 만든 것" 을 잰다.
    state = PostgresRunStateStore(app_conn_factory).load(run_id, scope)
    snapshot = state.policy
    assert snapshot is not None
    assert _FORBIDDEN in snapshot.forbidden_actions, (
        "점주가 금지한 도구가 run 스냅샷에 실리지 않았다 — 화면은 저장했다고 말하고 "
        "실행은 계속된다(그 상태가 Phase 2 이전이다)."
    )

    # ── ③ 집행 게이트가 실제로 막는다 (Phase 2) ─────────────────────────────
    # 🔒 실 quota enforcer 를 붙인다. 없으면 스냅샷의 자율성 한도 때문에 **모든 호출이**
    #    `durable quota enforcer unavailable` 로 막히고, 그 DENY 를 위임 집행의 증거로
    #    세면 정책이 아니라 조립 부족을 재는 셈이 된다(실측으로 그 상태를 한 번 봤다).
    gateway = StaticToolPolicyGateway(quota=PostgresToolQuotaEnforcer(app_conn_factory))
    denied = gateway.authorize(_call(_FORBIDDEN, state.identity), snapshot)
    assert denied.kind == "DENY", f"금지 도구가 통과했다: {denied}"
    assert "forbidden" in denied.reason, (
        f"막히긴 했는데 이유가 금지 목록이 아니다: {denied.reason!r} — 다른 이유로 막힌 "
        f"것을 위임 집행의 증거로 세면 안 된다."
    )

    # 🔒 양성 대조 — 금지하지 않은 도구까지 막혔다면 위 DENY 는 아무것도 증명하지 않는다.
    allowed = gateway.authorize(_call(_ALLOWED, state.identity), snapshot)
    assert allowed.kind != "DENY", f"금지하지 않은 도구가 막혔다: {allowed.reason}"

    # ── ④ /tick 이 이 사슬에 **들어오는** 자리 (Phase 3·4·6 + PLAN_58 Phase 7) ──
    # 🔴 예전엔 여기서 executor 를 손으로 불렀고, 파일 끝에 *"production 은 여기 못 온다"*
    #    를 부재로 등재해 뒀다. 이제 온다 — 그러니 그 진입로로 태운다.
    #    HITL 은 도구가 **실행되기 전에** 멈추므로 승인 행을 만드는 것은 도구가 아니라
    #    driver 의 다리다. 그 다리가 없던 동안 run 은 `waiting_approval` 인데
    #    `approval_requests` 는 0행이었고, **양쪽 다 자기 관점에서 참**이었다.
    executor = build_run_executor(app_conn_factory)(_Ctx(run_id, store_id), scope)
    outcome = AgentGraphDriver(
        graph=interrupts.InterruptingGraph(action=_ACTION, detail=_DETAIL),
        context_for=lambda _c, _s: None,
        initial_input=lambda _c, _s: {"messages": []},
        # 🔒 composition 이 넘기는 것과 **같은 모양**이다. 조립이 실제로 이것을 넘기는지는
        #    `test_tick_driver_composition` 이 따로 본다(그 자리가 오래 무검증이었다).
        stage_for=lambda _c, _s, action, detail: executor.stage(action=action, detail=detail),
    )(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    assert outcome.termination_reason == "waiting_approval", outcome

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        staged = conn.execute(
            "SELECT count(*) FROM approval_requests WHERE run_id=%s", (run_id,)
        ).fetchone()[0]
    assert staged == 1, (
        f"인터럽트 하나에 승인 행이 {staged}개다 — 0이면 다리가 없는 것이고(그때 run 은 "
        f"영원히 대기한다), 2 이상이면 매 tick 새 행이 쌓여 점주가 같은 것을 여러 번 본다."
    )

    # ⚠️ 검토함은 `run.status='waiting_approval'` 인 승인만 보여 준다 — 승인을 기다리며
    #    멈춘 run 만 사람에게 내민다는 뜻이다. driver 는 판정만 돌려주고 그 전이를 쓰는
    #    것은 `/tick` 이므로, 여기서는 그 한 줄만 재현한다.
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute("UPDATE graph_runs SET status='waiting_approval' WHERE run_id=%s", (run_id,))

    approvals = PostgresProductApprovalService(app_conn_factory)
    queue = approvals.list_pending(ProductIdentity(tenant_id, _APPROVER, "owner", store_id))
    item = next(entry for entry in queue if entry["kind"] == "run")
    assert item["action_preview"] == _SENTENCE, (
        f"검토함이 보여 주는 문장이 {item['action_preview']!r} 다 — 점주가 읽고 누를 수 "
        f"있어야 승인이 결정이 된다."
    )

    # ── ⑤ 승인 → outbox, 그리고 executor 는 그것을 **읽는다** ────────────────
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        # 🔒 출발이 0 이어야 아래 1건이 "이번 승인이 만들었다" 를 뜻한다.
        assert conn.execute("SELECT count(*) FROM outbox").fetchone()[0] == 0

    # 🔒 승인도 **제품 표면**으로 한다. 커널 processor 를 직접 부르면 역할 검사·매장 범위·
    #    자기승인 금지가 통째로 건너뛰어져, 사슬이 아니라 그 아래 한 조각만 재게 된다.
    approvals.decide(
        ProductIdentity(tenant_id, _APPROVER, "owner", store_id),
        item["id"],
        "approve",
        item["preview_hash"],
    )

    settled = executor.execute(store_id, _ACTION, _DETAIL)
    assert settled.startswith(OUTBOX_RECEIPT_PREFIX), settled

    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        jobs = conn.execute("SELECT id::text FROM outbox").fetchall()
    assert len(jobs) == 1, (
        f"승인 뒤 outbox job 이 {len(jobs)}개다 — executor 가 job 을 **읽는** 대신 새로 "
        f"만들고 있으면 승인 하나가 두 번 나갈 수 있다."
    )
    assert settled == f"{OUTBOX_RECEIPT_PREFIX}{jobs[0][0]}"


def test_the_chain_is_entered_by_production_and_going_dark_again_is_loud() -> None:
    """⬜ 이 자리에는 2026-08-26 까지 **부재**가 적혀 있었다.

    *"어느 capability 도 집행 도구를 선언하지 않아 concierge 그래프가 조립되지 않는다"* —
    배선이 아니라 **권위 계약**이 비어 있다는 등재였다. 이제 `exe01` 이 그것을 선언하고,
    위 사슬은 driver 진입까지 실제로 흐른다.

    🔒 그래서 등재를 **반대 방향으로** 남긴다. 집행 집합이 다시 비면:

      · 그래프에 집행 도구가 실리지 않는다 → 인터럽트가 없다 → 승인 행이 없다
      · 검토함의 0행은 *"승인할 것이 없다"* 와 **구별되지 않는다** — 오류도 배지도 없다
      · 위 사슬 테스트는 executor 를 직접 들고 있으므로 **여전히 초록**이다

    한 번 겪은 상태다([[register-gaps-as-sensors]]). 그래서 빈 집합이 조용히 지나가지
    않게 한다 — 끄는 것이 옳은 결정일 수는 있어도 **조용한** 결정이어서는 안 된다.
    """

    from src.infrastructure.agents.instructions import EXECUTING_CAPABILITIES

    assert EXECUTING_CAPABILITIES, (
        "집행 capability 가 하나도 없다 — 위 사슬은 production 에서 다시 도달 불가다. "
        "의도한 것이라면 이 테스트를 그렇게 고쳐 적어라(침묵으로 두지 마라)."
    )
