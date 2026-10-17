"""One versioned output contract for MON-03 completed result admission."""

from typing import Literal

DOSSIER_JOB_SCHEMA = "schema:mon03-dossier.v1"
DOSSIER_DRAFT_SCHEMA = "schema:mon03-dossier-draft.v1"
DossierRejectionReason = Literal[
    "case_binding_mismatch",
    "schema_mismatch",
    "storage_binding_mismatch",
    "content_digest_mismatch",
    "draft_schema_invalid",
    "evidence_binding_mismatch",
]
