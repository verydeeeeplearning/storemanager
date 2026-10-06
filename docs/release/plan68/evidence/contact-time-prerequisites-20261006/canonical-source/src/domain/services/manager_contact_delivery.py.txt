"""Exact reviewed inquiry steps; no approval, current access or dispatch authority.

The product/source reader must supply actual eligible recipients and frozen source
bindings. The existing saga canonicalizer must retain explicit start times before
these steps may be materialized. Inquiry is separate from schedule publication.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSenderKind,
)
from src.domain.value_objects.approval import canonical_payload_hash

INQUIRY_POLICY_TOOL = "schedule_vacancy_inquire"
CONTACT_DELIVERY_TOOL = "manager_vacancy_contact"
CONTACT_DELIVERY_SCHEMA = "schema:manager-vacancy-contact:v1"


def canonical_uuid(value: str, label: str) -> None:
    try:
        valid = isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        valid = False
    if not valid:
        raise InvalidValue(f"{label} requires a canonical UUID")


def utc(value: datetime | None) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("followup must have an explicit timezone")
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class ContactDeliveryStep:
    preparation_id: str
    tenant_id: str
    store_id: str
    vacancy_id: str
    recipient_id: str
    phase: str
    not_before: datetime
    contact: ContactScope = field(repr=False)

    def __post_init__(self) -> None:
        for label in ["preparation_id", "tenant_id", "store_id", "vacancy_id", "recipient_id"]:
            canonical_uuid(getattr(self, label), label)
        if (
            not isinstance(self.contact, ContactScope)
            or self.recipient_id not in self.contact.recipient_ids
        ):
            raise InvalidValue("delivery step must keep its exact reviewed recipient")
        contact = self.contact
        if (
            contact.purpose is not ContactPurpose.TRANSACTIONAL_INFORMATION
            or contact.channel is not ContactChannel.APP
            or contact.sender.kind is not ContactSenderKind.HUMAN
        ):
            raise PermissionDenied("delivery step cannot widen reviewed human APP information")
        if (
            contact.initial_count != 1
            or contact.followup_count not in {0, 1}
            or len(contact.recipient_ids) > 10
            or len(contact.message) > 2000
        ):
            raise InvalidValue("delivery step exceeds the bounded contact contract")
        object.__setattr__(self, "not_before", utc(self.not_before))
        if self.phase == "initial":
            if self.not_before != contact.window_start:
                raise InvalidValue("initial contact must preserve the reviewed window start")
        elif self.phase == "followup":
            if (
                contact.followup_count != 1
                or contact.followup_at is None
                or self.not_before != contact.followup_at
                or not contact.window_start < self.not_before < contact.window_end
            ):
                raise InvalidValue("followup must preserve its exact reviewed bounded count/window")
        else:
            raise InvalidValue("contact phase must be initial or followup")

    def to_payload(self) -> dict[str, Any]:
        return {
            "kind": "manager_vacancy_contact",
            "preparation_id": self.preparation_id,
            "tenant_id": self.tenant_id,
            "store_id": self.store_id,
            "vacancy_id": self.vacancy_id,
            "recipient_id": self.recipient_id,
            "phase": self.phase,
            "purpose": self.contact.purpose.value,
            "channel": self.contact.channel.value,
            "message": self.contact.message,
            "sender": self.contact.sender.to_payload(),
            "not_before": self.not_before.isoformat(),
            "execute_before": self.contact.window_end.isoformat(),
            "expected_cost_krw": 0,
        }

    def to_step(self, index: int) -> dict[str, Any]:
        # Each recipient has its own approved start time. Initial visibility and
        # reply exclusion are rechecked by the handler, not guessed from sequence.
        return {
            "step_kind": "notify",
            "tool_name": CONTACT_DELIVERY_TOOL,
            "tool_schema_hash": CONTACT_DELIVERY_SCHEMA,
            "risk_tier": "R3",
            "target_ref": f"staff:{self.recipient_id}",
            "payload_ref": (
                f"state:manager_vacancy_contact_preparations:{self.preparation_id}:step:{index}"
            ),
            "payload_hash": canonical_payload_hash(self.to_payload()),
            "idempotency_key": (
                f"manager-contact:{self.preparation_id}:{self.recipient_id}:{self.phase}"
            ),
            "precondition_step_ids": [],
            "not_before": self.not_before.isoformat(),
            "execute_before": self.contact.window_end.isoformat(),
            "max_attempts": 1,
        }


def inquiry_steps(
    *,
    preparation_id: str,
    tenant_id: str,
    store_id: str,
    vacancy_id: str,
    contact: ContactScope,
    followup_at: datetime | None,
) -> tuple[ContactDeliveryStep, ...]:
    for label, value in [
        ("preparation_id", preparation_id),
        ("tenant_id", tenant_id),
        ("store_id", store_id),
        ("vacancy_id", vacancy_id),
    ]:
        canonical_uuid(value, label)
    if not isinstance(contact, ContactScope):
        raise InvalidValue("inquiry requires the exact typed contact scope")
    if (
        contact.purpose is not ContactPurpose.TRANSACTIONAL_INFORMATION
        or contact.channel is not ContactChannel.APP
        or contact.sender.kind is not ContactSenderKind.HUMAN
    ):
        raise PermissionDenied("this product inquiry supports reviewed human APP information only")
    if contact.initial_count != 1 or contact.followup_count not in {0, 1}:
        raise InvalidValue("inquiry requires initial1 and reviewed followup0/1")
    if len(contact.recipient_ids) > 10 or len(contact.message) > 2000:
        raise InvalidValue("inquiry exceeds the existing bounded candidate/message surface")
    if contact.followup_count == 0 and followup_at is not None:
        raise InvalidValue("a zero-followup review cannot carry a followup time")
    if contact.followup_count == 1:
        followup_at = utc(followup_at)
        if contact.followup_at is None or followup_at != contact.followup_at:
            raise InvalidValue("followup must match its exact publicly reviewed instant")
        if not contact.window_start < followup_at < contact.window_end:
            raise InvalidValue("followup must fit strictly within its reviewed contact window")
    initial = tuple(
        ContactDeliveryStep(
            preparation_id,
            tenant_id,
            store_id,
            vacancy_id,
            recipient,
            "initial",
            contact.window_start,
            contact,
        )
        for recipient in contact.recipient_ids
    )
    followups = (
        ()
        if followup_at is None
        else tuple(
            ContactDeliveryStep(
                preparation_id,
                tenant_id,
                store_id,
                vacancy_id,
                recipient,
                "followup",
                followup_at,
                contact,
            )
            for recipient in contact.recipient_ids
        )
    )
    return initial + followups
