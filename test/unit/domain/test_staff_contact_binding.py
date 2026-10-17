"""직원 연락 native 결속 schema v3 (PLAN_70 7.5).

옛 v1/v2는 Decision/head를 결속 키로 쓴다. v3는 native run, Case 버전, 접수 근거, 준비본 hash로
결속하며, 옛 파서는 그대로 v3를 거부하고 새 파서는 v1/v2를 거부한다. 시각은 모두 고정 값이다.
"""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
    parse_manager_contact_approval_payload,
)
from src.domain.services.staff_contact_binding import (
    STAFF_CONTACT_SCHEMA_VERSION,
    StaffContactApprovalPreview,
    StaffContactNativeBinding,
    parse_contact_approval_payload,
    parse_staff_contact_approval_payload,
)

TENANT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"
STORE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
CASE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3"
RUN = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa4"
SNAPSHOT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa5"
OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa6"
SERVICE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa7"
VACANCY = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa8"
CALL = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa9"
STAFF_A = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1"
STAFF_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2"
# 2026-10-12 11:00 KST = 02:00 UTC. 한낮이라 발송 가능하다.
PREPARED = datetime(2026, 10, 12, 2, 0, tzinfo=UTC)


def scope(**changes: object) -> ContactScope:
    base: dict[str, object] = {
        "purpose": ContactPurpose.TRANSACTIONAL_INFORMATION,
        "recipient_ids": (STAFF_A, STAFF_B),
        "channel": ContactChannel.APP,
        "message": "내일 오전 근무 가능 여부를 앱에서 답해 주세요.",
        "window_start": PREPARED - timedelta(seconds=1),
        "window_end": PREPARED + timedelta(hours=6),
        "initial_count": 1,
        "followup_count": 0,
        "sender": ContactSender(ContactSenderKind.HUMAN, OWNER),
    }
    base.update(changes)
    return ContactScope(**base)  # type: ignore[arg-type]


def binding(**changes: object) -> StaffContactNativeBinding:
    base: dict[str, object] = {
        "tenant_id": TENANT,
        "store_id": STORE,
        "case_id": CASE,
        "case_version": 3,
        "run_id": RUN,
        "tool_call_ref": CALL,
        "accepted_snapshot_id": SNAPSHOT,
        "acting_for_actor_id": OWNER,
        "acting_for_role": "owner",
        "requester_actor_id": SERVICE,
        "vacancy_id": VACANCY,
    }
    base.update(changes)
    return StaffContactNativeBinding(**base)  # type: ignore[arg-type]


def preview(contact: ContactScope | None = None, bound: StaffContactNativeBinding | None = None):
    contact = contact or scope()
    return StaffContactApprovalPreview.create(
        contact=contact,
        binding=bound or binding(),
        prepared_at=PREPARED,
        review_expires_at=contact.window_end,
    )


def test_v3_payload_round_trips_and_names_native_binding_keys_only() -> None:
    value = preview()
    payload = value.to_payload()
    assert payload["schema_version"] == STAFF_CONTACT_SCHEMA_VERSION == 3
    assert set(payload) == {
        "schema_version",
        "contact",
        "native_binding",
        "prepared_at",
        "review_expires_at",
        "prepared_hash",
    }
    assert "manager_binding" not in payload and "private_snapshot_hash" not in payload
    assert set(payload["native_binding"]) == {
        "tenant_id",
        "store_id",
        "case_id",
        "case_version",
        "run_id",
        "tool_call_ref",
        "accepted_snapshot_id",
        "acting_for_actor_id",
        "acting_for_role",
        "requester_actor_id",
        "vacancy_id",
    }
    assert parse_staff_contact_approval_payload(payload, value.semantic_hash) == value
    assert parse_contact_approval_payload(payload, value.semantic_hash) == value


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c, b: (replace(c, message="다른 문구입니다."), b),
        lambda c, b: (replace(c, recipient_ids=(STAFF_A,)), b),
        lambda c, b: (replace(c, window_end=c.window_end - timedelta(hours=1)), b),
        lambda c, b: (c, replace(b, case_version=4)),
        lambda c, b: (c, replace(b, run_id="cccccccc-cccc-4ccc-8ccc-ccccccccccc1")),
        lambda c, b: (c, replace(b, accepted_snapshot_id="cccccccc-cccc-4ccc-8ccc-ccccccccccc2")),
        lambda c, b: (c, replace(b, vacancy_id="cccccccc-cccc-4ccc-8ccc-ccccccccccc3")),
    ],
)
def test_changing_message_recipients_period_or_binding_changes_both_hashes(mutate) -> None:
    base_contact, base_binding = scope(), binding()
    original = preview(base_contact, base_binding)
    changed_contact, changed_binding = mutate(base_contact, base_binding)
    changed = StaffContactApprovalPreview.create(
        contact=changed_contact,
        binding=changed_binding,
        prepared_at=PREPARED,
        review_expires_at=changed_contact.window_end,
    )
    assert changed.prepared_hash != original.prepared_hash
    assert changed.semantic_hash != original.semantic_hash


