"""QA 전수 스모크가 필요한 **동적 라우트용 실 ID** 를 심는다.

## 왜 필요한가

`/cases/[caseId]` 에 아무 UUID 나 넣으면 "없는 케이스" 화면이 **렌더에 성공한다.**
스모크는 통과하고 커버리지는 0 이다. 동적 화면 10장이 전부 그 상태가 될 수 있으므로,
실재하는 ID 를 주입하고 화면이 **콘텐츠를 그렸는지** 를 404·게이트와 구별해 단언해야 한다.

## API 우선, SQL 은 최소

가능한 것은 전부 제품 API 로 만든다 — 실 검증을 통과한 행이라야 화면이 기대하는 모양이다.
SQL 은 **생성 엔드포인트가 아예 없는 둘**에만 쓴다:

- `grants_catalog` — 지원사업 기회는 외부 인입으로 들어온다(`GET` 만 존재)
- `order_proposal_versions` — 발주 제안은 에이전트가 만든다(propose-only)

⚠️ SQL 로 심은 행은 **제품이 만드는 행과 같다는 보장이 없다.** 그 두 화면의 스모크 결과는
   그만큼 약한 진술이다 — 리포트에 그렇게 적는다.

🔒 `storeos_qa` 외의 DB 는 거부한다.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.seed._qa_guard import guard_qa_dsn  # noqa: E402
from scripts.seed._qa_operation_screens import seed_operation_screens  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa"
API = "http://127.0.0.1:8300"
TOKEN = "e2e-mock-access-token"
# `scripts/dev/run_local_dev_api.py::DEV_INVITEE_TOKEN` 과 같은 값이어야 한다 — 다르면
# 초대 수락이 401 로 거절된다(오타로 한 번 그랬다).
INVITEE_TOKEN = "e2e-mock-invitee-token"
DEV_ACTOR = "00000000-0000-4000-8000-0000000000a1"
# `scripts/dev/run_local_dev_api.py::DEV_INVITEE_ACTOR_ID` 와 같은 값이어야 한다.
INVITEE_ACTOR = "00000000-0000-4000-8000-0000000000b1"

TENANT_A = "11111111-1111-1111-1111-111111111111"
STORE_A = "22222222-2222-4222-8222-222222222222"

OUT = _REPO_ROOT / "e2e" / "qa" / ".seed" / "screen-ids.json"

# 목적 동의 레코드 ID. `consent_ref` 는 `consent:<uuid>` 정규형이어야 한다(`_consent_id`).
_CONSENT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, "qa/grant-consent"))

_NOW = datetime.now(UTC)


def _iso(delta_hours: int = 0) -> str:
    return (_NOW + timedelta(hours=delta_hours)).isoformat().replace("+00:00", "Z")


def call(
    method: str, path: str, body: dict | None = None, *, bearer: str = TOKEN
) -> tuple[int, dict | str]:
    req = urllib.request.Request(
        f"{API}{path}",
        # GET 에 본문을 붙이지 않는다 — 붙여도 대개 통과하지만, 통과 여부가 서버 구현에
        # 달린 것을 시드의 전제로 삼을 이유가 없다.
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"content-type": "application/json", "authorization": f"Bearer {bearer}"},
    )
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def _dig(payload: dict, *keys: str) -> str | None:
    """응답 모양이 라우트마다 다르다(`item` 래핑 여부). 여러 자리를 훑는다."""
    for scope in (payload, payload.get("item") or {}, payload.get("data") or {}):
        if not isinstance(scope, dict):
            continue
        for key in keys:
            value = scope.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def _dig_int(payload: dict, *keys: str) -> int | None:
    """`_dig` 는 문자열만 돌려준다 — 정수 필드(`version`)를 그것으로 찾으면 **못 찾는다.**

    ⚠️ 이 함정에 한 번 빠졌다: 템플릿 생성은 **201 로 성공**했는데 추출기가 `int` 를
       버려서 스크립트가 *"운영 템플릿 실패 201"* 을 찍었다. 상태코드가 성공인데 실패라고
       적힌 줄은 원인을 서버 쪽으로 돌린다. 실패 메시지는 **누가 실패했는지**를 말해야 한다.
    """
    for scope in (payload, payload.get("item") or {}, payload.get("data") or {}):
        if not isinstance(scope, dict):
            continue
        for key in keys:
            value = scope.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                return value
            if isinstance(value, str) and value.isdigit():
                return int(value)
    return None


def seed_via_api() -> dict[str, str]:
    ids: dict[str, str] = {}
    run = uuid.uuid4().hex[:10]

    # 1) 고객 케이스 — /cases/[caseId] · /store/inquiries/[caseId]
    status, body = call(
        "POST",
        "/v1/customer-cases",
        {
            "storeId": STORE_A,
            "caseType": "inquiry",
            "sourceRef": f"qa-{run}",
            "channelRef": f"qa-{run}",
            "redactedBodyRef": f"redacted:qa-{run}",
            "occurredAt": _iso(-2),
            "slaDueAt": _iso(24),
            "severity": "normal",
            "sensitivity": "normal",
        },
    )
    case_id = _dig(body, "caseId", "case_id", "id") if isinstance(body, dict) else None
    if case_id:
        ids["customerCaseId"] = case_id
    else:
        print(f"  ! 고객 케이스 실패 {status}: {str(body)[:180]}")

    # 2) 사고 — /store/incidents/[incidentId]
    status, body = call(
        "POST",
        "/v1/incidents",
        {
            "storeId": STORE_A,
            "incidentType": "facility_issue_reported",
            # sourceRef 는 `prefix:ref` 형태를 요구한다(패턴 확인)
            "sourceRef": f"qa:{run}",
            "redactedSummaryRef": f"redacted:qa-incident-{run}",
            "startedAt": _iso(-1),
            "nextCheckAt": _iso(3),
            "majorOperationalImpact": False,
        },
    )
    incident_id = _dig(body, "incidentId", "incident_id", "id") if isinstance(body, dict) else None
    if incident_id:
        ids["incidentId"] = incident_id
    else:
        print(f"  ! 사고 실패 {status}: {str(body)[:180]}")

    # 3) 초대 — /invite/[token]
    #
    # ⚠️ **두 장 만든다.** 하나는 이 화면(수락 전 미리보기)용으로 **펜딩 상태로 남긴다.**
    #    다른 하나는 아래 `seed_staff_membership` 이 즉시 수락해 직원 멤버십을 만드는 데
    #    쓰고 버린다 — 같은 토큰을 두 용도로 쓰면 수락 직후 이 화면이 "이미 수락됨" 거절
    #    상태로 바뀐다(실제로 한 번 그랬다: 미리보기가 깨졌다고 오독할 뻔했다).
    status, body = call(
        "POST", "/v1/invitations", {"storeId": STORE_A, "role": "staff", "ttlDays": 7}
    )
    token = (
        _dig(body, "token", "inviteToken", "invitation_token") if isinstance(body, dict) else None
    )
    if token:
        ids["invitationToken"] = token
    else:
        print(f"  ! 초대 실패 {status}: {str(body)[:180]}")

    status, body = call(
        "POST", "/v1/invitations", {"storeId": STORE_A, "role": "staff", "ttlDays": 7}
    )
    acceptance_token = (
        _dig(body, "token", "inviteToken", "invitation_token") if isinstance(body, dict) else None
    )
    if acceptance_token:
        ids.update(seed_staff_membership(acceptance_token))
    else:
        print(f"  ! 직원 멤버십용 초대 실패 {status}: {str(body)[:180]}")

    # 4) 본사 작성/수신 화면과 직원 점검 상세. 수락한 직원에게 실제로 배정하고
    #    같은 직원 토큰으로 본문을 되읽은 뒤에만 동적 화면 ID 를 남긴다.
    #    API 시딩은 읽기 전용 화면 QA 의 준비이며 UI 작성/수행 완료 증거가 아니다.
    if "staffActorId" in ids:
        ids.update(
            seed_operation_screens(
                call,
                store_id=STORE_A,
                staff_actor_id=ids["staffActorId"],
                staff_token=INVITEE_TOKEN,
                now=_NOW,
            )
        )

    return ids


def seed_staff_membership(invitation_token: str) -> dict[str, str]:
    """직원(F그룹) 화면 `/work/*` 7장을 **역할이 맞는 세션**으로 열려면 실 직원 멤버십이
    있어야 한다. 없으면 그 7장은 점주 세션으로만 열리고, 백엔드가 정확히 403 을 돌려주는
    것까지만 검증된다 — "거절이 정답이다"까지고, 직원이 보는 화면은 한 번도 열린 적이 없다.

    수락자는 `scripts/dev/run_local_dev_api.py` 가 아는 고정 초대자 토큰
    (`DEV_INVITEE_TOKEN`)으로 인가한다 — 로컬 dev resolver 가 그 토큰만 받는다.

    🥇 **재초대는 오류가 아니다.** `accept()` 는 같은 (테넌트, 배우) 조합을 다시 받으면
       매장·역할만 갱신하고 성공을 돌려준다(`_ensure_user`) — 그래서 이 스크립트를 몇 번
       다시 돌려도 안전하다. 실측: 연속 2회 `200` + 같은 `role: staff`.
    """
    status, body = call(
        "POST",
        f"/v1/invitations/accept?token={invitation_token}",
        {
            "name": "QA 직원",
            "selfConsentRef": "qa-staff-self-consent",
            "birthDate": "1995-05-05",
            "hireDate": _NOW.date().isoformat(),
        },
        bearer=INVITEE_TOKEN,
    )
    role = _dig(body, "role") if isinstance(body, dict) else None
    if role != "staff":
        print(f"  ! 초대 수락 실패 {status}: {str(body)[:200]}")
        return {}
    return {"staffActorId": INVITEE_ACTOR}


def seed_via_sql(dsn: str) -> dict[str, str]:
    """생성 엔드포인트가 없는 둘만 직접 심는다."""
    # 🔒 아래 리터럴은 짐작이 아니라 **체크 제약에서 읽은 값**이다(`pg_get_constraintdef`).
    #    `actual_order_contract='A2'` · `data_source_mode IN (USER_INPUT,CSV,MIXED)` ·
    #    `delivery_evidence_level='LOCAL_INTEGRATED'` · `effect_capability='PROPOSAL_ONLY'` ·
    #    `payload_hash ~ '^[0-9a-f]{64}$'`. 짐작한 첫 판은 전부 CheckViolation 이었다.
    ids: dict[str, str] = {}
    opportunity_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "qa/grant-opportunity"))
    proposal_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "qa/order-proposal"))

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            """
            INSERT INTO grants_catalog
              (id, tenant_id, source, biz_type, region, deadline, external_id, title,
               source_url, source_type, trust_level, injection_policy, confidence, ttl_days,
               extracted_at, apply_start, apply_end)
            VALUES (%s, %s, 'qa-seed', 'cafe', '서울', %s, %s, 'QA 지원사업 기회',
                    'https://example.invalid/qa', 'manual', 'verified', 'ignore', 0.9, 30,
                    %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title
            """,
            (
                opportunity_id,
                TENANT_A,
                _NOW + timedelta(days=30),
                f"qa-{opportunity_id[:8]}",
                _NOW,
                _NOW.date().isoformat(),
                (_NOW + timedelta(days=30)).date().isoformat(),
            ),
        )
        ids["grantOpportunityId"] = opportunity_id

        # 🔒 **준비실(dossier)은 전제가 6겹이다.** 하나라도 없으면 생성이 거부된다:
        #    소스 신선도(ttl_days·extracted_at) · confidence ≥ 0.6 · 마감 미도래 ·
        #    적격 판정 `pass` · 목적 동의 · 소스 버전 일치.
        #    아래 둘이 그중 "적격"과 "동의" 를 만든다.
        #
        # ⚠️ `explain_eligibility` 는 프로필 결측을 **fail 이 아니라 unknown** 으로 둔다.
        #    그리고 dossier 는 `pass` 만 허용하므로, 프로필이 빈 매장은 *거절이 아니라
        #    판정 불가*로 막힌다 — 화면상 "정보 부족" 이고 원인이 안 보인다.
        conn.execute(
            "UPDATE stores SET biz_type=COALESCE(biz_type,'cafe'), "
            "region=COALESCE(region,'서울') WHERE tenant_id=%s AND id=%s",
            (TENANT_A, STORE_A),
        )

        conn.execute(
            """
            INSERT INTO consent_records
              (id, tenant_id, subject_id, purpose, channel, status, version, recorded_at)
            VALUES (%s, %s, %s, 'grant_application_preparation', 'product', 'granted', 'v1', %s)
            ON CONFLICT (id) DO UPDATE SET status = 'granted'
            """,
            (_CONSENT_ID, TENANT_A, DEV_ACTOR, _NOW),
        )

        # ⚠️ **부모가 먼저다.** `order_proposal_versions` 의 복합 FK 는
        #    `(tenant_id, proposal_id, store_id)` → `orders(tenant_id, id, store_id)` 다.
        #    즉 `orders.id` 가 곧 `proposal_id` 여야 한다 — 이름이 달라서 안 보인다.
        #    이 행 없이 넣으면 FK 위반이 나고, 그것을 "제안 테이블 모양이 틀렸다" 로
        #    오독하기 쉽다(실제로 한 번 그랬다).
        conn.execute(
            """
            INSERT INTO orders
              (id, tenant_id, store_id, item, qty, recommended_at, status, amount_krw,
               idempotency_key, proposal)
            VALUES (%s, %s, %s, 'qa-item', 3, %s, 'proposed', 120000, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                proposal_id,
                TENANT_A,
                STORE_A,
                _NOW,
                f"order-idem-{proposal_id[:12]}",
                json.dumps({"source": "qa-seed", "lines": [{"sku": "qa-item", "qty": 3}]}),
            ),
        )

        conn.execute(
            """
            INSERT INTO order_proposal_versions
              (id, tenant_id, store_id, proposal_id, version, supplier_id, item_lines,
               expected_cost_krw, policy_versions, inventory_watermark, demand_watermark,
               warnings, delivery_evidence_level, data_source_mode, effect_capability,
               actual_order_contract, payload_hash, idempotency_key, created_by, created_at)
            VALUES (%s, %s, %s, %s, 1, 'qa-supplier', %s,
                    120000, %s, 'inv:qa', 'dem:qa',
                    %s, 'LOCAL_INTEGRATED', 'USER_INPUT', 'PROPOSAL_ONLY',
                    'A2', %s, %s, 'qa-seed', %s)
            ON CONFLICT (tenant_id, store_id, proposal_id, version) DO NOTHING
            """,
            (
                # ⚠️ `ON CONFLICT (id)` 로는 재실행이 막힌다 — 행 id 가 uuid4 면 매번 새 값이라
                #    충돌 대상이 되지 않고, 정작 유니크한 것은 **자연키**
                #    `(tenant_id, store_id, proposal_id, version)` 다. 첫 판이 그래서 두 번째
                #    실행에서 UniqueViolation 으로 죽었다. id 도 결정적으로 만든다.
                str(uuid.uuid5(uuid.NAMESPACE_URL, "qa/order-proposal-version-1")),
                TENANT_A,
                STORE_A,
                proposal_id,
                json.dumps([{"sku": "qa-item", "qty": 3, "unit_cost_krw": 40000}]),
                json.dumps({"ordering": "v1"}),
                [],
                hashlib.sha256(proposal_id.encode()).hexdigest(),  # 제약: ^[0-9a-f]{64}$
                f"idem-{proposal_id[:12]}",
                _NOW,
            ),
        )
        ids["orderProposalId"] = proposal_id

    return ids


