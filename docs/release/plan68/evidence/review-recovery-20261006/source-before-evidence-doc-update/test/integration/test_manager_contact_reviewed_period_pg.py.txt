"""A staffing inquiry must stay in the actual accepted evidence's weekly period."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.services.korea_time import KST

from test.integration.test_manager_contact_preparation_api_pg import client, post
from test.integration.test_manager_contact_preparation_pg import effect_counts, prepare
from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_source_transaction_pg import StaffingGateway
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_intent_restore_pg import oracle
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture(autouse=True)
def reviewed_period(monkeypatch, request):
    offset = request.node.callspec.params.get("review_offset_days", 0)
    day = (datetime.now(UTC) + timedelta(days=2)).replace(
        hour=8, minute=0, second=0, microsecond=0
    ).astimezone(KST).date() + timedelta(days=offset)
    original = StaffingGateway.complete

    def complete(self, *args, **kwargs):
        output = original(self, *args, **kwargs)
        if output.tool_calls[0].name == "ManagerInterpretationOutput":
            output.tool_calls[0].arguments["items"][0]["business_date"] = day.isoformat()
        return output

    monkeypatch.setattr(StaffingGateway, "complete", complete)


def count_preparations(item):
    return item.admin.execute(
        "SELECT count(*) n FROM manager_vacancy_contact_preparations"
    ).fetchone()["n"]


@pytest.mark.parametrize("review_offset_days", [-7, 7])
def test_other_accepted_week_is_refused_atomically(inquiry, review_offset_days):
    item = inquiry
    before = oracle(item.admin)
    effects = effect_counts(item)
    assert count_preparations(item) == 0
    with pytest.raises(ManagerContractConflict, match="period|week"):
        prepare(item)
    assert count_preparations(item) == 0
    assert oracle(item.admin) == before
    assert effect_counts(item) == effects


@pytest.mark.parametrize("review_offset_days", [-7, 7])
def test_actual_http_refuses_other_accepted_week_without_a_preparation(inquiry, review_offset_days):
    item = inquiry
    before = oracle(item.admin)
    response = post(client(item), item)
    assert response.status_code == 409, response.text
    assert count_preparations(item) == 0
    assert oracle(item.admin) == before


@pytest.mark.parametrize("review_offset_days", [0])
def test_the_reviewed_period_keeps_the_real_preparation_and_exact_replay(
    inquiry, review_offset_days
):
    item = inquiry
    effects = effect_counts(item)
    api = client(item)
    first = post(api, item)
    assert first.status_code == 201, first.text
    assert post(api, item).json() == first.json()
    assert count_preparations(item) == 1
    assert effect_counts(item) == effects
