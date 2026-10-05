"""New candidate responses must retain existing current staff authority to commit."""

from copy import deepcopy

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.api.schedules import PostgresScheduleService
from test.unit.api.test_schedule_vacancy_self import AuthorityRows, response, service


@pytest.mark.parametrize("value", ["available", "unavailable", "question"])
def test_new_reply_loses_authority_after_staging_and_rolls_back(monkeypatch, value):
    rows = AuthorityRows()
    api = service(rows)
    before = deepcopy(rows.artifacts)
    insert = PostgresScheduleService._insert_artifact

    def stage_then_revoke(cur, identity, **kwargs):
        result = insert(cur, identity, **kwargs)
        assert rows.in_transaction and len(rows.artifacts) == len(before) + 1
        rows.active = False
        return result

    monkeypatch.setattr(api, "_insert_artifact", stage_then_revoke)
    with pytest.raises(PermissionDenied, match="active employee membership"):
        response(api, rows, value=value, key=f"new-response:authority:{value}")
    assert rows.artifacts == before and rows.transactions == ["rollback"]


@pytest.mark.parametrize("value", ["available", "unavailable", "question"])
def test_new_reply_holds_current_authority_until_same_transaction_commit(monkeypatch, value):
    rows = AuthorityRows()
    api = service(rows)
    original = PostgresScheduleService._self_access
    final_calls = []

    def observe(cur, identity, store_id, **kwargs):
        result = original(cur, identity, store_id, **kwargs)
        if kwargs.get("hold_authority_until_commit"):
            assert rows.in_transaction and cur is rows.last_cursor
            assert len(rows.artifacts) == 1
            final_calls.append((identity, store_id))
        return result

    monkeypatch.setattr(api, "_self_access", observe)
    result = response(api, rows, value=value, key=f"new-response:commit:{value}")
    assert result.artifact_kind == "candidate_response"
    assert len(final_calls) == 1
    assert rows.transactions == ["commit"]