def _existing_dossier(dsn: str, opportunity_id: str) -> str | None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(
            "SELECT case_id::text FROM grant_dossier_cases "
            "WHERE tenant_id=%s AND store_id=%s AND opportunity_id=%s "
            "ORDER BY case_id LIMIT 1",
            (TENANT_A, STORE_A, opportunity_id),
        ).fetchone()
    return None if row is None else str(row[0])


def _prepare_qa_grant_access() -> None:
    """F06 reads require a committed store and an active local mock subscription.

    Use the existing product transitions; never set entitlement columns by SQL.
    A non-mock billing vendor is refused before any preparation write.
    """

    def request(method: str, path: str, body: dict | None = None) -> dict:
        status, payload = call(method, path, body)
        if status != 200 or not isinstance(payload, dict):
            raise RuntimeError(f"QA grant preparation: {method} {path} returned {status}")
        return payload

    entitlement_path = f"/v1/me/entitlements?storeId={STORE_A}"

    def f06_state() -> str:
        entitlement = request("GET", entitlement_path)
        states = [
            item.get("state")
            for item in entitlement.get("items", [])
            if item.get("feature") == "F06"
        ]
        if entitlement.get("storeId") != STORE_A or len(states) != 1:
            raise RuntimeError("QA grant preparation: invalid F06 store entitlement")
        return str(states[0])

    current = f06_state()
    if current == "UNLOCKED":
        return
    if current not in {"LOCKED_PENDING", "LOCKED_PAYMENT"}:
        raise RuntimeError("QA grant preparation: F06 is not available to this role")

    billing = request("GET", "/v1/billing/subscriptions/current")
    if billing.get("paymentVendor") != "mock":
        raise RuntimeError("QA grant preparation requires the local mock payment vendor")
    if billing.get("operationState") not in {"IDLE", "SUCCEEDED", "FAILED"}:
        raise RuntimeError("QA grant preparation: billing operation needs reconciliation")

    stores = request("GET", "/v1/onboarding/stores")
    matches = [store for store in stores.get("items", []) if store.get("id") == STORE_A]
    if len(matches) != 1 or matches[0].get("onboardingState") not in {
        "STORE_DRAFT",
        "STORE_ACTIVE",
    }:
        raise RuntimeError("QA grant preparation: expected QA store is missing or not preparable")
    store = matches[0]
    store_path = f"/v1/onboarding/stores/{STORE_A}"
    if store["onboardingState"] != "STORE_ACTIVE" and store.get("mapState") != "MATCH_CONFIRMED":
        if store.get("mapState") not in {"MATCH_PENDING", "MATCH_SUGGESTED"}:
            raise RuntimeError("QA grant preparation: store location requires review")
        found = request(
            "POST",
            f"{store_path}/map-search",
            {
                "query": store.get("address") or store["name"],
            },
        )
        candidates = found.get("candidates", [])
        if found.get("id") != STORE_A or not candidates:
            raise RuntimeError("QA grant preparation: no location candidate for the QA store")
        place_ref = candidates[0].get("placeRef")
        if not isinstance(place_ref, str) or not place_ref.startswith("mock-place-"):
            raise RuntimeError("QA grant preparation requires a returned mock location candidate")
        confirmed = request("POST", f"{store_path}/map-confirm", {"placeRef": place_ref})
        if confirmed.get("id") != STORE_A or confirmed.get("mapState") != "MATCH_CONFIRMED":
            raise RuntimeError("QA grant preparation: store location was not confirmed")

    if billing.get("state") != "PAYMENT_ACTIVE":
        paid = request(
            "POST",
            "/v1/billing/subscriptions",
            {
                "paymentMethodToken": f"tok_qa_grants_{_CONSENT_ID}",
                "planRef": "qa-screen-local-only",
            },
        )
        if paid.get("state") != "PAYMENT_ACTIVE":
            raise RuntimeError("QA grant preparation: mock subscription is not active")
    if store["onboardingState"] != "STORE_ACTIVE":
        committed = request("POST", f"{store_path}/commit")
        if committed.get("id") != STORE_A or committed.get("onboardingState") != "STORE_ACTIVE":
            raise RuntimeError("QA grant preparation: store was not committed")
    if f06_state() != "UNLOCKED":
        raise RuntimeError("QA grant preparation: F06 is still locked after preparation")


