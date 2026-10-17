"""Private retention remains a tick duty when the autonomous worker is closed."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from src.infrastructure.runtime.tick_maintenance import (
    MaintenanceSweepTotals,
    run_maintenance_sweeps,
)

TENANT = "11111111-1111-1111-1111-111111111111"
KINDS = ("output", "note", "attestation")


def sweep(**callbacks):
    totals, errors = MaintenanceSweepTotals(), []
    run_maintenance_sweeps(
        TENANT,
        hitl_expiry=None,
        checkpoint_retention=None,
        retention_sweeper=None,
        totals=totals,
        error_sink=errors,
        **callbacks,
    )
    return totals, errors


def test_private_artifacts_have_separate_counts_without_a_model_or_actor():
    totals, errors = sweep(
        manager_output_retention=lambda tenant: 2 if tenant == TENANT else 0,
        manager_note_retention=lambda tenant: 3 if tenant == TENANT else 0,
        manager_attestation_retention=lambda tenant: 4 if tenant == TENANT else 0,
    )
    assert totals.manager_output_expired == 2
    assert totals.manager_note_expired == 3
    assert totals.manager_attestation_expired == 4
    assert errors == []


@pytest.mark.parametrize("failed", KINDS)
def test_one_private_purge_failure_is_visible_and_does_not_skip_the_others(failed, caplog):
    calls = []

    def callback(kind):
        def run(tenant):
            calls.append((kind, tenant))
            if kind == failed:
                raise RuntimeError("private question text must stay private")
            return 1

        return run

    totals, errors = sweep(**{f"manager_{kind}_retention": callback(kind) for kind in KINDS})
    assert calls == [(kind, TENANT) for kind in KINDS]
    for kind in KINDS:
        assert getattr(totals, f"manager_{kind}_expired") == (0 if kind == failed else 1)
        assert getattr(totals, f"manager_{kind}_errors") == ([TENANT] if kind == failed else [])
    assert errors == [f"manager-{failed}-retention:{TENANT}"]
    assert "private question text" not in caplog.text + repr(totals) + repr(errors)


class Connection:
    def __init__(self, calls):
        self.calls = calls
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def transaction(self):
        return nullcontext()

    def cursor(self, **_):
        return nullcontext(self)

    def execute(self, query, params):
        self.calls.append((query, params))
        self.result = {"count": 2}

    def fetchone(self):
        return self.result


@pytest.mark.parametrize("agent_flag", [None, "false", "true"])
def test_default_production_tick_assembles_retention_when_worker_settings_are_absent(
    monkeypatch, agent_flag
):
    from src.infrastructure.composition import parts, runtime
    from src.infrastructure.runtime import canary_tick, tick

    monkeypatch.setenv("APP_ENV", "prod")
    for name in (*parts._MANAGER_WORKER_FLAGS, *parts._MANAGER_WORKER_SETTINGS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("MANAGER_RUN_ADMISSION", raising=False)
    if agent_flag is None:
        monkeypatch.delenv("MANAGER_AGENT_ENABLED", raising=False)
    else:
        monkeypatch.setenv("MANAGER_AGENT_ENABLED", agent_flag)
    assert parts.manager_message_worker_configured() is False
    monkeypatch.setattr(runtime.config, "_list_tenant_ids", lambda _: [TENANT])
    monkeypatch.setattr(runtime, "_build_default_agent_driver", lambda *_, **__: None)
    monkeypatch.setattr(runtime, "build_secure_mcp_runtime_from_env", lambda: None)
    monkeypatch.setattr(parts, "build_remote_sandbox_from_env", lambda: None)
    monkeypatch.setattr(
        runtime, "build_authorized_tick_dispatcher", lambda _, *, fallback, **__: fallback
    )
    monkeypatch.setattr(
        tick, "run_tick", lambda **_: tick.TickReport(advanced=(), completed=(), dispatched=0)
    )
    monkeypatch.setattr(canary_tick, "reconcile_runtime_canaries", lambda *_: ([], []))
    calls = []

    def factory():
        return Connection(calls)

    runner = runtime.build_tick_runtime(
        app_factory=factory,
        admin_factory=factory,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),
        model_gateway=object(),
        runtime_tracer=SimpleNamespace(record_outbox=lambda *_: None),
        aggregate_saga_worker=object(),
        canary_reconciler=object(),
        checkpoint_sweeper=SimpleNamespace(
            sweep=lambda _: SimpleNamespace(deleted_threads=0, backlog_may_remain=False)
        ),
        approval_sweeper=SimpleNamespace(
            sweep=lambda _: SimpleNamespace(
                timed_out_runs=0,
                invalid_policy_runs=0,
                orphan_requeued_runs=0,
                backlog_may_remain=False,
            )
        ),
        grant_deadline_worker=SimpleNamespace(
            sweep_tenant=lambda _: SimpleNamespace(skipped_reason="test")
        ),
        manager_memory_retention=lambda _: 0,
    )
    assert runner is not None
    report = runner()
    assert report["manager_messages_configured"] is False
    assert report["driver_kind"] == "unconfigured"
    for kind in KINDS:
        assert report[f"manager_{kind}_retention_configured"] is True
        assert report[f"manager_{kind}_expired"] == 2
        assert report[f"manager_{kind}_errors"] == []
    purges = [(sql, params) for sql, params in calls if "app.purge_" in sql]
    assert purges == [
        ("SELECT app.purge_manager_operational_outputs(%s,%s) AS count", (TENANT, 250)),
        ("SELECT app.purge_manager_agent_case_notes(%s,%s) AS count", (TENANT, 250)),
        ("SELECT app.purge_manager_human_attestations(%s,%s) AS count", (TENANT, 250)),
    ]


def test_private_retention_uses_three_transactions_with_tenant_only_scope():
    from src.infrastructure.persistence.manager_private_retention import (
        PostgresManagerPrivateRetention,
    )

    calls, connections = [], []

    def connect():
        conn = Connection(calls)
        connections.append(conn)
        return conn

    retention = PostgresManagerPrivateRetention(connect, batch_size=1)
    assert [
        retention.purge_outputs(TENANT),
        retention.purge_notes(TENANT),
        retention.purge_attestations(TENANT),
    ] == [2, 2, 2]
    assert len(connections) == 3
    assert sum("set_config('app.tenant_id'" in sql for sql, _ in calls) == 3
    assert all("request.jwt.claims" not in sql for sql, _ in calls)
    assert all(params == (TENANT, 1) for sql, params in calls if "app.purge_" in sql)


@pytest.mark.parametrize("batch", [0, 1001, True, 2.5])
def test_private_retention_rejects_unbounded_batches_before_connecting(batch):
    from src.infrastructure.persistence.manager_private_retention import (
        PostgresManagerPrivateRetention,
    )

    with pytest.raises(ValueError, match="batch_size"):
        PostgresManagerPrivateRetention(
            lambda: pytest.fail("unexpected connection"), batch_size=batch
        )
