"""발송 접합부가 원자적 허용 판단을 먼저 거치는지 확인합니다."""

from dataclasses import replace

from src.domain.value_objects.driver_data import DeliveryResult

from test.unit.agents.test_notifier_seam import _InApp, _notifier, _Outbox


def test_a_denied_repeat_does_not_reach_either_effect_writer() -> None:
    calls = []

    class Gate:
        def dispatch(self, **kwargs):
            calls.append(kwargs)
            return DeliveryResult(
                status="skipped_frequency",
                channel="app",
                target_id="recipient",
                detail="repeat_limit",
            )

    inapp, outbox = _InApp(), _Outbox()
    bound = replace(
        _notifier(inapp, outbox),
        transactional_dispatch=Gate(),
        transaction_io=lambda _: (inapp, outbox),
    )
    result = bound.send("ignored-store", "case-1", "내용")
    assert result.status == "skipped_frequency"
    assert not inapp.calls and not outbox.calls
    assert calls[0]["case_ref"] == "case-1"
    assert len(calls[0]["attempt_ref"]) == 64


def test_an_allowed_emission_uses_only_the_transaction_bound_io() -> None:
    old_inapp, old_outbox = _InApp(), _Outbox()
    tx_inapp, tx_outbox = _InApp(), _Outbox()
    marker = object()

    class Gate:
        def dispatch(self, **kwargs):
            return kwargs["emit"](marker)

    def io(connection):
        assert connection is marker
        return tx_inapp, tx_outbox

    bound = replace(
        _notifier(old_inapp, old_outbox), transactional_dispatch=Gate(), transaction_io=io
    )
    bound.send("ignored-store", "case-1", "내용")
    assert len(tx_inapp.calls) == 1
    assert not old_inapp.calls and not old_outbox.calls and not tx_outbox.calls
