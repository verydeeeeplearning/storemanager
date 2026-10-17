"""Connect an existing receipt to a need while the operational run is current."""

from collections.abc import Callable
from typing import Any

from src.domain.entities.manager_inventory import (
    InventoryApportionRequest,
    InventoryReallocationRequest,
)
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_inventory import ManagerInventoryPort


class ManagerInventory:
    def __init__(
        self, repository: ManagerInventoryPort, *, assert_current: Callable[[RunContext], None]
    ) -> None:
        self._repository, self._assert_current = repository, assert_current

    def apportion(
        self, context: RunContext, request: InventoryApportionRequest, tool_call_id: str
    ) -> dict[str, Any]:
        self._assert_current(context)
        return self._repository.apportion(context, request, tool_call_id)

    def reallocate(
        self, context: RunContext, request: InventoryReallocationRequest, tool_call_id: str
    ) -> dict[str, Any]:
        self._assert_current(context)
        return self._repository.reallocate(context, request, tool_call_id)
