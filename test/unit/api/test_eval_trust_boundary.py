"""Eval API accepts reviewed references, never client-computed gate booleans."""

from __future__ import annotations

import base64
import hashlib

import pytest
from pydantic import ValidationError
from src.infrastructure.api.eval_promotion import EvalAttestationBody, EvalDatasetBody


def test_dataset_body_requires_attestation_ref_and_rejects_gate_booleans() -> None:
    payload = {
        "capability": "mon03",
        "tag": "holdout-v1",
        "asOf": "2026-07-14T00:00:00Z",
        "snapshotBase64": base64.b64encode(b"redacted snapshot").decode(),
        "candidates": [
            {
                "traceId": "trace:1",
                "inputsRef": "object:input",
                "expectedRef": "object:expected",
                "smeApproved": True,
                "redactionApplied": True,
                "assertionEvalPassed": True,
            }
        ],
    }

    with pytest.raises(ValidationError):
        EvalDatasetBody.model_validate(payload)


def test_attestation_body_has_no_client_reviewer_or_gate_fields() -> None:
    snapshot = b"redacted snapshot"
    payload = {
        "capability": "mon03",
        "snapshotSha256": hashlib.sha256(snapshot).hexdigest(),
        "evidenceRef": "review-evidence:1",
        "evidenceDigest": "e" * 64,
        "idempotencyKey": "attestation:1",
        "reviewerId": "forged-reviewer",
        "candidates": [
            {
                "traceId": "trace:1",
                "inputsRef": "object:input",
                "expectedRef": "object:expected",
                "smeApproved": True,
            }
        ],
    }

    with pytest.raises(ValidationError):
        EvalAttestationBody.model_validate(payload)
