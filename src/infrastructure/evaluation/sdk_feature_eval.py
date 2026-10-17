"""Run one comparison arm through the installed LangSmith SDK, locally.

Verified against langsmith 0.10.18 (`langsmith/evaluation/_runner.py`): `evaluate(target, data=
<list of Example>, evaluators=..., upload_results=False)` creates no experiment project, reads
no dataset and sends nothing. The adapter keeps that mode fixed, passes only references as
example content, and treats SDK feedback as a mirror: acceptance is recomputed from the
observation (`FeatureEvalObservationV1.passes`), and cost, latency and safety come from the
resolver's server-verified rows. Uploading is a separate port that the later transport work
(P71-C03) implements; its result never reaches the judgement.
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import langsmith
from langsmith import evaluate, schemas
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
)
from src.infrastructure.evaluation.feature_gate_mapping import VerifiedFeatureSourceRun
from src.infrastructure.evaluation.feature_promotion import (
    ArmEvidenceV1,
    FeatureEvalRunContractV1,
)

_log = logging.getLogger(__name__)

ArmRole = Literal["baseline", "candidate"]
_EXAMPLE_NAMESPACE = uuid.UUID("5f0c6f9a-3c52-4f0e-8d0b-71c05e0a1e11")
_OFFLINE_URL = "http://offline.invalid"


@dataclass(frozen=True)
class ArmUploadRecord:
    """Reference-only projection a future transport may send. No fixture or oracle content."""

    role: ArmRole
    contract_digest: str
    candidate_id: str
    population_digest: str
    case_acceptance: tuple[tuple[str, bool], ...]


class EvalResultUploader(Protocol):
    def upload(self, record: ArmUploadRecord) -> None:
        """Send an already finished arm. Implemented by the destination-pinned transport."""
        ...


SourceResolver = Callable[[FeatureEvalObservationV1], VerifiedFeatureSourceRun]
"""Authenticated resolver. It must read the server records of the observed source run."""


def offline_client() -> langsmith.Client:
    """An explicit client that cannot reach a real destination.

    The SDK would otherwise build a cached client from process environment. `.invalid` never
    resolves, batching is off, and `upload_results=False` means no call is attempted anyway.
    """

    return langsmith.Client(api_url=_OFFLINE_URL, api_key="offline", auto_batch_tracing=False)


def _example_for(case: FeatureEvalCaseV1, dataset_id: uuid.UUID) -> schemas.Example:
    return schemas.Example(
        id=uuid.uuid5(_EXAMPLE_NAMESPACE, f"{case.case_id}:{case.case_revision}"),
        dataset_id=dataset_id,
        created_at=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        inputs={
            "case_id": case.case_id,
            "case_revision": case.case_revision,
            "case_digest": case.content_digest,
        },
        outputs={"required_assertions": list(case.required_assertions)},
        metadata={"dataset_content_digest": case.dataset_content_digest},
    )


def run_arm_with_sdk(
    *,
    contract: FeatureEvalRunContractV1,
    manifest: EvalCandidateManifestV1,
    role: ArmRole,
    execute: Callable[[FeatureEvalCaseV1], FeatureEvalObservationV1],
    resolve_source: SourceResolver,
    client: langsmith.Client,
    uploader: EvalResultUploader | None = None,
) -> ArmEvidenceV1:
    expected = {
        "baseline": contract.baseline_manifest.candidate_id,
        "candidate": contract.candidate_manifest.candidate_id,
    }
    if role not in expected:
        raise InvalidValue("arm role must be baseline or candidate")
    if manifest.candidate_id not in expected.values():
        raise InvalidValue("manifest is not an arm of the frozen run contract")
    if manifest.candidate_id != expected[role]:
        raise InvalidValue("arm role differs from the manifest in the run contract")

    cases = {c.case_id: c for c in contract.cases}
    dataset_id = uuid.uuid5(_EXAMPLE_NAMESPACE, contract.baseline_manifest.dataset_content_digest)
    examples = [_example_for(c, dataset_id) for c in contract.cases]
    observed: dict[str, FeatureEvalObservationV1] = {}
    failed: dict[str, str] = {}

    def target(inputs: dict[str, Any]) -> dict[str, Any]:
        case = cases[inputs["case_id"]]
        try:
            observed[case.case_id] = execute(case)
        except Exception as exc:  # noqa: BLE001 - only the type reaches logs and the arm
            # Without this the SDK logs a traceback that carries the exception message.
            failed[case.case_id] = type(exc).__name__
            return {"status": "error"}
        return {"status": "observed"}

    def case_accepted(run: Any, example: Any) -> dict[str, Any]:
        case_id = example.inputs["case_id"]
        obs = observed.get(case_id)
        if obs is None:
            return {"key": "case_accepted", "score": None}
        return {"key": "case_accepted", "score": int(obs.passes(cases[case_id]))}

    results = evaluate(
        target,
        data=examples,
        evaluators=[case_accepted],
        client=client,
        upload_results=False,
        num_repetitions=1,
        max_concurrency=0,
        blocking=True,
        experiment_prefix=f"{role}-{contract.contract_digest[:12]}",
        metadata={"contract_digest": contract.contract_digest, "role": role},
    )
    executed = [(row["example"].inputs or {}).get("case_id") for row in results]
    if len(executed) != len(contract.cases) or set(executed) != set(cases):
        raise InvalidValue("SDK evaluation did not cover each frozen case exactly once")

    runs: list[VerifiedFeatureSourceRun] = []
    incomplete: list[str] = []
    codes = set(failed.values())
    for case in contract.cases:
        obs = observed.get(case.case_id)
        if obs is None:
            incomplete.append(case.case_id)
            continue
        try:
            run = resolve_source(obs)
        except (InvalidValue, PermissionDenied, LookupError) as exc:
            incomplete.append(case.case_id)
            codes.add(type(exc).__name__)
            continue
        if run.observation.case_id != case.case_id:
            raise InvalidValue("resolver returned a source run for another case")
        runs.append(run)

    status: Literal["not_requested", "uploaded", "failed"] = "not_requested"
    if uploader is not None:
        record = ArmUploadRecord(
            role=role,
            contract_digest=contract.contract_digest,
            candidate_id=manifest.candidate_id,
            population_digest=contract.population_digest,
            case_acceptance=tuple(
                (r.observation.case_id, r.observation.passes(cases[r.observation.case_id]))
                for r in sorted(runs, key=lambda r: r.observation.case_id)
            ),
        )
        try:
            uploader.upload(record)
            status = "uploaded"
        except Exception as exc:  # noqa: BLE001 - upload is never promotion evidence
            status = "failed"
            _log.warning("evaluation result upload failed: %s", type(exc).__name__)
    return ArmEvidenceV1(
        runs=tuple(runs),
        incomplete_case_ids=tuple(incomplete),
        population_digest=contract.population_digest,
        error_codes=tuple(sorted(codes)),
        upload_status=status,
    )
