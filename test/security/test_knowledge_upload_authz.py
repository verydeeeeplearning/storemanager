"""지식 업로드 표면의 경계 — 어휘 함정·플래그·미배선 공백 (PLAN_32 §3 step1 · §4).

DB 없이 도는 것만 여기 둔다. 실제 인가 왕복(staff 403 · 타 매장 403 · 타 테넌트 404)은
`test/integration/test_knowledge_upload_pg.py` 가 실 PG 로 한다.

📎 계획서 Phase 2 는 이 스위트를 `test/security/test_okf_upload_authz.py` 라는 이름으로
적었다. 파일을 둘로 나눴기 때문에 이름이 다르다 — 계획서의 그 이름으로 검색하는 사람을 위해
여기 적어 둔다(권한 왕복은 위 통합 파일, 어휘·플래그·공백은 이 파일).
"""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient
from src.domain.errors import InvalidValue
from src.domain.value_objects.enums import coerce_role
from src.infrastructure.api.feature_flags import (
    PLAN40_FEATURE_FLAGS,
    Plan40FeatureFlags,
    required_plan40_flag,
)
from src.infrastructure.api.knowledge import _UPLOAD_ROLES
from src.infrastructure.api.main import create_app

pytestmark = pytest.mark.security

_API_ROLES = ("owner", "hq_admin", "store_manager", "staff", "auditor")


def test_the_plan_prescription_would_invert_this_gate_so_we_do_not_use_it() -> None:
    """🔴 **계획서를 그대로 따르면 정확히 반대로 동작한다** (실측 2026-08-18).

    `PLAN_32` §3 step1 은 *"`authorize_tool_for_role(actor.role, "commit")` 로 강제,
    staff 거부"* 라고 적는다. 그런데 그 함수가 쓰는 `Role` 어휘와 HTTP 신원의 역할 어휘는
    **다른 집합**이고, 겹치는 토큰이 하필 `staff` 하나뿐이다:

        owner · hq_admin · store_manager  →  InvalidValue (500)
        staff                             →  Role.STAFF   (곱게 403)

    즉 올려야 할 사람 전원이 터지고 막아야 할 사람만 정상 거부된다. 이 테스트는 그
    사실을 **고정**해서, 나중에 누가 "계획서대로 안 돼 있네" 하고 되돌리지 못하게 한다.

    ⚠️ 되돌릴 조건: 두 어휘가 하나로 합쳐지거나 매핑 함수가 생기면 그때 다시 본다.
    """
    resolvable = {role for role in _API_ROLES if _coerces(role)}
    assert resolvable == {"staff"}, (
        f"두 어휘의 교집합이 {sorted(resolvable)} 로 바뀌었다 — `authorize_tool_for_role` 을 "
        "이 층에서 쓸 수 있는지 다시 판단하라(지금은 막아야 할 역할만 통과해서 못 쓴다)."
    )
    # 그리고 이 층의 게이트는 실제로 API 어휘로 적혀 있다.
    #
    # 🔒 **이 집합은 악성코드 스캔 결정의 전제이기도 하다** (사용자 2026-08-18).
    #    계획서(§3 step1)는 *"악성/매크로 스캔"* 을 요구하는데 **매크로 절반만** 만들었다
    #    (`_has_vba_macros` — `.docm` 을 `.docx` 로 개명한 위장을 잡는다). 악성코드 엔진은
    #    레포에 없고 어느 계획서도 엔진을 지목하지 않는다.
    #
    #    엔진 없이 여는 근거가 **바로 이 집합**이다 — 업로더가 테넌트 관리자뿐이고 익명
    #    경로가 없어서, 최악이 *"관리자가 자기 테넌트 코퍼스에 나쁜 파일을 넣는다"* 다.
    #    집합이 넓어지면 그 근거가 사라진다. 아래 단언이 그때 발화한다.
    assert _UPLOAD_ROLES == frozenset({"owner", "hq_admin", "store_manager"}), (
        "업로드 역할이 바뀌었다. 이 집합은 **악성코드 스캔을 만들지 않은 근거**이기도 하다 "
        "(사용자 결정 2026-08-18: 지금은 매크로까지만) — 넓히거나 외부 사용자에게 열려면 "
        "스캔 엔진을 함께 판단하라(ClamAV 워커 내장 vs 클라우드 API: 후자는 원문이 외부로 "
        "나가 egress-0 원칙과 충돌한다)."
    )
    assert "staff" not in _UPLOAD_ROLES


