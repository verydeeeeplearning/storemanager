from types import SimpleNamespace

from scripts.dev.r3b_completion_recovery_trace_eval import CompletionQuotaFault


def call(name, run="first"):
    return SimpleNamespace(
        tool_name=name,
        tool_call_id=name,
        identity=SimpleNamespace(
            run_id=run,
            authority_context={"manager_case_id": "synthetic-case"},
        ),
    )


def test_evaluation_fault_preserves_answer_and_new_worker_admission(monkeypatch):
    admitted = []
    fault = CompletionQuotaFault(
        "unused", lambda enforcer, item, **kw: admitted.append(item) or True
    )
    monkeypatch.setattr(fault, "_committed_native_result", lambda item: True)
    assert not fault.admit(None, call("complete_case"), per_run_limit=12)
    assert not fault.admit(None, call("manager_apportion_received_stock"), per_run_limit=12)
    assert fault.admit(None, call("manager_answer"), per_run_limit=14)
    assert fault.admit(None, call("complete_case", "recovery"), per_run_limit=12)
    assert [item.identity.run_id for item in admitted] == ["first", "recovery"]
    assert len(fault.denied) == 2


def test_evaluation_fault_never_denies_before_native_effect_and_result(monkeypatch):
    fault = CompletionQuotaFault("unused", lambda *a, **kw: True)
    monkeypatch.setattr(fault, "_committed_native_result", lambda item: False)
    assert fault.admit(None, call("complete_case"), per_run_limit=12)
    assert fault.blocked_run is None and not fault.denied
