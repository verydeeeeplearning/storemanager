"""job·고정 권위·스키마는 신뢰된 공급자가 조회합니다. 요청으로 받지 않습니다."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any, ClassVar

from langchain_core.runnables import RunnableConfig
from langgraph_sdk.runtime import ServerRuntime
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.dossier_graph_seam import (
    DossierProjectionGuard,
    FrozenPinDossierGraphs,
)

from agents.shared.factory import BaseBindings, GraphRequest, build_registered_graph


@dataclass(frozen=True, kw_only=True)
class DossierBindings(BaseBindings):
    graph_kind: ClassVar[str] = "dossier"
    graphs: FrozenPinDossierGraphs
    job: Mapping[str, Any]

    def with_storage_check(self, check: Callable[[], None]) -> DossierBindings:
        original_authority = self.graphs.model_authority

        def authority(job: Any, scope: Any, request: Any) -> None:
            check()
            if original_authority is not None:
                original_authority(job, scope, request)

        return replace(
            super().with_storage_check(check),
            graphs=replace(self.graphs, model_authority=authority),
        )

    async def build(self, config: RunnableConfig, request: GraphRequest) -> Any:
        job = deepcopy(dict(self.job))
        if str(job.get("tenant_id")) != self.scope.tenant_id:
            raise PermissionDenied("dossier job tenant disagrees with authenticated scope")
        original_resolve = self.graphs.resolve_context

        def resolve(run_id: str, scope: Any) -> Any:
            ctx = original_resolve(run_id, scope)
            if tuple(
                str(getattr(ctx.identity, field)) for field in ("tenant_id", "store_id", "actor_id")
            ) != (
                self.scope.tenant_id,
                self.scope.store_id,
                self.scope.actor_id,
            ):
                raise PermissionDenied("dossier parent scope disagrees with authenticated scope")
            return ctx

        # The existing seam verifies all frozen parent/policy/prompt/schema pins.
        # This extra entry guard preserves GraphDossierDraft's frozen input at the HTTP boundary.
        graphs = replace(
            self.graphs, input_guard=DossierProjectionGuard(job), resolve_context=resolve
        )
        return await asyncio.to_thread(graphs, job)


async def make_graph(config: RunnableConfig, runtime: ServerRuntime) -> Any:
    return await build_registered_graph("dossier", DossierBindings, config, runtime)
