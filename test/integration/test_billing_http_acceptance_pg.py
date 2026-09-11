"""Independent worker processes, real local HTTP, real PG, synthetic money only."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from src.domain.services.billing_policy import BillingPeriodWindow, BillingStoreEvent
from src.infrastructure.billing.collection_worker import (
    CollectionAuthorization,
    PostgresCollectionAuthorizationStore,
)
from src.infrastructure.billing.policy import PostgresBillingPolicyStore

from test.conftest import _ADMIN_DSN, DB_STORE_A, DB_TENANT_A
from test.integration.test_billing_policy_pg import _add_store, _at, _policy
from test.integration.test_billing_worker_pg import _authorize
from test.integration.test_recurring_billing_pg import _insert_subscription

pytestmark = pytest.mark.integration

_PROCESS = """
import json, os
from dataclasses import asdict
import httpx, psycopg
from src.infrastructure.billing.collection_worker import (
    PostgresCollectionAuthorizationStore, RecurringBillingWorker,
)
from src.infrastructure.billing.recurring import PostgresRecurringBillingService
from src.infrastructure.drivers.recurring_billing import TossRecurringChargeGateway
def connect():
    return psycopg.connect(os.environ['BILLING_TEST_DSN'])
class CrashAfterReceipt(PostgresRecurringBillingService):
    def _complete(self, *args, **kwargs):
        os._exit(91)
client = httpx.Client(base_url=os.environ['BILLING_TEST_HTTP'], timeout=20, trust_env=False)
gateway = TossRecurringChargeGateway(
    secret_key='test_sk_local_only',
    authorizations=PostgresCollectionAuthorizationStore(connect), client=client,
)
kind = PostgresRecurringBillingService
if os.environ['BILLING_TEST_CRASH'] == '1':
    kind = CrashAfterReceipt
try:
    result = RecurringBillingWorker(connect, kind(connect, gateway),
        collection_enabled=os.environ['BILLING_TEST_ENABLED'] == '1').run_once()
    print(json.dumps(asdict(result)))
finally:
    gateway.close()
