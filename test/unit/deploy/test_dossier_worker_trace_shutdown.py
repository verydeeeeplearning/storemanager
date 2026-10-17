"""The actual CLI drains the selected sink on success, error and SIGTERM."""

import signal

import pytest
from scripts.workers import run_dossier_worker
from src.infrastructure.agents.dossier_worker import DossierWorker


@pytest.mark.parametrize("result", ["empty", "tenant_error", "exception", "sigterm"])
def test_cli_always_drains_its_worker_and_restores_the_signal_handler(monkeypatch, result):
    closed, handlers = [], []
    previous = object()

    def install(signum, handler):
        assert signum == signal.SIGTERM
        handlers.append(handler)
        return previous

    class Worker:
        def run_once(self):
            if result == "exception":
                raise RuntimeError("private failure")
            if result == "sigterm":
                handlers[0](signal.SIGTERM, None)
            return {"errors": ["tenant"] if result == "tenant_error" else []}

        def shutdown(self):
            closed.append(True)

    monkeypatch.setattr(run_dossier_worker, "build_dossier_worker", lambda: Worker())
    monkeypatch.setattr(signal, "signal", install)
    if result == "exception":
        with pytest.raises(RuntimeError):
            run_dossier_worker.main([])
    elif result == "sigterm":
        with pytest.raises(SystemExit) as caught:
            run_dossier_worker.main([])
        assert caught.value.code == 143
    else:
        assert run_dossier_worker.main([]) == (1 if result == "tenant_error" else 0)
    assert closed == [True]
    assert handlers[-1] is previous


@pytest.mark.parametrize("flush", [True, False, "exception"])
@pytest.mark.parametrize("shutdown_error", [False, True])
def test_trace_delivery_failure_does_not_reexecute_or_change_the_business_result(
    monkeypatch, caplog, flush, shutdown_error
):
    calls = []

    class Exporter:
        export_counts = object()

        def force_flush(self, timeout_millis):
            calls.append(("flush", timeout_millis))
            if flush == "exception":
                raise RuntimeError("PRIVATE transport failure")
            return flush

        def shutdown(self):
            calls.append("shutdown")
            if shutdown_error:
                raise RuntimeError("PRIVATE cleanup failure")

    worker = DossierWorker(
        tenant_ids=lambda: (),
        scope_for=lambda _t: None,
        runner_for=lambda *_a: None,
        trace_exporter=Exporter(),
    )
    monkeypatch.setattr(run_dossier_worker, "build_dossier_worker", lambda: worker)
    monkeypatch.setattr(signal, "signal", lambda *_args: None)
    assert run_dossier_worker.main([]) == 0
    assert calls == [("flush", 5000), "shutdown"]
    assert "PRIVATE" not in caplog.text
