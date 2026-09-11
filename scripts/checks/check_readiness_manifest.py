"""Fail release readiness unless manifest rows have fresh pytest results."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.domain.services.release_gates import readiness_gate  # noqa: E402
from src.infrastructure.persistence.lab01_rules import (  # noqa: E402
    LAB01_REQUIREMENTS,
    LAB01_REVIEW_PATHS,
    lab01_approval_results,
    review_target_sha256,
)

_LAB01_REQUIREMENTS = LAB01_REQUIREMENTS
_LAB01_REVIEW_PATHS = LAB01_REVIEW_PATHS
_RESULT_SEVERITY = {"passing": 0, "skipped": 1, "failed": 2}


def only_external_approvals_pending(result: dict[str, Any]) -> bool:
    """Allow technical CI to defer only the independently signed LAB evidence.

    The production migration verifies the same exact-target signature against the
    deploy-pinned Secret Manager keyring before any runtime candidate is created.
    """

    return (
        result.get("ready") is False
        and not result.get("missing")
        and set(result.get("failures", ())) == set(_LAB01_REQUIREMENTS)
    )


def fresh_results_from_junit(path: Path) -> dict[str, str]:
    """Keep the worst result for each normalized nodeid, regardless of case order."""
    root = ET.parse(path).getroot()
    results: dict[str, str] = {}
    for case in root.iter("testcase"):
        nodeid = _nodeid_from_case(case)
        if nodeid is None:
            continue
        status = _case_status(case)
        if nodeid not in results or _RESULT_SEVERITY[status] > _RESULT_SEVERITY[results[nodeid]]:
            results[nodeid] = status
    return results


def _nodeid_from_case(case: ET.Element) -> str | None:
    classname = case.attrib.get("classname", "")
    name = case.attrib.get("name", "")
    if not classname or not name:
        return None
    test_name = name.split("[", 1)[0]
    path = classname.replace(".", "/") + ".py"
    if not path.startswith("test/"):
        test_index = path.find("/test/")
        if test_index >= 0:
            path = path[test_index + 1 :]
    return f"{path}::{test_name}"


def _case_status(case: ET.Element) -> str:
    if case.find("failure") is not None or case.find("error") is not None:
        return "failed"
    if case.find("skipped") is not None:
        return "skipped"
    return "passing"


def load_manifest(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def check_readiness_manifest(manifest: Path, junit: Path) -> dict[str, Any]:
    entries = load_manifest(manifest)
    fresh = fresh_results_from_junit(junit)
    result = readiness_gate(
        entries,
        fresh_results=fresh,
        approval_evidence_results=lab01_approval_results(ROOT),
    )
    missing = tuple(
        entry["test_id"]
        for entry in entries
        if entry.get("blocking") and entry["test_id"] not in fresh
    )
    return {**result, "missing": missing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("test/readiness/readiness_manifest.json"),
    )
    parser.add_argument("--junit", type=Path)
    parser.add_argument("--print-lab01-review-target", action="store_true")
    parser.add_argument(
        "--defer-external-approvals-to-production",
        action="store_true",
        help=(
            "pass technical CI only when the exact independent LAB approvals are "
            "the sole remaining failures; production migration still verifies them"
        ),
    )
    args = parser.parse_args(argv)

    if args.print_lab01_review_target:
        paths = [ROOT / path for path in _LAB01_REVIEW_PATHS]
        print(review_target_sha256(paths, root=ROOT))
        return 0
    if args.junit is None:
        parser.error("--junit is required unless --print-lab01-review-target is used")

    result = check_readiness_manifest(args.manifest, args.junit)
    if result["ready"]:
        print("READINESS_FRESH_PASS")
        return 0
    if args.defer_external_approvals_to_production and only_external_approvals_pending(result):
        print("READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED")
        return 0
    print("READINESS_FRESH_FAIL")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 1


if __name__ == "__main__":
    sys.exit(main())
