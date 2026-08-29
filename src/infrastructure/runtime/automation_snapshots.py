"""자동화 등록부 한 줄이 얼려 두는 두 스냅샷 (PLAN_60 P2.4 · 진단 A3).

## 🔒 왜 `api/automation.py` 에서 옮겨 왔나

이 함수는 원래 `api/automation.py` 의 private helper 였다. P2.4 가 **두 번째 등록 경로**
(기본 자동화 프로비저너)를 만들면서 같은 스냅샷이 두 곳에서 필요해졌다.

⚠️ 복사했다면 `executable_digest` 를 싣는 자리가 둘이 되고, 그것이 갈리는 날의 증상은
*"어떤 자동화는 run 이 생기고 어떤 자동화는 안 생긴다"* 다 — 등록부를 봐도 두 행이 똑같이
생겼으므로 원인을 되짚을 수 없다([[sync-list-cannot-count-itself]]).

## ⚠️ 이 스냅샷은 **출처 기록**이지 집행 정책이 아니다

run 생성이 정책을 다시 컴파일한다(`PostgresAgentRunFactory` 가 `policy_provider` 로
생성 시점에 얼린다). 여기 값은 *"이 등록부 행이 언제·무엇으로 만들어졌는가"* 를 남긴다.

## 🔴 `identity_snapshot` 에는 `executable_digest` 가 **반드시** 있어야 한다

`0048_runtime_executable_digest_contract.sql` 의 트리거가 INSERT 를 거부한다. 그 실패는
`23514` 체크 위반으로만 보여서, 어느 필드가 빠졌는지 메시지가 말해 주지 않는다.
"""

from __future__ import annotations

import hashlib

from src.domain.interfaces.ports import PolicySnapshotRef, RuntimeIdentity, TriggerKind
from src.infrastructure.runtime.executable_digest import current_executable_digest

__all__ = ["REGISTRY_VERSION", "frozen_automation_snapshots"]

REGISTRY_VERSION = "automation-registry-v1"


def frozen_automation_snapshots(
    *,
    tenant_id: str,
    actor_id: str,
    actor_role: str,
    automation_id: str,
    store_id: str | None,
    trigger_kind: TriggerKind,
) -> tuple[RuntimeIdentity, PolicySnapshotRef]:
    """Freeze local registry metadata; it is not a capability-runtime invocation."""

    base = f"automation-registry:{automation_id}"
    snapshot_hash = hashlib.sha256(
        f"{tenant_id}:{automation_id}:{REGISTRY_VERSION}".encode()
    ).hexdigest()
    runtime = RuntimeIdentity(
        tenant_id=tenant_id,
        store_id=store_id,
        actor_id=actor_id,
        actor_role=actor_role,
        session_id=f"{base}:session",
        thread_id=f"{base}:thread",
        run_id=f"{base}:run",
        trace_id=f"{base}:trace",
        event_id=f"{base}:event",
        idempotency_key=f"{base}:registry",
        graph_version=REGISTRY_VERSION,
        executable_digest=current_executable_digest(),
        prompt_version=REGISTRY_VERSION,
        agent_version=REGISTRY_VERSION,
        model_name=None,
        tool_registry_version=REGISTRY_VERSION,
        model_policy_version=REGISTRY_VERSION,
        policy_version=REGISTRY_VERSION,
        okf_commit_sha=REGISTRY_VERSION,
        ruleset_version=REGISTRY_VERSION,
        auth_type=(
            "platform_service_account" if trigger_kind is TriggerKind.SCHEDULE else "on_behalf_of"
        ),
        caller_actor_id=actor_id,
    )
    policy = PolicySnapshotRef(
        tenant_id=tenant_id,
        snapshot_hash=snapshot_hash,
        policy_version=REGISTRY_VERSION,
        tool_registry_version=REGISTRY_VERSION,
        model_policy_version=REGISTRY_VERSION,
        tool_policy_version=REGISTRY_VERSION,
        budget_policy_version=REGISTRY_VERSION,
        approval_policy_version=REGISTRY_VERSION,
        data_classification_policy_ref=f"policy:{REGISTRY_VERSION}:classification",
        redaction_policy_ref=f"policy:{REGISTRY_VERSION}:redaction",
        trace_policy_ref=f"policy:{REGISTRY_VERSION}:trace",
        delegation_policy_ref=f"delegation-policy:automation-registry:{automation_id}",
        delegation_policy_version=1,
        delegation_policy_hash=hashlib.sha256(f"{base}:delegation:v1".encode()).hexdigest(),
        compiled_authorization_digest="sha256:"
        + hashlib.sha256(f"{base}:no-action-authority:v1".encode()).hexdigest(),
        revocation_epoch=0,
    )
    return runtime, policy
