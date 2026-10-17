from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from src.domain.value_objects.delivery_stage import DeliveryStage
from src.infrastructure.api.manager_deadline_briefing import deadline_briefing_item

NOW = datetime(2026, 10, 10, 3, tzinfo=UTC)


def row():
    return dict(
        notification_id=str(uuid4()),
        store_id=str(uuid4()),
        store_name="성수점",
        grant_id=str(uuid4()),
        alert_date=date(2026, 10, 10),
        deadline=date(2026, 10, 17),
        created_at=NOW,
        extracted_at=NOW,
        ttl_days=30,
        source="bizinfo",
        apply_end="20261017",
        source_expires_at=None,
        onboarding_state="STORE_ACTIVE",
        billing_state="PAYMENT_ACTIVE",
        native_case_id=None,
        title="PRIVATE injected title",
        body="PRIVATE raw payload",
    )


def test_deadline_delivery_is_read_only_and_has_no_invented_case_or_raw_message():
    data = row()
    item = deadline_briefing_item(data, now=NOW)
    assert item is not None
    assert item.case_id is item.case_version is None
    assert item.read_target.kind == "grant_opportunity"
    assert str(item.read_target.opportunity_id) == data["grant_id"]
    assert str(item.read_target.store_id) == data["store_id"]
    assert item.next_user_action is None
    assert item.effect_capability.value == "READ_ONLY"
    assert "PRIVATE" not in item.model_dump_json()
    assert "완료" not in item.title


@pytest.mark.parametrize(
    "change",
    ["deadline", "current_deadline", "catalog_ttl", "source_ttl", "future", "fixture", "locked"],
)
def test_expired_or_changed_source_has_no_fallback_card(change):
    data = row()
    if change == "deadline":
        data["deadline"] = date(2026, 10, 9)
    elif change == "current_deadline":
        data["apply_end"] = "20261018"
    elif change == "catalog_ttl":
        data["extracted_at"] = NOW - timedelta(days=31)
    elif change == "source_ttl":
        data["source_expires_at"] = NOW
    elif change == "future":
        data["created_at"] = NOW + timedelta(seconds=1)
    elif change == "fixture":
        data["source"] = "fixture"
    else:
        data["onboarding_state"] = "STORE_LOCKED"
    assert deadline_briefing_item(data, now=NOW) is None


def test_case_less_card_cannot_carry_an_execution_action_or_case_version():
    item = deadline_briefing_item(row(), now=NOW)
    assert item is not None
    with pytest.raises(ValidationError):
        type(item).model_validate({**item.model_dump(), "case_version": 1})
    with pytest.raises(ValidationError):
        type(item).model_validate({**item.model_dump(), "read_target": None})


def test_a_notice_without_stage_evidence_is_only_prepared():
    item = deadline_briefing_item(row(), now=NOW)
    assert item is not None
    assert item.delivery_stage is DeliveryStage.PREPARED


@pytest.mark.parametrize(
    ("evidence", "expected"),
    [
        ({"published_at": NOW}, DeliveryStage.APP_PUBLISHED),
        ({"published_at": NOW, "reached_at": NOW, "read_at": NOW}, DeliveryStage.READ),
        ({"published_at": NOW, "unknown_since": NOW}, DeliveryStage.UNKNOWN),
        # 모순된 증거(게시 없이 열람)는 도달로 올리지 않고 결과 불명으로 둔다.
        ({"read_at": NOW}, DeliveryStage.UNKNOWN),
    ],
)
def test_the_notice_reports_the_stage_its_evidence_supports(evidence, expected):
    item = deadline_briefing_item({**row(), **evidence}, now=NOW)
    assert item is not None
    assert item.delivery_stage is expected
