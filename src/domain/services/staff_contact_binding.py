"""직원 연락 native 결속 schema v3 (PLAN_70 7.5).

옛 v1/v2 공개 payload는 `manager_binding`(Decision, head, 정책 hash)으로 결속한다. 자율형 매니저의
native 연락은 Decision을 만들지 않으므로 v3는 아래 `native_binding`으로 결속한다.

- 어느 run이 준비했는가: `run_id`, `tool_call_ref`
- 어느 Case의 어느 버전에서 준비했는가: `case_id`, `case_version`, 접수 근거 `accepted_snapshot_id`
- 누가 요청했고 누구를 대신하는가: `requester_actor_id`(서비스), `acting_for_actor_id`(접수자)
- 어느 결원 근거인가: `vacancy_id`

`prepared_hash`는 문구, 수신자, 기간, 결속을 모두 포함한 준비본 hash다. 이 값 하나라도 바뀌면
`semantic_hash`도 바뀌므로 기존 승인을 다른 준비본에 쓸 수 없다. v1/v2의 hash와 저장 자료는 이
모듈이 건드리지 않는다. 이 모듈은 승인, 발송, 현재 DB 권한을 만들지 않는다.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, Final

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
    ManagerContactApprovalPreview,
    _canonical_uuid,
    _digest,
    _integer,
    _utc,
    parse_manager_contact_approval_payload,
)
from src.domain.services.staff_contact_quiet_hours import staff_contact_sendable_start
from src.domain.value_objects.approval import canonical_payload_hash

STAFF_CONTACT_SCHEMA_VERSION: Final = 3
STAFF_CONTACT_MAX_RECIPIENTS: Final = 10
STAFF_CONTACT_MAX_MESSAGE: Final = 2000
STAFF_CONTACT_MAX_WINDOW: Final = timedelta(days=7)
_ACTING_ROLES: Final = frozenset({"owner", "hq_admin", "store_manager"})
_CONTACT_KEYS: Final = frozenset(
    {
        "purpose",
        "recipient_ids",
        "channel",
        "message",
        "window_start",
        "window_end",
        "initial_count",
        "followup_count",
        "sender",
    }
)
_BINDING_KEYS: Final = frozenset(
    {
        "tenant_id",
        "store_id",
        "case_id",
        "case_version",
        "run_id",
        "tool_call_ref",
        "accepted_snapshot_id",
        "acting_for_actor_id",
        "acting_for_role",
        "requester_actor_id",
        "vacancy_id",
    }
)
_PAYLOAD_KEYS: Final = frozenset(
    {
        "schema_version",
        "contact",
        "native_binding",
        "prepared_at",
        "review_expires_at",
        "prepared_hash",
    }
)


@dataclass(frozen=True, slots=True)
class StaffContactNativeBinding:
    tenant_id: str
    store_id: str
    case_id: str
    case_version: int
    run_id: str
    tool_call_ref: str
    accepted_snapshot_id: str
    acting_for_actor_id: str
    acting_for_role: str
    requester_actor_id: str
    vacancy_id: str

    def __post_init__(self) -> None:
        for value in (
            self.tenant_id,
            self.store_id,
            self.case_id,
            self.run_id,
            self.tool_call_ref,
            self.accepted_snapshot_id,
            self.acting_for_actor_id,
            self.requester_actor_id,
            self.vacancy_id,
        ):
            _canonical_uuid(value)
        _integer(self.case_version)
        if self.acting_for_role not in _ACTING_ROLES:
            raise InvalidValue("staff contact acting_for role must be an accepting manager role")
        if self.requester_actor_id == self.acting_for_actor_id:
            raise InvalidValue("staff contact requester must be the service principal")

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StaffContactApprovalPreview:
    """Operational approval storage for a native contact; contains no private run state."""

    contact: ContactScope
    binding: StaffContactNativeBinding
    prepared_at: datetime
    review_expires_at: datetime
    prepared_hash: str

    @classmethod
    def create(
        cls,
        *,
        contact: ContactScope,
        binding: StaffContactNativeBinding,
        prepared_at: datetime,
        review_expires_at: datetime,
    ) -> StaffContactApprovalPreview:
        return cls(
            contact,
            binding,
            prepared_at,
            review_expires_at,
            cls._hash_of(contact, binding, _utc(prepared_at), _utc(review_expires_at)),
        )

    @staticmethod
    def _hash_of(
        contact: ContactScope,
        binding: StaffContactNativeBinding,
        prepared_at: datetime,
        review_expires_at: datetime,
    ) -> str:
        return canonical_payload_hash(
            {
                "schema_version": STAFF_CONTACT_SCHEMA_VERSION,
                "contact": contact.to_payload(),
                "native_binding": binding.to_payload(),
                "prepared_at": prepared_at.isoformat(),
                "review_expires_at": review_expires_at.isoformat(),
            }
        )

    def __post_init__(self) -> None:
        if not isinstance(self.contact, ContactScope) or not isinstance(
            self.binding, StaffContactNativeBinding
        ):
            raise InvalidValue("staff contact preview requires typed public scope and binding")
        object.__setattr__(self, "prepared_at", _utc(self.prepared_at))
        object.__setattr__(self, "review_expires_at", _utc(self.review_expires_at))
        contact = self.contact
        if (
            contact.purpose is not ContactPurpose.TRANSACTIONAL_INFORMATION
            or contact.channel is not ContactChannel.APP
            or contact.sender.kind is not ContactSenderKind.HUMAN
            or contact.sender.principal_id != self.binding.acting_for_actor_id
        ):
            raise InvalidValue("staff contact supports reviewed APP information from the acceptor")
        if (
            contact.initial_count != 1
            or contact.followup_count != 0
            or contact.followup_at is not None
        ):
            raise InvalidValue("staff contact v3 allows one initial contact and no followup")
        if (
            len(contact.recipient_ids) > STAFF_CONTACT_MAX_RECIPIENTS
            or len(contact.message) > STAFF_CONTACT_MAX_MESSAGE
            or contact.window_end - contact.window_start > STAFF_CONTACT_MAX_WINDOW
        ):
            raise InvalidValue("staff contact exceeds the bounded recipient, message or window")
        if self.binding.acting_for_actor_id in contact.recipient_ids:
            raise InvalidValue("staff contact cannot target the accepting manager")
        if not self.prepared_at < self.review_expires_at == contact.window_end:
            raise InvalidValue("staff contact review must end exactly with its contact window")
        if (
            staff_contact_sendable_start(
                max(self.prepared_at, contact.window_start), contact.window_end
            )
            is None
        ):
            raise InvalidValue("staff contact window has no sendable time outside quiet hours")
        _digest(self.prepared_hash)
        if self.prepared_hash != self._hash_of(
            contact, self.binding, self.prepared_at, self.review_expires_at
        ):
            raise InvalidValue("staff contact prepared hash differs from its exact content")

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": STAFF_CONTACT_SCHEMA_VERSION,
            "contact": self.contact.to_payload(),
            "native_binding": self.binding.to_payload(),
            "prepared_at": self.prepared_at.isoformat(),
            "review_expires_at": self.review_expires_at.isoformat(),
            "prepared_hash": self.prepared_hash,
        }

    @property
    def semantic_hash(self) -> str:
        return canonical_payload_hash(self.to_payload())

    @property
    def tenant_id(self) -> str:
        return self.binding.tenant_id

    @property
    def store_id(self) -> str:
        return self.binding.store_id

    @property
    def action_preview(self) -> str:
        contact, binding = self.contact, self.binding
        return (
            f"거래 안내 · 앱 연락 · 수신자 {', '.join(contact.recipient_ids)}\n"
            f"기간 {contact.window_start.isoformat()} ~ {contact.window_end.isoformat()}\n"
            f"수신자별 최초 {contact.initial_count}회 · 후속 {contact.followup_count}회\n"
            "한국 시간 22:00부터 08:00 전까지는 발송하지 않고 08:00 이후에 처리하며, "
            "기간이 그 전에 끝나면 발송하지 않고 만료합니다\n"
            f"발신 주체 {contact.sender.kind.value}:{contact.sender.principal_id} "
            f"(요청 주체 서비스 {binding.requester_actor_id})\n"
            f"Case {binding.case_id} v{binding.case_version} · "
            f"접수 {binding.accepted_snapshot_id} · 실행 {binding.run_id}\n"
            f"{contact.message}"
        )


def parse_staff_contact_approval_payload(
    payload: object, semantic_hash: object
) -> StaffContactApprovalPreview:
    """Decode persisted public JSON, requiring the exact canonical v3 schema."""
    _digest(semantic_hash)
    try:
        if (
            not isinstance(payload, dict)
            or set(payload) != _PAYLOAD_KEYS
            or type(payload["schema_version"]) is not int
            or payload["schema_version"] != STAFF_CONTACT_SCHEMA_VERSION
        ):
            raise InvalidValue("staff contact approval schema is invalid")
        raw, bound = payload["contact"], payload["native_binding"]
        if (
            not isinstance(raw, dict)
            or set(raw) != _CONTACT_KEYS
            or not isinstance(raw["recipient_ids"], list)
            or not isinstance(bound, dict)
            or set(bound) != _BINDING_KEYS
            or not isinstance(raw["sender"], dict)
            or set(raw["sender"]) != {"kind", "principal_id"}
        ):
            raise InvalidValue("staff contact approval shape is invalid")
        contact = ContactScope(
            ContactPurpose(raw["purpose"]),
            tuple(raw["recipient_ids"]),
            ContactChannel(raw["channel"]),
            raw["message"],
            datetime.fromisoformat(raw["window_start"]),
            datetime.fromisoformat(raw["window_end"]),
            raw["initial_count"],
            raw["followup_count"],
            ContactSender(ContactSenderKind(raw["sender"]["kind"]), raw["sender"]["principal_id"]),
        )
        value = StaffContactApprovalPreview(
            contact,
            StaffContactNativeBinding(**bound),
            datetime.fromisoformat(payload["prepared_at"]),
            datetime.fromisoformat(payload["review_expires_at"]),
            payload["prepared_hash"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidValue("staff contact approval payload is invalid") from exc
    if value.to_payload() != payload:
        raise InvalidValue("staff contact approval payload must be canonical and public only")
    if value.semantic_hash != semantic_hash:
        raise ManagerContractConflict("staff contact approval public semantic hash changed")
    return value


def parse_contact_approval_payload(
    payload: object, semantic_hash: object
) -> ManagerContactApprovalPreview | StaffContactApprovalPreview:
    """Route a stored public contact payload by schema version; each parser stays strict."""
    version = payload.get("schema_version") if isinstance(payload, dict) else None
    if version == STAFF_CONTACT_SCHEMA_VERSION:
        return parse_staff_contact_approval_payload(payload, semantic_hash)
    return parse_manager_contact_approval_payload(payload, semantic_hash)
