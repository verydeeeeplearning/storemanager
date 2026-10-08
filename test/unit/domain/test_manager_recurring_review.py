"""Finite reviewed recurrence, exact v2 compatibility, and no implied authority."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from src.domain.entities.manager_intent import (
    ManagerIntentKind,
    intent_json_metadata,
    intent_payload,
    intent_preview_hash,
)
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST
from src.infrastructure.persistence.manager_intent_repository import decode_intent_payload

pytestmark = pytest.mark.security


def schedule(**changes):
    from src.domain.entities.manager_recurring_intent import (
        ManagerResponsibilitySchedule,
        ResponsibilityRestartMode,
    )

    values = dict(
        starts_at=datetime(2026, 10, 6, 15, tzinfo=UTC),
        ends_at=datetime(2026, 10, 13, 15, tzinfo=UTC),
        recurrence_seconds=86400,
        restart_mode=ResponsibilityRestartMode.LATEST_ONLY,
    )
    values.update(changes)
    return ManagerResponsibilitySchedule(**values)


def legacy():
    raw = json.loads(
        (Path(__file__).parent / "fixtures/manager-intent-v2-compatibility.json").read_text(
            encoding="utf-8"
        )
    )
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        decode_accepted_snapshot,
    )
    from src.infrastructure.persistence.manager_intent_repository import _decode

    return (
        raw,
        _decode(raw["draft_payload"]),
        decode_accepted_snapshot(raw["accepted_snapshot_json"]),
    )


def recurring_payload():
    from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload

    _, draft, _ = legacy()
    values = {name: getattr(draft.payload, name) for name in draft.payload.__dataclass_fields__}
    values.update(kind=ManagerIntentKind.RESPONSIBILITY, schema_version=3, schedule=schedule())
    return ManagerRecurringIntentPayload(**values)


@pytest.mark.parametrize(
    "changes",
    [
        {"ends_at": None},
        {"ends_at": datetime(2026, 10, 6, 15, tzinfo=UTC)},
        {"ends_at": datetime(2027, 10, 8, 15, tzinfo=UTC)},
        {"starts_at": datetime(2026, 10, 6, 15)},
        {"recurrence_seconds": True},
        {"recurrence_seconds": 299},
        {"recurrence_seconds": 366 * 86400 + 1},
        {"restart_mode": None},
        {"restart_mode": "latest_only"},
        {"restart_mode": "replay_all"},
    ],
)
def test_unreviewed_or_unbounded_schedule_is_refused(changes):
    with pytest.raises(InvalidValue):
        schedule(**changes)


def test_kst_boundary_and_restart_use_the_same_reviewed_slot():
    from src.domain.entities.manager_recurring_intent import latest_reviewed_slot

    value = schedule()
    assert value.starts_at.astimezone(KST).date().isoformat() == "2026-10-07"
    now = value.starts_at + timedelta(days=3, hours=2)
    expected = (3, value.starts_at + timedelta(days=3))
    assert latest_reviewed_slot(value, now=now) == expected
    assert latest_reviewed_slot(value, now=now.astimezone(KST)) == expected
    assert latest_reviewed_slot(value, now=now + timedelta(minutes=1)) == expected


def test_outside_window_has_no_new_occurrence_and_does_not_claim_completion():
    from src.domain.entities.manager_recurring_intent import latest_reviewed_slot

    value = schedule()
    assert latest_reviewed_slot(value, now=value.starts_at - timedelta(microseconds=1)) is None
    assert latest_reviewed_slot(value, now=value.starts_at) == (0, value.starts_at)
    assert latest_reviewed_slot(value, now=value.ends_at) is None


def test_existing_v2_draft_hash_and_accepted_snapshot_bytes_stay_exact():
    raw, draft, accepted = legacy()
    assert draft.payload.schema_version == 2
    assert intent_preview_hash(draft) == raw["preview_hash"]
    assert intent_payload(draft) == raw["draft_payload"]
    assert (
        json.loads(json.dumps(asdict(accepted), default=intent_json_metadata))
        == raw["accepted_snapshot_json"]
    )


def test_v3_round_trip_and_review_hash_bind_every_recurring_term():
    _, draft, _ = legacy()
    value = replace(draft, payload=recurring_payload())
    stored = intent_payload(value)
    assert stored["payload"]["schema_version"] == 3
    assert decode_intent_payload(stored["payload"]) == value.payload
    for changed in (
        replace(
            value.payload.schedule, starts_at=value.payload.schedule.starts_at + timedelta(hours=1)
        ),
        replace(value.payload.schedule, ends_at=value.payload.schedule.ends_at - timedelta(days=1)),
        replace(value.payload.schedule, recurrence_seconds=3600),
    ):
        assert intent_preview_hash(
            replace(value, payload=replace(value.payload, schedule=changed))
        ) != intent_preview_hash(value)


def test_one_off_task_or_wrong_schema_cannot_carry_recurring_review():
    value = recurring_payload()
    for changes in (
        {"kind": ManagerIntentKind.TASK},
        {"schema_version": 2},
        {"schedule": None},
        {"due_at": value.schedule.ends_at},
    ):
        with pytest.raises(InvalidValue):
            replace(value, **changes)


def test_typed_interpretation_keeps_recurring_terms_without_adding_authority():
    from src.domain.entities.manager_recurring_intent import ManagerRecurringInterpretationItem

    item = ManagerRecurringInterpretationItem(
        ManagerIntentKind.RESPONSIBILITY,
        "grants",
        "새 지원사업 공고를 확인합니다.",
        (),
        (),
        None,
        schedule=schedule(),
    )
    assert item.schedule == schedule()
    assert not hasattr(item, "acceptance_ref")
    assert not hasattr(item, "wakeup_ref")
    with pytest.raises(InvalidValue):
        replace(item, kind=ManagerIntentKind.QUESTION)
