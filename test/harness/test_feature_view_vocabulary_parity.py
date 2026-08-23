"""웹 파서가 비교하는 enum 값이 **백엔드가 실제로 내보내는 값**인지 고정한다.

🔴 **왜 필요한가** (2026-08-21 실측). `web/lib/feature-views.ts` 가 두 곳에서 존재하지
   않는 값과 비교하고 있었다:

     `data.calculation_status !== 'calculated'`   ← 계약은 complete|partial|blocked
     `data.outcome !== 'recommended'`             ← 계약은 recommend_campaign|…

   둘 다 **항상 참**이 되어, 마진(F05)과 캠페인(F10) 화면이 데이터와 무관하게 영원히
   "계산할 수 없습니다"/"근거가 부족합니다" 를 보여줬다. 시드로 매출·원가·재고를 전부
   채우고 엔드포인트가 `complete` 를 돌려주는 것을 확인한 **뒤에도** 화면은 그대로였다.

🔒 **이 결함은 모든 기존 검사를 통과한다.** 타입스크립트는 `unknown` 비교라 막지 않고,
   렌더는 성공하며(빈 상태 화면이 정상적으로 그려진다), E2E 는 "빈 상태 문구가 보인다"를
   통과로 읽는다. 화면이 **정직하게 비어 있는 것**과 **구조적으로 못 채우는 것**이
   화면상 구별되지 않는다 — 그래서 코드끼리 대조하는 수밖에 없다.

⚠️ 이 센서는 **프로즈를 지키지 않는다.** 문구는 바뀌어도 된다. 검사하는 것은
   "웹이 비교하는 리터럴이 백엔드 Literal 안에 있는가" 하나다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_FEATURE_VIEWS = _ROOT / "web" / "lib" / "feature-views.ts"
_FINANCE = _ROOT / "src" / "infrastructure" / "api" / "finance.py"
_CAMPAIGN = _ROOT / "src" / "domain" / "services" / "campaign_opportunity.py"
_GRANTS = _ROOT / "src" / "infrastructure" / "api" / "grants.py"


def _literal_members(path: Path, name: str) -> set[str]:
    """`NAME = Literal["a", "b"]` 또는 `x: Literal[...]` 의 문자열 멤버를 AST 로 읽는다.

    🔒 정규식으로 긁지 않는다 — 이 레포는 주석·docstring 안의 같은 문자열에 헛맞는
       문자열 센서를 이미 여러 번 만들었다. AST 는 주석을 보지 않는다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        subscript = None
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Subscript):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if name in targets:
                subscript = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.annotation, ast.Subscript):
            base = node.annotation.value
            if isinstance(base, ast.Name) and base.id == "Literal" and name == "calculation_status":
                target = node.target
                if isinstance(target, ast.Name) and target.id == name:
                    subscript = node.annotation
        if subscript is None:
            continue
        members = subscript.slice
        elements = members.elts if isinstance(members, ast.Tuple) else [members]
        for element in elements:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                found.add(element.value)
    return found


def _web_compared_literals(field: str) -> set[str]:
    """`data.<field> !== '...'` / `=== '...'` / `includes('...')` 가 비교하는 리터럴.

    ⚠️ 주석을 먼저 걷어낸다. 이 파일의 주석에는 **틀렸던 옛 값**(`'calculated'`)이
       설명으로 인용돼 있어서, 걷어내지 않으면 센서가 자기 설명문에 걸려 빨개진다.
    """
    source = _FEATURE_VIEWS.read_text(encoding="utf-8")
    source = re.sub(r"//[^\n]*", "", source)
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)

    # ⚠️ **별칭을 한 홉 따라간다.** `const eligible = row.eligibility_status;` 처럼 한 번
    #    담아 두고 비교하는 자리가 있다(`parseGrantView`). 별칭을 안 따라가면 그 필드는
    #    "비교하는 곳을 못 찾았다"로 떨어져 **센서가 공허하게 통과**한다 — 이 레포가
    #    반복해 겪은 *"열거 0건이면 전부 공허"* 와 같은 모양이다.
    holders = {"data", "row"} | set(
        re.findall(rf"const\s+(\w+)\s*=\s*(?:data|row)\.{field}\b", source)
    )
    accessors = "|".join(
        rf"{re.escape(holder)}\.{field}" if holder in {"data", "row"} else re.escape(holder)
        for holder in sorted(holders)
    )

    # ⚠️ **`typeof` 비교는 계약값이 아니다.** `typeof row.eligibility_status === 'string'`
    #    을 그대로 세면 `'string'` 이 계약에 없는 값으로 잡혀 **엉뚱하게 빨개진다**(실측
    #    2026-08-23 — C9 Phase 2 리팩터 직후). 값으로 거르지 않고(=`'string'` 을 금지어로
    #    두지 않고) **구조로** 거른다 — 앞이 `typeof ` 면 그 비교는 타입 검사다.
    literals = set(re.findall(rf"(?<!typeof )(?:{accessors})\s*[!=]==\s*'([a-z_]+)'", source))
    # 허용목록 형태(`const RENDERABLE = [...]` 뒤 `.includes(String(data.<field>))`)도 읽는다.
    for name, body in re.findall(r"const\s+([A-Z_]+)\s*=\s*\[([^\]]*)\]", source):
        if re.search(rf"{name}\.includes\(\s*String\(data\.{field}\)", source):
            literals |= set(re.findall(r"'([a-z_]+)'", body))
    return literals


