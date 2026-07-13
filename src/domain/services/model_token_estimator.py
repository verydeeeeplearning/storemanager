"""Versioned conservative token estimate used before model egress."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

INPUT_TOKEN_ESTIMATOR_VERSION = "utf8-json-bytes-v1"
OUTPUT_TOKEN_ESTIMATOR_VERSION = "utf8-text-bytes-v1"


def estimate_input_tokens(payload: Mapping[str, Any]) -> tuple[str, int]:
    """Return the estimator version and a tokenizer-free UTF-8 byte upper bound."""
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return INPUT_TOKEN_ESTIMATOR_VERSION, len(canonical)


def estimate_output_tokens(text: str) -> tuple[str, int]:
    """Return a tokenizer-free UTF-8 byte upper bound for generated text."""
    return OUTPUT_TOKEN_ESTIMATOR_VERSION, len(text.encode("utf-8"))
