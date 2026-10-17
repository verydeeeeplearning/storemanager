"""직원 연락 native 승인 단계 (PLAN_70 7.4). 승인, 현재 권한, 발송 권한을 만들지 않는다.

옛 `manager_contact_delivery`의 단계는 사람이 준비한 peo01 run과 `manager_vacancy_contact` 도구에
묶인다. native 연락은 자율형 매니저 run이 준비하므로 별도 도구 이름과 스키마 해시를 쓴다. 단계의
`not_before`는 검토된 연락 시작 시각이며, 22:00~08:00 보류가 이 값을 바꾸지 않는다(결정 7).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_delivery import canonical_uuid, utc
from src.domain.services.manager_contact_preview import ContactScope
from src.domain.services.staff_contact_binding import StaffContactApprovalPreview
from src.domain.value_objects.approval import canonical_payload_hash

STAFF_CONTACT_PREPARE_TOOL: Final = "manager_prepare_staff_contact"
"""모델이 부르는 준비 도구이자 승인 요청의 `target_kind`다. 외부 효과가 없다."""
STAFF_CONTACT_DELIVERY_TOOL: Final = "manager_staff_contact"
"""승인 뒤 saga가 실행하는 단계 도구다."""
STAFF_CONTACT_DELIVERY_SCHEMA: Final = "schema:manager-staff-contact:v1"


@dataclass(frozen=True, slots=True)
class StaffContactDeliveryStep:
    preparation_id: str
    recipient_id: str
    not_before: datetime
    contact: ContactScope = field(repr=False)

    def __post_init__(self) -> None:
        canonical_uuid(self.preparation_id, "preparation_id")
        canonical_uuid(self.recipient_id, "recipient_id")
        if not isinstance(self.contact, ContactScope) or self.recipient_id not in (
            self.contact.recipient_ids
        ):
            raise InvalidValue("staff contact step must keep its exact reviewed recipient")
        object.__setattr__(self, "not_before", utc(self.not_before))
        if self.not_before != self.contact.window_start:
            raise InvalidValue("staff contact step must preserve the reviewed window start")

    def to_payload(self, preview: StaffContactApprovalPreview) -> dict[str, Any]:
        binding = preview.binding
        return {
            "kind": STAFF_CONTACT_DELIVERY_TOOL,
            "preparation_id": self.preparation_id,
            "tenant_id": binding.tenant_id,
            "store_id": binding.store_id,
            "vacancy_id": binding.vacancy_id,
            "recipient_id": self.recipient_id,
            "phase": "initial",
            "purpose": self.contact.purpose.value,
            "channel": self.contact.channel.value,
            "message": self.contact.message,
            "sender": self.contact.sender.to_payload(),
            "prepared_hash": preview.prepared_hash,
            "not_before": self.not_before.isoformat(),
            "execute_before": self.contact.window_end.isoformat(),
            "expected_cost_krw": 0,
        }

    def to_step(self, preview: StaffContactApprovalPreview, index: int) -> dict[str, Any]:
        return {
            "step_kind": "notify",
            "tool_name": STAFF_CONTACT_DELIVERY_TOOL,
            "tool_schema_hash": STAFF_CONTACT_DELIVERY_SCHEMA,
            "risk_tier": "R3",
            "target_ref": f"staff:{self.recipient_id}",
            "payload_ref": (
                f"state:manager_staff_contact_preparations:{self.preparation_id}:step:{index}"
            ),
            "payload_hash": canonical_payload_hash(self.to_payload(preview)),
            "idempotency_key": (
                f"manager-staff-contact:{self.preparation_id}:{self.recipient_id}:initial"
            ),
            "precondition_step_ids": [],
            "not_before": self.not_before.isoformat(),
            "execute_before": self.contact.window_end.isoformat(),
            # Known no-effect failures (a hold that raced the 22:00 boundary) may retry;
            # an effect that started and lost its outcome is never retried by the saga.
            "max_attempts": 3,
        }


def staff_contact_steps(
    *, preparation_id: str, preview: StaffContactApprovalPreview
) -> tuple[StaffContactDeliveryStep, ...]:
    """수신자마다 최초 연락 단계 1개. 후속 단계는 v3에 없다."""
    canonical_uuid(preparation_id, "preparation_id")
    contact = preview.contact
    return tuple(
        StaffContactDeliveryStep(preparation_id, recipient, contact.window_start, contact)
        for recipient in contact.recipient_ids
    )
