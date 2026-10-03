"""Record completed read-only/isolated QA results without rerunning the suite."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import platform
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs/release/plan68"
EVIDENCE = OUT / "evidence"


def sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def main() -> None:
    path = OUT / "baseline.json"
    baseline = json.loads(path.read_text(encoding="utf-8"))
    runs = []
    for stem in ("qa-baseline-awaiting-impl", "qa-baseline-focused"):
        run_path = EVIDENCE / f"{stem}.json"
        run = json.loads(run_path.read_text(encoding="utf-8-sig"))
        run["metadata_path"] = str(run_path.relative_to(ROOT)).replace("\\", "/")
        log_path = EVIDENCE / f"{stem}.log"
        run["log_path"] = str(log_path.relative_to(ROOT)).replace("\\", "/")
        run["log_sha256"] = sha(log_path)
        if stem.endswith("focused"):
            xml_path = EVIDENCE / f"{stem}.xml"
            suite = ET.parse(xml_path).getroot().find("testsuite")
            run["junit_path"] = str(xml_path.relative_to(ROOT)).replace("\\", "/")
            run["junit_sha256"] = sha(xml_path)
            run["junit_totals"] = dict(suite.attrib) if suite is not None else None
            run["outcome"] = "91_existing_tests_passed_no_pg_no_live"
        else:
            run["outcome"] = "collection_error_during_concurrent_new_red_work"
            run["deselected"] = 8592
            run["collection_errors"] = 1
            run["error_test_path"] = "test/unit/domain/test_manager_conversation_contracts.py"
            run["error_module"] = "src.domain.entities.manager_conversation"
            run["inventory_zero_claim_allowed"] = False
        runs.append(run)
    baseline["test_runs"] = runs
    flags_path = ROOT / "src/infrastructure/api/feature_flags.py"
    flag_names = set()
    for node in ast.parse(flags_path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name)
            and target.id in {"PLAN40_FEATURE_FLAGS", "PLAN40_CONNECTOR_FLAGS"}
            for target in node.targets
        ):
            if isinstance(node.value, ast.Call):
                flag_names.update(ast.literal_eval(node.value.args[0]))
    baseline["actual_flag_process_state"] = {
        name: {
            "present": name in os.environ,
            "enabled_by_known_parser": os.environ.get(name, "").lower() in {"1", "true", "on"},
        }
        for name in sorted(flag_names)
    }
    baseline["feature_flag_source_sha256"] = sha(flags_path)
    baseline["runtime_versions"] = {"python": platform.python_version()}
    for name in ("pytest", "langchain", "langgraph", "langgraph-checkpoint-postgres", "deepagents"):
        try:
            baseline["runtime_versions"][name] = version(name)
        except PackageNotFoundError:
            baseline["runtime_versions"][name] = "not_installed"
    baseline["database_applied_schema_head"] = (
        "not_queried_pg_target_not_running_no_connection_attempt"
    )
    baseline["post_test_source_sha256"] = {
        name: sha(ROOT / name) for name in baseline["source_sha256"]
    }
    baseline["source_changes_during_baseline"] = [
        name
        for name, digest in baseline["source_sha256"].items()
        if baseline["post_test_source_sha256"][name] != digest
    ]
    baseline["q01_remaining"] = [
        "Recollect awaiting_impl after concurrent K01/runtime files stabilize; root owns rerun.",
        "Finish actual requirements-to-nodeid matrix and negative evidence aggregation sensors.",
        "Collect Playwright projects/spec membership and confirm real PG "
        "schema/checkpointer in isolated environment.",
        "Fresh bundle fingerprint and complete verification belong to root's serial final gate.",
    ]
    baseline["local_pg_preparation_note"] = (
        "docs/release/plan68/evidence/qa-baseline-local-pg-preparation.md"
    )
    baseline["dsn_guard_observation"] = (
        "conftest has no host/dbname allowlist; advisory lock prevents competing sessions, "
        "not wrong-target reset"
    )
    baseline["qa_recorded_at_utc"] = datetime.now(UTC).isoformat()
    path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "test_runs": [
                    {"exit": run["exit_code"], "outcome": run["outcome"]} for run in runs
                ],
                "versions": baseline["runtime_versions"],
                "source_changes_during_baseline": baseline["source_changes_during_baseline"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
