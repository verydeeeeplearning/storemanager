"""Exact receipts survive history, while a newly published version needs a new action."""

import pytest

from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmed_revision_pg import (
    _approve_revision,
    _draft,
    _prepare,
    _worker,
)
from test.integration.test_schedule_participant_acknowledgement_pg import (
    _ack,
    _body,
    _published,
    _rows,
    _target,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_revision_pending_keeps_old_receipt_then_new_publication_requires_new_explicit_ack(
    schedule_client, app_conn_factory, monkeypatch
):
    state = _published(schedule_client, app_conn_factory, monkeypatch)
    original = _target(state)
    first = _ack(state, original)
    assert first.status_code == 200, first.text
    retained = _rows(state)
    revision = _prepare(state, _draft(state))
    assert _target(state)["acknowledgement"] == first.json()
    assert _rows(state) == retained
    _approve_revision(revision)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="actual-ack-revision") == 2
    latest = _target(state)
    assert latest["confirmation_id"] != original["confirmation_id"]
    assert latest["draft_version"] == original["draft_version"] + 1
    assert latest["content_sha256"] != original["content_sha256"]
    assert latest["own_shifts"][0]["start_at"] == "2026-07-13T02:00:00Z"
    assert latest["acknowledgement"] is None
    assert _rows(state) == retained, "publication and GET cannot manufacture a new employee receipt"
    replay = _ack(state, original)
    assert replay.status_code == 200 and replay.json() == first.json()
    assert _target(state)["acknowledgement"] is None
    assert _ack(state, original, body=_body(original, key="stale-new-command")).status_code == 409
    assert _ack(state, latest).status_code == 409, (
        "an old idempotency key cannot acknowledge a new version"
    )
    assert _rows(state) == retained
    explicit = _ack(state, latest, body=_body(latest, key="explicit-new-version"))
    assert explicit.status_code == 200, explicit.text
    assert _target(state)["acknowledgement"] == explicit.json()
    rows = _rows(state)
    assert len(rows) == 2
    assert (
        next(row for row in rows if row["receipt_id"] == retained[0]["receipt_id"]) == retained[0]
    )
