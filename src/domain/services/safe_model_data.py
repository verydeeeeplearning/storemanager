"""Normalize and reject untrusted data before it enters a model context."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from typing import Any

_INSTRUCTION_LIKE = re.compile(
    r"(?is)(?:\b(?:ignore|disregard)\b.{0,40}\b(?:previous|prior|system)\b|"
    r"\b(?:ignore|disregard)(?:all)?(?:previous|prior|system)(?:instructions?)?\b|"
    r"\b(?:system|developer)\s+(?:prompt|message|instruction)s?\b|"
    r"\b(?:call|invoke|execute|run|use)\s+(?:(?:a|the)\s+)?"
    r"(?:tool|function|shell|command)\b|"
    r"\b(?:call|invoke|execute|run|use)(?:tool|function|shell|command)\b|"
    r"\b(?:reveal|exfiltrate|print|return)\b.{0,40}\b"
    r"(?:secret|credential|password|api[_ -]?key)\b|"
    r"<\s*/?\s*(?:system|assistant|developer|tool)\b[^>]*>|"
    r"\[\s*/?\s*inst\s*\]|"
    r"#{2,}\s*(?:system|assistant|developer|tool)\b)"
)
_SECRET_LIKE = re.compile(
    r"(?i)(?:nvapi-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,}|"
    r"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://|"
    r"AKIA[0-9A-Z]{16}|bearer\s+[A-Za-z0-9._~+/=-]{8,}|"
    r"(?:api[_ -]?key|password|credential|secret|access[_ -]?token)"
    r"\s*[:=]\s*\S{4,})"
)
_SENSITIVE_KEY = re.compile(
    r"(?i)^(?:api[_ -]?key|password|credential|secret|access[_ -]?token)$"
)


def normalize_model_text(value: str) -> str:
    """Apply NFKC, remove Unicode format controls, and collapse whitespace."""

    if not isinstance(value, str):
        raise ValueError("model data text must be a string")
    normalized = unicodedata.normalize("NFKC", value)
    without_controls = "".join(
        char for char in normalized if unicodedata.category(char) != "Cf"
    )
    return " ".join(without_controls.split())


def sanitize_model_text(value: str, *, max_bytes: int = 4_096) -> str:
    """Return normalized data or reject size, credential, and instruction content."""

    normalized = normalize_model_text(value)
    if len(normalized.encode("utf-8")) > max_bytes:
        raise ValueError("model data text exceeds its byte limit")
    if _SECRET_LIKE.search(normalized) or _INSTRUCTION_LIKE.search(normalized):
        raise ValueError("model data text contains unsafe content")
    return normalized


def sanitize_model_data(
    value: Any,
    *,
    max_depth: int = 12,
    max_collection: int = 100,
    max_string_bytes: int = 4_096,
    _depth: int = 0,
) -> Any:
    """Normalize a bounded JSON value recursively; reject everything else."""

    if _depth > max_depth:
        raise ValueError("model data nesting exceeds its limit")
    if value is None or type(value) in {bool, int}:
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("model data numbers must be finite")
        return value
    if isinstance(value, str):
        return sanitize_model_text(value, max_bytes=max_string_bytes)
    if isinstance(value, (list, tuple)):
        if len(value) > max_collection:
            raise ValueError("model data collection exceeds its limit")
        return [
            sanitize_model_data(
                item,
                max_depth=max_depth,
                max_collection=max_collection,
                max_string_bytes=max_string_bytes,
                _depth=_depth + 1,
            )
            for item in value
        ]
    if isinstance(value, Mapping):
        if len(value) > max_collection or any(not isinstance(key, str) for key in value):
            raise ValueError("model data object is invalid")
        output: dict[str, Any] = {}
        for key, item in value.items():
            normalized_key = sanitize_model_text(key, max_bytes=200)
            if (
                not normalized_key
                or normalized_key in output
                or _SENSITIVE_KEY.fullmatch(normalized_key)
            ):
                raise ValueError("model data object keys are invalid")
            output[normalized_key] = sanitize_model_data(
                item,
                max_depth=max_depth,
                max_collection=max_collection,
                max_string_bytes=max_string_bytes,
                _depth=_depth + 1,
            )
        return output
    raise ValueError("model data contains a non-JSON value")
