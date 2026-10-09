"""Approved memory and the source clock are refreshed only after current authority checks."""

from datetime import UTC, datetime

import pytest
from langchain.agents.middleware.types import ModelRequest
from langchain_core.messages import HumanMessage, SystemMessage
from src.domain.errors import PermissionDenied

from test.support.models import ScriptedChatModel, final_message


def request():
    return ModelRequest(
        model=ScriptedChatModel(responses=[final_message("ok")], calls=[]),
        messages=[HumanMessage(content="오늘 자료를 확인해 주세요.")],
        system_message=SystemMessage(content="매니저입니다."),
        state={"messages": []},
        runtime=None,
    )


def test_reference_context_uses_source_korean_date_and_fresh_approved_memory():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    calls = []
    memory = ["승인한 운영 규칙입니다."]
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC),
        assert_runnable=lambda: calls.append("guard"),
        memory_loader=lambda: calls.append("memory") or memory[0],
    )
    seen = []
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert calls == ["guard", "memory"]
    assert "2026-10-09" in seen[-1].system_message.text
    assert "Asia/Seoul" in seen[-1].system_message.text
    assert "승인한 운영 규칙입니다." in seen[-1].system_message.text
    memory[0] = ""
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert "승인한 운영 규칙입니다." not in seen[-1].system_message.text
    assert seen[-1].messages[0].content == "오늘 자료를 확인해 주세요."


def test_revoked_run_reads_no_memory_and_calls_no_model():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    def denied():
        raise PermissionDenied("revoked")

    calls = []
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime.now(UTC),
        assert_runnable=denied,
        memory_loader=lambda: calls.append("memory") or "",
    )
    with pytest.raises(PermissionDenied):
        layer.wrap_model_call(request(), lambda value: calls.append("model"))
    assert calls == []
