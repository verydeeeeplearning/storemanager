"""QA preparation must return usable staff-scoped IDs, not a renderable denial.

The API transport is scripted here. These tests check caller binding and current
request schemas; real PostgreSQL and browser acceptance are separate checks.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from scripts.seed._qa_operation_screens import seed_operation_screens
from src.infrastructure.api.operation_sessions import SessionScheduleBody
from src.infrastructure.api.operation_standards import DraftCreate, DraftPublish, DraftReview

STORE = "22222222-2222-4222-8222-222222222222"
STAFF = "00000000-0000-4000-8000-0000000000b1"
STAFF_TOKEN = "e2e-mock-invitee-token"
TEMPLATE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
REVIEW = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
SESSION = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
DISTRIBUTION = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
DIGEST = "a" * 64
NOW = datetime(2026, 9, 11, 16, 30, tzinfo=UTC)


class ProductApi:
    def __init__(self, *, base=7, defect=None):
        self.base = base
        self.defect = defect
        self.calls = []
        self.manual = None
        self.draft_id = None
        self.scheduled = None

    def declaration(self):
        return {
            "declarationRef": f"template:{TEMPLATE}@{self.base + 1}",
            "contentSha256": DIGEST,
            "items": deepcopy(self.manual["items"]),
        }

    def __call__(self, method, path, body=None, *, bearer="owner-token"):
        self.calls.append((method, path, deepcopy(body), bearer))
        endpoint = urlsplit(path)
        query = parse_qs(endpoint.query)
        route = endpoint.path
        if route.endswith("/head"):
            assert query == {"storeId": [STORE], "operationKind": ["open"]}
            return 200, {
                "storeId": STORE,
                "operationKind": "open",
                "head": {"templateVersion": self.base} if self.base else None,
            }
        if route.endswith("/drafts"):
            DraftCreate.model_validate(body)
            assert body["expectedBaseVersion"] == self.base
            self.manual = deepcopy(body["body"])
            self.draft_id = body["draftId"]
            return 201, {
                "draftId": self.draft_id,
                "revision": 3,
                "bodyDigest": "b" * 64,
                "baseVersion": self.base,
            }
        if route.endswith("/reviews"):
            DraftReview.model_validate(body)
            assert body["expectedRevision"] == 3
            assert body["expectedBodyDigest"] == "b" * 64
            assert body["notificationStoreIds"] == [STORE]
            assert body["inFlightPolicy"] == "keep"
            assert datetime.fromisoformat(body["effectiveFrom"]) < NOW
            return 201, {"reviewId": REVIEW, "reviewDigest": "c" * 64}
        if route.endswith("/publish"):
            DraftPublish.model_validate(body)
            assert body == {
                "reviewId": REVIEW,
                "expectedDraftRevision": 3,
                "expectedReviewDigest": "c" * 64,
                "expectedBaseVersion": self.base,
            }
            return 200, {
                "templateId": TEMPLATE,
                "templateVersion": self.base + 1,
                "contentSha256": DIGEST,
                "distributionId": DISTRIBUTION,
            }
        if route == "/v1/operations/declarations/effective":
            assert query == {"storeId": [STORE], "operationKind": ["open"]}
            declaration = self.declaration()
            if self.defect == "stale_effective":
                declaration["contentSha256"] = "f" * 64
            availability = "gate_evaluation_unavailable" if self.defect == "gate" else "available"
            return 200, {
                "data": {
                    "storeId": STORE,
                    "schedulingAvailability": availability,
                    "declaration": declaration,
                }
            }
        if route == "/v1/operations/sessions":
            SessionScheduleBody.model_validate(body)
            self.scheduled = deepcopy(body)
            assert body["assignments"] == [
                {
                    "itemId": self.manual["items"][0]["itemId"],
                    "assigneeId": STAFF,
                }
            ]
            assert body["declarationRef"] == self.declaration()["declarationRef"]
            assert body["expectedContentSha256"] == DIGEST
            assert body["businessDate"] == "2026-09-12"  # KST, not the UTC date.
            assert datetime.fromisoformat(body["dueAt"]) > NOW
            return 201, {"data": {"sessionId": SESSION}}
        if route == f"/v1/operations/sessions/{SESSION}/open":
            assert method == "POST" and body is None and bearer == "owner-token"
            assert query == {"storeId": [STORE]}
            return 200, {"data": {"sessionId": SESSION}}
        if route == f"/v1/operations/sessions/{SESSION}":
            assert method == "GET" and body is None and bearer == STAFF_TOKEN
            assert query == {"storeId": [STORE]}
            if self.defect == "staff_denied":
                return 403, {"detail": "forbidden"}
            declaration = self.declaration()
            if self.defect == "changed_instructions":
                declaration["items"][0]["standardText"] = "wrong original"
            item_id = self.manual["items"][0]["itemId"]
            return 200, {
                "data": {
                    "sessionId": SESSION,
                    "storeId": "foreign-store" if self.defect == "wrong_store" else STORE,
                    "lifecycle": "scheduled" if self.defect == "not_open" else "open",
                    "items": [
                        {
                            "itemId": item_id,
                            "assigneeId": "owner" if self.defect == "owner_assigned" else STAFF,
                        }
                    ],
                    "declaration": declaration,
                }
            }
        if route == f"/v1/operations/distributions/{DISTRIBUTION}":
            assert method == "GET" and body is None
            assert query == {"storeId": [STORE]}
            if self.defect == "staff_inbox_denied" and bearer == STAFF_TOKEN:
                return 403, {"detail": "forbidden"}
            target = "foreign-store" if self.defect == "wrong_distribution" else STORE
            return 200, {
                "distribution": {"distributionId": DISTRIBUTION},
                "targets": [{"storeId": target}],
                "declaration": self.declaration(),
            }
        raise AssertionError(f"Unexpected API request: {method} {path}")


def seed(api):
    return seed_operation_screens(
        api, store_id=STORE, staff_actor_id=STAFF, staff_token=STAFF_TOKEN, now=NOW
    )


@pytest.mark.parametrize("base", [0, 7])
def test_seed_binds_current_head_and_reads_actual_staff_content_before_export(base):
    api = ProductApi(base=base)
    ids = seed(api)
    assert ids["staffOperationSessionId"] == ids["operationSessionId"] == SESSION
    assert ids["operationDraftId"] == api.draft_id
    assert ids["operationDistributionId"] == DISTRIBUTION
    assert ids["operationDeclarationRef"] == f"template:{TEMPLATE}@{base + 1}"
    assert ids["operationContentSha256"] == DIGEST
    assert ids["operationItemLabel"] == api.manual["items"][0]["label"]
    staff_reads = [(method, path) for method, path, _, bearer in api.calls if bearer == STAFF_TOKEN]
    assert staff_reads == [
        ("GET", f"/v1/operations/sessions/{SESSION}?storeId={STORE}"),
        ("GET", f"/v1/operations/distributions/{DISTRIBUTION}?storeId={STORE}"),
    ]
    assert not any(
        "acknowledgements" in path or "/evidence" in path or "/close" in path
        for _, path, _, _ in api.calls
    )


@pytest.mark.parametrize(
    "defect",
    [
        "stale_effective",
        "gate",
        "staff_denied",
        "wrong_store",
        "not_open",
        "owner_assigned",
        "changed_instructions",
        "staff_inbox_denied",
        "wrong_distribution",
    ],
)
def test_seed_does_not_return_screen_ids_for_denied_stale_or_wrong_actor_content(defect):
    api = ProductApi(defect=defect)
    with pytest.raises(RuntimeError, match="QA operation seed"):
        seed(api)
    if defect in {"stale_effective", "gate"}:
        assert api.scheduled is None


def test_missing_staff_identity_stops_before_any_write():
    api = ProductApi()
    with pytest.raises(ValueError, match="accepted staff membership"):
        seed_operation_screens(
            api, store_id=STORE, staff_actor_id="", staff_token=STAFF_TOKEN, now=NOW
        )
    assert api.calls == []


def test_naive_clock_stops_before_any_write():
    api = ProductApi()
    with pytest.raises(ValueError, match="aware clock"):
        seed_operation_screens(
            api,
            store_id=STORE,
            staff_actor_id=STAFF,
            staff_token=STAFF_TOKEN,
            now=NOW.replace(tzinfo=None),
        )
    assert api.calls == []
