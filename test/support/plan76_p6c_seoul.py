"""Explicit local-only qualification: real DeepSeek, real PG, existing Native graphs."""

import os
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from dotenv import dotenv_values
from scripts.dev.plan76_live_budget import CURRENT_LIVE_SOURCE, build_live_provider
from src.domain.interfaces.ports import ModelGatewayPort
from src.infrastructure.agents.dossier_model_authority import (
    DossierAuthorityModelGateway,
    PostgresDossierModelAuthority,
)
from src.infrastructure.composition.remote_execution_runtime import build_remote_execution_runtime
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway

from test.support import plan76_p6b2_seoul as base
from test.support.plan76_p6c_artifacts import resolver

if os.environ.get("STOREOS_P6C_LIVE") != "1" or not os.environ.get("STOREOS_P6C_APPROVAL_REF"):
    raise RuntimeError("explicit synthetic live qualification and user cost approval are required")
credentials = dotenv_values(Path("C:/Users/aquap/Desktop/내 가게 매니저/.env"))
key = credentials.get("DEEPSEEK_API_KEY")
if not key:
    raise RuntimeError("the existing local DeepSeek key is not configured")
provider = build_live_provider(
    base.ROOT / "live-model-attempts.sqlite",
    api_key=key,
    approval_ref=os.environ["STOREOS_P6C_APPROVAL_REF"],
)
artifacts = resolver()
gateways: dict[str, Any] = {}


def ports(record, owner):
    scaffold = base.ports(record, owner)
    ctx = scaffold.context
    if not artifacts.identity_available(ctx.capability, ctx.identity):
        raise RuntimeError("live qualification executable is not in its real artifact manifest")
    if record.run_id not in gateways:

        def current_provider(payload):
            token = CURRENT_LIVE_SOURCE.set(record.run_id)
            try:
                reply = provider(payload)
            finally:
                CURRENT_LIVE_SOURCE.reset(token)
            if base.mode(record.run_id) == "stop_after_model":
                scope = owner.scope
                who = base.ServiceIdentity(scope.tenant_id, scope.actor_id)
                runtime.service_for(record.tenant_id, record.actor_id, record.run_id).stop(
                    who, record.run_id, ""
                )
            return reply

        gateways[record.run_id] = StaticModelGateway(
            current_provider,
            provider_name="deepseek",
            model_name=ctx.identity.model_name,
            budget_ledger=PostgresModelBudgetLedger(base.connect),
        )
    gateway = gateways[record.run_id]
    if record.graph == "dossier":
        gateway = DossierAuthorityModelGateway(
            gateway,
            lambda request: PostgresDossierModelAuthority(
                base.connect, clock=lambda: base.BUSINESS_NOW
            )(owner.job(record), owner.scope, request),
        )
    return replace(scaffold, model_gateway=cast(ModelGatewayPort, gateway))


runtime = build_remote_execution_runtime(
    flags=base.flags,
    dependencies=replace(
        base.runtime.deps, ports_for=ports, artifact_available=artifacts.identity_available
    ),
)
registry = runtime.registry()
port_service = runtime.port_service(registry)
port_service.observe = base.observe
app = base.create_app(
    product_identity_resolver=base.identity,
    agent_execution_registry=registry,
    agent_runtime_service=port_service,
    grant_service=base.PostgresGrantService(base.connect, clock=lambda: base.BUSINESS_NOW),
    readiness_probe=lambda: [],
    tick_runner=lambda: {},
    plan40_feature_flags=base.flags,
)


def worker():
    return base.build_agent_dispatch_worker(bindings=runtime.dispatch(), flags=base.flags)
