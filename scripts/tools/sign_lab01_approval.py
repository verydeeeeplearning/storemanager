"""Create a detached Ed25519 LAB-01 approval after independent human review."""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.serialization import load_pem_private_key  # noqa: E402
from src.infrastructure.persistence.lab01_rules import (  # noqa: E402
    LAB01_REQUIREMENTS,
    LAB01_REVIEW_PATHS,
    lab01_approval_signing_payload,
    review_target_sha256,
)


def build_signed_approval(
    *,
    private_key: Ed25519PrivateKey,
    reviewer_key_id: str,
    reviewed_by: str,
    reviewer_credential_ref: str,
    reviewed_commit_sha: str,
    reviewed_at: str,
    root: Path = ROOT,
) -> dict[str, object]:
    paths = [root / relative for relative in LAB01_REVIEW_PATHS]
    if not all(path.is_file() for path in paths):
        raise RuntimeError("the exact LAB-01 review target is incomplete")
    if re.fullmatch(r"[0-9a-f]{40}", reviewed_commit_sha) is None:
        raise RuntimeError("reviewed commit must be a full lowercase Git SHA")
    approval: dict[str, object] = {
        "schema_version": 2,
        "status": "approved",
        "reviewed_by": reviewed_by,
        "reviewer_credential_ref": reviewer_credential_ref,
        "reviewed_at": reviewed_at,
        "reviewed_commit_sha": reviewed_commit_sha,
        "review_target_sha256": review_target_sha256(paths, root=root),
        "approved_requirements": sorted(LAB01_REQUIREMENTS),
        "signature_algorithm": "Ed25519",
        "reviewer_key_id": reviewer_key_id,
        "signature_base64": "",
    }
    approval["signature_base64"] = base64.b64encode(
        private_key.sign(lab01_approval_signing_payload(approval))
    ).decode("ascii")
    return approval


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-key-pem", type=Path, required=True)
    parser.add_argument("--reviewer-key-id", required=True)
    parser.add_argument("--reviewed-by", required=True)
    parser.add_argument("--credential-ref", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument(
        "--reviewed-at",
        default=datetime.now(UTC).isoformat(),
        help="timezone-aware ISO-8601 timestamp; defaults to now in UTC",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/release/lab01/2026-approval.json",
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.output.exists() and not args.force:
        parser.error("approval output already exists; use --force only after re-review")
    try:
        key = load_pem_private_key(args.private_key_pem.read_bytes(), password=None)
    except (OSError, TypeError, ValueError) as exc:
        raise SystemExit("invalid unencrypted Ed25519 private-key PEM") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("LAB-01 approvals require an Ed25519 private key")
    approval = build_signed_approval(
        private_key=key,
        reviewer_key_id=args.reviewer_key_id,
        reviewed_by=args.reviewed_by,
        reviewer_credential_ref=args.credential_ref,
        reviewed_commit_sha=args.commit,
        reviewed_at=args.reviewed_at,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(approval, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(args.output)


if __name__ == "__main__":
    main()
