from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
)
from src.infrastructure.evaluation.feature_registry import load_feature_registry

ROOT = Path(__file__).resolve().parents[3]
DIGEST = "a" * 64


def candidate():
    return EvalCandidateManifestV1(
        source_tree_digest=DIGEST,
        dirty_file_manifest_digest=DIGEST,
        lockfile_digest=DIGEST,
        schema_digest=DIGEST,
        runtime_artifact_ref="runtime:v1",
        model_profile_ref="model:v1",
        prompt_skill_digest=DIGEST,
        tool_registry_ref="tools:v1",
        policy_ref="policy:v1",
        dataset_content_digest=DIGEST,
        dataset_vendor_version_pin="version:v1",
        grader_version="grader:v1",
        environment_manifest=("env:local",),
        substitution_manifest=("substitution:scripted-model",),
        baseline_candidate_ref="candidate:baseline",
        preregistered_threshold_ref="threshold:v1",
    )


def case():
    return FeatureEvalCaseV1(
        case_id="view-001.normal",
        case_revision="v1",
        view_key="view-001",
        canonical_ids=registry().feature("view-001").canonical_ids,
        fixture_ref="fixture:input",
        initial_state_ref="fixture:state",
        authority_fixture_ref="fixture:authority",
        clock_fixture_ref="fixture:clock",
        connector_behavior_ref="fixture:connector",
        expected_state_assertions=("state:one-case",),
        forbidden_effect_assertions=("effect:no-duplicate",),
        semantic_rubric_ref=None,
        no_judge_scope=True,
        dataset_content_digest=DIGEST,
        retention_policy_ref="retention:local",
        review_attestation_ref="review:v1",
    )


def registry():
    return load_feature_registry(
        ROOT / "docs/design/adlc-engine-application-design-20261010.json",
        ROOT / "docs/design/adlc-engine-feature-inventory-20261010.json",
    )


def test_catalog_preserves_scope_without_claiming_execution_or_workload_support():
    catalog = registry()
    assert len(catalog.features) == 71
    assert len(catalog.scenario_ids) == 142
    assert len(catalog.source_ids) == 165
    assert catalog.feature("view-001").canonical_ids[0] == "F01"
    assert all(slot.fixture_status == "design_only" for f in catalog.features for slot in f.slots)
    assert catalog.supported_workloads == ()
    assert catalog.authored_case_ids == ()
    assert catalog.executed_case_ids == ()


def test_candidate_identity_changes_with_dirty_schema_and_vendor_pins():
    pinned = candidate()
    assert pinned.candidate_id != replace(pinned, dirty_file_manifest_digest="b" * 64).candidate_id
    assert pinned.candidate_id != replace(pinned, schema_digest="b" * 64).candidate_id
    assert pinned.candidate_id != replace(pinned, dataset_vendor_version_pin="tag:v2").candidate_id
    with pytest.raises(InvalidValue):
        replace(pinned, dataset_content_digest="version:v1")
    with pytest.raises(InvalidValue):
        replace(pinned, policy_ref="")
    with pytest.raises(FrozenInstanceError):
        pinned.schema_digest = "b" * 64


def test_case_requires_explicit_no_judge_scope_and_nonempty_oracles():
    with pytest.raises(InvalidValue):
        replace(case(), no_judge_scope=False)
    with pytest.raises(InvalidValue):
        replace(case(), expected_state_assertions=())
    with pytest.raises(InvalidValue):
        replace(case(), canonical_ids=["F01"])


def test_catalog_rejects_missing_views_duplicate_slots_and_changed_source_mapping():
    import json

    from src.infrastructure.evaluation.feature_registry import FeatureRegistry

    design = json.loads(
        (ROOT / "docs/design/adlc-engine-application-design-20261010.json").read_text("utf-8")
    )
    inventory = json.loads(
        (ROOT / "docs/design/adlc-engine-feature-inventory-20261010.json").read_text("utf-8")
    )
    broken = {**design, "feature_applications": design["feature_applications"][:-1]}
    with pytest.raises(InvalidValue):
        FeatureRegistry.from_documents(broken, inventory)
    design["feature_applications"][0]["scenarios"][1]["id"] = "view-001.normal"
    with pytest.raises(InvalidValue):
        FeatureRegistry.from_documents(design, inventory)
    design["feature_applications"][0]["scenarios"][1]["id"] = "view-001.edge"
    inventory["canonical_source_map"][0]["related_views"] = ["view-002"]
    with pytest.raises(InvalidValue):
        FeatureRegistry.from_documents(design, inventory)
