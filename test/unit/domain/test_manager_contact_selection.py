"""Candidate-only DB-free contract checks; not canonical or user-flow acceptance."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
)
from src.domain.services.manager_contact_selection import (
    ContactPhase,
    RecipientContactState,
    contact_recipients,
)

START = datetime(2026, 10, 6, 8, tzinfo=UTC)
DUE = START + timedelta(hours=2)
END = START + timedelta(hours=4)
IDS = tuple(str(UUID(int=index)) for index in [1, 2, 3])
SCOPE = ContactScope(
    ContactPurpose.TRANSACTIONAL_INFORMATION,
    IDS,
    ContactChannel.APP,
    "17–21시 근무 가능 여부를 본인 요청에서 응답해 주세요.",
    START,
    END,
    1,
    1,
    ContactSender(ContactSenderKind.HUMAN, str(UUID(int=4))),
    followup_at=DUE,
)


def state(recipient, **changes):
    return RecipientContactState(recipient, None, False, False, False, True, **changes)


def choose(*, states=None, phase=ContactPhase.INITIAL, at=START, scope=SCOPE, parent=True, due=DUE):
    return contact_recipients(
        scope,
        phase=phase,
        states=states or tuple(state(id) for id in IDS),
        at=at,
        frozen_followup_due_at=due,
        parent_active=parent,
    )


def test_initial_exact_approved_set_and_recorded_retry_does_not_recontact():
    assert choose() == IDS
    assert (
        choose(states=(replace(state(IDS[0]), initial_recorded=True), state(IDS[1]), state(IDS[2])))
        == IDS[1:]
    )


@pytest.mark.parametrize("reply", ["available", "partially_available", "unavailable", "withdrawn"])
def test_every_current_reply_excludes_initial_and_followup_without_a_private_reason(reply):
    states = tuple(
        replace(
            state(id),
            current_reply=reply,
            initial_recorded=True,
            initial_visible=True,
            initial_visible_at=START,
        )
        for id in IDS
    )
    assert choose(states=states) == ()
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE) == ()


def test_followup_requires_actual_visible_initial_and_one_remaining_approved_followup():
    states = (
        replace(
            state(IDS[0]), initial_recorded=True, initial_visible=True, initial_visible_at=START
        ),
        replace(state(IDS[1]), initial_recorded=True),
        replace(
            state(IDS[2]),
            initial_recorded=True,
            initial_visible=True,
            initial_visible_at=START,
            followup_recorded=True,
        ),
    )
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE) == (IDS[0],)
    assert (
        choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE - timedelta(microseconds=1)) == ()
    )
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE, due=None) == ()
    assert (
        choose(
            states=states,
            phase=ContactPhase.FOLLOWUP,
            at=DUE,
            scope=replace(SCOPE, followup_count=0, followup_at=None),
        )
        == ()
    )


def test_parent_stop_or_window_end_blocks_both_phases():
    states = tuple(
        replace(state(id), initial_recorded=True, initial_visible=True, initial_visible_at=START)
        for id in IDS
    )
    for phase in ContactPhase:
        assert choose(states=states, phase=phase, at=DUE, parent=False) == ()
        assert choose(states=states, phase=phase, at=END) == ()
        assert choose(states=states, phase=phase, at=START - timedelta(microseconds=1)) == ()


def test_current_employment_and_membership_ineligibility_excludes_each_recipient():
    states = tuple(replace(state(id), currently_eligible=False) for id in IDS)
    assert choose(states=states) == ()
    states = tuple(
        replace(item, initial_recorded=True, initial_visible=True, initial_visible_at=START)
        for item in states
    )
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE) == ()


@pytest.mark.parametrize("field,value", [("initial_count", 2), ("followup_count", 2)])
def test_cannot_expand_exact_vacancy_contact_counts(field, value):
    with pytest.raises(InvalidValue):
        choose(scope=replace(SCOPE, **{field: value}))


def test_missing_duplicate_and_foreign_recipient_states_are_not_assumed_eligible():
    for states in [
        (state(IDS[0]),),
        (state(IDS[0]), state(IDS[0]), state(IDS[2])),
        (state(IDS[0]), state(IDS[1]), state(str(UUID(int=5)))),
    ]:
        with pytest.raises(InvalidValue):
            choose(states=states)


def test_no_naive_current_or_followup_clock_and_no_invented_followup_time():
    with pytest.raises(InvalidValue):
        choose(at=START.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        choose(due=DUE.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        choose(phase=ContactPhase.FOLLOWUP, at=DUE, due=END)
    with pytest.raises(InvalidValue):
        RecipientContactState(IDS[0], None, True, False, False, True)
    with pytest.raises(InvalidValue):
        choose(at="client-supplied-clock")
    with pytest.raises(InvalidValue):
        choose(due="client-supplied-clock")


def test_late_initial_visibility_does_not_turn_an_overdue_followup_into_an_immediate_repeat():
    states = tuple(
        replace(
            state(id),
            initial_recorded=True,
            initial_visible=True,
            initial_visible_at=DUE + timedelta(seconds=1),
        )
        for id in IDS
    )
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE + timedelta(minutes=1)) == ()


def test_visible_initial_requires_actual_aware_time_before_followup_due():
    states = tuple(
        replace(
            state(id),
            initial_recorded=True,
            initial_visible=True,
            initial_visible_at=DUE - timedelta(seconds=1),
        )
        for id in IDS
    )
    assert choose(states=states, phase=ContactPhase.FOLLOWUP, at=DUE) == IDS
    with pytest.raises(InvalidValue):
        replace(
            state(IDS[0]),
            initial_recorded=True,
            initial_visible=True,
            initial_visible_at=START.replace(tzinfo=None),
        )


def test_a_changed_execution_timer_cannot_replace_the_publicly_reviewed_time():
    states = tuple(
        replace(state(id), initial_recorded=True, initial_visible=True, initial_visible_at=START)
        for id in IDS
    )
    with pytest.raises(InvalidValue, match="publicly reviewed"):
        choose(
            states=states,
            phase=ContactPhase.FOLLOWUP,
            at=DUE + timedelta(minutes=1),
            due=DUE + timedelta(seconds=1),
        )


def test_legacy_count_only_preview_never_grants_a_followup_instant():
    states = tuple(
        replace(state(id), initial_recorded=True, initial_visible=True, initial_visible_at=START)
        for id in IDS
    )
    assert (
        choose(
            states=states,
            phase=ContactPhase.FOLLOWUP,
            at=DUE,
            scope=replace(SCOPE, followup_at=None),
        )
        == ()
    )
