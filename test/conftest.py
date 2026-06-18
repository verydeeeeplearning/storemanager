"""Shared pytest fixtures and RED-stub handling for the backend harness."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from test.fakes import FakeActor, InMemoryApprovalGate, InMemoryStateRepository


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip_red = pytest.mark.skip(
        reason="awaiting_impl RED stub; activate when src implementation starts"
    )
    for item in items:
        if item.get_closest_marker("awaiting_impl"):
            item.add_marker(skip_red)


@pytest.fixture
def tenant_a() -> str:
    return "tenant-a"


@pytest.fixture
def tenant_b() -> str:
    return "tenant-b"


@pytest.fixture
def make_actor() -> Callable[..., FakeActor]:
    def _make_actor(
        *,
        role: str = "tenant",
        tenant_id: str = "tenant-a",
        actor_id: str = "actor-1",
        store_scope: tuple[str, ...] = (),
    ) -> FakeActor:
        return FakeActor(id=actor_id, role=role, tenant_id=tenant_id, store_scope=store_scope)

    return _make_actor


@pytest.fixture
def fake_state_repo() -> InMemoryStateRepository:
    return InMemoryStateRepository()


@pytest.fixture
def fake_approval_gate() -> InMemoryApprovalGate:
    return InMemoryApprovalGate()
