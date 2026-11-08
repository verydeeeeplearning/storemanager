"""One persisted authoring boundary shared by chat and graphical editing."""

from __future__ import annotations

from typing import Any, Protocol

from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class StoreWorkflowRepositoryPort(Protocol):
    def page(self, identity: AuthoringIdentity, store_id: str) -> list[dict[str, Any]]: ...

    def get(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str, *, active: bool = False
    ) -> dict[str, Any]: ...

    def command(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str | None,
        *,
        command_id: str,
        operation: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]: ...

    def revisions(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]: ...

    def revision(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        revision: int,
    ) -> dict[str, Any]: ...
