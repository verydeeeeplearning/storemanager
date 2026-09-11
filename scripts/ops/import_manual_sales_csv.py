"""Bounded CSV replay through the existing authenticated manual-sales API.

This format is manual input, not a POS connector or menu/alias mapper. It never
opens a database or impersonates an actor. Store authorization, feature gates and
idempotency remain owned by /v1/finance/sales-entries. No token or source values
are retained in progress reports. Stop between requests; retry an uncertain
response with the exact same server idempotency key.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx

VERSION = "storeos-manual-sales-v1"
MAX_BYTES = 1024 * 1024
MAX_ROWS = 1000
FIELDS = ("business_date", "menu_id", "units_sold", "source_row_id")


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def preview(raw: bytes, *, store_id: str, source_name: str) -> dict[str, Any]:
    store_id = str(UUID(store_id))
    if not 1 <= len(source_name) <= 128 or source_name != source_name.strip():
        raise ValueError("source_name must be a stable bounded label")
    if len(raw) > MAX_BYTES:
        raise ValueError("manual CSV exceeds 1 MiB")
    try:
        records = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("CSV must be strict UTF-8 with valid quoting") from exc
    if not records or len(records[0]) != len(FIELDS) or set(records[0]) != set(FIELDS):
        raise ValueError("CSV must contain exactly: " + ",".join(FIELDS))
    if not 1 <= len(records) - 1 <= MAX_ROWS:
        raise ValueError("manual CSV requires 1 to 1000 data rows")
    rows: list[dict[str, Any]] = []
    ids = []
    for number, cells in enumerate(records[1:], 2):
        if len(cells) != len(FIELDS):
            raise ValueError(f"CSV row {number} has a different number of columns")
        values = dict(zip(records[0], cells, strict=True))
        ids.append(values["source_row_id"])
        errors = []
        for field, maximum in (("menu_id", 200), ("source_row_id", 200)):
            if not 1 <= len(values[field]) <= maximum or values[field] != values[field].strip():
                errors.append(
                    f"{field}: bounded nonblank value without surrounding spaces required"
                )
        try:
            day = date.fromisoformat(values["business_date"])
            if day.isoformat() != values["business_date"]:
                raise ValueError
        except ValueError:
            errors.append("business_date: YYYY-MM-DD required")
        units = values["units_sold"]
        if not re.fullmatch(r"[1-9][0-9]{0,9}", units) or int(units) > 2147483647:
            errors.append("units_sold: positive integer required; cancellations are unsupported")
        key = _digest([VERSION, store_id, source_name, values["source_row_id"]])
        body = {
            "store_id": store_id,
            "business_date": values["business_date"],
            "menu_id": values["menu_id"],
            "units_sold": int(units) if not errors else None,
            "idempotency_key": f"manual-csv:{key}",
        }
        rows.append(
            {"row": number, "sourceRowId": values["source_row_id"], "body": body, "errors": errors}
        )
    duplicates = Counter(ids)
    for row in rows:
        if duplicates[row["sourceRowId"]] > 1:
            row["errors"].append(
                "source_row_id: repeated within this file; all occurrences require correction"
            )
    invalid = sum(bool(row["errors"]) for row in rows)
    result = {
        "mappingVersion": VERSION,
        "storeId": store_id,
        "sourceName": source_name,
        "sourceSha256": hashlib.sha256(raw).hexdigest(),
        "rows": rows,
        "counts": {"total": len(rows), "valid": len(rows) - invalid, "invalid": invalid},
    }
    return result | {"approvalDigest": _digest(result)}


def apply_batch(
    plan: dict[str, Any],
    *,
    approved_digest: str,
    post: Callable[[dict[str, Any]], dict[str, Any]],
    batch_size: int = 20,
    previous: dict[str, Any] | None = None,
    target: str = "inprocess",
    cancelled: Callable[[], bool] = lambda: False,
    checkpoint: Callable[[dict[str, Any]], None] = lambda _: None,
) -> dict[str, Any]:
    computed = _digest({key: value for key, value in plan.items() if key != "approvalDigest"})
    if approved_digest != computed or computed != plan["approvalDigest"]:
        raise ValueError("approval does not match this exact preview")
    if type(batch_size) is not int or not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")
    result: dict[str, Any] = (
        deepcopy(previous)
        if previous is not None
        else {
            "approvalDigest": computed,
            "target": target,
            "rows": [
                {
                    "row": row["row"],
                    "key": row["body"]["idempotency_key"],
                    "status": "invalid" if row["errors"] else "pending",
                    "attempts": 0,
                }
                for row in plan["rows"]
            ],
        }
    )
    if result.get("approvalDigest") != computed or result.get("target") != target:
        raise ValueError("progress report belongs to another preview or server")
    if len(result["rows"]) != len(plan["rows"]) or any(
        item["row"] != row["row"]
        or item["key"] != row["body"]["idempotency_key"]
        or item["status"] not in {"invalid", "pending", "failed", "applied"}
        for item, row in zip(result["rows"], plan["rows"], strict=True)
    ):
        raise ValueError("progress report rows do not match the preview")

    def save() -> None:
        counts = Counter(item["status"] for item in result["rows"])
        result["counts"] = {
            "total": len(result["rows"]),
            **{key: counts[key] for key in ("applied", "failed", "invalid", "pending")},
        }
        checkpoint(deepcopy(result))

    save()
    remaining = batch_size
    for item, row in zip(result["rows"], plan["rows"], strict=True):
        if not remaining or cancelled():
            break
        if row["errors"] or item["status"] == "applied":
            continue
        remaining -= 1
        item["attempts"] += 1
        interrupted = False
        try:
            receipt = post(row["body"])
            UUID(receipt["id"])
            if (
                receipt.get("source") != "user_input"
                or type(receipt.get("deduplicated")) is not bool
                or any(
                    receipt.get(field) != row["body"][field]
                    for field in ("store_id", "business_date", "menu_id", "units_sold")
                )
            ):
                raise ValueError("server receipt differs from the approved row")
            item.update(
                status="applied", receiptId=receipt["id"], deduplicated=receipt["deduplicated"]
            )
            item.pop("error", None)
        except (httpx.HTTPError, ValueError, TypeError, KeyError, KeyboardInterrupt) as exc:
            # Do not log response bodies, request headers, tokens or source values.
            item.update(status="failed", error=type(exc).__name__)
            interrupted = isinstance(exc, KeyboardInterrupt)
        save()
        if interrupted:
            break
    return result


def _write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--store-id", required=True)
    parser.add_argument("--source-name", required=True)
    parser.add_argument("--approve-digest", help="omit for a read-only preview")
    parser.add_argument("--report", type=Path, help="local progress file, required for application")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument(
        "--allow-invalid-rows", action="store_true", help="explicitly approve only valid rows"
    )
    args = parser.parse_args()
    with args.file.open("rb") as source:
        plan = preview(
            source.read(MAX_BYTES + 1), store_id=args.store_id, source_name=args.source_name
        )
    if not args.approve_digest:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    if args.report is None or args.report.resolve() == args.file.resolve():
        parser.error("a separate --report path is required")
    if plan["counts"]["invalid"] and not args.allow_invalid_rows:
        parser.error("correct invalid rows or explicitly select --allow-invalid-rows")
    base = os.environ.get("STOREOS_IMPORT_API_URL", "").rstrip("/")
    address = urlsplit(base)
    if (
        address.scheme not in {"http", "https"}
        or not address.hostname
        or address.username
        or address.password
        or address.query
        or address.fragment
        or address.path
        or (address.scheme == "http" and address.hostname not in {"localhost", "127.0.0.1", "::1"})
    ):
        parser.error("STOREOS_IMPORT_API_URL must be an HTTPS origin or a local HTTP origin")
    token = os.environ.get("STOREOS_IMPORT_BEARER_TOKEN")
    if not token:
        parser.error("STOREOS_IMPORT_BEARER_TOKEN is required; it is never stored in the report")
    previous = json.loads(args.report.read_text(encoding="utf-8")) if args.report.exists() else None
    with httpx.Client(
        base_url=base,
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
        follow_redirects=False,
    ) as client:

        def post(body: dict[str, Any]) -> dict[str, Any]:
            response = client.post("/v1/finance/sales-entries", json=body)
            response.raise_for_status()
            return response.json()

        result = apply_batch(
            plan,
            approved_digest=args.approve_digest,
            post=post,
            batch_size=args.batch_size,
            previous=previous,
            target=base,
            checkpoint=lambda value: _write(args.report, value),
        )
    print(json.dumps(result["counts"]))
    return (
        0
        if not (
            result["counts"]["failed"] or result["counts"]["pending"] or result["counts"]["invalid"]
        )
        else 2
    )


if __name__ == "__main__":
    raise SystemExit(main())