def _web_record_keys(path: Path, name: str) -> set[str]:
    """`const NAME: Record<string, …> = { a: …, b: … }` 의 **키**.

    🔴 **비교가 표로 바뀌면 이 센서가 실명한다** (실측 2026-08-23). C9 Phase 2 에서
       `eligible === 'pass' ? … : …` 를 `GRANT_ELIGIBILITY_TONE[…]` 조회로 바꾸자, 비교
       리터럴을 세던 위 추출기가 **0건**이 됐다. 결함은 사라지지 않았고 모양만 바뀐다 —
       표가 계약에 없는 값으로 키를 잡으면 조회가 조용히 기본값으로 떨어진다.

    🔒 그래서 "웹이 이 필드를 어떤 값들로 다루는가" 를 **두 모양 모두**에서 읽는다.
    """
    source = path.read_text(encoding="utf-8")
    source = re.sub(r"//[^\n]*", "", source)
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    shape = rf"const\s+{re.escape(name)}\s*(?::[^=]*)?=\s*\{{(.*?)\n\}};"
    match = re.search(shape, source, re.DOTALL)
    if match is None:
        return set()
    return set(re.findall(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", match.group(1), re.MULTILINE))


def test_margin_status_literals_exist_in_the_backend_contract() -> None:
    backend = _literal_members(_FINANCE, "calculation_status")
    assert backend, "백엔드 calculation_status Literal 을 읽지 못했다 — 센서가 공허하다"

    web = _web_compared_literals("calculation_status")
    assert web, "웹이 calculation_status 를 비교하는 곳을 찾지 못했다 — 센서가 공허하다"

    unknown = web - backend
    assert not unknown, (
        f"웹이 백엔드에 없는 값과 비교한다: {sorted(unknown)}. "
        f"계약값은 {sorted(backend)} 다. 이 비교는 항상 같은 분기로 떨어져 화면이 "
        f"데이터와 무관하게 빈 상태가 된다."
    )


def test_campaign_outcome_literals_exist_in_the_backend_contract() -> None:
    backend = _literal_members(_CAMPAIGN, "CampaignOutcome")
    assert backend, "CampaignOutcome Literal 을 읽지 못했다 — 센서가 공허하다"

    web = _web_compared_literals("outcome")
    assert web, "웹이 outcome 을 비교하는 곳을 찾지 못했다 — 센서가 공허하다"

    unknown = web - backend
    assert not unknown, (
        f"웹이 백엔드에 없는 값과 비교한다: {sorted(unknown)}. 계약값은 {sorted(backend)} 다."
    )


def test_grant_eligibility_literals_exist_in_the_backend_contract() -> None:
    """지원사업 요건 판정(C9).

    🔒 웹이 이 필드를 다루는 모양이 **둘**이다 — 직접 비교(`=== 'pass'`)와 조회표
       (`GRANT_ELIGIBILITY_TONE[…]`). C9 Phase 2 가 앞엣것을 뒤엣것으로 바꿨고, 그때
       비교만 세던 이 센서는 **추출 0건**이 됐다. 둘을 합쳐서 본다.
    """
    backend = _literal_members(_GRANTS, "MatchStatus")
    assert backend == {"pass", "fail", "unknown"}, (
        f"MatchStatus 가 {sorted(backend)} 로 바뀌었다 — 판정 문구를 함께 갱신하라"
    )

    tone = _web_record_keys(_FEATURE_VIEWS, "GRANT_ELIGIBILITY_TONE")
    assert tone, "요건 판정 색 표를 못 읽었다 — 이름이 바뀌었으면 이 센서도 따라가야 한다."
    web = _web_compared_literals("eligibility_status") | tone

    unknown = web - backend
    assert not unknown, (
        f"웹이 백엔드에 없는 값과 비교한다: {sorted(unknown)}. 계약값은 {sorted(backend)} 다."
    )
    # 🔒 세 값 전부에 색이 있어야 한다 — 빠진 값은 조회가 조용히 기본값으로 떨어진다.
    assert backend <= tone, f"색이 없는 판정 값: {sorted(backend - tone)}"


def test_the_sensor_actually_catches_a_wrong_literal() -> None:
    """🔒 양성 대조 — 이 검사가 무엇을 잡는지 스스로 증명한다.

    위 두 검사는 **집합 차집합**이라, 추출이 0건이면 공허하게 통과한다. 추출이 살아 있다는
    것은 위에서 `assert web` 로 막았고, 여기서는 *틀린 값이 실제로 걸리는지*를 확인한다.
    """
    backend = _literal_members(_FINANCE, "calculation_status")
    assert "calculated" not in backend, (
        "'calculated' 가 계약에 생겼다면 이 양성 대조를 다른 값으로 바꿔라"
    )
    assert {"calculated"} - backend == {"calculated"}
