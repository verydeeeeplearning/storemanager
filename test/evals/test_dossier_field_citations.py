import pytest
from src.domain.entities.grant_dossier import DossierArtifact
from src.domain.errors import InvalidValue


def test_dossier_artifact_requires_field_evidence_and_official_citation() -> None:
    artifact = DossierArtifact(
        version=1,
        content_ref="artifact:dossier:sha256",
        schema_version="mon03-dossier.v1",
        field_evidence_map=(("employee_count", "safe-fact:employee-count:sha256"),),
        citations=("https://official.example/grant/1",),
        unresolved_conflicts=(),
        policy_snapshot_ref="policy-snapshot:sha256",
    )
    assert artifact.field_evidence_map[0][0] == "employee_count"

    with pytest.raises(InvalidValue):
        DossierArtifact(
            version=1,
            content_ref="artifact:dossier:sha256",
            schema_version="mon03-dossier.v1",
            field_evidence_map=(),
            citations=("https://official.example/grant/1",),
            unresolved_conflicts=(),
            policy_snapshot_ref="policy-snapshot:sha256",
        )