def seed_dossier(opportunity_id: str, dsn: str) -> dict[str, str]:
    """기회가 있어야 만들 수 있으므로 SQL 뒤에 온다 — 이건 제품 API 로 만든다.

    🥇 `expected_source_version` 은 **제품에게 물어서** 채운다. 같은 해시를 여기서
       다시 계산하면(13개 컬럼 · 정렬 · 직렬화 규칙) 그 계산이 계약의 두 번째 사본이 되고,
       계약이 바뀔 때 시드만 조용히 어긋난다. `GET` 이 그 값을 이미 내준다.

    ⚠️ 기회 상세 GET 은 `storeId`, 준비실 POST 본문은 `store_id` 를 쓴다.

    🔒 매장 인자는 **필수**다(2026-08-27). 상세가 매장 자격까지 판정하도록 바뀌었고,
       안 넘기면 422 다 — 그 422 는 여기서 *"기회 조회 실패"* 로만 보인다.
    """
    _prepare_qa_grant_access()
    status, body = call("GET", f"/v1/grants/opportunities/{opportunity_id}?storeId={STORE_A}")
    version = _dig(body, "source_version") if isinstance(body, dict) else None
    if not version:
        print(f"  ! 기회 조회 실패 {status}: {str(body)[:200]}")
        return {}

    status, body = call(
        "POST",
        f"/v1/grants/{opportunity_id}/dossiers",
        {
            "store_id": STORE_A,
            "expected_source_version": version,
            "goal_ref": "goal:qa/grant-dossier",
            "consent_ref": f"consent:{_CONSENT_ID}",
            "retention_until": _iso(24 * 90),
            "idempotency_key": f"qa-dossier-{_CONSENT_ID[:12]}",
        },
    )
    dossier = _dig(body, "caseId", "case_id", "dossierId", "id") if isinstance(body, dict) else None
    if dossier:
        return {"grantDossierCaseId": dossier}

    # 🔴 **두 번째 실행이 진짜 첫 실행이다.** 같은 (매장, 공고)에 준비실이 이미 있으면
    #    409 다 — 즉 이 스크립트는 *한 번만* 성공하고 재실행에서 키를 잃는다. 그러면
    #    manifest 가 실행마다 달라지고, 초록/빨강이 코드가 아니라 **실행 순서**에 대한
    #    진술이 된다. 만들 수 없으면 **되읽는다**.
    if status == 409:
        existing = _existing_dossier(dsn, opportunity_id)
        if existing:
            print(f"    (이미 있음 — 되읽었다: {existing})")
            return {"grantDossierCaseId": existing}
    print(f"  ! dossier 실패 {status}: {str(body)[:300]}")
    return {}


