"""HQ manual authoring boundary with revision-bound review and atomic publication."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from datetime import datetime

    from src.domain.entities.work_plan_draft import (
        ManualWorkPlanBody,
        WorkPlanDraft,
        WorkPlanReplacement,
    )


class AuthoringIdentity(Protocol):
    @property
    def tenant_id(self) -> str: ...
    @property
    def actor_id(self) -> str: ...
    @property
    def role(self) -> str: ...
    @property
    def store_id(self) -> str | None: ...


class WorkPlanAuthoringPort(Protocol):
    def head(
        self, identity: AuthoringIdentity, *, store_id: str | None, operation_kind: str
    ) -> dict[str, Any]: ...

    def source(
        self, identity: AuthoringIdentity, *, template_id: str, version: int
    ) -> dict[str, Any]: ...

    def create(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        store_id: str | None,
        body: ManualWorkPlanBody,
        expected_base_version: int,
    ) -> WorkPlanDraft: ...

    def get(self, identity: AuthoringIdentity, *, draft_id: str) -> WorkPlanDraft: ...

    def publication(
        self, identity: AuthoringIdentity, *, draft_id: str
    ) -> dict[str, Any] | None: ...

    def edit(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        expected_revision: int,
        body: ManualWorkPlanBody,
    ) -> WorkPlanDraft: ...

    def review(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        expected_revision: int,
        expected_body_digest: str,
        effective_from: datetime,
        notification_store_ids: tuple[str, ...],
        in_flight_policy: str = "keep",
        expected_impact_digest: str | None = None,
        replacements: tuple[WorkPlanReplacement, ...] = (),
        switch_reason: str | None = None,
    ) -> dict[str, Any]: ...

    def publish(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        review_id: str,
        expected_draft_revision: int,
        expected_review_digest: str,
        expected_base_version: int,
    ) -> dict[str, Any]: ...
