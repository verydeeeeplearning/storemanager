"""Activity is scoped current metadata, with integrity-bound deterministic paging."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.manager_activity import ManagerActivityService
from src.domain.entities.manager_activity import ActivityEntry, ActivityKind, ActivityReadPage
from src.domain.errors import InvalidValue
from src.domain.services.manager_activity_cursor import ManagerActivityCursorCodec

NOW = datetime(2026, 10, 9, tzinfo=UTC)
STORE = str(uuid4())
IDENTITY = SimpleNamespace(tenant_id=str(uuid4()), actor_id=str(uuid4()), role="owner")


def entry(index=1, **changes):
    return ActivityEntry(
        **dict(
            entry_id=f"case_active:{index:08x}-0000-4000-8000-000000000001",
            kind=ActivityKind.CASE_ACTIVE,
            store_id=STORE,
            occurred_at=NOW - timedelta(seconds=index),
            status="monitoring",
            case_id=str(uuid4()),
        )
        | changes
    )


class Repository:
    def __init__(self):
        self.calls = []

    def page(self, identity, store_id, **kwargs):
        self.calls.append((identity, store_id, kwargs))
        if kwargs["before"] is not None:
            return ActivityReadPage((entry(3), entry(4)), has_more=False)
        return ActivityReadPage((entry(), entry(2)), has_more=True)


def test_scoped_cursor_reuses_asof_order_and_limit_but_revalidates_current_reads():
    repo = Repository()
    service = ManagerActivityService(
        repo, cursor_codec=ManagerActivityCursorCodec(b"a" * 32), now=lambda: NOW
    )
    page = service.list(IDENTITY, store_id=STORE, limit=2)
    assert page.as_of == NOW and page.next_cursor
    service.list(IDENTITY, store_id=STORE, limit=2, cursor=page.next_cursor)
    assert repo.calls[1][2]["as_of"] == NOW
    assert repo.calls[1][2]["before"].entry_id == page.items[-1].entry_id
    assert page.items[0].label == "업무를 살피고 있어요."


@pytest.mark.parametrize(
    "axis", ["tenant_id", "actor_id", "role", "store", "limit", "tampered", "expired"]
)
def test_cursor_cannot_be_borrowed_for_another_authority_or_pagination(axis):
    repo = Repository()
    codec = ManagerActivityCursorCodec(b"a" * 32)
    page = ManagerActivityService(repo, cursor_codec=codec, now=lambda: NOW).list(
        IDENTITY, store_id=STORE, limit=2
    )
    identity = SimpleNamespace(**vars(IDENTITY))
    store, limit, cursor, now = STORE, 2, page.next_cursor, NOW
    if axis in {"tenant_id", "actor_id", "role"}:
        setattr(identity, axis, "hq_admin" if axis == "role" else str(uuid4()))
    elif axis == "store":
        store = str(uuid4())
    elif axis == "limit":
        limit = 3
    elif axis == "tampered":
        cursor = cursor[:-1] + ("1" if cursor[-1] != "1" else "2")
    else:
        now += timedelta(hours=1)
    with pytest.raises(InvalidValue):
        ManagerActivityService(repo, cursor_codec=codec, now=lambda: now).list(
            identity, store_id=store, limit=limit, cursor=cursor
        )
    assert len(repo.calls) == 1


def test_future_followup_is_a_scheduled_record_and_never_business_completion():
    item = ActivityEntry(
        entry_id=f"followup_scheduled:{uuid4()}",
        kind=ActivityKind.FOLLOWUP_SCHEDULED,
        store_id=STORE,
        occurred_at=NOW,
        scheduled_for=NOW + timedelta(hours=1),
        status="active",
        case_id=str(uuid4()),
    )
    assert item.label == "다음 확인을 예약했어요."
    assert "완료" not in item.label
    with pytest.raises(InvalidValue):
        replace(item, status="completed")


def test_unknown_status_and_unscoped_page_are_rejected():
    with pytest.raises(InvalidValue):
        entry(status="provider says success")
    with pytest.raises(InvalidValue):
        ManagerActivityService(
            Repository(), cursor_codec=ManagerActivityCursorCodec(b"a" * 32)
        ).list(IDENTITY, store_id="", limit=1)
