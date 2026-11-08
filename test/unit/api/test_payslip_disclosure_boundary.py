"""급여 금액의 **노출 경계**가 형제 엔드포인트에서 갈린다 (진단 A12 파생, 2026-08-29).

## 무엇을 찾았나

LAB-01 은 독립 노무 전문가의 Ed25519 서명 전까지 급여 금액을 점주에게 내보내지 않는다.
그 판정은 도메인에 **1급 필드**로 있다:

    PayrollCloseGate.amounts_exposable
    \"\"\"급여 금액(gross/net 등)을 점주에게 노출해도 되는가.\"\"\"

`GET /v1/labor/close` 는 그것을 지킨다 — `amounts_exposable` 이 참일 때만 초안 행에
`items·deductions·gross·net·rule_ref` 를 얹는다(`operations.py` `safe_drafts`).

🔴 **형제인 `GET /v1/labor/payslips` 는 그 판정을 보지 않는다.** 같은 금액을 아무 조건
없이 돌려준다. 즉 **하나의 노출 경계에 문이 둘인데 잠긴 것은 하나**다.

⚠️ 그 사실이 오래 조용했던 이유: `/v1/labor/payslips` 에는 **웹 소비자가 0건**이라
화면에 나타난 적이 없었다. 실제로 A12(인건비 요약)를 구현하며 이 엔드포인트를 쓰려다
발견했고, 쓰지 않기로 했다 — 이미 게이트된 `close` 투영이 같은 데이터를 준다.

## 🔒 왜 여기서 고치지 않았나

`list_payslips` 는 **직원 본인**도 부른다(`identity.role == "staff"` 분기: 자기 것만).
`amounts_exposable` 은 문구상 *"점주에게"* 노출 판정이라, 직원이 자기 급여를 보는 것에
같은 게이트를 씌우는 것은 **다른 질문**이다(본인 정보 열람권). 노무사법·개인정보 양쪽에
걸리므로 코딩 에이전트가 단독으로 좁힐 자리가 아니다.

👉 그래서 **막지 않고 등재한다.** 소비자가 생기는 순간(= 이 경계가 실제 위험이 되는
순간) 이 센서가 빨개져 판단을 강제한다([[register-gaps-as-sensors]]).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

_OPERATIONS: Final = Path("src/infrastructure/api/operations.py")
_WEB: Final = Path("web")


def _source() -> str:
    return _OPERATIONS.read_text(encoding="utf-8")


def test_the_close_endpoint_still_honours_the_disclosure_gate() -> None:
    """🔒 양성 대조 — 잠긴 문이 잠겨 있는가.

    ⚠️ 이게 없으면 아래 단언이 *"둘 다 안 잠겼다"* 로도 통과한다. 경계가 **어딘가에서는**
    지켜진다는 것을 먼저 확인하고 나서 갈림을 말한다.
    """
    source = _source()
    assert "amounts_exposable = gate.amounts_exposable" in source, (
        "마감 엔드포인트가 노출 판정을 읽지 않는다 — 경계가 통째로 사라졌다"
    )
    assert "if amounts_exposable:" in source, "금액을 조건 없이 싣고 있다"


def test_the_payslip_endpoint_bypasses_the_gate_and_has_no_web_consumer() -> None:
    """🚨 **등재된 공백** — 두 번째 문은 잠겨 있지 않고, 대신 아무도 열지 않는다.

    🔴 소비자가 생기면 빨개진다. 그때 할 일:

      1. 그 소비자가 **점주 표면**인가? 그렇다면 `amounts_exposable` 을 태워라 —
         이미 게이트된 `/v1/labor/close` 의 `drafts` 가 같은 데이터를 준다
      2. **직원 본인** 표면이라면 그것은 다른 질문이다(본인 정보 열람권). 노무·개인정보
         판단을 받고 나서 열어라
      3. 어느 쪽이든 이 파일의 판정문을 함께 고쳐라
    """
    source = _source()
    body = source.split("def list_payslips(", 1)[1].split("def ", 1)[0]
    assert "amounts_exposable" not in body, (
        "`list_payslips` 가 노출 판정을 읽기 시작했다. 좋은 소식이다 — 위 3단계를 따라 "
        "이 파일의 판정문을 함께 고쳐라."
    )
    # 2026-10-17 (P71-F021): 관리 역할 경로는 마감 게이트를 탄다. 직원 본인 열람만 열려 있다.
    route = source.split("def list_payslips_route(", 1)[1].split("@router.", 1)[0]
    assert "payslip_amounts_exposable" in route, "관리 역할 명세서 목록이 노출 게이트를 우회한다"
    assert 'identity.role == "staff"' in route, (
        "직원 본인 열람 예외가 사라졌다 — 판단을 다시 받아라"
    )

    # 🔒 위험이 현실이 되는 조건은 **소비자의 등장**이다. 경로 문자열을 웹 트리에서 찾는다.
    pattern = re.compile(r"/v1/labor/payslips|/api/labor/payslips")
    # ⚠️ `rglob("*.ts*")` 는 **빌드 산출물**(`tsconfig.tsbuildinfo`)까지 잡는다. 거기에는
    #    지운 파일의 경로가 캐시로 남아 있어서, 소비자가 0건인데도 1건으로 보였다(실측).
    #    확장자를 정확히 두 개로 고정한다 — 넓은 글롭은 넓은 오진을 만든다
    #    ([[grep-shaped-conclusions]]).
    consumers = sorted(
        str(path.relative_to(_WEB)).replace("\\", "/")
        for path in _WEB.rglob("*")
        if path.suffix in {".ts", ".tsx"}
        and "node_modules" not in path.parts
        and ".next" not in path.parts
        # `lib/api/generated.ts` 는 백엔드 계약의 **거울**이지 소비자가 아니다.
        and path.name != "generated.ts"
        and pattern.search(path.read_text(encoding="utf-8", errors="ignore"))
    )
    assert not consumers, (
        f"급여 명세 엔드포인트에 소비자가 생겼다: {consumers}\n"
        "이 경로는 `amounts_exposable` 을 우회한다 — docstring 의 3단계를 따르라."
    )
