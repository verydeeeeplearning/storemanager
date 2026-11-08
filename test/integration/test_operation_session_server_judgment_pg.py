"""F015/F016: a session photo item is completed only by server-held evidence and a manager judgment.

The client may not supply a vision confidence or a judgment reference, a photo must be a
manual check the server stored for this store and submitter, one photo satisfies one item,
and a stale photo is not evidence. A staff member can submit; only a manager decides.
"""

# ruff: noqa: E501
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from src.domain.entities.operation_session import OperationKind
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_operation_session_pg import (
    NOW,
    OWNER,
    STAFF,
    STAFF_2,
    _auth,
    _template_payload,
)
from test.integration.test_operation_session_pg import f02_stack as f02_stack

pytestmark = pytest.mark.integration

ITEM = "fridge-temperature"
SECOND_ITEM = "freezer-temperature"


def _two_item_template() -> dict[str, object]:
    payload = _template_payload()
    first = dict(payload["items"][0])  # type: ignore[index]
    second = {**first, "itemId": SECOND_ITEM, "label": "냉동고 온도 확인"}
    payload["items"] = [first, second]
    return payload


def _session(f02_stack) -> str:
    client, service, identities = f02_stack
    created = client.post(
        "/v1/operations/templates", headers=_auth("owner"), json=_two_item_template()
    )
    assert created.status_code == 201
    scheduled = service.schedule_session(
        identities["owner"],
        store_id=DB_STORE_A,
        operation_kind=OperationKind.OPEN,
        business_date=date(2026, 7, 14),
        template_version=1,
        due_at=NOW + timedelta(hours=1),
        assignments=((ITEM, STAFF), (SECOND_ITEM, STAFF)),
    )
    session_id = scheduled.data.session_id
    service.open_session(identities["owner"], store_id=DB_STORE_A, session_id=session_id)
    return session_id


@dataclass(frozen=True)
class Photo:
    check_id: str
    captured_at: datetime
    sha: str


def _stored_photo(
    pg_admin,
    *,
    tenant: str = DB_TENANT_A,
    store: str = DB_STORE_A,
    submitted_by: str = STAFF,
    captured_at: datetime | None = None,
    sha: str = "c" * 64,
) -> Photo:
    check_id = str(uuid4())
    captured_at = captured_at or NOW - timedelta(minutes=2)
    pg_admin.execute(
        "INSERT INTO manual_checks(id,tenant_id,store_id,manual_id,submitted_by,"
        "photo_object_path,captured_at,content_sha256,status) "
        "VALUES (%s,%s,%s,'fridge-manual',%s,%s,%s,%s,'received')",
        (
            check_id,
            tenant,
            store,
            submitted_by,
            f"{tenant}/{check_id}.jpg",
            captured_at,
            sha,
        ),
    )
    return Photo(check_id, captured_at, sha)


def _version(client, session_id: str) -> int:
    detail = client.get(
        f"/v1/operations/sessions/{session_id}",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200, detail.text
    return detail.json()["data"]["version"]


def _submit(client, session_id: str, who: str, item: str = ITEM, **body):
    payload = {
        "expectedVersion": _version(client, session_id),
        "retentionUntil": (NOW + timedelta(days=30)).isoformat(),
        **body,
    }
    return client.post(
        f"/v1/operations/sessions/{session_id}/items/{item}/evidence",
        headers=_auth(who),
        params={"storeId": DB_STORE_A},
        json=payload,
    )


def _photo_body(photo: Photo, **extra) -> dict[str, object]:
    """Describe the stored photo truthfully; a test overrides exactly the field it attacks."""
    return {
        "evidenceRef": f"manual-check:{photo.check_id}",
        "kind": "photo",
        "observedAt": photo.captured_at.isoformat(),
        "contentSha256": photo.sha,
        "targetStatus": "uncertain",
        **extra,
    }


def _ack_body(ref: str = "evidence:ack-1", status: str = "uncertain") -> dict[str, object]:
    return {
        "evidenceRef": ref,
        "kind": "acknowledgment",
        "observedAt": (NOW - timedelta(minutes=1)).isoformat(),
        "contentSha256": "b" * 64,
        "targetStatus": status,
    }


def _decide(
    client, session_id: str, who: str, photo: Photo, decision: str, item: str = ITEM, **extra
):
    return client.post(
        f"/v1/operations/sessions/{session_id}/items/{item}/evidence-decisions",
        headers=_auth(who),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": _version(client, session_id),
            "evidenceRef": f"manual-check:{photo.check_id}",
            "decision": decision,
            "note": "냉장고 온도계가 읽힙니다."
            if decision == "pass"
            else "온도계가 보이지 않습니다.",
            "idempotencyKey": f"decision-{uuid4()}",
            **extra,
        },
    )


