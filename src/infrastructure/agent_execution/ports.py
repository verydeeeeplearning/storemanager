"""서버 조립이 소유하는 기존 모델·도구 포트. 요청에서 정책이나 예산을 만들지 않습니다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import ToolMessage

from src.domain.interfaces.ports import ModelGatewayPort, ModelRequest, RunContext


@dataclass(frozen=True)
class RuntimePorts:
    context: RunContext
    model_gateway: ModelGatewayPort
    model_templates: Mapping[str, ModelRequest]
    model_schemas: tuple[Mapping[str, Any], ...]
    tool_schemas: Mapping[str, Mapping[str, Any]]
    invoke_tool: Callable[[str, Mapping[str, Any], str], ToolMessage]
