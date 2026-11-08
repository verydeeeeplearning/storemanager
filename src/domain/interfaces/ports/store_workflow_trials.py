"""Synthetic graph execution is independent of live operational workflow runs."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, Protocol

from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class StoreWorkflowTrialsPort(Protocol):
    def submit(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        workflow_id: str,
        *,
        command_id: str,
        draft_revision: int,
        synthetic_inputs: dict[str, Any],
        business_date: str | date,
        assert_current: Callable[[Any], None] | None = None,
    ) -> dict[str, Any]: ...

    def list(
        self, identity: AuthoringIdentity, store_id: str, workflow_id: str
    ) -> list[dict[str, Any]]: ...
