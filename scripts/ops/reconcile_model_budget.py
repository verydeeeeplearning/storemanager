"""List or retry model budget accounting. No provider calls or assumed usage.

Exit 0: no outstanding work / reconciled; 1: needs attention; 2: command failed.
The list includes delayed retries and old reservations without a result marker.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from src.infrastructure.model.budget_reconciliation import (  # noqa: E402
    PostgresModelBudgetReconciliation,
)


def main(argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list")
    listing.add_argument("--tenant-id", required=True, type=UUID)
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--stale-after-seconds", type=int, default=3600)
    retry = sub.add_parser("retry")
    retry.add_argument("--tenant-id", required=True, type=UUID)
    retry.add_argument("--source", required=True, choices=("run", "runless"))
    retry.add_argument("--reservation-key", required=True)
    args = parser.parse_args(argv)
    env = os.environ if environ is None else environ
    dsn = env.get("STOREOS_SERVICE_DSN", "").strip()
    if not dsn:
        print(json.dumps({"error": "STOREOS_SERVICE_DSN_required"}))
        return 2

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn, connect_timeout=10)

    try:
        queue = PostgresModelBudgetReconciliation(connect)
        tenant_id = str(args.tenant_id)
        if args.command == "list":
            items = queue.outstanding(
                tenant_id=tenant_id, limit=args.limit, stale_after_seconds=args.stale_after_seconds
            )
            print(
                json.dumps({"items": items, "limit": args.limit, "provider_calls": 0}, default=str)
            )
            return int(bool(items))
        if not args.reservation_key.strip() or len(args.reservation_key) > 500:
            raise ValueError("invalid_reservation_key")
        key = dict(tenant_id=tenant_id, source=args.source, reservation_key=args.reservation_key)
        result = queue.reconcile(**key)
        if result.status == "missing":
            # A crash may have prevented the marker itself. Do not replace an
            # existing marker or invent usage for an orphan.
            if queue.mark_unknown(**key, reason_code="operator_recovery"):
                result = queue.reconcile(**key)
        print(json.dumps({**asdict(result), "provider_calls": 0}, default=str))
        return 0 if result.status in {"reconciled", "already_reconciled"} else 1
    except Exception as exc:  # noqa: BLE001 - no DSNs or request data in operator logs
        print(json.dumps({"error": "budget_reconciliation_failed", "kind": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
