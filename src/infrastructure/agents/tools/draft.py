"""초안 툴 — `draft`.

초안은 바깥으로 나가지 않으므로 저위험이다 — 사람 승인 없이 누구나 쓴다(patrol도
concierge도). 초안을 실제로 집행하는 것은 `execute`(HITL 뒤)의 몫이다.
"""

from __future__ import annotations

from typing import Final

from langchain_core.tools import BaseTool, StructuredTool

DRAFT_TOOL: Final = "draft"

_DESCRIPTION = """\
안내문·메시지 초안을 만듭니다. 초안은 바깥으로 나가지 않으니 자유롭게 쓰십시오.
실제 게시·전달은 execute로 사장님 승인을 거쳐야 합니다.
"""


def build_draft_tool() -> BaseTool:
    """초안 툴. 부작용이 없어 승인 경계가 필요 없다."""

    def draft(title: str, body: str) -> str:
        return f"[초안] {title}\n{body}"

    return StructuredTool.from_function(func=draft, name=DRAFT_TOOL, description=_DESCRIPTION)
