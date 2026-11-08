"""Native 결과를 기존 게시·초안 저장으로 연결합니다. 업무 완료 권위는 원래 소유자입니다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import convert_to_messages

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext, StoragePort
from src.infrastructure.agent_execution.authority import FrozenExecution
from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft
from src.infrastructure.agents.dossier_runner import DossierDraftResult
from src.infrastructure.agents.manager_runner import _final_answer


def _state(result: Mapping[str, Any]) -> dict[str, Any]:
    return {**result, "messages": convert_to_messages(result.get("messages", []))}


def _no_local_graph(job: Mapping[str, Any]) -> Any:
    raise InvalidValue("remote completion must never execute a local graph")


@dataclass(frozen=True)
class ManagerAnswerProjection:
    context_for: Callable[[FrozenExecution], RunContext]
    messages: Any
    assert_current: Callable[[RunContext], None]
    lookup: Callable[[FrozenExecution, str], str | None]
    finish: Callable[[RunContext, Mapping[str, Any], str], str]

    def receipt(self, record: FrozenExecution, key: str) -> str | None:
        return self.lookup(record, key)

    def apply(self, record: FrozenExecution, result: Mapping[str, Any], key: str) -> str:
        ctx = self.context_for(record)
        actor = ctx.identity.authority_context.get("acting_for_actor_id") or ctx.identity.actor_id
        if (
            ctx.identity.tenant_id,
            ctx.identity.store_id,
            ctx.identity.run_id,
            actor,
            ctx.run_version,
        ) != (
            record.tenant_id,
            record.store_id,
            record.run_id,
            record.actor_id,
            record.run_version,
        ):
            raise PermissionDenied("publication context differs from the frozen execution")
        if result.get("native_status") == "success" and not result.get("stopped"):
            self.messages.assert_run_lease(ctx)
            self.assert_current(ctx)
            if self.messages.published_answer(ctx) is None:
                answer = _final_answer(SimpleNamespace(values=_state(result)))
                if answer is None:
                    raise InvalidValue(
                        "completed native manager has no publishable grounded answer"
                    )
                self.messages.publish_answer(ctx, answer, "remote-result:" + key)
        # This owner validates the current lease/version and performs existing
        # terminal transitions. Errors/cancellation cannot publish a success answer.
        return self.finish(ctx, result, key)


@dataclass(frozen=True)
class DossierDraftProjection:
    job_for: Callable[[FrozenExecution], Mapping[str, Any]]
    assert_current: Callable[[FrozenExecution, Mapping[str, Any]], None]
    storage: StoragePort
    lookup: Callable[[FrozenExecution, str], str | None]
    finish: Callable[
        [FrozenExecution, Mapping[str, Any], DossierDraftResult | None, Mapping[str, Any], str], str
    ]

    def receipt(self, record: FrozenExecution, key: str) -> str | None:
        return self.lookup(record, key)

    def apply(self, record: FrozenExecution, result: Mapping[str, Any], key: str) -> str:
        job = self.job_for(record)
        if str(job.get("tenant_id")) != record.tenant_id or record.graph != "dossier":
            raise PermissionDenied("dossier result differs from its canonical job")
        self.assert_current(record, job)
        draft = None
        if result.get("native_status") == "success" and not result.get("stopped"):
            draft = GraphDossierDraft(graph_for=_no_local_graph, storage=self.storage).materialize(
                job, _state(result)
            )
        # The existing job/result owner supplies its real lease and idempotent
        # receipt. This adapter never fabricates a parent claim or completes a job.
        return self.finish(record, job, draft, result, key)
