"""Recognize reserved inquiry envelopes even when their public scope is missing."""

from collections.abc import Mapping
from typing import Any

from src.domain.services.manager_contact_delivery import CONTACT_DELIVERY_TOOL, INQUIRY_POLICY_TOOL


def is_manager_contact_approval(value: Mapping[str, Any]) -> bool:
    steps = value.get("aggregate_steps")
    return (
        value.get("manager_contact_preview") is not None
        or value.get("manager_contact_semantic_hash") is not None
        or str(value.get("preview_ref", "")).startswith("manager-contact:")
        or value.get("tool_name") == INQUIRY_POLICY_TOOL
        or value.get("target_kind") == INQUIRY_POLICY_TOOL
        or (
            isinstance(steps, list)
            and any(
                isinstance(step, Mapping) and step.get("tool_name") == CONTACT_DELIVERY_TOOL
                for step in steps
            )
        )
    )
