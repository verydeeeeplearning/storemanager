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


def test_withdrawn_sources_route_returns_the_service_result_and_maps_denials():
    from src.domain.errors import PermissionDenied
    from src.infrastructure.api.document_revisions import create_document_revision_router

    class Service:
        def __init__(self, error=None):
            self.error, self.identities = error, []

        def withdrawn_sources(self, identity):
            self.identities.append(identity)
            if self.error:
                raise self.error
            return ({"itemId": "fridge_temp", "reason": "source_deleted", "stillGrounded": False},)

    def client_for(service):
        app = FastAPI()
        app.include_router(
            create_document_revision_router(
                identity_resolver=lambda _: ProductIdentity("tenant", "actor", "owner"),
                service=service,
            )
        )
        return TestClient(app)

    headers = {"Authorization": "Bearer token"}
    url = "/v1/operations/standard-revisions/withdrawn-sources"
    service = Service()
    with client_for(service) as client:
        response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.json() == [
        {"itemId": "fridge_temp", "reason": "source_deleted", "stillGrounded": False}
    ]
    assert response.headers["cache-control"] == "no-store"
    assert [i.tenant_id for i in service.identities] == ["tenant"]
    with client_for(Service(PermissionDenied("no"))) as client:
        assert client.get(url, headers=headers).status_code == 403
    with client_for(None) as client:
        assert client.get(url, headers=headers).status_code == 503
