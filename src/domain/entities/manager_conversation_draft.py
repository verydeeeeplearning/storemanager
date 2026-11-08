"""Private unsent text and immutable unknown-send envelopes for reconnects."""

from dataclasses import dataclass
from datetime import datetime

from src.domain.entities.manager_interaction import validate_interaction_mode
from src.domain.entities.manager_responsibility import _aware, _integer, _uuid
from src.domain.entities.manager_task_feedback import require_feedback_artifact
from src.domain.entities.store_workflow import validate_workflow_selection
from src.domain.errors import InvalidValue


@dataclass(frozen=True)
class PendingConversationSend:
    client_message_id: str
    idempotency_key: str
    message: str
    expected_version: int
    selected_store_id: str | None = None
    interaction_mode: str | None = None
    interaction_choice_required: bool = False
    target_case_id: str | None = None
    selected_workflow_id: str | None = None
    expected_workflow_revision: int | None = None

    def __post_init__(self) -> None:
        _uuid(self.client_message_id, "client_message_id")
        _integer(self.expected_version, "pending expected_version")
        if not self.message.strip() or len(self.message.encode()) > 2000:
            raise InvalidValue("pending message must fit the intake byte limit")
        if not 1 <= len(self.idempotency_key) <= 200 or any(
            not 33 <= ord(char) <= 126 for char in self.idempotency_key
        ):
            raise InvalidValue("pending idempotency key must be bounded ASCII")
        if self.selected_store_id is not None:
            _uuid(self.selected_store_id, "selected_store_id")
        if self.interaction_mode is not None:
            validate_interaction_mode(self.interaction_mode)
        if type(self.interaction_choice_required) is not bool:
            raise InvalidValue("pending interaction choice marker must be boolean")
        validate_workflow_selection(
            self.selected_workflow_id,
            self.expected_workflow_revision,
            selected_store_id=self.selected_store_id,
            target_case_id=self.target_case_id,
            interaction_mode=self.interaction_mode,
            interaction_choice_required=self.interaction_choice_required,
        )
        if self.target_case_id is not None:
            _uuid(self.target_case_id, "target_case_id")
            if self.interaction_mode is not None or self.interaction_choice_required:
                raise InvalidValue("a targeted send cannot declare a new Task choice")


@dataclass(frozen=True)
class ConversationReplyTarget:
    kind: str
    note_id: str
    case_id: str
    store_id: str
    artifact_ref: str | None = None
    interaction_version: int | None = None

    def __post_init__(self) -> None:
        for key in ("note_id", "case_id", "store_id"):
            _uuid(getattr(self, key), key)
        if self.kind == "feedback":
            if self.artifact_ref is None or self.interaction_version is None:
                raise InvalidValue("feedback reply requires its artifact and selection version")
            require_feedback_artifact(self.artifact_ref)
            _integer(self.interaction_version, "reply interaction version")
        elif (
            self.kind != "facts"
            or self.artifact_ref is not None
            or self.interaction_version is not None
        ):
            raise InvalidValue("facts and artifact feedback need distinct reply targets")


@dataclass(frozen=True)
class PendingConversationReply:
    target: ConversationReplyTarget
    body: str
    idempotency_key: str

    def __post_init__(self) -> None:
        if not isinstance(self.target, ConversationReplyTarget):
            raise InvalidValue("pending reply requires its exact typed target")
        from src.domain.entities.manager_question_reply import validate_question_reply

        if validate_question_reply(self.body, self.idempotency_key) != self.body:
            raise InvalidValue("pending reply must retain its canonical submitted body")


@dataclass(frozen=True)
class ConversationDraft:
    conversation_id: str
    text: str
    pending: tuple[PendingConversationSend, ...]
    selected_store_id: str | None
    interaction_mode: str | None
    version: int
    updated_at: datetime
    expires_at: datetime
    reply_target: ConversationReplyTarget | None = None
    pending_reply: PendingConversationReply | None = None
    target_case_id: str | None = None
    selected_workflow_id: str | None = None
    expected_workflow_revision: int | None = None

    def __post_init__(self) -> None:
        _uuid(self.conversation_id, "conversation_id")
        _integer(self.version, "draft version")
        _aware(self.updated_at, "draft updated_at")
        _aware(self.expires_at, "draft expires_at")
        if len(self.text.encode()) > 2000 or self.expires_at <= self.updated_at:
            raise InvalidValue("draft text or retained time is invalid")
        if (
            not isinstance(self.pending, tuple)
            or len(self.pending) > 10
            or any(not isinstance(item, PendingConversationSend) for item in self.pending)
        ):
            raise InvalidValue("draft must contain bounded typed pending sends")
        ids = [item.client_message_id for item in self.pending]
        keys = [item.idempotency_key for item in self.pending]
        if len(set(ids)) != len(ids) or len(set(keys)) != len(keys):
            raise InvalidValue("pending send identities must be unique")
        if self.selected_store_id is not None:
            _uuid(self.selected_store_id, "selected_store_id")
        if self.interaction_mode is not None:
            validate_interaction_mode(self.interaction_mode)
        validate_workflow_selection(
            self.selected_workflow_id,
            self.expected_workflow_revision,
            selected_store_id=self.selected_store_id,
            target_case_id=self.target_case_id,
            interaction_mode=self.interaction_mode,
        )
        if self.selected_workflow_id is not None and (
            self.reply_target is not None or self.pending_reply is not None
        ):
            raise InvalidValue("a workflow draft cannot also target a question")
        if self.reply_target is not None and not isinstance(
            self.reply_target, ConversationReplyTarget
        ):
            raise InvalidValue("draft reply target must be typed")
        if self.pending_reply is not None and (
            not isinstance(self.pending_reply, PendingConversationReply)
            or self.pending_reply.target != self.reply_target
        ):
            raise InvalidValue("pending reply must keep the draft's original target")
        if self.target_case_id is not None:
            _uuid(self.target_case_id, "target_case_id")
            if self.reply_target is not None or self.pending_reply is not None:
                raise InvalidValue("a draft cannot target both an existing Task and a question")
