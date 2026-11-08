"""P4 합성 업무. 실제 정책·gateway·registry를 쓰고 provider/업무 DB만 대체합니다."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field
from src.domain.interfaces.ports import ModelToolCall
from src.domain.value_objects.driver_data import ELIGIBILITY_AXES
from src.infrastructure.agent_execution.ports import RuntimePorts
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.agents.middleware.kernel_tools import KernelToolMiddleware
from src.infrastructure.agents.model_seam import build_agent_model_request
from src.infrastructure.agents.tools.kernel import build_kernel_tools
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry

from test.builders import make_model_usage, make_run_context
from test.fakes import FakeTenantScope
from test.support.models import ScriptedChatModel
from test.support.plan76_graphs import SCOPE, bindings


class Capture(ScriptedChatModel):
    schemas: list[Any] = Field(default_factory=list)

    def bind_tools(self, tools: Any, **kwargs: Any):
        self.schemas = [convert_to_openai_tool(tool) for tool in tools]
        return self


def code_manifest() -> list[dict[str, Any]]:
    model = Capture(responses=[AIMessage(content="synthetic schema compilation only")])
    binding = replace(
        bindings("manager"),
        model=model,
        tools=build_kernel_tools([TOOL_SPECS["draft_grant_match"]]),
    )
    graph = asyncio.run(binding.build({}, SimpleNamespace()))
    graph.invoke(
        manager_agent_initial_input({"messages": [{"role": "user", "content": "compile"}]}),
        context={"store_id": SCOPE.store_id},
    )
    return model.schemas


class SyntheticState:
    """StateRepository의 query/insert를 SQLite로 기록하는 시험 전용 어댑터입니다."""

    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS rows(tenant TEXT,kind TEXT,id TEXT,value TEXT,"
                "idem TEXT,PRIMARY KEY(tenant,kind,id),UNIQUE(tenant,kind,idem))"
            )

    def query(self, table: str, filters: dict[str, Any], scope: Any):
        with closing(sqlite3.connect(self.path)) as db:
            rows = [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT value FROM rows WHERE tenant=? AND kind=?", (scope.tenant_id, table)
                )
            ]
        return [row for row in rows if all(row.get(key) == value for key, value in filters.items())]

    def insert(self, table: str, values: Any, scope: Any):
        row = {**dict(values), "id": str(values.get("id") or uuid4()), "tenant_id": scope.tenant_id}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO rows(tenant,kind,id,value,idem) VALUES (?,?,?,?,?)",
                (
                    scope.tenant_id,
                    table,
                    row["id"],
                    json.dumps(row, default=str),
                    row.get("idempotency_key"),
                ),
            )
        return row


def owned_ports(
    record: Any,
    *,
    repo: SyntheticState,
    schemas: Any,
    mode: str,
    provider_seen: list[Any],
    policy_seen: list[Any],
    context: Any = None,
    after_provider: Any = None,
) -> RuntimePorts:
    scope = FakeTenantScope(record.tenant_id)
    if not repo.query("stores", {"id": record.store_id}, scope):
        repo.insert(
            "stores",
            {
                "id": record.store_id,
                "biz_type": "cafe",
                "region": "seoul",
                "annual_revenue_krw": 100000,
                "employee_count": 2,
            },
            scope,
        )
    if not repo.query("grants_catalog", {"external_id": "synthetic-grant"}, scope):
        repo.insert(
            "grants_catalog",
            {
                "external_id": "synthetic-grant",
                "title": "Synthetic grant",
                "biz_type": "cafe",
                "region": "seoul",
                "max_revenue_krw": 1000000,
                "min_employee_count": 0,
                "max_employee_count": 100,
                "source_url": "https://example.invalid/synthetic",
                "confidence": 1.0,
                "ttl_days": 30,
                "extracted_at": "2026-11-03",
                "requirement_axes_extracted": list(ELIGIBILITY_AXES),
            },
            scope,
        )
    ctx = context or make_run_context(
        tenant_id=record.tenant_id,
        run_id=record.run_id,
        store_id=record.store_id,
        actor_id=record.actor_id,
        provider_allowlist=("deepseek",),
        run_version=record.run_version,
        lease_owner="synthetic-only",
    )
    if context is None:
        ctx = replace(
            ctx,
            policy=replace(
                ctx.policy,
                tenant_id=record.tenant_id,
                allowed_tools={} if mode == "tool_denied" else {"draft_grant_match": "R2"},
            ),
        )
    if mode == "budget":
        ctx = replace(
            ctx,
            control=replace(
                ctx.control, token_budget=replace(ctx.control.token_budget, max_input_tokens=1)
            ),
        )

    def provider(payload):
        provider_seen.append({"run_id": record.run_id, "payload": payload})
        if after_provider is not None:
            after_provider(record)
        messages = payload["messages"]
        result = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), None)
        usage = make_model_usage(input_tokens=120, output_tokens=45, model_name="claude")
        if result is not None:
            text = (
                "synthetic draft stored"
                if str(result).startswith("state:grant_applications:")
                else "synthetic not executed"
            )
            return text, usage
        if mode == "stop_after_model":
            from test.support import plan76_p3_seoul as seoul

            data = seoul.source()
            data["records"][record.run_id]["stopped"] = True
            seoul.save(data)
        return (
            "",
            usage,
            (
                ModelToolCall(
                    "draft_grant_match",
                    {
                        "grant_external_id": "synthetic-grant",
                        "draft_fields": {
                            "summary": "synthetic",
                            "eligibility_basis": "synthetic",
                            "next_steps": "synthetic",
                        },
                    },
                    "draft-1",
                ),
            ),
        )

    gateway = StaticModelGateway(provider, provider_name="deepseek", model_name="claude")
    policy = StaticToolPolicyGateway()
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 11, 3))
    middleware = KernelToolMiddleware(
        ctx=ctx, scope=scope, registry=registry, gateway=policy, resolve_spec=TOOL_SPECS.get
    )

    def invoke(name, args, call_id):
        result = middleware.invoke_call(
            {"name": name, "args": args, "id": call_id}, record_result=True
        )
        policy_seen[:] = list(policy.audit)
        if result is None:
            raise ValueError("tool not registered")
        return result

    tool = build_kernel_tools([TOOL_SPECS["draft_grant_match"]])[0]
    return RuntimePorts(
        ctx,
        gateway,
        {
            "identity": build_agent_model_request(
                ctx,
                purpose="store_monitor",
                data_class="internal",
                prompt_ref="agent-prompt:claude",
            )
        },
        tuple(schemas),
        {tool.name: convert_to_openai_tool(tool)},
        invoke,
    )
