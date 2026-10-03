"""Canonical private-message snapshot used to prepare a bounded interpretation input."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256

from src.domain.entities.manager_conversation import (
    ConversationMessage,
    ManagerConversation,
    MessageProcessingReceipt,
    _require_claim,
)
from src.domain.entities.manager_intelligence import ManagerIntelligenceInput, ManagerTargetOption
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import ManagerWorkScope, _aware
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue, PermissionDenied


@dataclass(frozen=True, slots=True)
class ManagerMessageInputSnapshot:
    conversation: ManagerConversation
    message: ConversationMessage
    processing: MessageProcessingReceipt
    targets: tuple[ManagerTargetOption, ...]
    loaded_at: datetime
    expires_at: datetime
    body: str = field(repr=False)

    def __post_init__(self) -> None:
        _aware(self.loaded_at, "input load time")
        _aware(self.expires_at, "input expiry")
        conversation, message, receipt = self.conversation, self.message, self.processing
        if not receipt.lease_owner:
            raise InvalidValue("model input requires a claimed private message")
        _require_claim(receipt, receipt.lease_owner, receipt.claim_generation, self.loaded_at)
        if (
            message.role != "user"
            or message.tenant_id != conversation.tenant_id
            or message.conversation_id != conversation.conversation_id
            or receipt.tenant_id != conversation.tenant_id
            or receipt.conversation_id != conversation.conversation_id
            or receipt.message_id != message.message_id
            or message.created_at > self.loaded_at
            or message.content.prepared_at < conversation.created_at
            or message.content.retention_policy_ref != conversation.retention_policy_ref
            or not self.loaded_at < self.expires_at <= conversation.expires_at
            or normalize_summary_body(self.body) != self.body
            or sha256(self.body.encode()).hexdigest() != message.content.content_sha256
        ):
            raise InvalidValue("model input differs from its canonical live source")
        if (
            not isinstance(self.targets, tuple)
            or not 0 < len(self.targets) <= 100
            or any(not isinstance(t, ManagerTargetOption) for t in self.targets)
            or len({t.token for t in self.targets}) != len(self.targets)
            or {t.reference for t in self.targets} != {f"store:{s}" for s in conversation.store_ids}
        ):
            raise InvalidValue("message targets must cover exactly its verified stores")

    def interpretation_input(self, *, scope: ManagerWorkScope) -> ManagerIntelligenceInput:
        if scope.tenant_id != self.conversation.tenant_id or (
            scope.store_id is not None and scope.store_id not in self.conversation.store_ids
        ):
            raise PermissionDenied("interpretation scope is outside its private conversation")
        targets = tuple(
            t
            for t in self.targets
            if scope.store_id is None or t.reference == f"store:{scope.store_id}"
        )
        ref = f"manager-message:{self.message.message_id}"
        return ManagerIntelligenceInput(
            scope=scope,
            conversation_id=self.conversation.conversation_id,
            message_id=self.message.message_id,
            owner_actor_id=self.conversation.owner_actor_id,
            claim_generation=self.processing.claim_generation,
            text=self.body,
            targets=targets,
            basis=(
                ManagerActionBasis(
                    ref, self.message.sequence, self.message.created_at, self.expires_at
                ),
            ),
            facts=((ref, "현재 권한으로 접수한 사용자 지시입니다."),),
            tools=(),
            expected_result_refs=("result:interpreted_request",),
            now=self.loaded_at,
            expires_at=self.expires_at,
        )