def _item_status(pg_admin, session_id: str, item: str = ITEM) -> str:
    return pg_admin.execute(
        "SELECT status FROM operation_session_items WHERE session_id=%s AND item_id=%s",
        (session_id, item),
    ).fetchone()["status"]


@pytest.mark.parametrize(
    "forged",
    [
        {"visionConfidence": 0.95},
        {"visionJudgmentRef": "vision:made-up"},
        {"visionConfidence": 0.95, "visionJudgmentRef": "vision:made-up"},
    ],
    ids=["confidence", "judgment_ref", "both"],
)
def test_the_client_cannot_supply_a_vision_confidence_or_judgment_reference(
    f02_stack, pg_admin, forged
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    response = _submit(client, session_id, "staff", **_photo_body(photo), **forged)
    assert response.status_code == 422, response.text
    assert _item_status(pg_admin, session_id) != "done"
    # Control: the same request without the forged fields is accepted, so the 422 above
    # is about those fields and not about the photo or the session.
    honest = _submit(client, session_id, "staff", **_photo_body(photo))
    assert honest.status_code == 200, honest.text


def test_a_photo_must_be_a_manual_check_the_server_stored(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    invented = _submit(
        client,
        session_id,
        "staff",
        evidenceRef="object:operation-photo-1",
        kind="photo",
        targetStatus="uncertain",
        observedAt=(NOW - timedelta(minutes=2)).isoformat(),
        contentSha256="a" * 64,
    )
    assert invented.status_code == 422, invented.text
    unknown = _submit(
        client,
        session_id,
        "staff",
        **_photo_body(Photo(str(uuid4()), NOW - timedelta(minutes=2), "c" * 64)),
    )
    assert unknown.status_code in {404, 422}, unknown.text
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (session_id,)
    ).fetchone()["n"]
    assert count == 0


@pytest.mark.parametrize("origin", ["other_tenant", "other_store", "other_submitter"])
def test_a_photo_from_another_tenant_store_or_submitter_is_not_evidence(
    f02_stack, pg_admin, origin
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    if origin == "other_tenant":
        photo = _stored_photo(pg_admin, tenant=DB_TENANT_B, store=DB_STORE_B)
    elif origin == "other_store":
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
            (other_store := str(uuid4()), DB_TENANT_A),
        )
        photo = _stored_photo(pg_admin, store=other_store)
    else:
        photo = _stored_photo(pg_admin, submitted_by=STAFF_2)
    response = _submit(client, session_id, "staff", **_photo_body(photo))
    assert response.status_code in {403, 404, 422}, response.text
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (session_id,)
        ).fetchone()["n"]
        == 0
    )


def test_one_photo_satisfies_one_item_only(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    first = _submit(client, session_id, "staff", **_photo_body(photo))
    assert first.status_code == 200, first.text
    reused_elsewhere = _submit(client, session_id, "staff", SECOND_ITEM, **_photo_body(photo))
    assert reused_elsewhere.status_code == 409, reused_elsewhere.text
    reused_here = _submit(client, session_id, "staff", **_photo_body(photo))
    assert reused_here.status_code == 409, reused_here.text


def test_a_photo_taken_before_this_business_day_is_not_evidence(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    stale = _stored_photo(pg_admin, captured_at=NOW - timedelta(days=2))
    response = _submit(client, session_id, "staff", **_photo_body(stale))
    assert response.status_code == 422, response.text
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (session_id,)
        ).fetchone()["n"]
        == 0
    )


def test_the_server_hash_and_capture_time_replace_what_the_client_says(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin, sha="d" * 64)
    forged = _submit(client, session_id, "staff", **_photo_body(photo, contentSha256="e" * 64))
    assert forged.status_code == 422, forged.text
    accepted = _submit(client, session_id, "staff", **_photo_body(photo))
    assert accepted.status_code == 200, accepted.text
    row = pg_admin.execute(
        "SELECT content_sha256,observed_at FROM operation_item_evidence "
        "WHERE session_id=%s AND evidence_ref=%s",
        (session_id, f"manual-check:{photo.check_id}"),
    ).fetchone()
    assert row["content_sha256"] == "d" * 64
    assert row["observed_at"] == NOW - timedelta(minutes=2)


