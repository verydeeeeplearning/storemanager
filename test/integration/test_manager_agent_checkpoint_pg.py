"""PLAN_70 5.18: 실제 매니저 그래프의 초기·모델·도구 checkpoint privacy와 RLS."""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_agent import build_manager_agent, manager_agent_initial_input
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def _saver(pg_admin: Any) -> Any:
    setup = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    setup.conn.close()
    saver = build_graph_checkpointer(
        os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
        tenant_id=DB_TENANT_A,
        require_durable=True,
        run_setup=False,
    )
    try:
        yield saver
    finally:
        saver.conn.close()


@pytest.mark.parametrize("raw", ["123-45-67890", "010-1234-5678", "900101-1234567"])
def test_initial_input_model_and_tool_messages_are_masked_in_all_pg_rows(
    pg_admin: Any, _saver: Any, raw: str
) -> None:
    @tool("draft")
    def draft(text: str) -> str:
        """가림 대조를 위한 내부 도구입니다."""
        return f"도구 결과 {raw}, {text}"

    model = ScriptedChatModel(
        responses=[tool_call_message("draft", {"text": raw}), final_message(f"답변 {raw}")]
    )
    graph = build_manager_agent(
        build_container(store=InMemoryStore()),
        model=model,
        tools=[draft],
        profile_loader=lambda _: {},
        checkpointer=_saver,
    )
    thread_id = f"{DB_TENANT_A}:{uuid4()}"
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 120}
    graph.invoke(
        manager_agent_initial_input({"messages": [HumanMessage(content=f"초안 {raw}")]}),
        config=config,
        context=StoreOsContext(StoreId("store-1")),
    )
    checkpoints = list(_saver.list({"configurable": {"thread_id": thread_id}}))
    assert any(item.metadata["source"] == "input" for item in checkpoints)
    assert raw not in repr(checkpoints)
    json_rows = pg_admin.execute(
        "SELECT checkpoint::text,metadata::text FROM checkpoints WHERE thread_id=%s", (thread_id,)
    ).fetchall()
    blob_rows = pg_admin.execute(
        "SELECT blob FROM checkpoint_blobs WHERE thread_id=%s UNION ALL "
        "SELECT blob FROM checkpoint_writes WHERE thread_id=%s",
        (thread_id, thread_id),
    ).fetchall()
    assert json_rows and blob_rows
    assert raw not in repr(json_rows)
    assert all(
        raw.encode() not in bytes(row["blob"]) for row in blob_rows if row["blob"] is not None
    )
    assert (
        _saver.conn.execute("SELECT current_setting('app.tenant_id')").fetchone()["current_setting"]
        == DB_TENANT_A
    )

    other = build_graph_checkpointer(
        os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
        tenant_id=DB_TENANT_B,
        require_durable=True,
        run_setup=False,
    )
    try:
        assert other.get_tuple({"configurable": {"thread_id": thread_id}}) is None
    finally:
        other.conn.close()


def test_unprotected_pg_saver_control_really_retains_raw_initial_message(
    pg_admin: Any, _saver: Any
) -> None:
    from src.infrastructure.agents.apps import build_patrol_agent

    raw = "123-45-67890"
    graph = build_patrol_agent(
        build_container(store=InMemoryStore()),
        model=ScriptedChatModel(responses=[final_message()]),
        checkpointer=_saver,
    )
    thread_id = f"{DB_TENANT_A}:{uuid4()}"
    graph.invoke(
        {"messages": [HumanMessage(content=raw)]},
        config={"configurable": {"thread_id": thread_id}},
        context=StoreOsContext(StoreId("store-1")),
    )
    rows = pg_admin.execute(
        "SELECT blob FROM checkpoint_blobs WHERE thread_id=%s UNION ALL "
        "SELECT blob FROM checkpoint_writes WHERE thread_id=%s",
        (thread_id, thread_id),
    ).fetchall()
    assert any(raw.encode() in bytes(row["blob"]) for row in rows if row["blob"] is not None)
