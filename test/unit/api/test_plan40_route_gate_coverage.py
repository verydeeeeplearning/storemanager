"""PLAN_40 게이트가 **실제로 몇 개의 라우트를 지배하는가** (감사 §2 마무리, 2026-08-18).

## 🔴 왜 이 파일이 생겼나

`_plan40_feature_gate` 미들웨어는 `required_plan40_flag(...)` 가 `None` 이면 **그냥 통과시킨다**
(`main.py:359-370`). 옳은 설계다 — `/healthz`·`/v1/invitations`·`/v1/me` 같은 기반 표면을
제품 플래그 뒤에 두면 초대 수락도 로그인도 플래그에 걸린다.

⚠️ **그런데 그 관대함에는 짝이 없었다.** 새 `/v1/...` 라우트를 만들면서 매핑을 빠뜨리면
그 라우트는 *"게이트를 통과"* 가 아니라 **"게이트가 존재하지 않는"** 상태가 된다. 실패가
아니라 침묵이라 리뷰에서도 안 보인다.

실측(2026-08-18): 198 operation 중 **103 만** 플래그를 요구한다. 나머지 95 는 대부분 정당한
기반 표면이지만, 그 사실이 어디에도 적혀 있지 않아 **96번째가 실수인지 의도인지 구별할 수
없었다.** 배포 자세(`production.env.example`)가 보증하는 범위가 API 의 절반뿐이라는 뜻이기도
하다 — §2 를 "해소" 라고 적으려면 이 범위를 함께 말해야 한다.

## 🔒 왜 전수 allowlist 가 아니라 접두사인가

95개를 통째로 적으면 기반 표면에 라우트 하나 더할 때마다 이 파일이 바뀐다(머지 소음).
접두사로 묶으면 **기존 기반 표면의 확장은 조용히 지나가고, 새 최상위 표면은 잡힌다** —
후자가 정확히 "새 제품 기능을 만들면서 게이트를 안 붙였다" 의 모양이다.
"""

from __future__ import annotations

from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.main import create_app

_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})

# 🔒 제품 플래그 없이 노출되는 것이 **의도된** 표면들. 각각 왜 기반인지 적는다.
UNGATED_PREFIXES: frozenset[str] = frozenset(
    {
        "/healthz",  # 배포 프로브 — 플래그 뒤에 두면 롤아웃이 자기를 못 본다
        "/readyz",
        "/v1/approvals",  # 승인 큐는 기능이 아니라 커널 표면이다
        "/v1/attendance",  # PEO-02 — PLAN_40 분할 대상이 아니다
        "/v1/billing",  # 요금·구독은 기능 게이트 앞에 있어야 한다(못 내면 못 켠다)
        "/v1/control",  # 멤버십·소속 — 게이트에 걸리면 누구인지도 못 읽는다
        # 권리 행사와 보존 처리는 구독/기능 플래그와 독립이며 자체 인가·승인은 유지한다.
        "/v1/governance",
        "/v1/evals",  # 내부 운영(Hermes/평가). 제품 표면이 아니다
        "/v1/grants",  # MON-03 본체. F06 은 그 안의 dossier room 만 가른다
        "/v1/growth",  # GRO 본체. F10 은 campaign-opportunities 만 가른다
        "/v1/inquiries",  # 고객지원 — 장애 신고 경로를 플래그로 막으면 안 된다
        "/v1/invitations",  # 초대 수락은 로그인 이전이다
        "/v1/labor",  # LAB-01 본체. F04 는 payroll close 만 가른다
        "/v1/me",  # 내 계정·알림 설정
        "/v1/onboarding",  # 가입 — 기능을 켜기 *전에* 지나는 길
        "/v1/ops",  # 내부 운영
        "/v1/pos",  # 커넥터 webhook(자체 인증)
        "/v1/redacted-summaries",  # F08·F09 인입의 선행 단계
        "/v1/staff-tasks",  # 업무지시 — 직원 표면 기반
        "/v1/stores",  # 매장 목록 없이는 어느 화면도 못 그린다
        "/v1/actions",  # pending action staging(외부효과 0) — 자체 JWT 신원 검증
        "/v1/dashboard",  # 홈 대시보드. 이게 막히면 로그인 후 빈 화면이다
    }
)


def _operations() -> list[tuple[str, str]]:
    spec = create_app(readiness_probe=lambda: []).openapi()["paths"]
    return [
        (method.upper(), path)
        for path, ops in spec.items()
        for method in ops
        if method.upper() in _METHODS
    ]


def _prefix(path: str) -> str:
    return "/".join(path.split("/")[:3])


