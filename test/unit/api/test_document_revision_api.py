"""Document review commands reject fabricated identity and invalid page indexes."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity


def test_unconfigured_document_review_service_is_unavailable():
    from src.infrastructure.api.document_revisions import create_document_revision_router

    app = FastAPI()
    app.include_router(
        create_document_revision_router(
            identity_resolver=lambda _: ProductIdentity("tenant", "actor", "owner"),
            service=None,
        )
    )
    with TestClient(app) as client:
        response = client.get(
            "/v1/operations/standard-revisions/reviews", headers={"Authorization": "Bearer token"}
        )
    assert response.status_code == 503


def test_revision_body_rejects_caller_identity_and_boolean_page():
    import pytest
    from pydantic import ValidationError
    from src.infrastructure.api.document_revisions import RevisionSubmission

    body = dict(
        revisionId="aaaaaaaa-0000-4000-8000-000000000001",
        oldTrackId="aaaaaaaa-0000-4000-8000-000000000002",
        newTrackId="aaaaaaaa-0000-4000-8000-000000000003",
        oldDigest="a" * 64,
        newDigest="b" * 64,
        pageMapping=[[0, 0]],
    )
    assert RevisionSubmission.model_validate(body)
    for change in ({"tenantId": "forged"}, {"pageMapping": [[True, 0]]}):
        with pytest.raises(ValidationError):
            RevisionSubmission.model_validate(body | change)
