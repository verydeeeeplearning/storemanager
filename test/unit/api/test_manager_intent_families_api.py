"""Closed human review endpoints with controlled ports; no database or model calls."""

from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import SerializationFailure
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_family import (
    ManagerIntentCorrectionReceipt,
    ManagerIntentFamilyAdoptionReceipt,
    family_preview_hash,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import (
    AgentRuntimeUnavailable,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.manager_intents import create_manager_intents_router
from test.unit.domain.test_manager_intent_families import scenario as scenario

HEADERS = {"Authorization": "Bearer verified-token", "Idempotency-Key": "human-correction-1"}


class Families:
    def __init__(self, values):
        self.family, self.candidate, self.source, _, _ = values
        self.calls = []
        self.error = None

    def get(self, identity, intent_id):
        self.calls.append(("get", identity, intent_id))
        if self.error:
            raise self.error
        return self.family

    def prepare_correction(self, identity, request, *, idempotency_key):
        self.calls.append(("prepare", identity, request, idempotency_key))
        if self.error:
            raise self.error
        return ManagerIntentCorrectionReceipt(self.family, str(uuid4()), self.source, 4)

    def adopt(self, identity, request, *, idempotency_key):
        self.calls.append(("adopt", identity, request, idempotency_key))
        if self.error:
            raise self.error
        return ManagerIntentFamilyAdoptionReceipt(
            str(uuid4()),
            request.family_id,
            2,
            request.candidate_intent_id,
            request.candidate_preview_hash,
            "f" * 64,
            self.candidate.created_at,
        )


@pytest.fixture
def api(scenario):
    family, _, _, access, _ = scenario
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    families = Families(scenario)
    intents = SimpleNamespace(calls=[], draft=family.original)

    def get(identity, intent_id):
        intents.calls.append((identity, intent_id))
        return intents.draft

    intents.get = get
    resolved = []

    def resolve(token):
        resolved.append(token)
        return identity

    return SimpleNamespace(
        family=family,
        families=families,
        intents=intents,
        identity=identity,
        resolver=resolve,
        resolved=resolved,
        path=f"/v1/manager/intents/{family.original.intent_id}",
    )


def client(api, *, families="configured", resolver="configured"):
    app = FastAPI()
    app.include_router(
        create_manager_intents_router(
            identity_resolver=api.resolver if resolver == "configured" else resolver,
            service=api.intents,
            families=api.families if families == "configured" else families,
        )
    )
    return TestClient(app)


def correction(api):
    return {
        "original_intent_id": api.family.original.intent_id,
        "expected_logical_version": 1,
        "expected_head_intent_id": api.family.head_intent_id,
        "expected_head_preview_hash": api.family.head_preview_hash,
        "expected_conversation_version": 3,
        "business_date": "2026-10-04",
        "objective": "해당 영업일 자료의 누락 조건을 확인합니다.",
    }


def adoption(api):
    request = api.families
    return {
        "original_intent_id": api.family.original.intent_id,
        "expected_logical_version": 1,
        "expected_head_intent_id": api.family.head_intent_id,
        "expected_head_preview_hash": api.family.head_preview_hash,
        "family_preview_hash": family_preview_hash(api.family),
        "candidate_intent_id": request.candidate.intent_id,
        "candidate_preview_hash": intent_preview_hash(request.candidate),
    }


def invoke(api, operation, *, body=None, headers=None, http=None):
    http = http or client(api)
    headers = HEADERS if headers is None else headers
    if operation == "get":
        return http.get(api.path + "/family", headers=headers)
    value = correction(api) if operation == "prepare" else adoption(api)
    suffix = "/corrections" if operation == "prepare" else "/family/adoptions"
    return http.post(api.path + suffix, headers=headers, json=value if body is None else body)


def test_family_get_exposes_only_exact_origin_head_metadata_and_no_approval(api):
    response = invoke(api, "get")
    assert response.status_code == 200
    body = response.json()
    assert body["purpose"] == "draft_review"
    assert body["original_intent_id"] == api.family.original.intent_id
    assert body["family"] == {
        "family_id": api.family.family_id,
        "original_intent_id": api.family.original.intent_id,
        "logical_version": 1,
        "head_intent_id": api.family.head_intent_id,
        "head_preview_hash": api.family.head_preview_hash,
        "family_preview_hash": family_preview_hash(api.family),
        "state": "open",
        "expires_at": api.family.expires_at.isoformat().replace("+00:00", "Z"),
    }
    assert response.headers["Cache-Control"] == "no-store"
    assert api.family.owner_actor_id not in response.text
    assert "body_ref" not in response.text and "producer" not in response.text


def test_family_absence_does_not_claim_that_original_is_eligible_for_correction(api):
    api.families.family = None
    response = invoke(api, "get")
    assert response.status_code == 200 and response.json()["family"] is None
    assert response.json()["purpose"] == "draft_review"


def test_prepare_is_intake_only_and_server_derives_scope_and_stable_message_identity(api):
    response = invoke(api, "prepare")
    assert response.status_code == 202
    body = response.json()
    assert body["command_effect"] == "correction_queued"
    assert body["execution_approved"] is body["operationally_accepted"] is False
    assert body["family"]["head_intent_id"] == api.family.head_intent_id
    assert body["source_message_id"] == api.families.source.message_id
    _, identity, request, key = api.families.calls[-1]
    assert identity == api.identity and key == HEADERS["Idempotency-Key"]
    assert request.original_intent_id == api.family.original.intent_id
    assert request.business_date == date(2026, 10, 4)
    assert request.store_id == api.family.original.payload.scope.store_id
    assert request.target_refs == api.family.original.payload.target_refs
    invoke(api, "prepare")
    assert api.families.calls[-1][2].client_message_id == request.client_message_id
    invoke(api, "prepare", headers={**HEADERS, "Idempotency-Key": "other-human-command"})
    assert api.families.calls[-1][2].client_message_id != request.client_message_id
    assert response.headers["Cache-Control"] == "no-store"


def test_adoption_is_a_historical_selection_receipt_not_case_acceptance(api):
    response = invoke(api, "adopt")
    assert response.status_code == 200
    body = response.json()
    assert body["command_effect"] == "draft_selected"
    assert body["execution_approved"] is body["operationally_accepted"] is False
    assert body["selected_logical_version"] == 2 and body["candidate_draft_version"] == 1
    assert body["candidate_intent_id"] == api.families.candidate.intent_id
    assert "case_ids" not in body and "current_head" not in body
    _, identity, request, key = api.families.calls[-1]
    assert identity == api.identity and key == HEADERS["Idempotency-Key"]
    assert request.family_id == api.family.family_id
    assert request.family_preview_hash == family_preview_hash(api.family)
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("operation", ["prepare", "adopt"])
@pytest.mark.parametrize(
    "field",
    ["actor_id", "tenant_id", "provider", "run_id", "client_message_id", "store_id", "target_refs"],
)
def test_client_cannot_supply_identity_authority_or_new_source_ids(api, operation, field):
    body = correction(api) if operation == "prepare" else adoption(api)
    response = invoke(api, operation, body={**body, field: str(uuid4())})
    assert response.status_code == 422
    assert api.families.calls == [] and api.intents.calls == []


@pytest.mark.parametrize("operation", ["prepare", "adopt"])
def test_body_origin_must_match_the_canonical_url_before_any_family_write(api, operation):
    body = correction(api) if operation == "prepare" else adoption(api)
    response = invoke(api, operation, body={**body, "original_intent_id": str(uuid4())})
    assert response.status_code == 422
    assert api.families.calls == [] and api.intents.calls == []


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
def test_misbound_original_read_is_forbidden_before_any_family_read_or_write(api, operation):
    api.intents.draft = replace(api.family.original, intent_id=str(uuid4()))
    response = invoke(api, operation)
    assert response.status_code == 403
    assert api.families.calls == []


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
def test_candidate_url_cannot_masquerade_as_the_immutable_original(api, operation):
    api.intents.draft = api.families.candidate
    api.path = f"/v1/manager/intents/{api.families.candidate.intent_id}"
    body = (
        None
        if operation == "get"
        else (correction(api) if operation == "prepare" else adoption(api))
    )
    if body:
        body["original_intent_id"] = api.families.candidate.intent_id
    assert invoke(api, operation, body=body).status_code == 422
    assert not any(call[0] in {"prepare", "adopt"} for call in api.families.calls)


@pytest.mark.parametrize("operation", ["prepare", "adopt"])
def test_command_requires_existing_bounded_idempotency_header(api, operation):
    response = invoke(api, operation, headers={"Authorization": HEADERS["Authorization"]})
    assert response.status_code == 422 and api.families.calls == []


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
@pytest.mark.parametrize(
    "error,status,detail",
    [
        (PermissionDenied("expired or unknown private ref"), 404, "intent_not_found"),
        (
            ManagerContractConflict("changed command or stale head/hash"),
            409,
            "manager_intent_conflict",
        ),
        (IllegalTransition("terminal family"), 409, "manager_intent_conflict"),
        (InvalidValue("invalid human command"), 422, "invalid_intent_request"),
        (AgentRuntimeUnavailable("current source unavailable"), 503, "manager_intent_unavailable"),
        (SerializationFailure("safe-test-primary"), 503, "manager_intent_unavailable"),
    ],
)
def test_family_paths_reuse_existing_error_statuses(api, operation, error, status, detail):
    api.families.error = error
    response = invoke(api, operation)
    assert (response.status_code, response.json()["detail"]) == (status, detail)
    assert str(error) not in response.text


def test_unregistered_family_cannot_be_adopted(api):
    api.families.family = None
    assert invoke(api, "adopt").status_code == 404
    assert not any(call[0] == "adopt" for call in api.families.calls)


@pytest.mark.parametrize(
    "objective",
    ["", "a" * 1990, "전화 010-1234-5678로 안내합니다."],
    ids=["empty", "byte-budget", "PII"],
)
def test_entire_canonical_content_remains_bounded_and_redacted(api, objective):
    response = invoke(api, "prepare", body={**correction(api), "objective": objective})
    assert response.status_code == 422
    assert not any(call[0] == "prepare" for call in api.families.calls)


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
def test_family_configuration_is_optional_and_fail_closed(api, operation):
    response = invoke(api, operation, http=client(api, families=None))
    assert (response.status_code, response.json()["detail"]) == (
        503,
        "manager_intent_families_not_configured",
    )
    assert api.intents.calls == []
    # Existing review routes work with the backwards-compatible default.
    app = FastAPI()
    app.include_router(
        create_manager_intents_router(identity_resolver=api.resolver, service=api.intents)
    )
    assert TestClient(app).get(api.path, headers=HEADERS).status_code == 200


def test_verified_identity_is_resolved_on_every_command_and_never_taken_from_headers(api):
    http = client(api)
    for operation in ("get", "prepare", "adopt"):
        response = invoke(
            api, operation, http=http, headers={**HEADERS, "X-Actor-ID": str(uuid4())}
        )
        assert response.status_code in {200, 202}
    assert api.resolved == ["verified-token"] * 3
    assert all(call[1] == api.identity for call in api.families.calls)


@pytest.mark.parametrize("operation", ["prepare", "adopt"])
@pytest.mark.parametrize(
    "change",
    [
        {"expected_logical_version": True},
        {"expected_head_intent_id": "not-a-uuid"},
        {"expected_head_preview_hash": "short"},
    ],
)
def test_head_and_hash_fields_are_typed_before_entering_the_usecase(api, operation, change):
    body = correction(api) if operation == "prepare" else adoption(api)
    assert invoke(api, operation, body={**body, **change}).status_code == 422
    assert api.families.calls == []


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
@pytest.mark.parametrize("change", ["owner", "tenant"])
def test_even_a_misconfigured_intent_service_cannot_rebind_current_identity(api, operation, change):
    if change == "owner":
        api.intents.draft = replace(api.family.original, owner_actor_id=str(uuid4()))
    else:
        value = api.family.original
        api.intents.draft = replace(
            value,
            payload=replace(
                value.payload, scope=replace(value.payload.scope, tenant_id=str(uuid4()))
            ),
        )
    assert invoke(api, operation).status_code == 403
    assert api.families.calls == []


@pytest.mark.parametrize("operation", ["get", "prepare", "adopt"])
def test_staff_missing_or_unverified_identity_cannot_reach_the_family_service(api, operation):
    staff = replace(api.identity, role="staff")
    assert invoke(api, operation, http=client(api, resolver=lambda token: staff)).status_code == 403
    assert invoke(api, operation, headers={"Idempotency-Key": "present"}).status_code == 401
    assert (
        invoke(api, operation, http=client(api, resolver=lambda token: object())).status_code == 401
    )
    assert api.families.calls == []


@pytest.mark.parametrize(
    "method,suffix", [("GET", "/family"), ("POST", "/corrections"), ("POST", "/family/adoptions")]
)
def test_new_review_endpoints_share_the_existing_conversation_flag(api, method, suffix):
    assert required_plan40_flag(method, api.path + suffix) == "AGENT_MANAGER_CONVERSATION"