def _coerces(role: str) -> bool:
    try:
        coerce_role(role)
    except InvalidValue:
        return False
    return True


def test_the_upload_surface_is_behind_a_product_flag() -> None:
    """새 제품 표면은 플래그 뒤에서 연다 — 매핑이 없으면 배포 자세가 아무 보증도 못 한다."""
    assert "KNOWLEDGE_CORPUS_UPLOAD" in PLAN40_FEATURE_FLAGS
    assert required_plan40_flag("POST", "/v1/knowledge/documents") == "KNOWLEDGE_CORPUS_UPLOAD"
    assert required_plan40_flag("GET", "/v1/knowledge/ingest-jobs/abc") == "KNOWLEDGE_CORPUS_UPLOAD"


def test_the_flag_actually_closes_the_door() -> None:
    """🔒 **매핑이 있다 ≠ 매핑이 문을 닫는다.** 꺼진 플래그로 실제 요청을 보내 확인한다."""
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        plan40_feature_flags=Plan40FeatureFlags.from_env({}),  # 전부 off
    )
    response = TestClient(app).post(
        "/v1/knowledge/documents",
        headers={"Authorization": "Bearer any"},
        json={
            "filename": "x.pdf",
            "contentType": "application/pdf",
            "contentBase64": base64.b64encode(b"%PDF-1.7\n").decode("ascii"),
        },
    )
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["detail"] == "feature_disabled"
    assert body["featureFlag"] == "KNOWLEDGE_CORPUS_UPLOAD"


def test_the_missing_malware_scan_is_registered_not_forgotten() -> None:
    """🔴 **계획서가 요구한 것 중 하나를 아직 안 만들었다** — 공백을 센서로 등재한다.

    `PLAN_32` §3 step1 은 *"악성/매크로 스캔"* 을 요구한다. 스캐너가 이 레포에 없어서
    만들지 않았고, **없는 것을 있는 척하지 않는다.** 지금의 완화책은 이것뿐이다:

    - 업로드 주체가 admin-tier 로 제한(자기 테넌트) — `_UPLOAD_ROLES`
    - 파일이 실행되지 않는다(파싱만)
    - 타입·크기가 좁다(3-way 일치 + 상한)

    ⚠️ **`.docx` 는 zip 이라 매직바이트로 `.zip` 과 구별되지 않는다.** 매크로가 든 문서를
    타입 검사로 걸러낼 수 없다는 뜻이다 — 스캐너의 자리가 정확히 거기다.

    🔴 **2026-08-18 사용자 결정: 이 위험을 받고 운영에서 켠다.** 근거는 위 완화책 셋과
    파일럿 규모(아는 사장님 3개 매장)다. 즉 이 공백은 *"아직 안 켰다"* 가 아니라
    **"켠 채로 남아 있는 위험"** 이다 — 외부 사용자에게 열기 전에 닫아야 한다.

    스캐너를 붙이면 이 테스트가 빨개진다. 그때 (1) 업로드 경로가 그것을 **저장 전에**
    부르는지, (2) 실패가 422 로 나가는지, (3) 이 문단을 지웠는지 확인하라.
    """
    import pathlib

    src = pathlib.Path("src/infrastructure/api/knowledge.py").read_text(encoding="utf-8")
    hits = [word for word in ("clamav", "virus_scan", "malware_scan", "scan_bytes") if word in src]
    assert not hits, (
        f"스캐너 배선으로 보이는 것이 생겼다: {hits}. 이 테스트를 갱신하고 "
        "`knowledge_upload_policy` 의 🔴 문단과 `test_knowledge_upload_pg` 에 "
        "'감염 파일은 저장 전에 거부된다' 를 더하라."
    )
    # 🔒 양성 대조 — 파일을 못 읽고 있으면 위 "0건" 은 아무 뜻이 없다.
    assert "_UPLOAD_ROLES" in src
