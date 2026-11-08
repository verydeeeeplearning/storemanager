"""실제 발송 접합부가 준비·게시를 도달로 올리지 않는지 확인합니다."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from src.domain.value_objects.delivery_stage import DeliveryEvidence, DeliveryStage
from src.domain.value_objects.driver_data import DeliveryResult
from src.infrastructure.agents.notifier_seam import ChannelBoundNotifier
from src.infrastructure.agents.persistence.ledger_repo import serialize_delivery
from src.infrastructure.agents.tools.signal import signal_handler
from src.infrastructure.drivers.notify import InAppNotifyDriver, build_state_notification_deliver

from test.builders import make_run_context
from test.unit.agents.application.test_emit_signal import CANDIDATE, CASE, NOW, STORE, build


class InApp:
    def send(self, target, message, channel):
        return DeliveryResult(status="delivered", channel=channel, target_id=target["id"])


class Outbox:
    def enqueue(self, **kwargs):
        return "outbox-receipt-1"


def notifier(channel="app"):
    return ChannelBoundNotifier(
        ctx=make_run_context(),
        scope=object(),
        inapp=InApp(),
        outbox=Outbox(),
        render=lambda _: ("제목", "본문"),
        channel=channel,
    )


def test_queued_external_dispatch_is_not_recorded_as_delivered() -> None:
    emit, ledger = build(notifier("kakao"))
    record = emit.execute(STORE, CASE, CANDIDATE)
    assert record.status.value == "queued"
    assert record.delivery_stage is DeliveryStage.PREPARED
    assert record.receipt_ref == "outbox-receipt-1"
    assert ledger.deliveries == [record]


def test_a_driver_success_without_evidence_does_not_prove_app_publication_or_reach() -> None:
    emit, _ = build(notifier())
    record = emit.execute(STORE, CASE, CANDIDATE)
    assert record.status.value == "unknown"
    assert record.delivery_stage is None


def test_legacy_none_return_does_not_prove_delivery() -> None:
    class LegacyNotifier:
        def send(self, *args):
            return None

    emit, _ = build(LegacyNotifier())
    assert emit.execute(STORE, CASE, CANDIDATE).status.value == "unknown"


@pytest.mark.parametrize("reached,read", [(False, False), (True, False), (True, True)])
def test_receipt_stage_survives_the_use_case_and_ledger(reached, read) -> None:
    class ConfirmedNotifier:
        def send(self, *args):
            return DeliveryResult(
                status="delivered",
                channel="app",
                target_id="synthetic-recipient",
                receipt_ref="notification-1",
                evidence=DeliveryEvidence(
                    published_at=NOW,
                    reached_at=NOW if reached else None,
                    read_at=NOW if read else None,
                ),
            )

    emit, _ = build(ConfirmedNotifier())
    record = emit.execute(STORE, CASE, CANDIDATE)
    expected = (
        DeliveryStage.READ
        if read
        else DeliveryStage.REACHED
        if reached
        else DeliveryStage.APP_PUBLISHED
    )
    assert record.delivery_stage is expected
    assert record.status.value == ("delivered" if reached else "app_published")
    stored = serialize_delivery(record)
    assert stored["delivery_stage"] == expected.value
    assert stored["receipt_ref"] == "notification-1"


def test_queued_tool_result_does_not_tell_the_model_emitted() -> None:
    emit, _ = build(notifier("kakao"))
    result = signal_handler(emit)(
        store_id=STORE.value,
        case_id=CASE.value,
        judgment_type="eligibility",
        criterion_source="statutory",
        claim="대상입니다",
        impact_score=0.5,
        evidence=[],
    )
    assert result["status"] == "queued"
    assert result["delivery_stage"] == "prepared"


def test_failure_reason_does_not_copy_secret_exception_text_into_the_ledger() -> None:
    class BrokenNotifier:
        def send(self, *args):
            raise ConnectionError("Bearer synthetic-secret-do-not-store")

    emit, _ = build(BrokenNotifier())
    record = emit.execute(STORE, CASE, CANDIDATE)
    assert record.status.value == "failed"
    assert "ConnectionError" in record.detail
    assert "synthetic-secret" not in record.detail


def test_production_inapp_driver_returns_the_same_persisted_publication_on_replay() -> None:
    class Repo:
        def __init__(self):
            self.rows = []

        def query(self, *args):
            return self.rows

        def insert(self, entity, row, scope):
            stored = {**row, "published_at": NOW}
            self.rows.append(stored)
            return stored

    repo = Repo()
    bound = notifier()
    scope = SimpleNamespace(tenant_id=bound.ctx.identity.tenant_id)
    driver = InAppNotifyDriver(deliver=build_state_notification_deliver(repo, scope))
    emit, _ = build(replace(bound, scope=scope, inapp=driver))
    first = emit.execute(STORE, CASE, CANDIDATE)
    replay = emit.execute(STORE, CASE, CANDIDATE)
    assert first.status.value == replay.status.value == "app_published"
    assert first.delivery_stage is DeliveryStage.APP_PUBLISHED
    assert first.receipt_ref == replay.receipt_ref == repo.rows[0]["id"]
    assert len(repo.rows) == 1
    assert first.channel == "app"


def test_opt_out_does_not_fall_through_to_another_delivery_queue() -> None:
    class ForbiddenOutbox:
        def enqueue(self, **kwargs):
            raise AssertionError("opt-out must not enqueue")

    bound = notifier()
    driver = InAppNotifyDriver(deliver=lambda *args: None, opt_out={bound.ctx.identity.actor_id})
    emit, _ = build(replace(bound, inapp=driver, outbox=ForbiddenOutbox()))
    result = emit.execute(STORE, CASE, CANDIDATE)
    assert result.status.value == "suppressed"
    assert result.delivery_stage is None


@pytest.mark.parametrize("channel,future", [("kakao", False), ("app", True)])
def test_unusable_stage_evidence_is_not_promoted_to_reach(channel, future) -> None:
    class BadEvidence:
        def send(self, *args):
            at = NOW + timedelta(seconds=1) if future else NOW
            return DeliveryResult(
                status="delivered",
                channel=channel,
                target_id="recipient",
                receipt_ref="ref-1",
                evidence=DeliveryEvidence(published_at=at, reached_at=at),
            )

    emit, _ = build(BadEvidence())
    result = emit.execute(STORE, CASE, CANDIDATE)
    assert result.status.value == "unknown"
    assert result.delivery_stage is None


def test_outbox_duplicate_is_unconfirmed_until_its_current_outcome_is_read() -> None:
    class DuplicateOutbox:
        def enqueue(self, **kwargs):
            return None

    bound = replace(notifier("kakao"), outbox=DuplicateOutbox())
    emit, _ = build(bound)
    record = emit.execute(STORE, CASE, CANDIDATE)
    assert record.status.value == "unknown"
    assert record.delivery_stage is None
    assert record.receipt_ref.startswith("agent-notify:")
    assert bound.dispatch(case_id=CASE, candidate=CANDIDATE) == "outbox:duplicate"


def test_frequency_reason_and_retry_time_reach_the_tool_and_ledger() -> None:
    class Held:
        def send(self, *args):
            return DeliveryResult(
                status="skipped_frequency",
                channel="app",
                target_id="recipient",
                detail="cooldown",
                retry_at=NOW + timedelta(hours=6),
            )

    emit, ledger = build(Held())
    result = signal_handler(emit)(
        store_id=STORE.value,
        case_id=CASE.value,
        judgment_type="eligibility",
        criterion_source="statutory",
        claim="대상",
        impact_score=0.5,
        evidence=[],
    )
    assert result["status"] == "suppressed" and result["detail"] == "cooldown"
    assert result["retry_at"] == (NOW + timedelta(hours=6)).isoformat()
    assert ledger.deliveries[-1].retry_at == NOW + timedelta(hours=6)
