"""Human document provenance and review surface; no rule-maturity mutation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class DocumentRevisionPort(Protocol):
    def documents(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]: ...

    def document(self, identity: AuthoringIdentity, *, track_id: str) -> dict[str, Any]: ...

    def link_source(
        self,
        identity: AuthoringIdentity,
        *,
        template_id: str,
        template_version: int,
        item_id: str,
        track_id: str,
        page_idx: int,
        manifest_digest: str,
    ) -> dict[str, Any]: ...

    def submit(
        self,
        identity: AuthoringIdentity,
        *,
        revision_id: str,
        old_track_id: str,
        new_track_id: str,
        old_digest: str,
        new_digest: str,
        page_mapping: tuple[tuple[int, int], ...],
    ) -> dict[str, Any]: ...

    def requests(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]: ...

    def reviews(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]: ...

    def successor(
        self, identity: AuthoringIdentity, *, review_id: str
    ) -> dict[str, Any] | None: ...

    def withdrawn_sources(self, identity: AuthoringIdentity) -> tuple[dict[str, Any], ...]: ...

    def decide(
        self,
        identity: AuthoringIdentity,
        *,
        review_id: str,
        decision_id: str,
        decision: str,
        reason: str,
        publication_draft_id: str | None,
    ) -> dict[str, Any]: ...
