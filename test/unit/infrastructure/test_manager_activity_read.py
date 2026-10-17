"""Metadata sources and existing queue are merged without reinterpreting private or future work."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_activity import ActivityPosition
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_activity import PostgresManagerActivityRead
from src.infrastructure.persistence.manager_case_repository import _action_json
from test.unit.infrastructure.test_manager_agent_case_notes import Reader

NOW = datetime(2026, 10, 9, tzinfo=UTC)
STORE = str(uuid4())
IDENTITY = SimpleNamespace(tenant_id=str(uuid4()), actor_id=str(uuid4()), role="owner")


def raw(kind, **changes):
    return (
        dict(
            entry_id=f"{kind}:{uuid4()}",
            kind=kind,
            store_id=STORE,
            occurred_at=NOW - timedelta(seconds=1),
            status="monitoring" if kind == "case_active" else "completed",
            scheduled_for=None,
            case_id=str(uuid4()) if kind == "case_active" else None,
            approval_id=None,
        )
        | changes
    )


@pytest.fixture
def adapter(monkeypatch):
    rows = [raw("case_active"), raw("run_finished", occurred_at=NOW - timedelta(seconds=2))]
    queries = []
    current = {"authorized": True, "questions": False, "checks": 0, "question_case": Reader().case}

    class Cursor:
        def execute(self, sql, params=()):
            queries.append((sql, params))
            self.sql, self.params = sql, params

        def fetchone(self):
            return {"ready": current["questions"]}

        def fetchall(self):
            wire = _action_json(current["question_case"].next_user_action)
            expected = (
                self.params[6] if "c.next_user_action->>'kind'=%s" in self.sql else "provide_facts"
            )
            return [
                row
                for row in rows
                if row["kind"] != "owner_question" or wire.obj["kind"] == expected
            ]

    class Access:
        def resolve_human(self, identity, *, scope):
            current["checks"] += 1
            if not current["authorized"]:
                raise PermissionDenied("current owner scope revoked")
            assert identity is IDENTITY and scope.store_id == STORE
            return object()

        @contextmanager
        def session(self, scope, actor):
            yield Cursor()

    approvals = [
        dict(
            id=f"approval:{uuid4()}",
            store_id=STORE,
            created_at=NOW,
            status="pending",
            action_preview="PRIVATE",
            requester_actor_id="PRIVATE",
        )
    ]
    monkeypatch.setattr("src.infrastructure.persistence.manager_activity.db_now", lambda cur: NOW)

    def queue(identity):
        return approvals

    repo = PostgresManagerActivityRead(lambda: None, approval_reader=queue)
    repo._access = Access()
    return repo, rows, queries, current, approvals


def read(adapter, **changes):
    options = dict(as_of=NOW, before=None, limit=2, now=NOW)
    options.update(changes)
    return adapter[0].page(IDENTITY, STORE, **options)


def test_sorted_sources_and_current_approval_queue_never_copy_private_preview(adapter):
    page = read(adapter)
    assert [item.kind.value for item in page.items] == ["approval_pending", "case_active"]
    assert page.has_more and "PRIVATE" not in repr(page)
    assert adapter[3]["checks"] == 2
    assert all(
        "c.body" not in sql and "n.body" not in sql and "payload_ref" not in sql
        for sql, _ in adapter[2]
    )


def test_missing_future_question_tables_leave_existing_feed_usable(adapter):
    page = read(adapter)
    assert page.items
    query = next(sql for sql, _ in adapter[2] if sql.startswith("WITH scope"))
    assert "FROM agent_manager_case_notes" not in query


def test_optional_question_source_requires_exact_current_private_head(adapter):
    adapter[3]["questions"] = True
    read(adapter)
    query, params = next(
        (sql, params) for sql, params in adapter[2] if sql.startswith("WITH scope")
    )
    assert "c.version=t.after_version" in query and "c.lifecycle='needs_takeover'" in query
    assert "n.owner_actor_id=%s" in query and IDENTITY.actor_id in params
    assert "n.expires_at>clock_timestamp()" in query and "n.body" not in query


def test_actual_case_writer_kind_is_consumed_by_optional_question_activity(adapter):
    adapter[3]["questions"] = True
    adapter[1].append(
        raw("owner_question", status="pending", case_id=adapter[3]["question_case"].case_id)
    )
    page = read(adapter, limit=100)
    [question] = [item for item in page.items if item.kind.value == "owner_question"]
    assert question.case_id == adapter[3]["question_case"].case_id
    assert "PRIVATE" not in repr(question)


def test_revocation_during_approval_read_blocks_previously_read_metadata(adapter):
    def revoke(identity):
        adapter[3]["authorized"] = False
        return adapter[4]

    adapter[0]._approvals = revoke
    with pytest.raises(PermissionDenied):
        read(adapter)


def test_cursor_position_is_in_the_sql_and_does_not_duplicate_current_queue_entries(adapter):
    approval = adapter[4][0]
    position = ActivityPosition(NOW, f"approval_pending:{approval['id']}")
    page = read(adapter, before=position)
    assert all(item.kind.value != "approval_pending" for item in page.items)
    assert any(position.entry_id in params for _, params in adapter[2])
