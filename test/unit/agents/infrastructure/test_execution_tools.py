"""집행·초안 툴.

설계서 §7: 초안(draft)은 저위험이라 누구나 쓴다. 집행(execute)은 사람 승인
경계가 필요해 concierge에서 HITL로 감싼다. 여기서는 툴 자체의 동작만 본다 —
HITL 배선은 앱 테스트에서 확인한다.
"""

from typing import Any

from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.tools.draft import DRAFT_TOOL, build_draft_tool
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL, build_execute_tool


class RecordingExecutor:
    def __init__(self) -> None:
        self.calls: list[tuple[StoreId, str, str]] = []

    def execute(self, store_id: StoreId, action: str, detail: str) -> str:
        self.calls.append((store_id, action, detail))
        return f"실행됨: {action}"


class TestExecuteTool:
    def test_name_is_stable_for_hitl_matching(self) -> None:
        # HITL은 이름으로 매칭한다 — 이름이 바뀌면 승인 경계가 새어나간다.
        assert build_execute_tool(RecordingExecutor()).name == EXECUTE_TOOL

    def test_delegates_to_the_executor(self) -> None:
        executor = RecordingExecutor()
        tool = build_execute_tool(executor)
        result = tool.invoke(
            {"action": "게시", "detail": "영업시간 안내문 게시", "store_id": "store-001"}
        )
        assert executor.calls == [(StoreId("store-001"), "게시", "영업시간 안내문 게시")]
        assert "실행됨" in str(result)


class TestDraftTool:
    def test_name_is_stable(self) -> None:
        assert build_draft_tool().name == DRAFT_TOOL

    def test_draft_marks_the_text_as_a_draft(self) -> None:
        result: Any = build_draft_tool().invoke({"title": "안내문", "body": "영업시간 변경"})
        assert "안내문" in str(result)
        assert "영업시간 변경" in str(result)
