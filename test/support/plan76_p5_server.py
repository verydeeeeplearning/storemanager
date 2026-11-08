"""P5 로컬 Native 시험. dossier만 고정 지연을 주어 비동기 상태를 관측합니다."""

import time
from dataclasses import replace

from agents.shared.access import auth as auth
from agents.shared.factory import configure_graph_provider

from test.support import plan76_p4_server as p4
from test.support.plan76_graphs import DossierGateway


class SlowGateway(DossierGateway):
    def complete(self, request, policy, budget):
        time.sleep(3)
        return super().complete(request, policy, budget)


def provide(request):
    binding = p4.provide(request)
    if request.graph_kind != "dossier":
        return binding
    from test.support.plan76_p2_seoul import source

    job = source()["jobs"][request.user.storage_ref]
    ctx = binding.graphs.resolve_context(job["parent_run_id"], binding.graphs.scope)
    ctx = replace(ctx, identity=replace(ctx.identity, run_id=job["parent_run_id"]))
    return replace(
        binding,
        job=job,
        graphs=replace(
            binding.graphs, resolve_context=lambda run_id, scope: ctx, gateway=SlowGateway()
        ),
    )


configure_graph_provider(provide)
