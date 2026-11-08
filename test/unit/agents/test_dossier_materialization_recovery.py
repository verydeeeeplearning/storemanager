from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft
from src.infrastructure.storage.local_file_storage import LocalFileStorage


def test_same_completed_draft_reuses_the_actual_append_only_storage_object(tmp_path):
    storage = LocalFileStorage(tmp_path)
    draft = GraphDossierDraft(graph_for=lambda _: None, storage=storage)
    job = {
        "tenant_id": str(uuid4()),
        "job_id": str(uuid4()),
        "input_ref": "summary:dossier:synthetic",
    }
    state = {
        "structured_response": {
            "field_evidence_map": [],
            "citations": [],
            "unresolved_conflicts": [],
        }
    }
    first = draft.materialize(job, state)
    assert draft.materialize(job, state) == first
    assert len(list(tmp_path.rglob("*.json"))) == 1


def test_corrupted_existing_object_is_rejected_without_overwriting_it(tmp_path):
    storage = LocalFileStorage(tmp_path)
    draft = GraphDossierDraft(graph_for=lambda _: None, storage=storage)
    job = {"tenant_id": str(uuid4()), "job_id": str(uuid4()), "input_ref": "summary:synthetic"}
    state = {"structured_response": {"citations": []}}
    result = draft.materialize(job, state)
    key = result.result_ref.removeprefix("storage:")
    path = tmp_path / key
    path.write_bytes(b"corrupt")
    with pytest.raises(InvalidValue, match="differs"):
        draft.materialize(job, state)
    assert path.read_bytes() == b"corrupt"