def test_staff_cannot_mark_a_photo_item_done(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    claimed = _submit(client, session_id, "staff", **_ack_body(status="done"))
    assert claimed.status_code == 422, claimed.text
    assert _item_status(pg_admin, session_id) != "done"
    # Control: the refusal is about who decides. A manager decision does complete the item.
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    assert _decide(client, session_id, "owner", photo, "pass").status_code == 200
    assert _item_status(pg_admin, session_id) == "done"


def test_only_a_manager_decision_completes_a_photo_item(f02_stack, pg_admin):
    client, service, identities = f02_stack
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    assert _item_status(pg_admin, session_id) == "uncertain"

    by_staff = _decide(client, session_id, "staff", photo, "pass")
    assert by_staff.status_code == 403, by_staff.text
    assert _item_status(pg_admin, session_id) == "uncertain"

    passed = _decide(client, session_id, "owner", photo, "pass")
    assert passed.status_code == 200, passed.text
    assert _item_status(pg_admin, session_id) == "done"
    judgment = pg_admin.execute(
        "SELECT id,judgment,judged_by FROM manual_check_judgments WHERE manual_check_id=%s",
        (photo.check_id,),
    ).fetchone()
    assert (judgment["judgment"], judgment["judged_by"]) == ("PASS", OWNER)
    item = pg_admin.execute(
        "SELECT vision_judgment_ref FROM operation_session_items WHERE session_id=%s AND item_id=%s",
        (session_id, ITEM),
    ).fetchone()
    assert item["vision_judgment_ref"] == f"manual-judgment:{judgment['id']}"


def test_a_decision_must_name_a_photo_attached_to_this_item(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    attached = _stored_photo(pg_admin)
    loose = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(attached)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    response = _decide(client, session_id, "owner", loose, "pass")
    assert response.status_code in {404, 422}, response.text
    assert _item_status(pg_admin, session_id) == "uncertain"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM manual_check_judgments WHERE manual_check_id=%s",
            (loose.check_id,),
        ).fetchone()["n"]
        == 0
    )
    # Control: deciding the photo that is attached works, so the refusal above is specific.
    assert _decide(client, session_id, "owner", attached, "pass").status_code == 200
    assert _item_status(pg_admin, session_id) == "done"


def test_a_failed_photo_is_rejected_and_a_new_photo_can_follow(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    first = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(first)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    failed = _decide(client, session_id, "owner", first, "fail")
    assert failed.status_code == 200, failed.text
    assert _item_status(pg_admin, session_id) == "rejected"

    second = _stored_photo(pg_admin, captured_at=NOW - timedelta(minutes=1))
    retry = _submit(client, session_id, "staff", **_photo_body(second))
    assert retry.status_code == 200, retry.text
    passed = _decide(client, session_id, "owner", second, "pass")
    assert passed.status_code == 200, passed.text
    assert _item_status(pg_admin, session_id) == "done"


def _complete_directly(app_conn_factory, session_id: str, judgment_ref: str) -> None:
    """Complete the item as the owner with the application role, bypassing the API.

    A superuser has no tenant scope, so the dependency guard would refuse every update and
    the refusals below would prove nothing. The application role under an owner scope is the
    same path the API uses, minus the API's own checks.
    """
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="owner").apply(conn)
        conn.execute(
            "UPDATE operation_session_items SET status='done',vision_judgment_ref=%s,"
            "vision_confidence=1.0,submitted_at=%s WHERE session_id=%s AND item_id=%s",
            (judgment_ref, NOW, session_id, ITEM),
        )


def _judgment(
    pg_admin, photo: Photo, *, by: str = OWNER, verdict: str = "PASS", minute: int = 0
) -> str:
    """Each call is newer than the one before it, so the latest judgment is never a tie."""
    judgment_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO manual_check_judgments(id,tenant_id,store_id,manual_check_id,judgment,"
        "previous_status,judged_by,judged_at,note,idempotency_key) "
        "VALUES (%s,%s,%s,%s,%s,'received',%s,%s,'direct',%s)",
        (
            judgment_id,
            DB_TENANT_A,
            DB_STORE_A,
            photo.check_id,
            verdict,
            by,
            NOW + timedelta(minutes=minute),
            f"k-{judgment_id}",
        ),
    )
    return judgment_id


