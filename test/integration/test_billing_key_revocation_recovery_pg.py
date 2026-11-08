"""Keep replaced-key cleanup durable across provider failure, restart and reactivation."""

import pytest

from test.integration.test_billing_replaced_key_revoke_pg import (
    _KeyedGateway,
    _method,
    _product,
    _stored_key,
)
from test.integration.test_recurring_billing_local_run_pg import fake_toss as fake_toss

pytestmark = pytest.mark.integration


def last_operation(pg_admin):
    return pg_admin.execute(
        "SELECT to_jsonb(o) AS body FROM billing_subscription_operations o "
        "ORDER BY revision DESC LIMIT 1"
    ).fetchone()["body"]


def due_now(pg_admin):
    pg_admin.execute(
        "UPDATE billing_subscription_operations "
        "SET replaced_key_retry_at=now()-interval '1 second' "
        "WHERE replaced_key_revoke_status IN ('PENDING','UNKNOWN')"
    )


def recovery(admin_conn_factory, gateway):
    from src.infrastructure.billing.key_revocations import PostgresBillingKeyRevocations

    return PostgresBillingKeyRevocations(admin_conn_factory, gateway.cancel)


def test_failed_revoke_can_resume_after_process_restart(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    _method(product, "second")
    operation = last_operation(pg_admin)
    assert operation.get("replaced_provider_ref") == "key-first"
    assert operation.get("replaced_key_revoke_status") == "UNKNOWN"
    assert _stored_key(pg_admin) == "key-second"
    assert gateway.revoked == ["key-first"]

    gateway._revoke_result = True
    due_now(pg_admin)
    restarted = recovery(admin_conn_factory, gateway)
    assert restarted.run_once(limit=1).revoked == 1
    assert restarted.run_once(limit=1).revoked == 0
    assert gateway.revoked == ["key-first", "key-first"]
    assert _stored_key(pg_admin) == "key-second"
    operation = last_operation(pg_admin)
    assert operation["replaced_key_revoke_status"] == "SUCCEEDED"
    assert operation["replaced_key_revoke_attempts"] == 2


def test_the_actual_collection_job_recovers_keys_with_new_collection_disabled(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, fake_toss, capsys
):
    import json

    from scripts.workers import run_recurring_billing

    from test.conftest import _ADMIN_DSN

    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    _method(product, "second")
    due_now(pg_admin)
    env = {
        "STOREOS_SERVICE_DSN": _ADMIN_DSN,
        "BILLING_PROVIDER_MODE": "test",
        "PAYMENT_GATEWAY_API_KEY": "test_sk_local_fake_only",
        "BILLING_PROVIDER_BASE_URL": fake_toss.base_url,
        "BILLING_COLLECTION_ENABLED": "0",
    }
    assert run_recurring_billing.main(["run-once", "--limit", "1"], environ=env) == 0
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert result["key_revocations"] == {"checked": 1, "revoked": 1, "unresolved": 0}
    assert result["dispatched"] == 0
    assert fake_toss.delete_count == 1
    assert fake_toss.post_count == 0
    assert _stored_key(pg_admin) == "key-second"
    assert run_recurring_billing.main(["run-once", "--limit", "1"], environ=env) == 0
    assert fake_toss.delete_count == 1


def test_schema_rejects_a_target_without_an_explicit_cleanup_state(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    import psycopg

    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    with pytest.raises(psycopg.errors.CheckViolation), pg_admin.transaction():
        pg_admin.execute(
            "UPDATE billing_subscription_operations SET replaced_provider_ref='synthetic-orphan'"
        )


def test_replacement_commit_retains_cleanup_intent_before_any_provider_delete(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, monkeypatch
):
    gateway = _KeyedGateway()
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")

    def crash_after_commit(*args):
        raise KeyboardInterrupt("synthetic process exit")

    monkeypatch.setattr(product, "_revoke_replaced_key", crash_after_commit)
    with pytest.raises(KeyboardInterrupt, match="synthetic process exit"):
        _method(product, "second")
    assert _stored_key(pg_admin) == "key-second"
    assert gateway.revoked == []
    operation = last_operation(pg_admin)
    assert operation.get("replaced_provider_ref") == "key-first"
    assert operation.get("replaced_key_revoke_status") == "PENDING"

    assert recovery(admin_conn_factory, gateway).run_once(limit=1).revoked == 1
    assert gateway.revoked == ["key-first"]
    assert _stored_key(pg_admin) == "key-second"


def test_pending_revoke_target_cannot_become_the_current_key_again(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first:a")
    _method(product, "second")

    result = _method(product, "first:b")

    assert _stored_key(pg_admin) == "key-second"
    assert last_operation(pg_admin)["provider_reason"] == "key_revocation_conflict"
    assert result.has_payment_method is True
    from test.integration.test_billing_method_replacement_admission_pg import _OWNER

    current = product.current_subscription(_OWNER)
    assert current.operation_state == "UNKNOWN"
    assert "key-first" not in current.model_dump_json()
    assert "key-second" not in current.model_dump_json()
    gateway._revoke_result = True
    due_now(pg_admin)
    assert recovery(admin_conn_factory, gateway).run_once(limit=10).revoked == 1
    assert gateway.revoked == ["key-first", "key-first"]


def test_a_due_legacy_target_that_is_current_is_never_deleted(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    _method(product, "second")
    pg_admin.execute("UPDATE billing_subscriptions SET pg_customer_ref='key-first'")
    due_now(pg_admin)
    before = list(gateway.revoked)

    result = recovery(admin_conn_factory, gateway).run_once(limit=1)

    assert result.unresolved == 1
    assert gateway.revoked == before
    assert _stored_key(pg_admin) == "key-first"
    assert last_operation(pg_admin)["provider_reason"] == "previous_key_is_current"


def test_retry_backoff_is_enforced_even_for_a_direct_retry_call(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    _method(product, "second")
    operation = last_operation(pg_admin)
    service = recovery(admin_conn_factory, gateway)

    assert service.run_once(limit=1).checked == 0
    assert service.retry(operation["tenant_id"], operation["operation_id"]) is None
    assert gateway.revoked == ["key-first"]


def test_concurrent_workers_serialize_the_same_provider_delete(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory
):
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    gateway = _KeyedGateway(revoke_result=False)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _method(product, "first")
    _method(product, "second")
    due_now(pg_admin)
    entered = threading.Event()
    release = threading.Event()
    second_entered = threading.Event()
    calls = []
    lock = threading.Lock()

    def slow_delete(**kwargs):
        with lock:
            calls.append(kwargs)
            if len(calls) > 1:
                second_entered.set()
        entered.set()
        assert release.wait(10)
        return True

    from src.infrastructure.billing.key_revocations import PostgresBillingKeyRevocations

    service = PostgresBillingKeyRevocations(admin_conn_factory, slow_delete)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.run_once, limit=1)
        try:
            assert entered.wait(5)
            second = pool.submit(service.run_once, limit=1)
            deadline = time.monotonic() + 3
            blocked = False
            while time.monotonic() < deadline and not second_entered.is_set():
                blocked = pg_admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                    "WHERE datname=current_database() AND wait_event_type='Lock' "
                    "AND cardinality(pg_blocking_pids(pid))>0) AS blocked"
                ).fetchone()["blocked"]
                if blocked:
                    break
                time.sleep(0.02)
            assert blocked and not second_entered.is_set()
        finally:
            release.set()
        assert first.result(timeout=5).revoked == 1
        assert second.result(timeout=5).revoked == 0
    assert len(calls) == 1
    assert _stored_key(pg_admin) == "key-second"


@pytest.mark.parametrize("completed", [False, True], ids=["pending", "already_deleted"])
def test_reactivation_cannot_use_a_key_with_a_committed_deletion_intent(
    seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, completed
):
    from test.integration.test_billing_method_replacement_admission_pg import _OWNER
    from test.integration.test_billing_replaced_key_revoke_pg import _subscribe

    gateway = _KeyedGateway(revoke_result=completed)
    product = _product(app_conn_factory, admin_conn_factory, gateway)
    _subscribe(product, "first:a")
    _method(product, "second")
    product.cancel_subscription(_OWNER)

    result = _subscribe(product, "first:b")

    assert _stored_key(pg_admin) != "key-first"
    assert result.state.value == "PAYMENT_PENDING"
    assert result.operation_state == "UNKNOWN"
    assert last_operation(pg_admin)["provider_reason"] == "key_revocation_conflict"
