"""게이트가 **가족 안에서 갈리는** 자리 (진단 A12 에서 파생, 2026-08-29).

## 어떻게 발견했나

`/v1/labor/close` 는 `F04_PAYROLL_CLOSE_READ` 뒤에 있는데 형제 `/v1/labor/payslips`
(GET·POST)는 **접두사에 안 걸려** 게이트 밖이었다. 미매핑 경로는 그냥 지나가므로
(`main.py` — `required is not None`), 결과는 **직원별 급여 행이 마감 요약보다 덜 잠긴**
상태였다. 민감도는 정반대다.

🔴 **그 함정은 이미 두 번 기록돼 있었다.** 같은 파일의 재무 주석이
`margins`→`margin-trend`, `automations`→`automation-inbox` 를 적어 두었는데 labor 줄만
좁은 채로 남았다 — **경고가 바로 이웃에 있어도 옮지 않는다.** 그래서 산문이 아니라
목록으로 센다.

## 이 파일이 하는 것

앱이 실제로 여는 `/v1/*` 경로를 **가족**(`/v1/<기능>`)으로 묶어, 게이트 있는 형제와
게이트 없는 형제가 **섞인** 자리를 전부 열거한다. 그리고 그 목록을 고정한다.

⚠️ **섞인 것이 곧 결함은 아니다.** 공개 웹훅처럼 열려 있어야 하는 것도 있다. 이 파일은
*고치라*고 말하지 않는다 — **새로 섞이면 말한다.** 판정 없이 하나 더 늘어나는 것을 막는
것이 목적이고, 판정 자체는 사람의 몫이다([[register-gaps-as-sensors]]).

🔒 아래 주석의 "왜 열려 있나"는 **관찰할 수 있는 것만** 적었다. 모르는 것은 `미판정` 이라
쓴다 — 그럴듯한 이유를 지어 두면 다음 사람이 그것을 검토 결과로 읽는다.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Final

from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.main import create_app

#: 게이트 있는 형제가 있는데 **자기는 없는** 경로. 값 = 관찰된 성격(모르면 미판정).
_UNGATED_IN_A_GATED_FAMILY: Final = {
    # `/v1/attendance/corrections`·`exceptions` 는 F04 뒤. 아래는 직원 출퇴근 표면이라
    # 점주 기능 플래그로 잠그면 **직원이 출근을 못 찍는다** — 열려 있는 것이 정합해 보인다.
    "/v1/attendance": "미판정 — 목록/루트",
    "/v1/attendance/clock-in": "직원 출퇴근 표면",
    "/v1/attendance/clock-out": "직원 출퇴근 표면",
    "/v1/attendance/sessions": "미판정",
    "/v1/attendance/today": "직원 출퇴근 표면",
    # `/v1/grants/{id}/dossiers` 는 F06 뒤. 읽기 두 개가 밖에 있다.
    "/v1/grants/matches": "미판정 — 읽기",
    "/v1/grants/opportunities/{opportunity_id}": "미판정 — 읽기",
    # F10 은 캠페인 **기회/계획**만 잠근다. 아래 13개는 그 밖이다.
    "/v1/growth/campaigns": "미판정",
    "/v1/growth/customer-segments": "미판정",
    "/v1/growth/customers": "미판정",
    "/v1/growth/location-briefs": "미판정",
    "/v1/growth/location-briefs/{location_id}/scenarios": "미판정",
    "/v1/growth/location-scenarios": "미판정",
    "/v1/growth/review-replies": "미판정",
    "/v1/growth/reviews": "미판정",
    # 🔒 공개 웹훅 수신부 — 외부 플랫폼이 친다. 점주 플래그로 잠글 대상이 아니다(A13).
    "/v1/growth/reviews/webhooks/{tenant_id}/{connection_id}": "공개 웹훅 수신부",
    "/v1/growth/reviews/{review_id}/draft-reply": "미판정",
    "/v1/growth/social-posts": "미판정",
    "/v1/growth/social-posts/drafts": "미판정",
    "/v1/growth/social-posts/{post_id}/schedule": "미판정",
    # 수요 예측과 실제값 기록은 F07 뒤에 함께 둡니다. 아래 셋은 밖입니다.
    "/v1/ops/franchise-roadmaps": "미판정",
    "/v1/ops/monitor": "미판정",
    "/v1/ops/store-metrics": "미판정",
}


def test_forecast_and_its_actuals_use_the_inventory_feature_gate():
    for method, path in (
        ("POST", "/v1/ops/demand-forecasts"),
        ("GET", "/v1/ops/demand-forecasts/id"),
        ("POST", "/v1/ops/demand-forecasts/id/actuals"),
    ):
        assert required_plan40_flag(method, path) == "F07_ORDER_PROPOSALS"


def _surface_paths(app: Any) -> set[str]:
    """앱이 **실제로 여는** 경로 전부.

    🔴 `app.routes` 만 보면 안 된다 — `include_router` 래퍼는 `.path` 가 없다. openapi
    스키마와 재귀 순회의 **합집합**을 쓴다(`test_app_hardening` 과 같은 규칙).
    """
    paths: set[str] = set(app.openapi().get("paths", {}))

    def walk(routes: Any) -> None:
        for route in routes:
            path = getattr(route, "path", None)
            if isinstance(path, str) and path:
                paths.add(path)
            walk(getattr(route, "routes", ()) or ())

    walk(app.routes)
    return paths


def _mixed_families() -> dict[str, list[str]]:
    """가족 → 그 안에서 게이트 없는 경로들. 가족에 게이트 있는 형제가 하나라도 있을 때만."""
    paths = _surface_paths(create_app(readiness_probe=lambda: []))
    families: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"gated": [], "open": []})
    for path in sorted(p for p in paths if p.startswith("/v1/")):
        family = "/".join(path.split("/")[:3])
        # 🔒 메서드를 GET 으로 고정하지 않는다 — POST 만 걸리는 경로가 있다
        #    (`/v1/finance/margin-observations`). 하나라도 걸리면 '게이트 있음'이다.
        gated = any(required_plan40_flag(method, path) for method in ("GET", "POST", "DELETE"))
        families[family]["gated" if gated else "open"].append(path)
    return {
        family: entry["open"]
        for family, entry in families.items()
        if entry["gated"] and entry["open"]
    }


def test_no_new_sibling_slips_outside_its_family_gate() -> None:
    """🚨 **본문** — 섞인 자리가 목록 그대로인가.

    🔴 늘어나면 빨개진다. 그때 물어야 할 것은 *"이 경로가 형제와 같은 민감도인가"* 다.
    같다면 `feature_flags.py` 의 접두사를 넓혀라(형제 하나만 적으면 또 갈린다).
    다르다면 위 목록에 **이유와 함께** 등재하라.

    ⚠️ 줄어들어도 빨개진다 — 게이트가 넓어졌다는 뜻이니 좋은 소식이지만, 목록에 남은
    낡은 항목은 *"검토했다"* 로 읽히므로 함께 지운다.
    """
    observed = {path for paths in _mixed_families().values() for path in paths}
    # 🔒 양성 대조 — 순회가 빗나가 빈 집합이면 아래 비교가 저절로 통과한다.
    assert observed, "게이트 혼합 가족이 0건이다 — 경로 순회나 플래그 조회를 확인하라"

    unregistered = sorted(observed - set(_UNGATED_IN_A_GATED_FAMILY))
    stale = sorted(set(_UNGATED_IN_A_GATED_FAMILY) - observed)
    assert not unregistered, (
        "게이트 있는 형제 옆에 잠기지 않은 경로가 새로 생겼다:\n  "
        + "\n  ".join(unregistered)
        + "\n\n형제와 같은 민감도면 접두사를 넓혀라. 아니면 이유와 함께 등재하라."
    )
    assert not stale, (
        f"목록에 남은 항목이 더는 열려 있지 않다: {stale}. 게이트가 넓어졌다는 뜻이니 "
        "목록에서 지워라 — 남겨 두면 검토한 것으로 읽힌다."
    )


def test_the_labor_family_is_fully_gated_now() -> None:
    """🔒 양성 대조 겸 A12 본문 — 급여 가족은 **더 이상 갈리지 않는다**.

    ⚠️ 이게 없으면 위 테스트는 *"labor 를 목록에 적어 두면"* 으로도 통과한다. 고친 것이
    고쳐진 채로 있는지는 따로 물어야 한다.
    """
    assert "/v1/labor" not in _mixed_families(), (
        "급여 가족이 다시 갈렸다 — `/v1/labor/` 접두사가 좁아졌는지 확인하라"
    )
    for path in ("/v1/labor/close", "/v1/labor/payslips"):
        assert required_plan40_flag("GET", path) == "F04_PAYROLL_CLOSE_READ", (
            f"{path} 가 급여 플래그 뒤에 있지 않다"
        )


def test_every_registered_path_still_exists() -> None:
    """🔒 목록이 **오탈자로 통과**하지 않게.

    ⚠️ 경로 이름이 틀리면 그 항목은 어떤 관찰 집합에도 없어 `stale` 로 잡히지만, 반대로
    관찰 쪽 오타는 조용하다. 등재된 경로가 실재하는지 앱에 직접 묻는다
    ([[existence-check-is-not-correctness]]).
    """
    paths = _surface_paths(create_app(readiness_probe=lambda: []))
    missing = sorted(path for path in _UNGATED_IN_A_GATED_FAMILY if path not in paths)
    assert not missing, f"목록에 실재하지 않는 경로가 있다: {missing}"
