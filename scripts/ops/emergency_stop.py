"""Operator emergency stop: block approved-but-unsent sends for one tenant (PLAN_70 Phase 3 D-44).

Inserts the next-epoch row into delegation_policy_revocations. After the row exists, the send path
refuses every approved action that was frozen before it: the dispatcher compares the epoch frozen
in the approval's policy snapshot with the latest epoch (aggregate_safety_revocation_drift) and
checks the forbidden list (aggregate_action_revoked).
Procedure: docs/operations/EMERGENCY_STOP_RUNBOOK.md.

Dry run is the default and reads only. Nothing is written unless --apply is given.

Exactly one stop mode:
  --forbid ACTION   add a tool name or capability id to the forbidden list (repeatable)
  --all             forbid everything ('*')
  --release         write an empty forbidden list (lifts the list; approvals frozen earlier stay
                    blocked by the epoch drift and need a new approval)

The reader takes only the latest row, so a new row would drop earlier forbidden actions if it listed
only the new ones. This tool therefore merges the new request into the latest list.

Connection: STOREOS_SERVICE_DSN (the owner role), falling back to STOREOS_MIGRATION_DSN.
The app role cannot write this table. The DSN is never printed.

Exit 0: dry run planned, applied, or nothing to change. Exit 2: refused or failed (JSON error).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from psycopg import errors  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

WILDCARD = "*"
_REASON = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_./#@-]{2,199}$")
_ACTOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@-]{0,99}$")
_ACTION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$")
_UNSENT_STEP_STATUSES = ("pending", "failed", "leased")


def merge_forbidden(
    current: Sequence[str], *, add: Sequence[str], release: bool
) -> tuple[str, ...]:
    """Next forbidden list: the latest list plus the requested actions, or empty on release."""
    if release:
        return ()
    return tuple(sorted({*current, *add}))


def next_epoch(current: int) -> int:
    return current + 1


def _tenant_id(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a UUID") from exc


def _matching(pattern: re.Pattern[str], what: str):
    def check(value: str) -> str:
        if not pattern.fullmatch(value):
            raise argparse.ArgumentTypeError(f"invalid {what}")
        return value

    return check


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--tenant-id", required=True, type=_tenant_id)
    parser.add_argument(
        "--reason-ref",
        required=True,
        type=_matching(_REASON, "reason reference"),
        help="incident or ticket reference without spaces, for example incident:2026-10-08-001",
    )
    parser.add_argument(
        "--created-by",
        required=True,
        type=_matching(_ACTOR, "operator id"),
        help="operator identifier recorded on the row",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--forbid",
        action="append",
        type=_matching(_ACTION, "action"),
        metavar="ACTION",
        help="tool name or capability id to forbid (repeatable)",
    )
    mode.add_argument("--all", action="store_true", help="forbid everything ('*')")
    mode.add_argument("--release", action="store_true", help="write an empty forbidden list")
    parser.add_argument(
        "--apply", action="store_true", help="write the row (default is a read-only dry run)"
    )
    return parser


def _plan(cur: Any, args: argparse.Namespace) -> dict[str, Any] | None:
    cur.execute("SELECT id::text AS id, name FROM tenants WHERE id=%s", (args.tenant_id,))
    tenant = cur.fetchone()
    if tenant is None:
        return None
    cur.execute(
        "SELECT revocation_epoch, forbidden_actions FROM delegation_policy_revocations "
        "WHERE tenant_id=%s ORDER BY revocation_epoch DESC LIMIT 1",
        (args.tenant_id,),
    )
    latest = cur.fetchone()
    current_epoch = int(latest["revocation_epoch"]) if latest else 0
    current = tuple(sorted(latest["forbidden_actions"])) if latest else ()
    add = (WILDCARD,) if args.all else tuple(args.forbid or ())
    planned = merge_forbidden(current, add=add, release=args.release)
    cur.execute(
        "SELECT count(*) AS n FROM approved_action_steps WHERE tenant_id=%s AND status = ANY(%s)",
        (args.tenant_id, list(_UNSENT_STEP_STATUSES)),
    )
    unsent = int(cur.fetchone()["n"])
    changed = planned != current
    return {
        "tenant": {"id": tenant["id"], "name": tenant["name"]},
        "current": {"epoch": current_epoch, "forbidden_actions": list(current)},
        "planned": {
            "epoch": next_epoch(current_epoch),
            "forbidden_actions": list(planned),
            "reason_ref": args.reason_ref,
            "created_by": args.created_by,
        },
        "impact": {"unsent_approved_steps": unsent},
        "changed": changed,
    }


def _run(conn: Any, args: argparse.Namespace) -> dict[str, Any]:
    with conn.transaction(force_rollback=not args.apply):
        if not args.apply:
            conn.execute("SET TRANSACTION READ ONLY")
        # A role that cannot bypass RLS gets an error here instead of silently reading zero rows.
        conn.execute("SELECT set_config('row_security', 'off', true)")
        with conn.cursor(row_factory=dict_row) as cur:
            if args.apply:
                # Same lock key as the table's insert trigger and the dispatch-start check.
                cur.execute(
                    "SELECT pg_advisory_xact_lock("
                    "hashtextextended(%s || ':delegation-revocation',0))",
                    (args.tenant_id,),
                )
            plan = _plan(cur, args)
            if plan is None:
                return {"error": "tenant_not_found"}
            if not plan["changed"]:
                return {
                    **plan,
                    "mode": "applied" if args.apply else "dry_run",
                    "status": "no_change",
                }
            if not args.apply:
                return {
                    **plan,
                    "mode": "dry_run",
                    "status": "planned",
                    "next": "re-run the same command with --apply to write this row",
                }
            planned = plan["planned"]
            cur.execute(
                "INSERT INTO delegation_policy_revocations("
                "id,tenant_id,revocation_epoch,forbidden_actions,reason_ref,created_by) "
                "VALUES (%s,%s,%s,%s::text[],%s,%s)",
                (
                    uuid4(),
                    args.tenant_id,
                    planned["epoch"],
                    planned["forbidden_actions"],
                    planned["reason_ref"],
                    planned["created_by"],
                ),
            )
            cur.execute(
                "SELECT revocation_epoch, forbidden_actions FROM delegation_policy_revocations "
                "WHERE tenant_id=%s ORDER BY revocation_epoch DESC LIMIT 1",
                (args.tenant_id,),
            )
            written = cur.fetchone()
            return {
                **plan,
                "mode": "applied",
                "status": "written",
                "written": {
                    "epoch": int(written["revocation_epoch"]),
                    "forbidden_actions": list(written["forbidden_actions"]),
                },
            }


def main(argv: Sequence[str] | None = None, *, environ: Mapping[str, str] | None = None) -> int:
    args = _parser().parse_args(argv)
    env = os.environ if environ is None else environ
    dsn = (env.get("STOREOS_SERVICE_DSN") or env.get("STOREOS_MIGRATION_DSN") or "").strip()
    if not dsn:
        print(json.dumps({"error": "dsn_required"}))
        return 2
    try:
        conn = psycopg.connect(dsn, autocommit=True, connect_timeout=10)
    except Exception:  # noqa: BLE001 - the DSN carries credentials; print nothing about it
        print(json.dumps({"error": "connection_failed"}))
        return 2
    try:
        with conn:
            result = _run(conn, args)
    except errors.InsufficientPrivilege:
        result = {"error": "permission_denied"}
    except errors.SerializationFailure:
        result = {"error": "epoch_conflict"}
    except Exception as exc:  # noqa: BLE001 - operator logs carry the kind only
        result = {"error": "failed", "kind": type(exc).__name__}
    print(json.dumps(result, default=str))
    return 2 if "error" in result else 0


if __name__ == "__main__":
    raise SystemExit(main())
