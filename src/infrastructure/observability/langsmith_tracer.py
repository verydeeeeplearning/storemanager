"""LangSmith trace adapter.

The adapter is intentionally thin: it honors env/config gating, then routes every
export through the domain trace privacy boundary before calling the LangSmith
client. Raw payloads never bypass ``prepare_trace_export``.
"""

from __future__ import annotations

from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.interfaces.ports import ObservabilityEnvelope
from src.domain.services.observability import prepare_trace_export


class LangSmithTracer:
    """Record ObservabilityEnvelope metadata as a LangSmith run."""

    def __init__(self, *, client: Any | None = None, enabled: bool = False) -> None:
        self._client = client
        self._enabled = enabled

    def record_run(
        self,
        envelope: ObservabilityEnvelope,
        payload: dict[str, Any] | None = None,
        *,
        tenant_trace_enabled: bool = True,
    ) -> bool:
        """Record one run after the shared redaction and trace policy gate."""
        if not self._enabled or self._client is None:
            return False
        projection = prepare_trace_export(
            envelope, payload, tenant_trace_enabled=tenant_trace_enabled
        )
        if not projection["external_export"]:
            return False

        extra = dict(projection["attributes"])
        if projection["payload"] is not None:
            extra["payload.redacted"] = projection["payload"]
        run_id = uuid5(
            NAMESPACE_URL,
            f"store-os:langsmith:{envelope.tenant_id}:{envelope.run_id}:{envelope.span_id}",
        )
        parent_run_id = (
            uuid5(
                NAMESPACE_URL,
                f"store-os:langsmith:{envelope.tenant_id}:{envelope.run_id}:"
                f"{envelope.parent_span_id}",
            )
            if envelope.parent_span_id is not None
            else None
        )
        self._client.create_run(
            name=envelope.event_name,
            inputs={},
            run_id=run_id,
            parent_run_id=parent_run_id,
            run_type="chain",
            extra=extra,
        )
        return True
