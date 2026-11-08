"""Change-set ledger for workflow edits; applying a change and recording it are one step."""

from __future__ import annotations

from typing import Any, Protocol

from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class StoreWorkflowChangesPort(Protocol):
    def record(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        origin: str,
        source_message_id: str | None,
        base_draft_revision: int,
        operations: list[dict[str, Any]],
        summary: list[str],
        proposed_definition: dict[str, Any],
        check_report: dict[str, Any],
        outcome: str,
    ) -> dict[str, Any]: ...

    def replay(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        origin: str,
        source_message_id: str | None,
        operations: list[dict[str, Any]],
    ) -> dict[str, Any] | None: ...

    def cancel(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]: ...

    def undo(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        change_id: str,
        *,
        command_id: str,
    ) -> dict[str, Any]: ...

    def list(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]: ...
