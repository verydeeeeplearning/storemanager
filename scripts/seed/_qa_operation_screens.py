"""Create readable QA operation screens through the current product API.

This prepares data for read-only screen checks. It is not evidence that a user
authored, acknowledged, executed or closed a standard through the browser.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

ApiCall = Callable[..., tuple[int, dict | str]]
_PREFIX = "/v1/operations/standards"


def seed_operation_screens(
    call: ApiCall,
    *,
    store_id: str,
    staff_actor_id: str,
    staff_token: str,
    now: datetime,
) -> dict[str, str]:
    """Return IDs only after owner and actual staff read back the same content."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("QA operation seed requires an aware clock")
    if not staff_actor_id or not staff_token:
        raise ValueError("QA operation seed requires the accepted staff membership")

    def request(
        method: str,
        path: str,
        body: dict | None = None,
        *,
        expected: int = 200,
        staff: bool = False,
    ) -> dict[str, Any]:
        auth = {"bearer": staff_token} if staff else {}
        status, payload = call(method, path, body, **auth)
        if status != expected or not isinstance(payload, dict):
            # Do not print response bodies, credentials or connection strings.
            raise RuntimeError(f"QA operation seed: {method} {path} returned {status}")
        return payload

    # Read the selected store's revision head, including future declarations.
    # Re-running the seed creates a new revision instead of assuming version 1.
    head = request("GET", f"{_PREFIX}/head?storeId={store_id}&operationKind=open")
    if head.get("storeId") != store_id or head.get("operationKind") != "open":
        raise RuntimeError("QA operation seed: head scope mismatch")
    base = 0 if head.get("head") is None else head["head"]["templateVersion"]
    if type(base) is not int or base < 0:
        raise RuntimeError("QA operation seed: invalid revision head")

    run = uuid4().hex[:10]
    item_id = f"qa-screen-{run}"
    label = f"QA 직원 개점 확인 {run}"
    standard_text = "개점 전에 출입구와 작업대가 정리되어 있는지 직접 확인하세요."
    manual: dict[str, Any] = {
        "operationKind": "open",
        "timezone": "Asia/Seoul",
        "calendarRule": "daily",
        "items": [
            {
                "itemId": item_id,
                "label": label,
                "requiredRole": "staff",
                "dueOffsetMinutes": 30,
                "severityOnMiss": "warning",
                "evidenceRule": {
                    "allowedKinds": ["acknowledgment"],
                    "minimumCount": 1,
                    "acknowledgmentRequired": True,
                },
                "privacyClass": "internal",
                "standardText": standard_text,
                "dependsOn": [],
            }
        ],
    }
    draft = request(
        "POST",
        f"{_PREFIX}/drafts",
        {
            "draftId": str(uuid4()),
            "storeId": store_id,
            "expectedBaseVersion": base,
            "body": manual,
        },
        expected=201,
    )
    draft_path = f"{_PREFIX}/drafts/{draft['draftId']}"
    review = request(
        "POST",
        f"{draft_path}/reviews",
        {
            "expectedRevision": draft["revision"],
            "expectedBodyDigest": draft["bodyDigest"],
            "effectiveFrom": (now - timedelta(minutes=1)).isoformat(),
            "notificationStoreIds": [store_id],
            "inFlightPolicy": "keep",
        },
        expected=201,
    )
    publication = request(
        "POST",
        f"{draft_path}/publish",
        {
            "reviewId": review["reviewId"],
            "expectedDraftRevision": draft["revision"],
            "expectedReviewDigest": review["reviewDigest"],
            "expectedBaseVersion": draft["baseVersion"],
        },
    )
    ref = f"template:{publication['templateId']}@{publication['templateVersion']}"
    digest = publication["contentSha256"]

    def verify_declaration(declaration: dict[str, Any]) -> None:
        if (
            declaration.get("declarationRef") != ref
            or declaration.get("contentSha256") != digest
            or len(declaration.get("items", [])) != 1
        ):
            raise RuntimeError("QA operation seed: declaration identity mismatch")
        item = declaration["items"][0]
        for key, value in manual["items"][0].items():
            if item.get(key) != value:
                raise RuntimeError(f"QA operation seed: declaration item mismatch ({key})")

    effective = request(
        "GET", f"/v1/operations/declarations/effective?storeId={store_id}&operationKind=open"
    )["data"]
    if (
        effective.get("storeId") != store_id
        or effective.get("schedulingAvailability") != "available"
    ):
        raise RuntimeError("QA operation seed: declaration is not available in the selected store")
    verify_declaration(effective["declaration"])

    scheduled = request(
        "POST",
        "/v1/operations/sessions",
        {
            "storeId": store_id,
            "operationKind": "open",
            "businessDate": now.astimezone(timezone(timedelta(hours=9))).date().isoformat(),
            "templateVersion": publication["templateVersion"],
            "declarationRef": ref,
            "expectedContentSha256": digest,
            "dueAt": (now + timedelta(hours=6)).isoformat(),
            "assignments": [{"itemId": item_id, "assigneeId": staff_actor_id}],
        },
        expected=201,
    )["data"]
    session_id = scheduled["sessionId"]
    session_path = f"/v1/operations/sessions/{session_id}"
    request("POST", f"{session_path}/open?storeId={store_id}")

    session = request("GET", f"{session_path}?storeId={store_id}", staff=True)["data"]
    if (
        session.get("sessionId") != session_id
        or session.get("storeId") != store_id
        or session.get("lifecycle") != "open"
        or len(session.get("items", [])) != 1
        or session["items"][0].get("itemId") != item_id
        or session["items"][0].get("assigneeId") != staff_actor_id
    ):
        raise RuntimeError("QA operation seed: staff session scope or assignment mismatch")
    verify_declaration(session["declaration"])

    distribution_id = publication["distributionId"]
    distribution_path = f"/v1/operations/distributions/{distribution_id}"
    for staff in (False, True):
        detail = request("GET", f"{distribution_path}?storeId={store_id}", staff=staff)
        if detail["distribution"].get("distributionId") != distribution_id or [
            target.get("storeId") for target in detail.get("targets", [])
        ] != [store_id]:
            raise RuntimeError("QA operation seed: distribution scope mismatch")
        verify_declaration(detail["declaration"])

    return {
        "operationSessionId": session_id,
        "staffOperationSessionId": session_id,
        "operationDraftId": draft["draftId"],
        "operationDistributionId": distribution_id,
        "operationDeclarationRef": ref,
        "operationContentSha256": digest,
        "operationItemId": item_id,
        "operationItemLabel": label,
        "operationStandardText": standard_text,
    }
