from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from src.infrastructure.api.grants import GrantDossierCreateBody

pytestmark = [pytest.mark.security]

_NOW = datetime(2026, 7, 14, tzinfo=UTC)


def _body(**changes: object) -> GrantDossierCreateBody:
    payload: dict[str, object] = {
        "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
        "expected_source_version": "a" * 64,
        "goal_ref": "goal:grant-preparation:1",
        "consent_ref": "consent:71000000-0000-0000-0000-000000000001",
        "retention_until": _NOW + timedelta(days=30),
        "document_candidates": [
            {
                "document_ref": "document:approved:business-registration",
                "source_sha256": "b" * 64,
            }
        ],
        "idempotency_key": "dossier:create:1",
    }
    payload.update(changes)
    return GrantDossierCreateBody.model_validate(payload)


def test_dossier_document_boundary_accepts_only_approved_opaque_refs() -> None:
    assert _body().document_candidates[0].document_ref.startswith("document:approved:")

    with pytest.raises(ValidationError):
        _body(
            document_candidates=[
                {
                    "document_ref": "document:raw:ssn-list",
                    "source_sha256": "b" * 64,
                }
            ]
        )


def test_dossier_create_contract_rejects_raw_or_prompt_fields() -> None:
    with pytest.raises(ValidationError):
        _body(raw_document="resident-number-list")
    with pytest.raises(ValidationError):
        _body(prompt="please infer missing facts")