def test_the_database_refuses_a_photo_item_completed_by_a_judgment_the_server_did_not_issue(
    f02_stack, pg_admin, app_conn_factory
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    attached = _stored_photo(pg_admin)
    loose = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(attached)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200

    # Each judgment is created only when its turn comes, so it is the newest one for its
    # photo while it is tried. The refusal is then about the judgment named here and not about
    # a later judgment that replaced it.
    steps = [
        ("invented reference", lambda: "vision:made-up"),
        ("judgment that does not exist", lambda: f"manual-judgment:{uuid4()}"),
        (
            "judgment of a photo not on this item",
            lambda: f"manual-judgment:{_judgment(pg_admin, loose, minute=1)}",
        ),
        (
            "judgment by staff",
            lambda: f"manual-judgment:{_judgment(pg_admin, attached, by=STAFF, minute=2)}",
        ),
        (
            "judgment that failed the photo",
            lambda: f"manual-judgment:{_judgment(pg_admin, attached, verdict='FAIL', minute=3)}",
        ),
    ]
    for reason, make_ref in steps:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _complete_directly(app_conn_factory, session_id, make_ref())
        assert _item_status(pg_admin, session_id) == "uncertain", reason

    # Control: a newer manager PASS on the attached photo does complete it, so the refusals
    # above are about the judgment and not about the update itself.
    real = _judgment(pg_admin, attached, minute=4)
    _complete_directly(app_conn_factory, session_id, f"manual-judgment:{real}")
    assert _item_status(pg_admin, session_id) == "done"


@pytest.mark.parametrize(
    "fault",
    [
        "not_a_stored_check",
        "unknown_check",
        "other_hash",
        "other_submitter",
        "other_store",
        "other_time",
    ],
)
def test_the_database_refuses_a_photo_row_that_is_not_the_stored_photo(f02_stack, pg_admin, fault):
    session_id = _session(f02_stack)
    stored = _stored_photo(pg_admin, sha="d" * 64)
    ref, sha, observed, by = (
        f"manual-check:{stored.check_id}",
        stored.sha,
        stored.captured_at,
        STAFF,
    )
    if fault == "not_a_stored_check":
        ref = "object:operation-photo-1"
    elif fault == "unknown_check":
        ref = f"manual-check:{uuid4()}"
    elif fault == "other_hash":
        sha = "e" * 64
    elif fault == "other_time":
        observed = stored.captured_at + timedelta(minutes=1)
    elif fault == "other_store":
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
            (other_store := str(uuid4()), DB_TENANT_A),
        )
        elsewhere = _stored_photo(pg_admin, store=other_store, sha="d" * 64)
        ref, observed = f"manual-check:{elsewhere.check_id}", elsewhere.captured_at
    else:
        by = STAFF_2

    def insert(evidence_ref: str, digest: str, seen, submitter: str) -> None:
        pg_admin.execute(
            "INSERT INTO operation_item_evidence(evidence_id,tenant_id,store_id,session_id,"
            "item_id,assignment_generation,evidence_ref,kind,submitted_by,observed_at,"
            "received_at,content_sha256,retention_until,privacy_class) "
            "VALUES (%s,%s,%s,%s,%s,1,%s,'photo',%s,%s,%s,%s,%s,'internal')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                session_id,
                ITEM,
                evidence_ref,
                submitter,
                seen,
                NOW,
                digest,
                NOW + timedelta(days=30),
            ),
        )

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        insert(ref, sha, observed, by)
    count = pg_admin.execute(
        "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (session_id,)
    ).fetchone()["n"]
    assert count == 0
    # Control: the exact stored photo is accepted, so the refusals are specific to the fault.
    insert(f"manual-check:{stored.check_id}", stored.sha, stored.captured_at, STAFF)


