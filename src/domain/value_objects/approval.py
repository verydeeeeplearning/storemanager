"""Approval vocabulary and canonical payload hashing.

The durable runtime owns approval/outbox authority.  This module only names the
product approval contracts (A0/A1/A2) and hashes a payload with stable ordering so
an approved payload cannot be swapped.  `ExactApproval`, the immutable binding that
callback-style seams used, was removed in PLAN_70 Phase 2 along with those seams.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from src.domain.errors import InvalidValue


class ApprovalContract(StrEnum):
    """Product approval vocabulary; independent from autonomy/risk tiers."""

    A0 = "A0"
    A1 = "A1"
    A2 = "A2"


def canonical_payload_hash(payload: Mapping[str, Any]) -> str:
    """Hash a JSON-safe payload with stable ordering and no implicit coercion."""

    try:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise InvalidValue("approval payload는 canonical JSON이어야 함") from exc
    return hashlib.sha256(encoded).hexdigest()