def test_the_route_inventory_is_not_empty() -> None:
    """🔒 양성 대조 — `app.routes` 는 이 레포에서 157→11 로 보인 적이 있다.

    정본은 `openapi()` 다. 열거가 비면 아래 단언들이 전부 공허하게 통과한다.
    """
    ops = _operations()
    assert len(ops) >= 150, f"operation 을 {len(ops)}개만 찾았다 — 열거가 고장 났다"


def test_a_gated_route_is_actually_gated() -> None:
    """양성 대조 2 — 매핑 함수가 죽어 `None` 만 돌려주면 아래가 '전부 미게이트'가 된다."""
    assert required_plan40_flag("GET", "/v1/incidents") == "F09_INCIDENTS"
    assert required_plan40_flag("GET", "/v1/customer-cases") == "F08_CUSTOMER_CASES"


def test_every_ungated_surface_is_a_declared_baseline_surface() -> None:
    """🚨 **새 최상위 표면이 게이트 없이 생기면 여기가 빨개진다.**

    미들웨어는 매핑 없는 경로를 조용히 통과시킨다 — 실패가 아니라 침묵이라 리뷰에서
    안 보인다. 그래서 "게이트가 없다" 를 **선언된 사실**로만 허용한다.
    """
    ungated = {path for method, path in _operations() if required_plan40_flag(method, path) is None}
    stray = {path for path in ungated if _prefix(path) not in UNGATED_PREFIXES}

    assert not stray, (
        f"제품 플래그 없이 노출되는 새 표면: {sorted(stray)}. "
        "둘 중 하나를 하라 — (1) `required_plan40_flag` 에 매핑을 더하고 "
        "`PLAN40_FEATURE_FLAGS`·`production.env.example`·`.env.example` 을 함께 갱신, "
        "또는 (2) 기반 표면이라면 `UNGATED_PREFIXES` 에 **이유와 함께** 올려라. "
        "그냥 두면 배포 자세가 이 라우트에 대해 아무것도 보증하지 않는다(감사 §2)."
    )


def test_the_automation_family_is_gated_as_one_unit() -> None:
    """✅ **열어 뒀던 질문의 답** (2026-08-18).

    `/v1/automation-inbox` 만 `AUTOMATION_GRAPH_RUNS` 매핑이 없었다. 원인은 판단이 아니라
    **문자열 접두사**였다 — `"/v1/automations"` 로는 `automation-inbox` 가 안 걸린다.
    그 한 글자 차이 때문에 플래그가 기능을 **절반만** 끄고 있었다: 자동화를 꺼도 그것이
    만든 검토함은 계속 열려 있었다.

    🔒 **미뤘던 이유("켜면 살아 있는 화면이 503 된다")는 확인해 보니 거짓이었다.**
    이 라우트의 소비자는 `web/`·`e2e/` 어디에도 없다(생성된 라우트 목록 1건뿐).
    막을 화면이 없으므로 위험이 아니었고, `AUTOMATION_GRAPH_RUNS` 는 배포 자세에서 켜져
    있어 운영 동작도 그대로다.

    ⚠️ 되돌릴 조건: *"자동화를 끈 뒤에도 남은 검토함은 비울 수 있어야 한다"* 가 제품 의도라면
    이 매핑을 빼고 그 의도를 여기 적어라. 지금은 그런 소비자가 없다.
    """
    family = ("/v1/agent-runs", "/v1/automations", "/v1/automation-inbox")
    flags = {path: required_plan40_flag("GET", path) for path in family}
    assert set(flags.values()) == {"AUTOMATION_GRAPH_RUNS"}, (
        f"자동화 계열이 한 플래그로 묶이지 않는다: {flags}. 한 갈래만 열려 있으면 "
        "플래그를 꺼도 기능이 절반만 꺼진다."
    )

    # 🔒 접두사가 너무 넓어지지 않았는가 — 이웃 표면을 삼키면 그것도 조용한 결함이다.
    for outsider in ("/v1/attendance", "/v1/stores", "/v1/approvals"):
        assert required_plan40_flag("GET", outsider) != "AUTOMATION_GRAPH_RUNS", (
            f"{outsider} 가 자동화 플래그에 걸렸다 — 접두사가 너무 넓다"
        )


def test_the_baseline_list_does_not_rot() -> None:
    """반대 방향 — 목록에만 있고 실재하지 않는 접두사는 지운다.

    ⚠️ 죽은 항목이 쌓이면 위 단언이 실제보다 넓어져, 언젠가 진짜 누락을 덮는다.
    """
    live = {_prefix(path) for _method, path in _operations()}
    dead = UNGATED_PREFIXES - live
    assert not dead, f"실재하지 않는 접두사: {sorted(dead)} — 목록에서 내려라"
