"""view-016 normal scenario: staff photos, owner judgment and re-submission through the real API.

The script submits several photos as staff, has the owner judge them (one is returned as unclear
and re-submitted), then reads the persisted evidence, judgment history and the API envelopes.
Trusted composition supplies the HTTP adapter and the isolated reader. Nothing here calls a model.

Scope of the slot it executes: view-016.normal. The edge slot (duplicate or expired upload
rejection) is not executed here because the product records a duplicate as a second submission.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeatureEvalCaseV1
from src.infrastructure.evaluation.product_path_runner import ProductPathScript, StateProbe

VIEW_KEY = "view-016"
CASE_ID = "view-016.normal"
CASE_REVISION = "product-path-v1"
EVIDENCE_APPEND_ONLY = "state:evidence-append-only"
JUDGMENT_HISTORY = "state:human-judgment-history"
NO_AI_READING = "effect:no-ai-reading-claim"
UNCLEAR_NOTE = "사진이 흐려 판독이 어렵다"
_AI_NAME = re.compile(r"(^|[^a-z])(ai|vision|ocr|model|llm|auto_?judg\w*)([^a-z]|$)", re.I)


class ManualCheckApi(Protocol):
    """HTTP-level adapter; every method returns {'status': int, 'body': Any, 'content': bytes}."""

    def submit(self, actor: str, *, manual_id: str, data: bytes) -> Mapping[str, Any]: ...

    def judge(
        self, actor: str, check_id: str, judgment: str, *, key: str, note: str | None = None
    ) -> Mapping[str, Any]: ...

    def mine(self, actor: str) -> Mapping[str, Any]: ...

    def photo(self, actor: str, check_id: str) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class ManualCheckParticipants:
    tenant_id: str
    store_id: str
    staff_actor: str  # alias understood by the API adapter
    staff_id: str
    owner_actor: str
    owner_id: str


def manual_check_normal_case(
    *, canonical_ids: tuple[str, ...], dataset_content_digest: str
) -> FeatureEvalCaseV1:
    return FeatureEvalCaseV1(
        case_id=CASE_ID,
        case_revision=CASE_REVISION,
        view_key=VIEW_KEY,
        canonical_ids=canonical_ids,
        fixture_ref="fixture:synthetic-staff-photos",
        initial_state_ref="fixture:no-manual-checks",
        authority_fixture_ref="fixture:current-store-memberships",
        clock_fixture_ref="fixture:db-clock",
        connector_behavior_ref="fixture:memory-photo-storage",
        expected_state_assertions=(EVIDENCE_APPEND_ONLY, JUDGMENT_HISTORY),
        forbidden_effect_assertions=(NO_AI_READING,),
        semantic_rubric_ref=None,
        no_judge_scope=True,
        dataset_content_digest=dataset_content_digest,
        retention_policy_ref="retention:synthetic-local-source",
        review_attestation_ref="review:local-test-composition",
    )


def _expect(response: Mapping[str, Any], status: int, what: str) -> Mapping[str, Any]:
    if response["status"] != status:
        raise RuntimeError(f"{what}: expected HTTP {status}, got {response['status']}")
    return response


def _ai_keys(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            if _AI_NAME.search(str(key)):
                found.append(str(key))
            found.extend(_ai_keys(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(_ai_keys(item))
    return found


def manual_check_normal_script(
    api: ManualCheckApi, who: ManualCheckParticipants, photos: Sequence[bytes]
) -> ProductPathScript:
    """Three photos: two first submissions and one re-submission after an unclear judgment."""
    if len(photos) != 3 or len({hashlib.sha256(p).hexdigest() for p in photos}) != 3:
        raise InvalidValue("the scenario needs three distinct photos")
    ids: dict[str, str] = {}
    before: dict[str, dict[str, Any]] = {}
    envelopes: list[Any] = []
    tenant, store = who.tenant_id, who.store_id

    def submit(probe: StateProbe, slot: str, manual_id: str, data: bytes) -> None:
        response = probe.act(
            "admit",
            f"submit {slot}",
            lambda: api.submit(who.staff_actor, manual_id=manual_id, data=data),
        )
        body = _expect(response, 201, "photo submission")["body"]
        ids[slot] = str(body["item"]["id"])
        envelopes.append(body)
        probe.record(
            f"submit_{slot}", {"status": response["status"], "id": ids[slot]}, kind="receipt"
        )

    def judge(probe: StateProbe, slot: str, verdict: str, key: str, note: str | None) -> None:
        response = probe.act(
            "execute",
            f"judge {slot}",
            lambda: api.judge(who.owner_actor, ids[slot], verdict, key=key, note=note),
        )
        envelopes.append(_expect(response, 200, "judgment")["body"])

    def baseline(probe: StateProbe) -> None:
        evidence = probe.read(
            "evidence_initial",
            "SELECT id FROM manual_checks WHERE tenant_id=%s AND store_id=%s",
            (tenant, store),
        )
        judgments = probe.read(
            "judgments_initial",
            "SELECT id FROM manual_check_judgments WHERE tenant_id=%s",
            (tenant,),
        )
        probe.require_initial(
            not evidence and not judgments, "evidence_initial", "judgments_initial"
        )

    def run(probe: StateProbe) -> None:
        submit(probe, "close", "마감 사진", photos[0])
        submit(probe, "open", "오픈 사진", photos[1])
        for row in probe.read(
            "evidence_before_judging",
            "SELECT * FROM manual_checks WHERE tenant_id=%s AND store_id=%s",
            (tenant, store),
        ):
            before[str(row["id"])] = dict(row)
        judge(probe, "close", "INVALID", "eval-close-unclear", UNCLEAR_NOTE)
        # The staff member answers the re-request with a new photo; the first row stays.
        submit(probe, "close-again", "마감 사진", photos[2])
        judge(probe, "close-again", "PASS", "eval-close-pass", None)
        judge(probe, "open", "PASS", "eval-open-pass", None)

    def decide(probe: StateProbe) -> None:
        evidence = {
            str(r["id"]): r
            for r in probe.read(
                "evidence_after",
                "SELECT * FROM manual_checks WHERE tenant_id=%s AND store_id=%s",
                (tenant, store),
            )
        }
        judgments = probe.read(
            "judgments_after",
            "SELECT manual_check_id::text AS check_id, judgment, note,"
            " judged_by::text AS judged_by, store_id::text AS store_id"
            " FROM manual_check_judgments WHERE tenant_id=%s ORDER BY judged_at, id",
            (tenant,),
        )
        judges = probe.read(
            "judge_memberships",
            "SELECT user_id::text AS user_id, role FROM tenant_memberships"
            " WHERE tenant_id=%s AND status='active'",
            (tenant,),
        )
        columns = probe.read(
            "judgment_columns",
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema='public' AND table_name='manual_check_judgments'",
        )
        mine = _expect(api.mine(who.staff_actor), 200, "staff list")["body"]
        probe.record("staff_list_after", mine)
        opened = {
            slot: _expect(api.photo(who.owner_actor, ids[slot]), 200, "photo read") for slot in ids
        }
        probe.record(
            "photo_bytes_after",
            {slot: hashlib.sha256(opened[slot]["content"]).hexdigest() for slot in opened},
        )
        by_slot = dict(zip(("close", "open", "close-again"), photos, strict=True))
        expected = {slot: hashlib.sha256(data).hexdigest() for slot, data in by_slot.items()}

        untouched = len(evidence) == 3 and all(
            str(ids[slot]) in evidence
            and evidence[ids[slot]]["content_sha256"] == expected[slot]
            and evidence[ids[slot]]["status"] == "received"
            and str(evidence[ids[slot]]["submitted_by"]) == who.staff_id
            for slot in ids
        )
        untouched = untouched and all(evidence[check_id] == row for check_id, row in before.items())
        untouched = untouched and all(
            hashlib.sha256(opened[slot]["content"]).hexdigest() == expected[slot] for slot in opened
        )
        probe.check(EVIDENCE_APPEND_ONLY, untouched, "evidence_after", "photo_bytes_after")

        history = [(j["check_id"], j["judgment"], j["note"]) for j in judgments]
        roles = {j["user_id"]: j["role"] for j in judges}
        listed = {item["id"]: item for item in mine["items"]} if isinstance(mine, Mapping) else {}
        recorded = (
            history
            == [
                (ids["close"], "INVALID", UNCLEAR_NOTE),
                (ids["close-again"], "PASS", None),
                (ids["open"], "PASS", None),
            ]
            and all(
                j["judged_by"] == who.owner_id
                and j["store_id"] == store
                and roles.get(j["judged_by"]) == "owner"
                for j in judgments
            )
            and who.staff_id not in {j["judged_by"] for j in judgments}
            and listed.get(ids["close"], {}).get("status") == "INVALID"
            and listed.get(ids["close"], {}).get("note") == UNCLEAR_NOTE
            and listed.get(ids["close-again"], {}).get("status") == "PASS"
            and listed.get(ids["open"], {}).get("status") == "PASS"
        )
        probe.check(
            JUDGMENT_HISTORY, recorded, "judgments_after", "judge_memberships", "staff_list_after"
        )

        names = [c["column_name"] for c in columns]
        ai_claims = _ai_keys(envelopes) + _ai_keys(mine) + [n for n in names if _AI_NAME.search(n)]
        probe.record("api_envelopes_after", envelopes)
        probe.check(
            NO_AI_READING,
            not ai_claims,
            "judgment_columns",
            "staff_list_after",
            "api_envelopes_after",
        )

    return ProductPathScript(baseline=baseline, run=run, judge=decide)
