"""Task-local collaboration preferences never grant business authority."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    _aware,
    _integer,
    _uuid,
)
from src.domain.errors import InvalidValue

InteractionMode = Literal["autonomous", "collaborative"]


def validate_interaction_mode(value: str) -> InteractionMode:
    if value not in {"autonomous", "collaborative"}:
        raise InvalidValue("interaction mode must be autonomous or collaborative")
    return value  # type: ignore[return-value]


@dataclass(frozen=True)
class MessageTaskInteractionResult:
    saved: TaskInteraction
    current: TaskInteraction
    replayed: bool

    def __post_init__(self) -> None:
        if (
            (
                self.saved.tenant_id,
                self.saved.store_id,
                self.saved.case_id,
                self.saved.owner_actor_id,
            )
            != (
                self.current.tenant_id,
                self.current.store_id,
                self.current.case_id,
                self.current.owner_actor_id,
            )
            or self.current.version < self.saved.version
            or type(self.replayed) is not bool
        ):
            raise InvalidValue("message setting receipt must name the same current Task")


@dataclass(frozen=True)
class InteractionDefault:
    tenant_id: str
    store_id: str
    owner_actor_id: str
    mode: InteractionMode
    version: int
    updated_at: datetime
    expires_at: datetime
    retention_policy_ref: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "owner_actor_id"):
            _uuid(getattr(self, name), name)
        validate_interaction_mode(self.mode)
        _integer(self.version, "interaction default version", minimum=1)
        _aware(self.updated_at, "interaction default updated_at")
        _aware(self.expires_at, "interaction default expires_at")
        if self.updated_at >= self.expires_at:
            raise InvalidValue("interaction default must have retained time")
        if not self.retention_policy_ref.strip():
            raise InvalidValue("interaction default requires its retention policy")


@dataclass(frozen=True)
class TaskInteraction:
    tenant_id: str
    store_id: str
    case_id: str
    owner_actor_id: str
    mode: InteractionMode
    source: Literal["task", "default", "inherited"]
    version: int
    updated_at: datetime
    expires_at: datetime
    feedback_artifact_ref: str | None = None
    feedback_note_id: str | None = None
    feedback_case_version: int | None = None
    inherited_from_case_id: str | None = None
    inherited_from_version: int | None = None

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "case_id", "owner_actor_id"):
            _uuid(getattr(self, name), name)
        validate_interaction_mode(self.mode)
        if self.source not in {"task", "default", "inherited"}:
            raise InvalidValue("interaction source must be explicit")
        if self.source == "inherited":
            if self.inherited_from_case_id is None or self.inherited_from_version is None:
                raise InvalidValue("inherited interaction requires its parent and revision")
            _uuid(self.inherited_from_case_id, "interaction parent Case")
            _integer(self.inherited_from_version, "interaction parent version", minimum=1)
            if self.inherited_from_case_id == self.case_id:
                raise InvalidValue("a Task cannot inherit its own choice")
        elif self.inherited_from_case_id is not None or self.inherited_from_version is not None:
            raise InvalidValue("only inherited choices carry a parent revision")
        _integer(self.version, "interaction version", minimum=1)
        _aware(self.updated_at, "interaction updated_at")
        _aware(self.expires_at, "interaction expires_at")
        if self.expires_at <= self.updated_at:
            raise InvalidValue("interaction must have retained time")
        ref = self.feedback_artifact_ref
        if ref is not None and (
            self.mode != "collaborative" or not ref.strip() or len(ref.encode()) > 512
        ):
            raise InvalidValue("feedback requires a bounded artifact reference and collaboration")
        if ref is None:
            if self.feedback_note_id is not None or self.feedback_case_version is not None:
                raise InvalidValue("feedback wait must be cleared together")
        else:
            if self.feedback_note_id is None or self.feedback_case_version is None:
                raise InvalidValue("feedback requires a typed Case wait")
            _uuid(self.feedback_note_id, "feedback note_id")
            _integer(self.feedback_case_version, "feedback Case version", minimum=1)

    def _current(self, expected_version: int, now: datetime) -> None:
        _aware(now, "interaction now")
        if type(expected_version) is not int or expected_version != self.version:
            raise ManagerContractConflict("interaction version changed")
        if now < self.updated_at or now >= self.expires_at:
            raise ManagerContractConflict("interaction is expired or clock moved backwards")

    def change(self, mode: str, *, expected_version: int, now: datetime) -> TaskInteraction:
        self._current(expected_version, now)
        selected = validate_interaction_mode(mode)
        if selected == self.mode:
            return self
        return replace(
            self,
            mode=selected,
            source="task",
            inherited_from_case_id=None,
            inherited_from_version=None,
            version=self.version + 1,
            updated_at=now,
            feedback_artifact_ref=(
                self.feedback_artifact_ref if selected == "collaborative" else None
            ),
            feedback_note_id=None,
            feedback_case_version=None,
        )

    def for_child(self, case_id: str, *, now: datetime, expires_at: datetime) -> TaskInteraction:
        self._current(self.version, now)
        _aware(expires_at, "child interaction expiry")
        if case_id == self.case_id or expires_at <= now:
            raise InvalidValue("a new child interaction needs its own retained Task")
        return replace(
            self,
            case_id=case_id,
            source="inherited",
            version=1,
            updated_at=now,
            expires_at=min(self.expires_at, expires_at),
            feedback_artifact_ref=None,
            feedback_note_id=None,
            feedback_case_version=None,
            inherited_from_case_id=self.case_id,
            inherited_from_version=self.version,
        )

    def request_feedback(
        self,
        artifact_ref: str,
        *,
        note_id: str,
        case_version: int,
        expected_version: int,
        now: datetime,
    ) -> TaskInteraction:
        self._current(expected_version, now)
        if self.mode != "collaborative" or self.feedback_artifact_ref is not None:
            raise ManagerContractConflict("this task cannot start an optional feedback wait")
        return replace(
            self,
            feedback_artifact_ref=artifact_ref,
            feedback_note_id=note_id,
            feedback_case_version=case_version,
            version=self.version + 1,
            updated_at=now,
        )

    def answer_feedback(
        self, artifact_ref: str, *, expected_version: int, now: datetime
    ) -> TaskInteraction:
        self._current(expected_version, now)
        if self.feedback_artifact_ref is None or self.feedback_artifact_ref != artifact_ref:
            raise ManagerContractConflict("feedback no longer matches the waiting artifact")
        return replace(
            self,
            feedback_artifact_ref=None,
            feedback_note_id=None,
            feedback_case_version=None,
            version=self.version + 1,
            updated_at=now,
        )
