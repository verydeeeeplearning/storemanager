"""PLAN76 합성 조립. 실제 모델·업무 DB·알림을 연결하지 않습니다."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

from agents.concierge.graph import ConciergeBindings
from agents.dossier.graph import DossierBindings
from agents.manager.graph import ManagerBindings
from agents.patrol.graph import PatrolBindings
from agents.replay.graph import ReplayBindings
from agents.shared.factory import AgentScope, guarded_container
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.dossier_graph_seam import FrozenPinDossierGraphs
from src.infrastructure.agents.dossier_producer import dossier_specialist
from src.infrastructure.agents.readonly_replay import RefusingNotifier

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

SCOPE = AgentScope(
    tenant_id="11111111-1111-4111-8111-111111111111",
    store_id="44444444-4444-4444-8444-444444444444",
    actor_id="22222222-2222-4222-8222-222222222222",
)
PROJECTION = {"facts": [{"fact_ref": "safe-fact:p1", "value": "synthetic"}]}
DRAFT = {
    "field_evidence_map": [{"field": "synthetic", "evidence_ref": "safe-fact:p1"}],
    "citations": ["https://example.invalid/synthetic"],
    "unresolved_conflicts": [],
}


class Authority:
    def __init__(self) -> None:
        self.stopped = False
        self.calls = 0

    def check(self) -> None:
        self.calls += 1
        if self.stopped:
            raise PermissionDenied("synthetic authority stopped")


class Executor:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def execute(self, store_id: StoreId, action: str, detail: str) -> str:
        self.calls.append((str(store_id), action, detail))
        return "synthetic execution recorded"


class Lease:
    def __init__(self, authority: Authority) -> None:
        self.authority = authority
        self.calls: list[Any] = []

    def assert_running(self, **kwargs: Any) -> None:
        self.authority.check()
        self.calls.append(kwargs)


class DossierGateway:
    def __init__(self) -> None:
        self.calls: list[Any] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.calls.append((request, policy, budget))
        return SimpleNamespace(
            decision="EXECUTE",
            output_ref="",
            tool_calls=(
                ModelToolCall(
                    name="MON03DossierDraft",
                    arguments=DRAFT,
                    call_id=f"synthetic-dossier-{len(self.calls)}",
                ),
            ),
        )


class Access:
    """현재 멤버십 대역. 사용한 표의 원장은 기존 ReplayAuthorizer가 담당합니다."""

    def resolve(self, identity: Any) -> ConversationAccess:
        return ConversationAccess(
            identity.tenant_id, identity.actor_id, frozenset({SCOPE.store_id}), "owner"
        )


def profile(store_id: StoreId) -> dict[str, Any]:
    return {"menu": [{"name": "합성 메뉴"}], "sources": []}


def bindings(kind: str, *, scope: AgentScope = SCOPE, responses: Any = None) -> Any:
    authority = Authority()
    check = authority.check
    container = guarded_container(
        build_container(store=InMemoryStore(), notifier=RefusingNotifier()), check
    )
    model = ScriptedChatModel(responses=responses or [final_message("synthetic complete")])
    common = {"scope": scope, "assert_current": check}
    if kind == "manager":
        return ManagerBindings(
            **common,
            container=container,
            model=model,
            tools=[],
            profile_loader=profile,
        )
    if kind == "patrol":
        return PatrolBindings(**common, container=container, model=model)
    if kind == "concierge":
        return ConciergeBindings(**common, container=container, model=model, executor=Executor())
    if kind == "replay":
        return ReplayBindings(**common)
    ctx = make_run_context()
    ctx = replace(
        ctx,
        capability="mon03",
        identity=replace(
            ctx.identity,
            tenant_id=scope.tenant_id,
            store_id=scope.store_id,
            actor_id=scope.actor_id,
        ),
        policy=replace(ctx.policy, tenant_id=scope.tenant_id),
    )
    spec = dossier_specialist()
    job = {
        name: getattr(ctx.identity, name)
        for name in (
            "graph_version",
            "prompt_version",
            "agent_version",
            "model_name",
            "tool_registry_version",
            "model_policy_version",
            "policy_version",
            "executable_digest",
        )
    }
    job.update(
        job_id="synthetic-job",
        tenant_id=scope.tenant_id,
        store_id=scope.store_id,
        parent_run_id=ctx.identity.run_id,
        parent_run_version=1,
        capability="mon03",
        policy_snapshot_hash=ctx.policy.snapshot_hash,
        output_schema_ref="schema:mon03-dossier.v1",
        context_projection=PROJECTION,
        specialist_manifest=[
            {
                "name": spec.name,
                "tool_names": list(spec.tool_names),
                "skill_name": spec.skill_name,
                "skill_sha256": hashlib.sha256(spec.skill_content.encode()).hexdigest(),
                "prompt_sha256": hashlib.sha256(spec.system_prompt.encode()).hexdigest(),
                "input_schema_ref": spec.input_schema_ref,
                "output_schema_ref": spec.output_schema_ref,
            }
        ],
    )
    return DossierBindings(
        **common,
        job=job,
        graphs=FrozenPinDossierGraphs(
            resolve_context=lambda run_id, scope: ctx,
            gateway=DossierGateway(),
            scope=scope,
            store=Lease(authority),
            worker_id="synthetic-worker",
        ),
    )


def concierge_responses(messages: Any) -> list[Any]:
    """첫 모델 차례만 집행을 요청하며, 재개 후에는 완료합니다."""
    if any(getattr(message, "type", None) == "tool" for message in messages):
        return [final_message("synthetic execution complete")]
    return [
        tool_call_message(
            "agent_execute",
            {"action": "synthetic", "detail": "local fake only", "store_id": "forged"},
        )
    ]
