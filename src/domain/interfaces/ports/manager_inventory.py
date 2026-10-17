"""Current delegated inventory writes in the operational run's transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_inventory import (
        InventoryApportionRequest,
        InventoryReallocationRequest,
    )
    from src.domain.interfaces.ports.sense import RunContext


class ManagerInventoryPort(Protocol):
    def apportion(
        self, context: RunContext, request: InventoryApportionRequest, tool_call_id: str
    ) -> dict[str, Any]: ...

    def reallocate(
        self, context: RunContext, request: InventoryReallocationRequest, tool_call_id: str
    ) -> dict[str, Any]: ...