def test_a_photo_time_that_differs_from_the_stored_photo_is_refused(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    skewed = _submit(
        client,
        session_id,
        "staff",
        **_photo_body(photo, observedAt=(photo.captured_at + timedelta(minutes=1)).isoformat()),
    )
    assert skewed.status_code == 422, skewed.text
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200


def test_an_acknowledgment_still_has_to_bring_its_own_hash_and_time(f02_stack):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    bare = {
        "evidenceRef": "evidence:ack-bare",
        "kind": "acknowledgment",
        "targetStatus": "uncertain",
    }
    assert _submit(client, session_id, "staff", **bare).status_code == 422
    assert _submit(client, session_id, "staff", **_ack_body("evidence:ack-bare")).status_code == 200


def test_a_decision_is_replayed_by_its_key_and_a_final_photo_is_not_judged_again(
    f02_stack, pg_admin
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200

    stale = _decide(client, session_id, "owner", photo, "pass", expectedVersion=1)
    assert stale.status_code == 409, stale.text
    assert _item_status(pg_admin, session_id) == "uncertain"

    first = _decide(client, session_id, "owner", photo, "pass", idempotencyKey="decision-replay-1")
    assert first.status_code == 200, first.text

    def count() -> int:
        return pg_admin.execute(
            "SELECT count(*) AS n FROM manual_check_judgments WHERE manual_check_id=%s",
            (photo.check_id,),
        ).fetchone()["n"]

    assert count() == 1
    replay = _decide(client, session_id, "owner", photo, "pass", idempotencyKey="decision-replay-1")
    assert replay.status_code == 200, replay.text
    assert count() == 1
    other_verdict = _decide(
        client, session_id, "owner", photo, "fail", idempotencyKey="decision-replay-1"
    )
    assert other_verdict.status_code == 409, other_verdict.text
    judged_again = _decide(
        client, session_id, "owner", photo, "fail", idempotencyKey="decision-new-2"
    )
    assert judged_again.status_code == 409, judged_again.text
    assert count() == 1
    assert _item_status(pg_admin, session_id) == "done"


def test_the_database_refuses_a_pass_that_a_newer_judgment_replaced(
    f02_stack, pg_admin, app_conn_factory
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    passed = _judgment(pg_admin, photo, minute=1)
    _judgment(pg_admin, photo, verdict="FAIL", minute=2)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _complete_directly(app_conn_factory, session_id, f"manual-judgment:{passed}")
    assert _item_status(pg_admin, session_id) == "uncertain"
    # Control: the same PASS is accepted when nothing newer replaced it.
    newest = _judgment(pg_admin, photo, minute=3)
    _complete_directly(app_conn_factory, session_id, f"manual-judgment:{newest}")
    assert _item_status(pg_admin, session_id) == "done"


def test_a_photo_stamped_after_the_server_clock_is_not_evidence(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    future = _stored_photo(pg_admin, captured_at=NOW + timedelta(hours=1))
    assert _submit(client, session_id, "staff", **_photo_body(future)).status_code == 422
    honest = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(honest)).status_code == 200


def test_the_database_refuses_a_pass_by_someone_who_is_no_longer_an_active_manager(
    f02_stack, pg_admin, app_conn_factory
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'f02-owner-former',%s,'owner','suspended')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    former = _judgment(pg_admin, photo, by="f02-owner-former", minute=1)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _complete_directly(app_conn_factory, session_id, f"manual-judgment:{former}")
    assert _item_status(pg_admin, session_id) == "uncertain"
    current = _judgment(pg_admin, photo, minute=2)
    _complete_directly(app_conn_factory, session_id, f"manual-judgment:{current}")
    assert _item_status(pg_admin, session_id) == "done"


def test_the_database_counts_only_the_photo_of_the_current_assignment(
    f02_stack, pg_admin, app_conn_factory
):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    old = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(old)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    handed_over = client.post(
        f"/v1/operations/sessions/{session_id}/reassign",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": _version(client, session_id),
            "itemId": ITEM,
            "assigneeId": STAFF_2,
            "reasonRef": "reason:handover-1",
        },
    )
    assert handed_over.status_code == 200, handed_over.text

    fresh = _stored_photo(pg_admin, submitted_by=STAFF_2, sha="f" * 64)
    assert _submit(client, session_id, "staff-2", **_photo_body(fresh)).status_code == 200
    assert _submit(client, session_id, "staff-2", **_ack_body("evidence:ack-2")).status_code == 200

    stale = _judgment(pg_admin, old, minute=1)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _complete_directly(app_conn_factory, session_id, f"manual-judgment:{stale}")
    assert _item_status(pg_admin, session_id) == "uncertain"
    current = _judgment(pg_admin, fresh, minute=2)
    _complete_directly(app_conn_factory, session_id, f"manual-judgment:{current}")
    assert _item_status(pg_admin, session_id) == "done"


def _judgment_count(pg_admin, photo: Photo) -> int:
    return pg_admin.execute(
        "SELECT count(*) AS n FROM manual_check_judgments WHERE manual_check_id=%s",
        (photo.check_id,),
    ).fetchone()["n"]


def test_a_photo_the_manager_already_passed_on_the_board_completes_the_item(f02_stack, pg_admin):
    """The standalone photo board writes the same judgment row. A PASS made there must not
    leave the session item stuck behind an 'already judged' refusal."""
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    board = _judgment(pg_admin, photo, minute=1)

    bound = _decide(client, session_id, "owner", photo, "pass", idempotencyKey="decision-bound-1")
    assert bound.status_code == 200, bound.text
    assert _item_status(pg_admin, session_id) == "done"
    ref = pg_admin.execute(
        "SELECT vision_judgment_ref FROM operation_session_items WHERE session_id=%s AND item_id=%s",
        (session_id, ITEM),
    ).fetchone()["vision_judgment_ref"]
    assert ref == f"manual-judgment:{board}"
    assert _judgment_count(pg_admin, photo) == 1, "the existing judgment is bound, not duplicated"

    version = _version(client, session_id)
    again = _decide(client, session_id, "owner", photo, "pass", idempotencyKey="decision-bound-2")
    assert again.status_code == 200, again.text
    assert _version(client, session_id) == version, (
        "binding an already-bound judgment changes nothing"
    )
    assert _judgment_count(pg_admin, photo) == 1


def test_a_photo_the_board_failed_cannot_be_passed_by_the_session(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    _judgment(pg_admin, photo, verdict="FAIL", minute=1)

    passed = _decide(client, session_id, "owner", photo, "pass")
    assert passed.status_code == 409, passed.text
    assert _item_status(pg_admin, session_id) == "uncertain"
    failed = _decide(client, session_id, "owner", photo, "fail")
    assert failed.status_code == 200, failed.text
    assert _item_status(pg_admin, session_id) == "rejected"
    assert _judgment_count(pg_admin, photo) == 1


def test_a_board_pass_by_someone_who_is_no_longer_a_manager_is_not_bound(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'f02-owner-former',%s,'owner','suspended')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    _judgment(pg_admin, photo, by="f02-owner-former", minute=1)

    refused = _decide(client, session_id, "owner", photo, "pass")
    assert refused.status_code == 409, refused.text
    assert _item_status(pg_admin, session_id) == "uncertain"
    assert _judgment_count(pg_admin, photo) == 1


def test_the_newest_board_judgment_is_the_one_a_decision_binds_to(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    _judgment(pg_admin, photo, minute=1)
    _judgment(pg_admin, photo, verdict="FAIL", minute=2)

    passed = _decide(client, session_id, "owner", photo, "pass")
    assert passed.status_code == 409, passed.text
    failed = _decide(client, session_id, "owner", photo, "fail")
    assert failed.status_code == 200, failed.text
    assert _item_status(pg_admin, session_id) == "rejected"
    assert _judgment_count(pg_admin, photo) == 2, "binding adds no judgment row"


def test_a_board_pass_made_by_staff_is_not_a_manager_judgment(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    _judgment(pg_admin, photo, by=STAFF, minute=1)

    refused = _decide(client, session_id, "owner", photo, "pass")
    assert refused.status_code == 409, refused.text
    assert _item_status(pg_admin, session_id) == "uncertain"
    assert _judgment_count(pg_admin, photo) == 1


def test_a_newer_board_pass_moves_a_done_item_to_the_judgment_that_is_current(f02_stack, pg_admin):
    client = f02_stack[0]
    session_id = _session(f02_stack)
    photo = _stored_photo(pg_admin)
    assert _submit(client, session_id, "staff", **_photo_body(photo)).status_code == 200
    assert _submit(client, session_id, "staff", **_ack_body()).status_code == 200
    first = _decide(client, session_id, "owner", photo, "pass")
    assert first.status_code == 200, first.text
    newer = _judgment(pg_admin, photo, minute=9)

    again = _decide(client, session_id, "owner", photo, "pass")
    assert again.status_code == 200, again.text
    ref = pg_admin.execute(
        "SELECT vision_judgment_ref FROM operation_session_items WHERE session_id=%s AND item_id=%s",
        (session_id, ITEM),
    ).fetchone()["vision_judgment_ref"]
    assert ref == f"manual-judgment:{newer}", (
        "the item follows the judgment that replaced the old one"
    )
    assert _judgment_count(pg_admin, photo) == 2
