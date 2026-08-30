"""재고 화면이 **무엇을 한자리에 놓는가** (PLAN_54 C8 Phase 7).

## 🔴 왜 이 파일이 생겼나 (실측 2026-08-23)

이 제품은 발주 수량을 **두 번** 계산한다 — 재고 화면의 품목별 제안
(`recommend_order_with_policy`)과 수요 예측의 `order_units`. 그런데 **나란히 본 적이
없었다**: 예측은 구 프로토타입 표면(`/[surface]`)에서만 그려졌고, 재고 화면은 예측을
몰랐다. 두 숫자가 따로 살면 어긋나도 아무도 모른다.

C8 은 F07 화면 하나에 네 가지를 모았다 — 발주 후보(본문) · 수요 예측 · 입력 폼 ·
발주안 목록. 그 조합은 **화면 파일 한 줄로 지워질 수 있고**, 지워도 build·tsc·유닛이
전부 통과한다(증상이 "실패" 가 아니라 "구획이 없음" 이다). 그래서 조합 자체를 고정한다.

🔒 여기서 문구를 지키지 않는다 — **무엇이 그려지는가**만 본다.
"""

from __future__ import annotations

from pathlib import Path

from test.web_reachability import code, strip_imports

_ROOT = Path(__file__).resolve().parents[2]
_INVENTORY_PAGE = _ROOT / "web" / "app" / "store" / "inventory" / "page.tsx"

#: 재고 화면이 그려야 하는 구획과 **왜 거기 있어야 하는가**.
_SECTIONS: dict[str, str] = {
    "InventoryEntryForm": "재고·규칙을 넣는 유일한 화면 — 없으면 안내문이 고칠 길을 안 준다",
    "DemandForecastSection": "두 번째 발주 수량(매장 전체 예측)을 같은 자리에서 본다",
    "OrderProposalSection": "만들어 둔 발주안 — 재고를 보고 발주를 판단하는 한 걸음이다",
}


def test_the_inventory_screen_puts_them_side_by_side() -> None:
    """🔴 구획이 빠져도 build·tsc·유닛은 전부 통과한다 — 증상이 "실패" 가 아니다."""

    drawn = strip_imports(code(_INVENTORY_PAGE))
    # 🔒 양성 대조 — 셸조차 못 찾으면 아래 전부가 공허하다.
    assert "<FeatureScreenShell" in drawn, "재고 화면의 셸을 못 찾았다 — 화면이 옮겨졌다."

    missing = {name: why for name, why in _SECTIONS.items() if f"<{name}" not in drawn}
    assert not missing, (
        f"재고 화면에서 사라진 구획: {missing}. 파일은 남아 있으니 다른 검사는 전부 통과한다."
    )


def test_the_sections_exist_as_files() -> None:
    """🔒 이름이 틀리면 위 검사가 **거짓 실패**한다 — 실재를 따로 묻는다."""

    components = _ROOT / "web" / "components"
    for name in _SECTIONS:
        assert (components / f"{name}.tsx").exists(), (
            f"`{name}` 컴포넌트 파일이 없다 — 이름이 바뀌었으면 이 센서도 옮겨라."
        )
