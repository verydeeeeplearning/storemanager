"""Synthetic local callback evidence only; no automatic external exporter."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

LOCK = threading.Lock()


def clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): clean(v)
            for k, v in value.items()
            if k not in {"configurable", "langgraph_auth_user"}
        }
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    if hasattr(value, "model_dump"):
        return clean(value.model_dump())
    return value if isinstance(value, (str, int, float, bool)) or value is None else str(value)


class Trace(BaseCallbackHandler):
    def __init__(self, path: Path, run_id: str, thread_id: str):
        self.path, self.source_run, self.thread_id = path, run_id, thread_id

    def save(self, event: str, kwargs: Any, **data: Any):
        row = {
            "at": datetime.now(UTC).isoformat(),
            "event": event,
            "source_run_id": self.source_run,
            "thread_id": self.thread_id,
            "run_id": str(kwargs.get("run_id")),
            "parent_run_id": str(kwargs["parent_run_id"]) if kwargs.get("parent_run_id") else None,
            **clean(data),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with LOCK, self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")

    def on_chain_start(self, serialized, inputs, **kwargs):
        self.save("chain_start", kwargs, name=kwargs.get("name"), inputs=inputs)

    def on_chain_end(self, outputs, **kwargs):
        self.save("chain_end", kwargs, outputs=outputs)

    def on_chain_error(self, error, **kwargs):
        self.save("chain_error", kwargs, error=str(error))

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self.save("model_start", kwargs, messages=messages)

    def on_llm_end(self, response, **kwargs):
        self.save(
            "model_end",
            kwargs,
            generations=[[g.message for g in row] for row in response.generations],
        )

    def on_llm_error(self, error, **kwargs):
        self.save("model_error", kwargs, error=str(error))

    def on_tool_start(self, serialized, input_str, **kwargs):
        self.save(
            "tool_start",
            kwargs,
            name=(serialized or {}).get("name"),
            arguments=kwargs.get("inputs") or input_str,
        )

    def on_tool_end(self, output, **kwargs):
        self.save("tool_end", kwargs, output=output)

    def on_tool_error(self, error, **kwargs):
        self.save("tool_error", kwargs, error=str(error))
