"""현재 graph 상태 계약과 암호화 키 목록을 함께 제한합니다."""

from __future__ import annotations

from typing import Any
from uuid import UUID

PRIVATE_STATE_KEYS = frozenset(
    {
        "messages",
        "files",
        "manager_store_profile",
        "structured_response",
        "jump_to",
        "skills_metadata",
        "skills_load_errors",
        "_summarization_event",
    }
)


def validate_storage_payload(body: dict[str, Any]) -> None:
    """JSON AES allowlist 밖의 자유 필드를 run 저장소로 들이지 않습니다."""
    for name in ("input", "values"):
        value = body.get(name)
        if value is not None and (not isinstance(value, dict) or value.keys() - PRIVATE_STATE_KEYS):
            raise ValueError("unsupported graph state field")
    for name, allowed in (
        ("config", {"recursion_limit", "max_concurrency"}),
        ("context", {"store_id"}),
        ("command", {"resume"}),
    ):
        value = body.get(name)
        if value is not None and (not isinstance(value, dict) or value.keys() - allowed):
            raise ValueError("unsupported graph execution field")
    for name in ("recursion_limit", "max_concurrency"):
        value = (body.get("config") or {}).get(name)
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError("execution limits must be positive integers")
    context = body.get("context")
    if context is not None and "store_id" in context:
        UUID(context["store_id"])
    # Metadata is an ownership index. Native auth fills it from the source.
    if "metadata" in body:
        body["metadata"] = {}
