"""Immutable approval binding used by legacy pure effect seams.

The durable runtime still owns approval/outbox authority.  This value object only
prevents an approved payload from being swapped before a callback-style seam is
retired or placed behind that runtime.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from src.domain.errors import InvalidValue

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ApprovalContract(StrEnum):
    """Product approval vocabulary; independent from autonomy/risk tiers."""

    A0 = "A0"
    A1 = "A1"
    A2 = "A2"


@dataclass(frozen=True)
class ExactApproval:
    """One approval bound to one tenant, target and canonical payload."""

    approval_ref: str
    contract: ApprovalContract
    tenant_id: str
    target_kind: str
    target_id: str
    payload_hash: str

    def __post_init__(self) -> None:
        for value, label in (
            (self.approval_ref, "approval_ref"),
            (self.tenant_id, "tenant_id"),
            (self.target_kind, "target_kind"),
            (self.target_id, "target_id"),
        ):
            if not value.strip():
                raise InvalidValue(f"{label} 필수")
        if not _SHA256.fullmatch(self.payload_hash):
            raise InvalidValue("payload_hash는 lowercase sha256이어야 함")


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