"""


@pytest.fixture
def provider():
    state = {"posts": [], "gets": [], "receipts": {}, "lose": False, "block": False}
    entered, release = threading.Event(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["posts"].append(body)
            receipt = state["receipts"].setdefault(
                body["orderId"],
                {
                    "orderId": body["orderId"],
                    "totalAmount": body["amount"],
                    "currency": "KRW",
                    "type": "BILLING",
                    "status": "DONE",
                    "paymentKey": "synthetic-receipt-" + str(len(state["receipts"])),
                },
            )
            entered.set()
            if state["block"] and not release.wait(25):
                self.send_error(504)
                return
            if state["lose"]:
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            self.reply(receipt)

        def do_GET(self):
            order = self.path.rsplit("/", 1)[-1]
            state["gets"].append(order)
            self.reply(state["receipts"][order])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, f"http://127.0.0.1:{server.server_port}", entered, release
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _start(url, *, enabled=True, crash=False):
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    }
    env.update(
        BILLING_TEST_DSN=_ADMIN_DSN,
        BILLING_TEST_HTTP=url,
        BILLING_TEST_ENABLED=str(int(enabled)),
        BILLING_TEST_CRASH=str(int(crash)),
    )
    return subprocess.Popen(
        [sys.executable, "-c", _PROCESS],
        env=env,
        cwd=Path(__file__).resolve().parents[2],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _finish(process, expected=0):
    try:
        stdout, stderr = process.communicate(timeout=35)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        pytest.fail("isolated billing worker did not finish")
    assert process.returncode == expected, stderr
    return json.loads(stdout) if stdout.strip() else None


def test_two_processes_collect_once_and_preserve_late_success(
    seed_tenants, pg_admin, admin_conn_factory, provider
):
    _authorize(pg_admin, admin_conn_factory)
    state, url, entered, release = provider
    state["block"] = True
    first = _start(url)
    try:
        assert entered.wait(20)
        assert _finish(_start(url))["dispatched"] == 0
        pg_admin.execute("UPDATE billing_subscriptions SET state='CANCELLED',revision=5")
    finally:
        release.set()
        result = _finish(first)
    assert result["errors"] == 0
    assert len(state["posts"]) == len(state["receipts"]) == 1
    row = pg_admin.execute("SELECT status,provider_reason FROM billing_charges").fetchone()
    assert row == {"status": "SUCCEEDED", "provider_reason": "late_success_subscription_changed"}
    assert (
        pg_admin.execute("SELECT state FROM billing_subscriptions").fetchone()["state"]
        == "CANCELLED"
    )


@pytest.mark.parametrize("failure", ["lost_response", "process_death"])
def test_receipt_survives_lost_response_or_process_death_then_query_only_restart(
    seed_tenants, pg_admin, admin_conn_factory, provider, failure
):
    _authorize(pg_admin, admin_conn_factory)
    state, url, _, _ = provider
    state["lose"] = failure == "lost_response"
    _finish(_start(url, crash=failure == "process_death"), 91 if failure == "process_death" else 0)
    row = pg_admin.execute("SELECT status FROM billing_charges").fetchone()
    assert row["status"] == ("PENDING" if failure == "process_death" else "UNKNOWN")
    pg_admin.execute(
        "UPDATE billing_subscriptions SET state='CANCELLED',revision=5,pg_customer_ref=NULL"
    )
    pg_admin.execute(
        "UPDATE billing_charges SET retry_not_before=now()-interval '1 second',"
        "lease_expires_at=now()-interval '1 second'"
    )
    result = _finish(_start(url, enabled=False))
    assert result == {"reconciled": 1, "dispatched": 0, "unresolved": 0, "errors": 0}
    assert len(state["posts"]) == len(state["receipts"]) == len(state["gets"]) == 1
    assert (
        pg_admin.execute("SELECT status FROM billing_charges").fetchone()["status"] == "SUCCEEDED"
    )


def test_three_five_four_zero_store_periods_use_frozen_authorized_amounts(
    seed_tenants, pg_admin, admin_conn_factory, provider
):
    tenant = DB_TENANT_A
    _insert_subscription(pg_admin, tenant_id=tenant)
    policies = PostgresBillingPolicyStore(admin_conn_factory)
    policies.put_policy(_policy())
    stores = [DB_STORE_A, *[_add_store(pg_admin, tenant) for _ in range(4)]]
    for index, store in enumerate(stores):
        policies.record_store_event(
            tenant_id=tenant,
            event=BillingStoreEvent(
                store, "opened", _at(2026, 8 if index < 3 else 10, 1), f"opened-{index}"
            ),
        )
    policies.record_store_event(
        tenant_id=tenant, event=BillingStoreEvent(stores[2], "closed", _at(2026, 11, 1), "closed-2")
    )
    for index, store in enumerate(stores[:2] + stores[3:]):
        policies.record_store_event(
            tenant_id=tenant,
            event=BillingStoreEvent(store, "terminated", _at(2026, 12, 1), f"terminated-{index}"),
        )
    authorizations = PostgresCollectionAuthorizationStore(admin_conn_factory)
    state, url, _, _ = provider
    snapshots = []
    for revision, (period, count) in enumerate(
        (("2026-09", 3), ("2026-10", 5), ("2026-11", 4), ("2026-12", 0)), start=4
    ):
        pg_admin.execute(
            "UPDATE billing_subscriptions SET plan_ref='franchise-standard',revision=%s,"
            "billable_stores=%s WHERE tenant_id=%s",
            (revision, count, tenant),
        )
        snapshot = policies.snapshot_period(
            tenant_id=tenant, window=BillingPeriodWindow.monthly(period), billing_revision=revision
        )
        snapshots.append(snapshot)
        assert snapshot.billable_stores == count
        assert snapshot.subtotal_minor == count * 100
        if count:
            authorizations.authorize(
                CollectionAuthorization(
                    tenant_id=tenant,
                    billing_period=period,
                    billing_revision=revision,
                    snapshot_hash=snapshot.snapshot_hash,
                    currency="KRW",
                    amount_minor=count * 110,
                    tax_free_amount_minor=0,
                    tax_exemption_amount_minor=0,
                    approval_ref="synthetic-exact-total-only",
                    order_name="Synthetic period",
                    due_at=datetime(2026, 9, 1, tzinfo=UTC),
                )
            )
            assert _finish(_start(url))["dispatched"] == 1
        else:
            pg_admin.execute("UPDATE billing_subscriptions SET state='CANCELLED'")
            assert _finish(_start(url))["dispatched"] == 0
    assert [body["amount"] for body in state["posts"]] == [330, 550, 440]
    assert len(state["receipts"]) == 3
    replay = policies.get_period_input(
        tenant_id=tenant, billing_period="2026-09", billing_revision=4
    )
    assert replay == snapshots[0]
    assert replay.billable_stores == 3
