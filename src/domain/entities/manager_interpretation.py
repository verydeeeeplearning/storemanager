"""Private classification checkpoint, never a draft, accepted job or business decision."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domain.entities.manager_intelligence import ManagerInterpretationItem
from src.domain.entities.manager_responsibility import ManagerWorkScope, _aware, _integer, _uuid
from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class ManagerInterpretationSnapshot:
    scope: ManagerWorkScope
    conversation_id: str
    message_id: str
    owner_actor_id: str
    claim_generation: int
    input_sha256: str
    producer_run_id: str
    producer_run_version: int
    items: tuple[ManagerInterpretationItem, ...]
    created_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("classification requires a canonical scope")
        for field in ("conversation_id", "message_id", "owner_actor_id"):
            _uuid(getattr(self, field), field)
        _integer(self.claim_generation, "claim generation", 1)
        _integer(self.producer_run_version, "producer version", 0)
        if not isinstance(self.producer_run_id, str) or not 1 <= len(self.producer_run_id) <= 200:
            raise InvalidValue("classification requires a bounded producer")
        if not re.fullmatch(r"[0-9a-f]{64}", self.input_sha256):
            raise InvalidValue("classification requires a canonical input digest")
        if (
            not isinstance(self.items, tuple)
            or not 1 <= len(self.items) <= 20
            or any(not isinstance(item, ManagerInterpretationItem) for item in self.items)
        ):
            raise InvalidValue("classification requires bounded typed items")
        _aware(self.created_at, "classification time")
        _aware(self.expires_at, "classification expiry")
        if self.expires_at <= self.created_at:
            raise InvalidValue("classification requires live finite retention")

    @property
    def reference(self) -> str:
        return f"manager-interpretation:{self.message_id}:{self.claim_generation}"


@dataclass(frozen=True, slots=True)
class ManagerMessageContinuation:
    """Requested planning runs and explicit pending items; never a completed message."""

    status: Literal["waiting", "failed", "plans_requested", "items_pending"]
    planning_runs: tuple[tuple[int, str], ...] = ()
    pending_items: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in {"waiting", "failed", "plans_requested", "items_pending"}:
            raise InvalidValue("unknown message continuation status")
        if not isinstance(self.planning_runs, tuple) or not isinstance(self.pending_items, tuple):
            raise InvalidValue("message continuation requires immutable item lists")
        indexes = []
        for pair in self.planning_runs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise InvalidValue("message continuation requires indexed run references")
            index, run_id = pair
            _integer(index, "planning item index", 0)
            _uuid(run_id, "planning run reference")
            indexes.append(index)
        for index in self.pending_items:
            _integer(index, "pending item index", 0)
            indexes.append(index)
        if len(indexes) > 20 or len(set(indexes)) != len(indexes) or any(i > 19 for i in indexes):
            raise InvalidValue("message continuation items must be bounded and disjoint")
        if len({run_id for _, run_id in self.planning_runs}) != len(self.planning_runs):
            raise InvalidValue("message continuation requires distinct item runs")
        if (
            self.status in {"waiting", "failed"}
            and indexes
            or self.status == "plans_requested"
            and (not self.planning_runs or self.pending_items)
            or self.status == "items_pending"
            and not self.pending_items
        ):
            raise InvalidValue("message continuation status differs from its items")
