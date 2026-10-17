"""직원 연락 소유자는 native `PostgresManagerStaffContacts` 하나다 (PLAN70 8.4, p8c2).

옛 연락 준비 경로(Decision head 전제)를 지운 뒤에도 승인 단계, 승인 처리, 발송 인가가 같은
소유자 하나로 동작해야 한다. 이 시험은 조립이 native 소유자를 만들고, 승인 단계가 그 소유자로
연결되며, native가 아닌 객체는 세 소비자 모두에서 거부되고, 옛 연락 발송 도구가 등록되지
않는지를 DB 없이 확인한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import PermissionDenied
from src.domain.services.manager_contact_delivery import CONTACT_DELIVERY_TOOL
from src.domain.services.staff_contact_delivery import STAFF_CONTACT_DELIVERY_TOOL
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.api.schedules import PostgresScheduleService
from src.infrastructure.composition import parts
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.outbox.aggregate_dispatch import PostgresAggregateDispatchAuthorizer
from src.infrastructure.persistence.manager_staff_contact import PostgresManagerStaffContacts


def never_connect() -> Any:
    raise AssertionError("assembly must not open a connection")


def build_owner() -> PostgresManagerStaffContacts:
    return parts.build_manager_staff_contacts(
        conn_factory=never_connect, schedules=PostgresScheduleService(never_connect)
    )


def test_assembly_builds_the_native_owner_without_decisions_or_a_connection() -> None:
    owner = build_owner()
    assert isinstance(owner, PostgresManagerStaffContacts)


def test_the_owner_stages_its_approval_through_a_stager_bound_to_itself() -> None:
    """승인 행을 만드는 단계기가 같은 소유자로 현재 원본을 검증해야 한다 (순환 연결)."""
    owner = build_owner()
    stager = owner._stager
    assert isinstance(stager, PostgresApprovalStager)
    assert stager._manager_contact_owner is owner


def test_every_contact_consumer_accepts_only_the_native_owner() -> None:
    owner = build_owner()
    stranger = object()
    PostgresProductApprovalService(never_connect, manager_contact_owner=owner)
    PostgresApprovalProcessor(never_connect, manager_contact_owner=owner)
    PostgresAggregateDispatchAuthorizer(never_connect, manager_contact_owner=owner)
    with pytest.raises(PermissionDenied):
        PostgresProductApprovalService(never_connect, manager_contact_owner=stranger)  # type: ignore[arg-type]
    with pytest.raises(PermissionDenied):
        PostgresApprovalProcessor(never_connect, manager_contact_owner=stranger)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        PostgresAggregateDispatchAuthorizer(never_connect, manager_contact_owner=stranger)  # type: ignore[arg-type]


def test_the_schedule_service_no_longer_carries_a_contact_preparation_owner() -> None:
    with pytest.raises(TypeError):
        PostgresScheduleService(never_connect, contact_preparations=object())  # type: ignore[call-arg]
    assert not hasattr(PostgresScheduleService(never_connect), "prepare_vacancy_contact")


def test_the_saga_worker_registers_the_native_contact_tool_and_not_the_old_one() -> None:
    worker = parts.build_aggregate_saga_worker(never_connect)
    registered = {key[0] for key in worker._registry.registered_keys}
    assert STAFF_CONTACT_DELIVERY_TOOL in registered
    assert CONTACT_DELIVERY_TOOL not in registered
