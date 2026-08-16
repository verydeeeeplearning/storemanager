"""제품 준비 → `graph_runs` → `/tick` claim: 생산자가 실제로 소비 가능한 것을 만드는가.

## 왜 이 테스트인가 (PLAN_47 B5)

`/tick`은 `graph_runs`에서 run을 claim한다. 그런데 그 표에 행을 넣는 **production 경로가
없었다** — 큐가 영원히 비어 driver·도구·예산·승인 배선이 전부 있어도 발화하지 않았다.

"행이 생긴다"만 확인하면 부족하다. 그건 내가 앞서 저지른 실수다(생산 경로를 `.create(`로만
grep해 "호출자 0건"이라 단정했는데, 실제 경로는 `create_product_workflow`였다). 생산자는
**소비자가 실제로 집을 수 있는 것**을 만들어야 한다. 그래서 여기서는 `PostgresRunQueue`로
끝까지 확인한다 — 대역이 아니라 진짜 큐로.

## F03 링크 가드도 여기서 처음 검증된다

`run_queue.py`의 claim 조건에는 이런 절이 있다:

    authority_kind='product_preparation'이면 schedule_approval_runtime_links 행이 있어야 claim

즉 **승인 준비에 묶이지 않은 준비 run은 구동되지 않는다.** 준비만 만들어 두고 사람 승인
경로에 묶이기 전에 에이전트가 먼저 움직이는 것을 막는 안전 장치다.
레포 전체에서 `product_preparation`을 언급하는 테스트가 **0건**이었다(2026-08-16 확인).
"""

from __future__ import annotations

import hashlib
from typing import Any
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.product_workflow_gateway import (
    PostgresProductWorkflowGateway,
)
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

pytestmark = [pytest.mark.integration]

_OWNER = "33333333-3333-3333-3333-333333333333"
_CAPABILITY = "peo01"
_SALT = "deploy-salt-v1"


def _hash(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def _bundle() -> dict[str, str]:
    return {
        "graph_version": "graph-v1",
        "executable_digest": "sha256:" + ("1" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _seed_runtime(pg_admin: Any, *, tenant_id: str, store_id: str) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["deepseek-chat"]', '["draft_grant_match"]'),
    )
    pg_admin.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,traffic_percent,"
        "version_bundle,model_name) VALUES (gen_random_uuid(),%s,%s,'known-v1',"
        "'known_good',100,%s,'deepseek-chat')",
        (tenant_id, _CAPABILITY, Jsonb(_bundle())),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
        (tenant_id, _OWNER, store_id),
    )


def _seed_preparation(pg_admin: Any, *, tenant_id: str, store_id: str) -> tuple[str, str]:
    """F03 승인 준비 하나 — 링크 행의 FK 사슬(cycle → draft → preparation)을 세운다."""

    cycle_id, draft_id, preparation_id = str(uuid4()), str(uuid4()), str(uuid4())
    aggregate_hash = _hash(f"aggregate:{preparation_id}")
    pg_admin.execute(
        "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
        "idempotency_key,created_by) "
        "VALUES (%s,%s,%s,DATE '2026-08-17','Asia/Seoul',%s,%s)",
        (cycle_id, tenant_id, store_id, f"cycle:{cycle_id}", _OWNER),
    )
    pg_admin.execute(
        "INSERT INTO schedule_draft_versions(id,tenant_id,store_id,cycle_id,version,"
        "base_version,assignments,uncovered_slots,hard_violations,soft_tradeoffs,diff,"
        "input_watermark,ruleset_version,payload_hash,idempotency_key,created_by) "
        "VALUES (%s,%s,%s,%s,1,0,'[]','[]','[]','[]','{}','watermark-1','rules-v1',"
        "%s,%s,%s)",
        (
            draft_id,
            tenant_id,
            store_id,
            cycle_id,
            _hash(f"draft:{draft_id}"),
            f"draft:{draft_id}",
            _OWNER,
        ),
    )
    steps = Jsonb([{"step": 1}, {"step": 2}])
    pg_admin.execute(
        "INSERT INTO schedule_approval_preparations(id,tenant_id,store_id,cycle_id,draft_id,"
        "draft_version,draft_payload_hash,input_watermark,recipient_ids,channel,"
        "expected_cost_krw,execute_before,step_payloads,aggregate_steps,"
        "aggregate_payload_hash,runtime_linkage_reason,idempotency_key,prepared_by) "
        "VALUES (%s,%s,%s,%s,%s,1,%s,'watermark-1',ARRAY['staff-1'],'app',0,"
        "now() + interval '7 days',%s,%s,%s,'no runtime run was created',%s,%s)",
        (
            preparation_id,
            tenant_id,
            store_id,
            cycle_id,
            draft_id,
            _hash(f"draft:{draft_id}"),
            steps,
            steps,
            aggregate_hash,
            f"prep:{preparation_id}",
            _OWNER,
        ),
    )
    return preparation_id, aggregate_hash


def _gateway(app_conn_factory: Any) -> PostgresProductWorkflowGateway:
    resolver = RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "test-product-workflow",
                "artifacts": [
                    {
                        "artifact_ref": "known-v1",
                        "capability": _CAPABILITY,
                        "model_name": "deepseek-chat",
                        **_bundle(),
                    }
                ],
            }
        )
    )
    return PostgresProductWorkflowGateway(
        PostgresAgentRunFactory(
            app_conn_factory,
            policy_provider=PostgresPolicyProvider(app_conn_factory, registry=StaticToolRegistry()),
            artifact_resolver=resolver,
        ),
        salt_version=_SALT,
    )


def _identity(tenant_id: str) -> ProductIdentity:
    return ProductIdentity(tenant_id=tenant_id, actor_id=_OWNER, role="owner")


