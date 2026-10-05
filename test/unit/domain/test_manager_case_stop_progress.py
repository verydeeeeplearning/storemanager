from src.domain.services.manager_case_stop_progress import (
    StopProgressState,
    project_stop_progress,
)


def test_without_stop_request_does_not_claim_stop():
    assert project_stop_progress(requested=False).state is StopProgressState.NONE


def test_current_step_must_finish_before_stop_is_confirmed():
    assert (
        project_stop_progress(requested=True, pending_runs=1).state is StopProgressState.REQUESTED
    )
    assert project_stop_progress(requested=True).state is StopProgressState.STOPPED


def test_sent_and_unknown_delivery_cannot_be_called_cancelled():
    sent = project_stop_progress(requested=True, outbox_statuses=("dispatched",))
    unknown = project_stop_progress(requested=True, outbox_statuses=("outcome_unknown",))
    assert sent.delivery == "already_sent"
    assert unknown.delivery == "unknown"
    assert unknown.state is StopProgressState.REQUESTED
    assert sent.state is StopProgressState.STOPPED


def test_inflight_send_and_missing_authority_keep_stop_unconfirmed():
    assert (
        project_stop_progress(requested=True, outbox_statuses=("leased",)).state
        is StopProgressState.REQUESTED
    )
    assert (
        project_stop_progress(requested=True, authority_missing=True).state
        is StopProgressState.UNKNOWN
    )


def test_cancelled_jobs_are_confirmed_and_receipts_are_not_erased():
    assert (
        project_stop_progress(requested=True, outbox_statuses=("cancelled",)).delivery
        == "cancelled"
    )
    assert project_stop_progress(requested=True, has_receipts=True).delivery == "already_sent"


def test_unknown_outbox_status_is_never_a_confirmed_stop():
    result = project_stop_progress(requested=True, outbox_statuses=("future_status",))
    assert result.state is StopProgressState.REQUESTED
    assert result.delivery == "unknown"


def test_failed_or_expired_delivery_is_never_evidence_of_a_send():
    for status in ("dead_letter", "expired_unexecuted"):
        result = project_stop_progress(requested=True, outbox_statuses=(status,))
        assert result.delivery == "unknown"
        assert result.state is StopProgressState.STOPPED
