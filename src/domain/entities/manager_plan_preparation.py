"""Provisional review material; a frozen run must bind this policy/preview before publication."""

from dataclasses import dataclass

from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    intent_preview_hash,
)
from src.domain.entities.manager_recurring_intent import is_plannable_payload
from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class ManagerPlanPreparation:
    evidence_id: str
    source_input_sha256: str
    input: ManagerIntelligenceInput
    draft: ManagerIntentDraft

    def __post_init__(self) -> None:
        from src.domain.entities.manager_responsibility import _digest, _uuid

        _uuid(self.evidence_id, "evidence_id")
        _digest(self.source_input_sha256, "source input digest")
        if not isinstance(self.input, ManagerIntelligenceInput) or not isinstance(
            self.draft, ManagerIntentDraft
        ):
            raise InvalidValue("planning preparation requires typed input and draft")
        if (
            self.input.scope != self.draft.payload.scope
            or self.input.message_id != self.draft.source_message_id
            or self.input.conversation_id != self.draft.conversation_id
            or self.input.owner_actor_id != self.draft.owner_actor_id
            or self.input.claim_generation != self.draft.source_claim_generation
            or self.input.basis != self.draft.payload.basis
            or self.input.expires_at != self.draft.expires_at
            or not is_plannable_payload(self.draft.payload)
            or self.input.text != self.draft.payload.work_summary
            or self.draft.payload.target_refs
            != tuple(target.reference for target in self.input.targets)
            or self.draft.payload.tool_arguments != {}
        ):
            raise InvalidValue("planning input differs from its immutable private preview")

    @property
    def preview_hash(self) -> str:
        return intent_preview_hash(self.draft)

    @property
    def expected_policy_authority(self) -> dict[str, str | int]:
        binding = self.draft.payload.policy
        return {
            "manager_draft_policy_ref": binding.policy_ref,
            "manager_draft_policy_version": binding.version,
            "manager_draft_policy_hash": binding.content_hash,
            "manager_draft_authorization_digest": self.draft.payload.compiled_authorization_digest,
        }
