"""A receipt assignment and another need compete for the same physical pool."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.persistence.stock_reservations import StockReservationConflict

from test.integration.test_inventory_apportion_stock_guards_pg import hold
from test.integration.test_inventory_apportion_stock_pg import env as env
from test.integration.test_inventory_apportion_stock_pg import inventory as inventory
from test.integration.test_inventory_apportion_stock_pg import parent as parent
from test.integration.test_inventory_apportion_stock_pg import wakeups as wakeups
from test.integration.test_manager_inventory_apportion_pg import ACTION, operational

pytestmark = pytest.mark.integration


def test_assignment_and_another_need_cannot_both_reserve_the_same_stock(inventory):
    item = inventory
    ctx = operational(item, allowed=(ACTION,))
    barrier = Barrier(2)

    def assign():
        barrier.wait(timeout=10)
        try:
            return (
                item.service.apportion(ctx, item.request, "race-assign")["outcome"] == "apportioned"
            )
        except VersionUnavailable:
            return False

    def reserve():
        barrier.wait(timeout=10)
        try:
            hold(item, "competing-race")
            return True
        except StockReservationConflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(assign), pool.submit(reserve)]
        results = [attempt.result(timeout=30) for attempt in attempts]
    assert sum(results) == 1
    stock = item.product.inventory_status(item.owner, store_id=item.store)["items"][0]
    assert stock["known_on_hand_quantity"] == stock["reserved_quantity"] == "7"
    assert stock["available_quantity"] == "0"
