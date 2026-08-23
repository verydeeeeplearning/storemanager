"""캠페인 판정의 입력에 **공급자가 있는가** (PLAN_54 C7 Phase 6 · PLAN_14).

## 🔴 무엇이 있었나 (실측 2026-08-23)

`compose_campaign_opportunity` 는 열한 개의 입력을 받고 그중 둘에 전용 분기가 있다 —
`quiet_hours_blocked` → `quiet_hours_blocked` 사유, `budget_available` →
`budget_unavailable` 사유. 그런데 조회 경로가 그 둘을 **손으로 `False`·`True` 로**
실어 보내고 있었다. 즉 그 두 분기는 **production 에서 한 번도 발화할 수 없었다.**

이 레포가 이미 적어 둔 교훈 그대로다 — *"옵션 인자를 안 넘기면 '미설정' 이 아니라
**동작**이 된다"*. 여기서 그 동작은 관대한 쪽(막지 않음)이었고, 야간 발송 금지는
PLAN_14 가 명시한 guardrail 이다.

## 🔒 왜 어휘 센서로는 못 잡았나

`test_campaign_vocabulary_parity.py` 는 **함수를 직접 돌려** 모든 분기의 사유를
방출시킨다. 그 입력은 테스트가 만든 것이라 두 분기도 잘 발화한다 — 그래서 그 센서는
초록이었다. 어휘가 번역됐는지는 맞는 말이었고, **그 분기에 production 이 도달할 수
있는지**는 아무도 묻지 않았다. 사유 하나가 영원히 안 뜨는 것은 실패로 보이지 않는다.

## 이 파일이 하는 일

호출 **자리**를 AST 로 읽어, 인자마다 *"값이 계산돼 오는가"* 를 묻는다. 상수를 그대로
실으면 실패하고, 공급자가 없는 것이 사실이면 **이유와 함께 등재**해야 통과한다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_GROWTH = _ROOT / "src" / "infrastructure" / "api" / "growth.py"
_PLAN_BODY = "CampaignPlanBody"

#: 공급자가 **없는** 입력과 그 이유. 🔒 이유 없이 이름만 넣지 않는다.
#:
#: 여기 이름이 있다는 것은 *"그 분기는 지금 production 에서 발화하지 않는다"* 는
#: 선언이다. 공급자가 생기면 이 파일이 빨개지고, 그때 등재를 지우는 것이 그 작업의
#: 일부가 된다.
_NO_SUPPLIER: dict[str, str] = {
    "budget_available": (
        "기회 조회는 발송안보다 앞서 돌아서 예산 상한(CampaignOfferFactsDTO.budget_cap_krw)이"
        " 아직 존재하지 않고, 미리보기는 외부로 나가지 않아 비용이 0이다"
    ),
}


def _call() -> ast.Call:
    """`compose_campaign_opportunity(CampaignOpportunityInputs(...))` 의 안쪽 호출."""

    tree = ast.parse(_GROWTH.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "CampaignOpportunityInputs"
    ]
    assert len(calls) == 1, (
        f"`CampaignOpportunityInputs(...)` 호출을 {len(calls)}건 찾았다. 하나여야 이 검사가"
        " 의미를 갖는다 — 늘었으면 여기서도 전부 보게 고쳐라."
    )
    return calls[0]


def _module_constants() -> set[str]:
    """모듈 최상위에서 **리터럴에 묶인** 이름들."""

    tree = ast.parse(_GROWTH.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and isinstance(node.value, ast.Constant)
        ):
            names.add(node.target.id)
    return names


def _is_supplied(value: ast.expr) -> bool:
    """이 인자가 **계산돼 오는가**.

    🔴 처음에는 `not isinstance(value, ast.Constant)` 하나였는데, 그러면
       `_F10_PREVIEW_BUDGET_AVAILABLE` 같은 **이름 붙은 상수**가 "이름이니까 공급자가
       있다" 로 통과한다 — 뮤테이션으로 실측했다(등재를 지워도 초록이었다). 상수에
       이름을 붙이는 것은 좋은 일이지만 그것이 검사를 무력화하면 안 된다.
    """

    if isinstance(value, ast.Constant):
        return False
    if isinstance(value, ast.Name):
        return value.id not in _module_constants()
    return True


def test_every_decision_input_is_supplied_or_registered() -> None:
    """🔴 상수를 그대로 실으면 그 분기는 production 에서 죽는다."""

    call = _call()
    assert len(call.keywords) >= 11, (
        f"인자를 {len(call.keywords)}개만 찾았다 — 계약이 줄었거나 추출이 어긋났다."
    )
    bare = sorted(
        keyword.arg or "?"
        for keyword in call.keywords
        if not _is_supplied(keyword.value) and (keyword.arg or "") not in _NO_SUPPLIER
    )
    assert not bare, (
        f"상수를 그대로 싣는 입력: {bare}. 그 값이 좌우하는 분기는 production 에서 "
        "발화하지 않는다. 실제 값을 공급하거나, 공급자가 없는 것이 사실이면 "
        "**이유와 함께** `_NO_SUPPLIER` 에 등재하라."
    )


def test_the_registered_gaps_are_still_gaps() -> None:
    """🔒 반대 방향 — 공급자가 생겼는데 등재가 남아 있으면 그 등재가 거짓말이 된다.

    ⚠️ 여기서 "공급자가 생겼다" 는 **호출 자리가 계산된 값을 싣는다**는 뜻이다.
       이름 붙은 상수(`_F10_PREVIEW_BUDGET_AVAILABLE`)는 여전히 상수이므로,
       그 이름이 가리키는 대상이 상수 대입인지까지 본다.
    """

    supplied = [
        keyword.arg
        for keyword in _call().keywords
        if (keyword.arg or "") in _NO_SUPPLIER and _is_supplied(keyword.value)
    ]
    assert not supplied, (
        f"등재된 공백에 공급자가 생겼다: {supplied}. 잘된 일이다 — `_NO_SUPPLIER` 에서 "
        "지워라. 등재가 남아 있으면 그것이 거짓말이 된다."
    )


def test_the_quiet_hours_rule_lives_in_one_place() -> None:
    """🔴 시간 리터럴이 API 층에 다시 나타나면 규칙이 두 벌이 된다.

    두 벌이면 한쪽만 고쳐질 때 **읽기는 열려 있는데 쓰기만 막히는** 상태가 되고,
    화면은 그 차이를 설명하지 못한다. 실제로 그 상태였다.
    """

    tree = ast.parse(_GROWTH.read_text(encoding="utf-8"))
    body = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and node.name == _PLAN_BODY
        ),
        None,
    )
    assert body is not None, f"{_PLAN_BODY} 를 못 찾았다 — 이름이 바뀌었으면 센서도 옮겨라"

    # `hour` 를 비교하는 자리에 숫자가 직접 오면 안 된다.
    offenders = [
        ast.dump(node)
        for node in ast.walk(body)
        if isinstance(node, ast.Compare)
        and _mentions_hour(node)
        and any(isinstance(item, ast.Constant) for item in [node.left, *node.comparators])
    ]
    assert not offenders, (
        "발송 시간 규칙이 API 층에 다시 인라인으로 적혔다. "
        "`src/domain/services/campaign_send_window.py` 의 `hour_is_quiet` 를 써라."
    )

    # 🔒 양성 대조 — 도메인 함수를 실제로 부르고 있어야 위 검사가 의미를 갖는다.
    called = any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "hour_is_quiet"
        for node in ast.walk(body)
    )
    assert called, f"{_PLAN_BODY} 가 `hour_is_quiet` 를 부르지 않는다 — 규칙을 안 쓰고 있다"


def _mentions_hour(node: ast.Compare) -> bool:
    return any(
        isinstance(item, ast.Name) and "hour" in item.id
        for item in ast.walk(node)
        if isinstance(item, ast.Name)
    )


def test_the_candidate_window_has_one_source() -> None:
    """🔒 DTO 의 `Literal` 기본값과 도메인 상수가 같은 문자열이어야 한다.

    🔴 예전에는 후보 시간대가 **DTO 기본값으로만** 존재했고 판정은 그것을 보지 않았다.
       이제는 판정이 그 문자열을 파싱하므로, 둘이 갈리면 화면이 말하는 창과 판정이
       쓰는 창이 달라진다.
    """

    from src.domain.services.campaign_send_window import CAMPAIGN_CANDIDATE_WINDOW

    tree = ast.parse(_GROWTH.read_text(encoding="utf-8"))
    dto = next(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and node.name == "CampaignOpportunityDTO"
        ),
        None,
    )
    assert dto is not None, "CampaignOpportunityDTO 를 못 찾았다"
    field = next(
        (
            stmt
            for stmt in dto.body
            if isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "candidate_window"
        ),
        None,
    )
    assert field is not None, "candidate_window 필드를 못 찾았다"
    literals = {
        node.value
        for node in ast.walk(field)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert literals == {CAMPAIGN_CANDIDATE_WINDOW}, (
        f"DTO 가 말하는 후보 시간대 {sorted(literals)} 가 도메인 상수 "
        f"{CAMPAIGN_CANDIDATE_WINDOW!r} 와 다르다."
    )
