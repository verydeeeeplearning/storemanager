"""Internal stock assignment never authorizes an order or creates physical stock."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from src.domain.entities.inventory_ledger import stock_quantity
from src.domain.errors import InvalidValue

APPORTION_RECEIVED_STOCK_ACTION = "inventory_received_stock_apportion"
REALLOCATE_PENDING_STOCK_ACTION = "inventory_pending_stock_reallocate"


@dataclass(frozen=True, slots=True)
class InventoryApportionRequest:
    demand_id: str
    source_receipt_id: str
    quantity: Decimal

    def __post_init__(self) -> None:
        try:
            for value in (self.demand_id, self.source_receipt_id):
                if str(UUID(value)) != value:
                    raise ValueError("canonical UUID required")
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("inventory assignment requires recorded UUID references") from exc
        if stock_quantity(self.quantity) <= 0:
            raise InvalidValue("inventory assignment quantity must be positive")


@dataclass(frozen=True, slots=True)
class InventoryReallocationRequest:
    source_allocation_id: str
    target_demand_id: str
    expected_pending_quantity: Decimal
    transfer_quantity: Decimal | None = None

    def __post_init__(self) -> None:
        try:
            for value in (self.source_allocation_id, self.target_demand_id):
                if str(UUID(value)) != value:
                    raise ValueError("canonical UUID required")
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("pending reallocation requires recorded UUID references") from exc
        for quantity in (self.expected_pending_quantity, self.transfer_quantity):
            if quantity is None:
                continue
            exponent = quantity.as_tuple().exponent
            if (
                not quantity.is_finite()
                or not isinstance(exponent, int)
                or exponent < -21
                or not 0 < quantity <= self.expected_pending_quantity <= 1_000_000
            ):
                raise InvalidValue("pending quantity requires a positive bounded canonical decimal")
