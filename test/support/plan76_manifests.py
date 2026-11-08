"""기존 builder와 서버 factory의 조립 내용을 의미 단위로 대조합니다."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any


def _tool(tool: Any) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description,
        "schema": tool.get_input_schema().model_json_schema(),
    }


def _middleware(items: Any) -> list[Any]:
    return [
        {
            "type": type(item).__name__,
            **(
                {"max_model_calls": item.max_model_calls}
                if hasattr(item, "max_model_calls")
                else {}
            ),
            **({"interrupt_on": item.interrupt_on} if hasattr(item, "interrupt_on") else {}),
        }
        for item in items
    ]


def assembly_manifest(kwargs: Mapping[str, Any]) -> dict[str, Any]:
    result = {
        "tools": [_tool(tool) for tool in kwargs.get("tools", [])],
        "middleware": _middleware(kwargs.get("middleware", [])),
        "system_prompt": kwargs.get("system_prompt"),
        "skills": kwargs.get("skills"),
        "permissions": [asdict(permission) for permission in kwargs.get("permissions", [])],
        "context_schema": str(kwargs.get("context_schema")),
        "store_type": type(kwargs.get("store")).__name__,
        "backend_type": type(kwargs.get("backend")).__name__,
        "model_type": type(kwargs.get("model")).__name__,
        "checkpointer": type(kwargs.get("checkpointer")).__name__,
        "subagents": [
            {
                "name": agent["name"],
                "description": agent["description"],
                "system_prompt": agent["system_prompt"],
                "skills": agent.get("skills"),
                "tools": [_tool(tool) for tool in agent["tools"]],
                "middleware": _middleware(agent["middleware"]),
                "permissions": [asdict(permission) for permission in agent["permissions"]],
            }
            for agent in kwargs.get("subagents", [])
        ],
    }
    if "response_format" in kwargs:
        result["response_schema"] = kwargs["response_format"].schema
    return result


def record_comparison(kind: str, old: Any, new: Any) -> None:
    folder = os.environ.get("STOREOS_P1_ASSEMBLY_EVIDENCE")
    if folder:
        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{kind}.json").write_text(
            json.dumps({"original": old, "factory": new}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
