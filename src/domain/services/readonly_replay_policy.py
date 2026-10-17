"""읽기 전용 replay가 허용하는 도구 이름과 Engine preview 노출 판정 (PLAN_71 P71-C07).

이 모듈은 외부 라이브러리를 쓰지 않는 순수 규칙입니다. 그래프 조립(`infrastructure/agents`)과
평가 쪽 의미 대조(`infrastructure/evaluation`)가 같은 목록을 보도록 한곳에 둡니다.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES

READ_TOOL_NAMES = frozenset(MANAGER_TOOL_NAMES)
# 에이전트 저장소(상태)만 읽는 프레임워크 도구와 하위 에이전트 호출입니다.
FRAMEWORK_READ_TOOLS = frozenset({"ls", "read_file", "glob", "grep", "write_todos", "task"})
# 프레임워크가 항상 등록하지만 replay에서는 실행하지 않는 도구입니다.
# 가드와 파일 권한이 이중으로 막습니다.
FRAMEWORK_BLOCKED_TOOLS = frozenset({"write_file", "edit_file", "delete", "execute"})
ALLOWED_TOOL_NAMES = READ_TOOL_NAMES | FRAMEWORK_READ_TOOLS


class ReplayDisposition(StrEnum):
    ENGINE_PREVIEW = "engine_preview"
    TRACE_DIAGNOSIS_ONLY = "trace_diagnosis_only"


@dataclass(frozen=True)
class ReplayDecision:
    disposition: ReplayDisposition
    reasons: tuple[str, ...] = field(default=())


def replay_disposition(tool_names: Iterable[str]) -> ReplayDecision:
    """원본 run이 쓴 도구로 Engine preview 노출 여부를 정합니다. 읽기 도구만 쓴 run만 노출합니다."""
    outside = sorted(set(tool_names) - ALLOWED_TOOL_NAMES)
    if outside:
        return ReplayDecision(
            ReplayDisposition.TRACE_DIAGNOSIS_ONLY, tuple(f"non_read_tool:{n}" for n in outside)
        )
    return ReplayDecision(ReplayDisposition.ENGINE_PREVIEW)
