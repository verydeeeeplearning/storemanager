"""Private non-work outcomes; clarification and unsupported never create accepted work."""

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal, get_args

from src.domain.entities.manager_intelligence import ManagerMissingInput, ManagerWorkload
from src.domain.entities.manager_intent import ManagerIntentKind, intent_json_metadata
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import _aware, _digest, _integer, _uuid
from src.domain.errors import InvalidValue

ItemResultDisposition = Literal["unsupported", "clarification"]
ItemResultReason = Literal[
    "unsupported", "owner_not_wired", "target_required", "details_required", "evidence_required"
]
"""`owner_not_wired`: a confident supported question, responsibility, change or stop item whose
owner is not wired yet. Only this item closes explicitly, so the whole message never waits
forever (M1 gate)."""
_UNSUPPORTED_REASONS: tuple[ItemResultReason, ...] = ("unsupported", "owner_not_wired")


@dataclass(frozen=True, slots=True)
class ManagerMessageItemResult:
    tenant_id: str
    conversation_id: str
    message_id: str
    owner_actor_id: str
    claim_generation: int
    item_index: int
    kind: ManagerIntentKind
    workload: ManagerWorkload
    disposition: ItemResultDisposition
    reason_code: ItemResultReason
    missing_inputs: tuple[ManagerMissingInput, ...]
    basis: tuple[ManagerActionBasis, ...]
    input_sha256: str
    producer_run_id: str
    producer_run_version: int
    evidence_id: str | None
    created_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for name in (
            "tenant_id",
            "conversation_id",
            "message_id",
            "owner_actor_id",
            "producer_run_id",
        ):
            _uuid(getattr(self, name), name)
        _integer(self.claim_generation, "item result generation", 1)
        _integer(self.item_index, "item result index", 0)
        _integer(self.producer_run_version, "item result producer version", 0)
        _digest(self.input_sha256, "item result input digest")
        if (
            self.item_index > 19
            or not isinstance(self.kind, ManagerIntentKind)
            or self.workload not in get_args(ManagerWorkload)
        ):
            raise InvalidValue("item result requires bounded canonical classification")
        if self.disposition not in get_args(ItemResultDisposition) or (
            self.reason_code not in get_args(ItemResultReason)
        ):
            raise InvalidValue("item result cannot claim work acceptance or completion")
        if (
            not isinstance(self.missing_inputs, tuple)
            or len(self.missing_inputs) > 7
            or len(set(self.missing_inputs)) != len(self.missing_inputs)
            or any(m not in get_args(ManagerMissingInput) for m in self.missing_inputs)
        ):
            raise InvalidValue("item result missing inputs must be bounded and typed")
        if (
            not isinstance(self.basis, tuple)
            or not self.basis
            or any(not isinstance(b, ManagerActionBasis) for b in self.basis)
        ):
            raise InvalidValue("item result requires actual private source evidence")
        if self.evidence_id is not None:
            _uuid(self.evidence_id, "item result evidence")
        ownerless = self.reason_code == "owner_not_wired"
        if (
            self.disposition == "unsupported"
            and (
                self.reason_code not in _UNSUPPORTED_REASONS
                or (self.workload == "unsupported") == ownerless
                or (ownerless and self.kind is ManagerIntentKind.TASK)
                or self.missing_inputs
                or self.evidence_id
            )
            or self.disposition == "clarification"
            and (self.reason_code in _UNSUPPORTED_REASONS or not self.missing_inputs)
            or self.reason_code == "target_required"
            and self.missing_inputs != ("input:target",)
            or self.reason_code == "details_required"
            and self.missing_inputs != ("input:human_decision",)
            or (self.reason_code == "evidence_required") != (self.evidence_id is not None)
        ):
            raise InvalidValue("item result disposition differs from its evidence/inputs")
        _aware(self.created_at, "item result creation")
        _aware(self.expires_at, "item result expiry")
        if self.expires_at <= self.created_at:
            raise InvalidValue("item result requires live finite retention")


def item_result_payload(result: ManagerMessageItemResult) -> dict[str, object]:
    """The exact stored payload; the database rejects any key outside this shape."""
    return json.loads(json.dumps(asdict(result), default=intent_json_metadata))
