"""승급 표면은 **제품 화면인데 제품 플래그가 없다** — 그 사실을 등재한다 (PLAN_61 P8.4).

## 🔴 면제 사유가 이 하위 경로에 대해서는 사실이 아니다

`test/unit/api/test_plan40_route_gate_coverage.py` 가 `/v1/evals` 를 통째로 면제하며 적은
사유는 *"내부 운영(Hermes/평가). **제품 표면이 아니다**"* 다. 그 문장은 그 접두사의
대부분(datasets·runs·attestations·experiments)에 대해서는 맞지만 `promotions/*` 에
대해서는 **틀렸다**:

    _require_admin()   그 테넌트의 **활성 멤버십**을 요구한다 — 플랫폼 롤이 아니다
    decide()           승인이 `autonomy_state(tenant_id, capability, level)` 를 쓴다
    그 표의 writer     이 파일 하나뿐이다 (전 트리 확인)

즉 **점주가 누르는 버튼**이고, 그 한 번이 그 업무의 판단에서 사람 확인을 뺀다
(`judge_against_standard._MIN_AUTONOMY = L3`). 계획서 Exit `S7` 도 이것을 *"제품 표면"*
이라고 부른다.

## 🔒 그런데 이번에 면제를 바꾸지 않았다 — 왜인가

BFF 를 붙인다고 백엔드 노출이 넓어지지는 **않는다.** 그 엔드포인트는 이 화면이 생기기
전에도 인증된 테넌트 admin 에게 열려 있었다. 그러니 안전 자세는 그대로다.

⚠️ 반대로 **새 플래그를 만드는 쪽이 위험하다.** 배포 쪽 `PLAN40_ENABLED_FEATURE_FLAGS` 에
등재되기 전까지 그 경로가 통째로 503 이 되고, 이 레포는 같은 판단을 이미 세 번 같은
방향으로 내렸다(`feature_flags.py` 의 `/v1/standards`·`/v1/labor/` 주석).

## 🥇 그래서 산문이 아니라 단언으로 남긴다

*"면제 사유가 낡았다"* 를 주석으로만 두면 다음 사람은 그 면제를 **현재의 판단**으로
읽는다. 이 센서는 상태가 바뀌면 말한다 — 플래그가 생기면 지우라고, 화면이 사라지면
왜 사라졌냐고.
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"

#: 이 화면이 실재해야 이 센서에 뜻이 있다.
_SURFACE = (
    _WEB / "app" / "promotions" / "page.tsx",
    _WEB / "app" / "api" / "promotions" / "route.ts",
    _WEB / "components" / "PromotionReview.tsx",
)


def test_the_promotion_surface_exists() -> None:
    """🔒 **먼저 과녁을 확인한다.** 화면이 없으면 아래 단언은 공허하게 통과한다."""
    missing = [p.relative_to(_ROOT).as_posix() for p in _SURFACE if not p.exists()]
    assert not missing, f"승급 표면이 사라졌다 — 이 센서의 과녁이 없어졌다: {missing}"


def test_the_exemption_still_covers_the_whole_evals_prefix() -> None:
    """⚠️ 면제가 좁혀지면(= 플래그가 생기면) 이 센서를 지우고 그 매핑을 검증하라.

    🔴 **그때 반드시 함께 해야 하는 일**: 새 플래그를 배포 쪽
    `PLAN40_ENABLED_FEATURE_FLAGS` 에 등재한다. 안 하면 이 화면이 **전부 503** 이 되고,
    증상은 *"기능이 아직 열리지 않았습니다"* 라 **의도된 게이트처럼 보인다.**
    """
    source = (_ROOT / "test" / "unit" / "api" / "test_plan40_route_gate_coverage.py").read_text(
        encoding="utf-8"
    )

    assert '"/v1/evals",' in source, (
        "🎉 `/v1/evals` 면제가 바뀌었다 — 승급 경로에 제품 플래그가 생겼다면 이 센서를 "
        "지우고, 그 플래그가 배포 쪽 `PLAN40_ENABLED_FEATURE_FLAGS` 에 **등재됐는지**를 "
        "검증하는 테스트로 대체하라. 등재 없이 매핑만 하면 이 화면이 통째로 503 이 된다."
    )


def test_the_promotion_decision_is_authorized_per_tenant_admin() -> None:
    """🔒 면제 사유(*"제품 표면이 아니다"*)가 왜 이 경로에 안 맞는지를 **코드로** 고정한다.

    ⚠️ 이 단언이 없으면 다음 사람이 면제 주석만 읽고 *"내부 API 니까 점주 화면을 붙이면
    안 된다"* 로 되돌린다 — 산문이 코드보다 오래 산다.
    """
    source = (_ROOT / "src" / "infrastructure" / "api" / "eval_promotion.py").read_text(
        encoding="utf-8"
    )

    assert "tenant_memberships" in source, "승급 인가가 테넌트 멤버십을 안 본다 — 전제가 바뀌었다"
    assert "autonomy_state" in source, (
        "승급 승인이 더 이상 `autonomy_state` 를 쓰지 않는다 — 그렇다면 이것은 자율도 "
        "조절이 아니고, 화면의 문장(`promotions.ts`)이 통째로 거짓말이 된다"
    )
