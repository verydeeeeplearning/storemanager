"""BIL-03 job entrypoint. No key registration and no implicit pricing defaults.

run-once queries outstanding intents even when BILLING_COLLECTION_ENABLED=0.
authorize freezes a FIN-approved exact period snapshot; it makes no HTTP call.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from src.domain.services.billing_policy import (  # noqa: E402
    BillingPeriodWindow,
    BillingPolicy,
    BillingStoreEvent,
)
from src.infrastructure.billing.collection_worker import (  # noqa: E402
    CollectionAuthorization,
    PostgresCollectionAuthorizationStore,
    RecurringBillingWorker,
)
from src.infrastructure.billing.key_revocations import PostgresBillingKeyRevocations  # noqa: E402
from src.infrastructure.billing.policy import PostgresBillingPolicyStore  # noqa: E402
from src.infrastructure.billing.recurring import PostgresRecurringBillingService  # noqa: E402
from src.infrastructure.drivers.payment_gateway import BillingKeyPaymentGateway  # noqa: E402
from src.infrastructure.drivers.recurring_billing import TossRecurringChargeGateway  # noqa: E402
from src.infrastructure.drivers.toss_billing import (  # noqa: E402
    TOSS_API_BASE_URL,
    TossBillingKeyTransport,
)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def resolve_provider_base_url(mode: str, raw: str) -> str | None:
    """Local rehearsal only: let `test` mode talk to a loopback fake of the provider API.

    Empty means the real provider host. A value is accepted only in `test` mode and only for
    a bare http(s) origin on the loopback interface, so a secret key can never be sent to an
    unintended host and a `live` key never reaches a local fake.
    """
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parts = urlsplit(cleaned)
        port = parts.port
    except ValueError as exc:
        raise ValueError("provider_base_url_not_allowed") from exc
    if (
        mode != "test"
        or parts.scheme not in {"http", "https"}
        or parts.hostname not in _LOOPBACK_HOSTS
        or parts.username is not None
        or parts.password is not None
        or parts.path not in {"", "/"}
        or parts.query
        or parts.fragment
    ):
        raise ValueError("provider_base_url_not_allowed")
    host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname
    return f"{parts.scheme}://{host}" + (f":{port}" if port is not None else "")


def main(argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run-once")
    run.add_argument("--limit", type=int, default=100)
    policy = sub.add_parser("register-policy")
    policy.add_argument("--file", required=True, type=Path)
    event = sub.add_parser("record-store-event")
    for name in ("tenant-id", "store-id", "event-ref", "effective-at"):
        event.add_argument("--" + name, required=True)
    event.add_argument("--kind", required=True, choices=["opened", "closed", "terminated"])
    snapshot = sub.add_parser("snapshot-period")
    snapshot.add_argument("--tenant-id", required=True)
    snapshot.add_argument("--billing-period", required=True)
    snapshot.add_argument("--billing-revision", type=int, required=True)
    authorize = sub.add_parser("authorize")
    for name in (
        "tenant-id",
        "billing-period",
        "snapshot-hash",
        "currency",
        "approval-ref",
        "order-name",
        "due-at",
    ):
        authorize.add_argument("--" + name, required=True)
    for name in (
        "billing-revision",
        "amount-minor",
        "tax-free-amount-minor",
        "tax-exemption-amount-minor",
    ):
        authorize.add_argument("--" + name, type=int, required=True)
    args = parser.parse_args(argv)
    env = os.environ if environ is None else environ
    dsn = env.get("STOREOS_SERVICE_DSN", "").strip()
    if not dsn:
        print(json.dumps({"error": "STOREOS_SERVICE_DSN_required"}))
        return 2

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn, connect_timeout=10)

    try:
        store = PostgresCollectionAuthorizationStore(connect)
        policies = PostgresBillingPolicyStore(connect)
        if args.command == "register-policy":
            policy_fields = json.loads(args.file.read_text(encoding="utf-8"))
            for name in ("effective_from", "effective_to"):
                if policy_fields.get(name) is not None:
                    policy_fields[name] = datetime.fromisoformat(policy_fields[name])
            stored_policy = policies.put_policy(BillingPolicy(**policy_fields))
            print(json.dumps({"policy_hash": stored_policy.policy_hash, "provider_calls": 0}))
            return 0
        if args.command == "record-store-event":
            policies.record_store_event(
                tenant_id=args.tenant_id,
                event=BillingStoreEvent(
                    args.store_id,
                    args.kind,
                    datetime.fromisoformat(args.effective_at),
                    args.event_ref,
                ),
            )
            print(json.dumps({"recorded": True, "provider_calls": 0}))
            return 0
        if args.command == "snapshot-period":
            frozen = policies.snapshot_period(
                tenant_id=args.tenant_id,
                window=BillingPeriodWindow.monthly(args.billing_period),
                billing_revision=args.billing_revision,
            )
            print(
                json.dumps(
                    {
                        "snapshot_hash": frozen.snapshot_hash,
                        "billable_stores": frozen.billable_stores,
                        "subtotal_minor": frozen.subtotal_minor,
                        "currency": frozen.currency,
                        "provider_calls": 0,
                    }
                )
            )
            return 0
        if args.command == "authorize":
            fields = vars(args).copy()
            fields.pop("command")
            fields["due_at"] = datetime.fromisoformat(fields["due_at"])
            store.authorize(CollectionAuthorization(**fields))
            print(json.dumps({"authorized": True, "provider_calls": 0}))
            return 0
        mode = env.get("BILLING_PROVIDER_MODE", "")
        key = env.get("PAYMENT_GATEWAY_API_KEY", "").strip()
        enabled = env.get("BILLING_COLLECTION_ENABLED", "0")
        if mode not in {"test", "live"} or not key.startswith(mode + "_sk_"):
            raise ValueError("provider_mode_key_mismatch")
        if enabled not in {"0", "1"}:
            raise ValueError("invalid_collection_activation")
        base_url = resolve_provider_base_url(mode, env.get("BILLING_PROVIDER_BASE_URL", ""))
        gateway = TossRecurringChargeGateway(
            secret_key=key, authorizations=store, base_url=base_url
        )
        key_transport = TossBillingKeyTransport(
            secret_key=key, base_url=base_url or TOSS_API_BASE_URL
        )
        try:
            cleanup = PostgresBillingKeyRevocations(
                connect, BillingKeyPaymentGateway(key_transport).cancel
            ).run_once(limit=args.limit)
            worker = RecurringBillingWorker(
                connect,
                PostgresRecurringBillingService(connect, gateway),
                collection_enabled=enabled == "1",
            )
            result = worker.run_once(limit=args.limit)
            print(json.dumps({**asdict(result), "key_revocations": asdict(cleanup)}))
            return 1 if result.errors or result.unresolved or cleanup.unresolved else 0
        finally:
            key_transport.client.close()
            gateway.close()
    except Exception as exc:  # noqa: BLE001 - DSNs/keys/provider URLs must not reach job logs
        print(json.dumps({"error": "billing_worker_failed", "kind": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
