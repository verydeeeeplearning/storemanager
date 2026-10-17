"""Validate already serialized native output identically at projection and recovery."""

import json
from collections.abc import Mapping
from hashlib import sha256
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.domain.entities.grant_dossier import DossierArtifact
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import StoragePort
from src.domain.services.dossier_result_contract import (
    DOSSIER_DRAFT_SCHEMA,
    DOSSIER_JOB_SCHEMA,
    DossierRejectionReason,
)


class DossierResultRejected(InvalidValue):
    def __init__(self, reason: DossierRejectionReason, *, observed_digest: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.observed_digest = observed_digest


class _Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field: str = Field(min_length=1, max_length=100)
    evidence_ref: str = Field(min_length=1, max_length=500)


class _Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    field_evidence_map: list[_Evidence] = Field(min_length=1, max_length=100)
    citations: list[str] = Field(min_length=1, max_length=100)
    unresolved_conflicts: list[str] = Field(max_length=100)


def dossier_citation_refs(projection: Mapping[str, Any]) -> set[str]:
    candidates = list(projection.get("citation_refs", ())) + [
        fact.get("citation_ref") for fact in projection.get("facts", ())
    ]
    return {
        value
        for value in candidates
        if isinstance(value, str)
        and urlparse(value).scheme in {"http", "https"}
        and urlparse(value).netloc
    }


def admit_dossier_result(row: Mapping[str, Any], storage: StoragePort) -> DossierArtifact:
    """Storage errors remain retryable; only validated observations become rejections."""
    projection = row["context_projection"]
    if projection.get("summary_ref") != f"summary:dossier:{row['case_id']}":
        raise DossierResultRejected("case_binding_mismatch")
    manifest = row["specialist_manifest"]
    if (
        row["output_schema_ref"] != DOSSIER_JOB_SCHEMA
        or len(manifest) != 1
        or manifest[0]["output_schema_ref"] != DOSSIER_DRAFT_SCHEMA
    ):
        raise DossierResultRejected("schema_mismatch")
    key = f"{row['tenant_id']}/dossier-drafts/{row['job_id']}/{row['output_digest']}.json"
    if row["result_ref"] != f"storage:{key}":
        raise DossierResultRejected("storage_binding_mismatch")
    body = storage.get(key)
    observed = sha256(body).hexdigest()
    if len(body) > 524288 or observed != row["output_digest"]:
        raise DossierResultRejected("content_digest_mismatch", observed_digest=observed)
    try:
        draft = _Draft.model_validate_json(body)
    except ValidationError as exc:
        raise DossierResultRejected("draft_schema_invalid", observed_digest=observed) from exc
    refs = set(projection.get("selected_refs", ()))
    citations = dossier_citation_refs(projection)
    if any(item.evidence_ref not in refs for item in draft.field_evidence_map) or any(
        url not in citations for url in draft.citations
    ):
        raise DossierResultRejected("evidence_binding_mismatch", observed_digest=observed)
    frozen = {fact["fact_ref"]: fact for fact in projection.get("facts", ())}
    for item in draft.field_evidence_map:
        if item.evidence_ref.startswith(("safe-fact:store-profile:", "safe-fact:dossier-answer:")):
            try:
                values = json.loads(frozen[item.evidence_ref]["text"])
            except (KeyError, ValueError, TypeError):
                values = None
            if not isinstance(values, dict) or set(values) != {item.field}:
                raise DossierResultRejected("evidence_binding_mismatch", observed_digest=observed)
        elif (
            item.evidence_ref.startswith("document:")
            and item.evidence_ref.rsplit(":", 1)[-1] != item.field
        ):
            raise DossierResultRejected("evidence_binding_mismatch", observed_digest=observed)
    try:
        return DossierArtifact(
            version=1,
            content_ref=f"artifact:dossier:{row['job_id']}:{row['output_digest']}",
            schema_version=DOSSIER_DRAFT_SCHEMA,
            field_evidence_map=tuple(
                (item.field, item.evidence_ref) for item in draft.field_evidence_map
            ),
            citations=tuple(draft.citations),
            unresolved_conflicts=tuple(
                f"conflict:sha256:{sha256(value.encode()).hexdigest()}"
                for value in draft.unresolved_conflicts
            ),
            policy_snapshot_ref=f"policy-snapshot:{row['policy_snapshot_hash']}",
        )
    except InvalidValue as exc:
        raise DossierResultRejected("draft_schema_invalid", observed_digest=observed) from exc