def _authority(preparation_id: str, aggregate_hash: str) -> dict[str, str | int]:
    """production 호출부(`api/schedules.py`)가 실제로 보내는 모양 그대로."""

    return {
        "authority_kind": "product_preparation",
        "preparation_kind": "f03_schedule_approval",
        "preparation_id": preparation_id,
        "aggregate_payload_hash": aggregate_hash,
    }


def test_gateway_creates_a_frozen_run_and_replays_idempotently(
    seed_tenants, pg_admin, app_conn_factory
):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    preparation_id, aggregate_hash = _seed_preparation(
        pg_admin, tenant_id=tenant_id, store_id=store_id
    )
    gateway = _gateway(app_conn_factory)

    first = gateway.create_product_workflow(
        _identity(tenant_id),
        capability=_CAPABILITY,
        store_id=store_id,
        session_id=f"f03:schedule-approval:{preparation_id}",
        idempotency_key=f"f03:schedule-approval:{preparation_id}",
        authority_context=_authority(preparation_id, aggregate_hash),
    )
    replay = gateway.create_product_workflow(
        _identity(tenant_id),
        capability=_CAPABILITY,
        store_id=store_id,
        session_id=f"f03:schedule-approval:{preparation_id}",
        idempotency_key=f"f03:schedule-approval:{preparation_id}",
        authority_context=_authority(preparation_id, aggregate_hash),
    )

    assert first["created"] is True and replay["created"] is False
    assert first["run_id"] == replay["run_id"]
    row = pg_admin.execute(
        "SELECT tenant_id::text,store_id::text,capability,execution_mode,"
        "runtime_identity,policy_snapshot FROM graph_runs WHERE run_id=%s",
        (first["run_id"],),
    ).fetchone()
    assert row is not None, "생산자가 graph_runs 행을 만들지 못했다"
    assert (row["tenant_id"], row["store_id"]) == (tenant_id, store_id)
    assert row["capability"] == _CAPABILITY
    assert row["execution_mode"] == "live"
    # 정책은 **생성 시점에 언다** — /tick은 이 스냅샷을 복원해 집행한다.
    assert row["policy_snapshot"]["allowed_models"] == ["deepseek-chat"]
    assert row["runtime_identity"]["authority_context"]["preparation_id"] == preparation_id


def test_run_is_bound_to_the_preparation_store_not_the_approver_identity_store(
    seed_tenants, pg_admin, app_conn_factory
):
    """본사 관리자가 **다른 매장**을 달고 승인해도 run은 준비의 매장에 묶여야 한다.

    이 케이스가 없으면 `store_id=identity.store_id or store_id` 같은 뒤바뀜을 테스트가
    **보지 못한다**(M58 실측: 돌연변이가 살아남았다 — 기본 identity의 `store_id`가 None이라
    두 식이 같은 값이 됐다). 대역의 데이터가 실물보다 단순하면 결함이 통과한다.
    """

    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    other_store = seed_tenants["store_b"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    preparation_id, aggregate_hash = _seed_preparation(
        pg_admin, tenant_id=tenant_id, store_id=store_id
    )
    approver = ProductIdentity(
        tenant_id=tenant_id, actor_id=_OWNER, role="hq_admin", store_id=other_store
    )

    created = _gateway(app_conn_factory).create_product_workflow(
        approver,
        capability=_CAPABILITY,
        store_id=store_id,
        session_id=f"f03:schedule-approval:{preparation_id}",
        idempotency_key=f"f03:schedule-approval:{preparation_id}",
        authority_context=_authority(preparation_id, aggregate_hash),
    )

    bound = pg_admin.execute(
        "SELECT store_id::text FROM graph_runs WHERE run_id=%s",
        (created["run_id"],),
    ).fetchone()
    assert bound["store_id"] == store_id, (
        "run이 준비의 매장이 아니라 승인자 identity의 매장에 묶였다 — 매장 권한이 뒤바뀐다"
    )


def test_preparation_run_is_not_claimable_until_it_is_linked_to_the_approval(
    seed_tenants, pg_admin, app_conn_factory
):
    """링크 전에는 claim되면 안 된다 — 사람 승인에 묶이기 전 에이전트 선행 구동 금지."""

    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    _seed_runtime(pg_admin, tenant_id=tenant_id, store_id=store_id)
    preparation_id, aggregate_hash = _seed_preparation(
        pg_admin, tenant_id=tenant_id, store_id=store_id
    )
    gateway = _gateway(app_conn_factory)
    created = gateway.create_product_workflow(
        _identity(tenant_id),
        capability=_CAPABILITY,
        store_id=store_id,
        session_id=f"f03:schedule-approval:{preparation_id}",
        idempotency_key=f"f03:schedule-approval:{preparation_id}",
        authority_context=_authority(preparation_id, aggregate_hash),
    )
    queue = PostgresRunQueue(app_conn_factory)
    scope = GucTenantScope(tenant_id)

    unlinked = queue.claim_due("worker-1", scope, limit=10)
    assert [run.run_id for run in unlinked] == [], (
        "승인 링크가 없는 product_preparation run이 claim됐다 — 사람 게이트를 앞질렀다"
    )

    pg_admin.execute(
        "INSERT INTO schedule_approval_runtime_links(tenant_id,store_id,preparation_id,"
        "run_id,aggregate_payload_hash) VALUES (%s,%s,%s,%s,%s)",
        (tenant_id, store_id, preparation_id, created["run_id"], aggregate_hash),
    )

    linked = queue.claim_due("worker-1", scope, limit=10)
    assert [run.run_id for run in linked] == [created["run_id"]], (
        "링크된 뒤에도 /tick이 claim하지 못한다 — 생산자와 소비자가 이어지지 않았다"
    )