def test_action_preview_states_exact_scope_hold_rule_and_binding() -> None:
    text = preview().action_preview
    for fragment in (
        STAFF_A,
        STAFF_B,
        "내일 오전 근무 가능 여부를 앱에서 답해 주세요.",
        "22:00",
        "08:00",
        CASE,
        "v3",
        RUN,
    ):
        assert fragment in text


def test_new_parser_refuses_legacy_versions_and_old_parser_refuses_v3() -> None:
    value = preview()
    payload = value.to_payload()
    with pytest.raises(InvalidValue):
        parse_manager_contact_approval_payload(payload, value.semantic_hash)
    for legacy in (1, 2):
        forged = {**deepcopy(payload), "schema_version": legacy}
        with pytest.raises(InvalidValue):
            parse_staff_contact_approval_payload(forged, value.semantic_hash)


@pytest.mark.parametrize(
    "tamper",
    [
        lambda p: p["native_binding"].update({"manager_binding": "x"}),
        lambda p: p.update({"manager_binding": {"decision_id": CASE}}),
        lambda p: p["native_binding"].pop("run_id"),
        lambda p: p["native_binding"].update({"case_version": 0}),
        lambda p: p["native_binding"].update({"acting_for_role": "staff"}),
        lambda p: p["contact"].update({"followup_count": 1}),
        lambda p: p["contact"].update({"sender": {"kind": "service", "principal_id": SERVICE}}),
        lambda p: p["contact"].update({"message": "바꾼 문구"}),
        lambda p: p.update({"prepared_hash": "0" * 64}),
        lambda p: p.update({"private_snapshot_hash": "0" * 64}),
        lambda p: p.update({"prepared_at": "2026-10-12T11:00:00"}),
    ],
)
def test_parser_rejects_tampered_or_noncanonical_payloads(tamper) -> None:
    value = preview()
    payload = deepcopy(value.to_payload())
    tamper(payload)
    with pytest.raises(InvalidValue):
        parse_staff_contact_approval_payload(payload, value.semantic_hash)


def test_parser_rejects_a_semantic_hash_that_does_not_match_the_payload() -> None:
    value = preview()
    with pytest.raises(Exception, match="semantic hash"):
        parse_staff_contact_approval_payload(value.to_payload(), "f" * 64)


@pytest.mark.parametrize(
    "contact_changes",
    [
        {"purpose": ContactPurpose.ADVERTISEMENT},
        {"followup_count": 1, "followup_at": PREPARED + timedelta(hours=1)},
        {"sender": ContactSender(ContactSenderKind.SERVICE, SERVICE)},
        {"sender": ContactSender(ContactSenderKind.HUMAN, STAFF_A)},
        {"recipient_ids": tuple(f"dddddddd-dddd-4ddd-8ddd-ddddddddddd{i:x}" for i in range(11))},
        {"message": "가" * 2001},
        {"window_end": PREPARED + timedelta(days=8)},
    ],
)
def test_native_preview_refuses_scope_outside_the_bounded_contract(contact_changes) -> None:
    with pytest.raises(InvalidValue):
        preview(scope(**contact_changes))


def test_service_requester_must_differ_from_acting_for_owner() -> None:
    with pytest.raises(InvalidValue):
        preview(bound=binding(requester_actor_id=OWNER))


def test_window_that_never_leaves_quiet_hours_cannot_be_prepared() -> None:
    # 2026-10-12 23:00 KST 에 준비한 22:00~07:30 기간은 보낼 수 있는 순간이 없다.
    prepared = datetime(2026, 10, 12, 14, 0, tzinfo=UTC)
    contact = scope(
        window_start=prepared - timedelta(seconds=1),
        window_end=prepared + timedelta(hours=8, minutes=30),
    )
    with pytest.raises(InvalidValue, match="sendable"):
        StaffContactApprovalPreview.create(
            contact=contact,
            binding=binding(),
            prepared_at=prepared,
            review_expires_at=contact.window_end,
        )


def test_review_expiry_must_equal_the_contact_window_end() -> None:
    contact = scope()
    with pytest.raises(InvalidValue):
        StaffContactApprovalPreview.create(
            contact=contact,
            binding=binding(),
            prepared_at=PREPARED,
            review_expires_at=contact.window_end - timedelta(minutes=1),
        )
