"""Record approved source evidence/allocation and produce immutable cost reports.

Inputs are one JSON object per file. Monetary amounts, labor rates, and
allocation rules are explicit operator inputs; this command never estimates
missing invoices or initiates customer payments.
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
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from src.domain.services.cost_evidence import CostAllocation, CostEvidence  # noqa: E402
from src.infrastructure.billing.cost_evidence import (  # noqa: E402
    CostEvidenceNotFound,
    PostgresCostEvidenceStore,
)


def _input(path: Path, timestamp: str) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object")
    if data.get(timestamp) is not None:
        data[timestamp] = datetime.fromisoformat(data[timestamp])
    return data


def main(argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("record-evidence", "record-allocation"):
        commands.add_parser(command).add_argument("--file", type=Path, required=True)
    report = commands.add_parser("report")
    for field in ("tenant-id", "period", "contract-ref", "report-ref"):
        report.add_argument("--" + field, required=True)
    report.add_argument("--report-version", type=int, required=True)
    args = parser.parse_args(argv)
    env = os.environ if environ is None else environ
    dsn = env.get("STOREOS_SERVICE_DSN", "").strip()
    if not dsn:
        print(json.dumps({"error": "STOREOS_SERVICE_DSN_required"}))
        return 2

    def connect() -> psycopg.Connection:
        return psycopg.connect(dsn, connect_timeout=10)

    try:
        store = PostgresCostEvidenceStore(connect)
        if args.command == "record-evidence":
            evidence = store.record_evidence(CostEvidence(**_input(args.file, "captured_at")))
            output = {"evidence_hash": evidence.evidence_hash}
        elif args.command == "record-allocation":
            allocation = store.record_allocation(
                CostAllocation(**_input(args.file, "allocated_at"))
            )
            output = {"allocation_hash": allocation.allocation_hash}
        else:
            table = store.build_contract_report(
                tenant_id=args.tenant_id,
                period=args.period,
                contract_ref=args.contract_ref,
                report_ref=args.report_ref,
                report_version=args.report_version,
            )
            output = asdict(table)
        print(json.dumps(output, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, CostEvidenceNotFound, psycopg.Error) as exc:
        # File paths, source payloads and connection errors can contain secrets.
        print(json.dumps({"error": "cost_evidence_command_failed", "kind": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
