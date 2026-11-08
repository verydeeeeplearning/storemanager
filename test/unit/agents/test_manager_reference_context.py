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


def test_selected_task_context_refreshes_only_after_the_current_run_guard():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    calls, selected, seen = [], ["collaborative"], []
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 21, tzinfo=UTC),
        assert_runnable=lambda: calls.append("guard"),
        task_context_loader=lambda: calls.append("task") or selected[0],
    )
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert calls == ["guard", "task"] and "collaborative" in seen[-1].system_message.text
    selected[0] = "autonomous"
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert "autonomous" in seen[-1].system_message.text


def test_reference_context_uses_source_korean_date_and_fresh_approved_memory():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    calls = []
    memory = ["승인한 운영 규칙입니다."]
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC),
        assert_runnable=lambda: calls.append("guard"),
        memory_loader=lambda _query: calls.append("memory") or memory[0],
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
        memory_loader=lambda _query: calls.append("memory") or "",
    )
    with pytest.raises(PermissionDenied):
        layer.wrap_model_call(request(), lambda value: calls.append("model"))
    assert calls == []


def test_task_interaction_is_refreshed_for_each_model_call_without_changing_authority():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    selected = ['{"mode":"collaborative","version":1}']
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime.now(UTC),
        assert_runnable=lambda: None,
        interaction_loader=lambda: selected[0],
    )
    seen = []
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert '"mode":"collaborative"' in seen[-1].system_message.text
    selected[0] = '{"mode":"autonomous","version":2}'
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert '"version":2' in seen[-1].system_message.text
    assert '"mode":"collaborative"' not in seen[-1].system_message.text
    assert "권한이나 예산을 늘리지" in seen[-1].system_message.text
    assert seen[-1].messages == request().messages


def test_current_delegations_are_read_fresh_on_every_model_call():
    """새 worker나 재접속에서도 같은 현재 규칙이 모델 문맥에 들어간다(AUTO-05)."""
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    state = ['{"delegations":[{"state":"not_delegated"}]}']
    calls = []
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC),
        assert_runnable=lambda: calls.append("guard"),
        delegation_loader=lambda: calls.append("delegation") or state[0],
    )
    seen = []
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert calls == ["guard", "delegation"]
    assert "<operating_delegations>" in seen[-1].system_message.text
    assert "not_delegated" in seen[-1].system_message.text
    state[0] = '{"delegations":[{"state":"delegated"}]}'
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert '"state":"delegated"' in seen[-1].system_message.text
    assert "not_delegated" not in seen[-1].system_message.text


def test_the_context_says_unlisted_actions_are_not_delegated_and_memory_is_not_authority():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC),
        assert_runnable=lambda: None,
        delegation_loader=lambda: "{}",
    )
    seen = []
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    text = seen[-1].system_message.text
    assert "위임됨으로 표시되지 않은 행동은 위임되지 않았습니다" in text


def test_without_a_delegation_loader_the_block_is_omitted():
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC), assert_runnable=lambda: None
    )
    seen = []
    layer.wrap_model_call(request(), lambda value: seen.append(value))
    assert "operating_delegations" not in seen[-1].system_message.text


def test_the_memory_loader_receives_the_owners_latest_message_as_the_question():
    """기억 선택은 점주의 현재 질문으로 한다. 도구 결과나 모델 문장으로 하지 않는다."""
    from langchain_core.messages import AIMessage, ToolMessage
    from src.infrastructure.agents.middleware.manager_reference_context import (
        ManagerReferenceContextMiddleware,
    )

    asked = []
    layer = ManagerReferenceContextMiddleware(
        prepared_at=datetime(2026, 10, 8, 16, tzinfo=UTC),
        assert_runnable=lambda: None,
        memory_loader=lambda query: asked.append(query) or "",
    )
    plain = request()
    layer.wrap_model_call(plain, lambda value: None)
    later = plain.override(
        messages=[
            HumanMessage(content="라떼 원가 알려줘"),
            AIMessage(content="", tool_calls=[{"name": "x", "args": {}, "id": "c1"}]),
            ToolMessage(content="도구가 돌려준 긴 결과", tool_call_id="c1"),
        ]
    )
    layer.wrap_model_call(later, lambda value: None)
    nobody = plain.override(messages=[AIMessage(content="혼잣말")])
    layer.wrap_model_call(nobody, lambda value: None)
    assert asked == ["오늘 자료를 확인해 주세요.", "라떼 원가 알려줘", None]
