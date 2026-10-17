"""Shared local-PG composition for product-path evaluation tests (P71-C06).

Test composition only: product code never imports this module. The dedicated isolated database
profile (`pg_migrated`) is the one the admission evaluation test already defines.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.domain.interfaces.ports import EvalCandidateManifestV1
from src.infrastructure.evaluation.feature_registry import load_feature_registry

from test import conftest as pg_support
from test.integration.test_feature_eval_manager_admission_pg import (
    pg_migrated as pg_migrated,
)

ROOT = Path(__file__).resolve().parents[2]
SUBSTITUTIONS = ("substitution:scripted-model", "substitution:synthetic-data")


def digest_paths(paths: Any) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def feature_catalog() -> Any:
    return load_feature_registry(
        ROOT / "docs/design/adlc-engine-application-design-20261010.json",
        ROOT / "docs/design/adlc-engine-feature-inventory-20261010.json",
    )


def isolated_database_name() -> str:
    return urlsplit(pg_support._APP_DSN).path.removeprefix("/")


def build_candidate(
    *, runtime_ref: str, tool_registry_ref: str, label: str
) -> EvalCandidateManifestV1:
    """Pin the code under test, the schema and the declared substitutions."""
    source_digest = digest_paths((ROOT / "src").rglob("*.py"))
    dirty = subprocess.run(
        ["git", "diff", "HEAD", "--binary", "--", "src", "pyproject.toml", "uv.lock"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    return EvalCandidateManifestV1(
        source_tree_digest=source_digest,
        dirty_file_manifest_digest=hashlib.sha256(dirty + source_digest.encode()).hexdigest(),
        lockfile_digest=hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        schema_digest=digest_paths((ROOT / "src/infrastructure/persistence").rglob("*.sql")),
        runtime_artifact_ref=runtime_ref,
        model_profile_ref="model:scripted-or-none",
        prompt_skill_digest=digest_paths(
            (ROOT / "src/infrastructure/agents/skills/manager").rglob("*.md")
        ),
        tool_registry_ref=tool_registry_ref,
        policy_ref="policy:existing-product-path-fixture",
        dataset_content_digest=dataset_digest(label),
        dataset_vendor_version_pin="dataset:synthetic-v1",
        grader_version="grader:product-path-oracle-v1",
        environment_manifest=("env:isolated-local-pg",),
        substitution_manifest=SUBSTITUTIONS,
        baseline_candidate_ref="candidate:uncompared",
        preregistered_threshold_ref="threshold:case-only",
    )


def dataset_digest(label: str) -> str:
    return hashlib.sha256(("synthetic-product-path:" + label).encode()).hexdigest()


@contextmanager
def admin_reader(admin: Any) -> Iterator[Any]:
    """Observer connection for the isolated database; the scenario guard checks its endpoint."""
    yield admin