def main() -> int:
    dsn = sys.argv[1] if len(sys.argv) > 1 else ADMIN_DSN
    guard_qa_dsn(dsn)

    print("API 로 심는다 (실 검증을 통과한 행)")
    ids = seed_via_api()
    print("\nSQL 로 심는다 (생성 엔드포인트가 없는 둘)")
    ids.update(seed_via_sql(dsn))
    if "grantOpportunityId" in ids:
        print("\ndossier 는 기회가 생긴 뒤 API 로")
        ids.update(seed_dossier(ids["grantOpportunityId"], dsn))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps({"tenantId": TENANT_A, "storeId": STORE_A, **ids}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\n" + "=" * 62)
    for key, value in sorted(ids.items()):
        print(f"  {key:<24} {value}")
    print("=" * 62)
    print(f"\n{OUT.relative_to(_REPO_ROOT)} 에 기록했다.")

    # 🥇 심었다는 주장이 아니라 **되읽은 사실**을 판정 기준으로 삼는다.
    missing = [
        key
        for key in (
            "customerCaseId",
            "incidentId",
            "invitationToken",
            "staffActorId",
            "operationSessionId",
            "staffOperationSessionId",
            "operationDraftId",
            "operationDistributionId",
            "operationDeclarationRef",
            "operationContentSha256",
            "operationItemId",
            "operationItemLabel",
            "operationStandardText",
            "grantOpportunityId",
            "orderProposalId",
            "grantDossierCaseId",
        )
        if key not in ids
    ]
    if missing:
        print(f"\n⚠️ 못 만든 것 {len(missing)}개: {', '.join(missing)}")
        print("   해당 동적 화면은 manifest 에서 `막힘` 으로 남는다 — 가짜 ID 를 넣지 않는다.")
        print("   `staffActorId` 가 빠지면 `/work/*` 화면은 여전히 역할이 틀린 세션으로만 연다.")
        return 1
    print("\n동적 화면의 실 ID, 직원 배정과 배포 본문을 확보했다. 화면 실행은 별도 QA 로 검증한다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
