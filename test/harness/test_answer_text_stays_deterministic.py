"""대화 답변의 **숫자는 모델이 만들지 않는다** — 봉인 센서 (PLAN_60 P5.1·P5.2).

## 무엇이 봉인돼 있나

`QueryIntentClassifierPort` 의 docstring 이 못박았다:

> 🔒 **여기까지가 모델의 일이다.** 숫자와 문장은 조회 결과에서 결정론적으로 만든다 —
> 그래야 답에 들어간 수치가 *반드시* 계산된 것이 된다(근거 없는 단정이 구조적으로 불가).

`AnswerStoreQueryUseCase` 는 포트를 **둘만** 받는다 — `reader`(조회)와
`classifier`(의도 분류). 모델 게이트웨이는 **없다.** 답변 문장은 전부 계산된 값 위의
f-string 이다. 즉 환각 방어가 프롬프트가 아니라 **구조**로 서 있다.

## 🔴 그런데 그 구조를 지키는 테스트가 0건이었다

실측(2026-08-29): 봉인을 언급하는 `src/` 파일은 5개인데 **`test/` 는 0개**. 그리고
계획서가 경고한 **숫자 인용 검증기도 아직 없다**(전 트리 0건).

⚠️ 그래서 지금 누가 P5.1(*"봉인 해제"*)을 하면서 P5.2(*"숫자 인용 검증기를 같은
커밋에"*)를 잊으면, **환각 방어가 함께 사라지고 아무도 말하지 않는다.** 계획서의 그
경고는 산문이라 아무것도 강제하지 않는다([[산문 규칙은 가드가 아니다]]).

## 이 파일이 하는 일

봉인을 **닫아 두는 것이 아니라**, 여는 순간 **무엇이 함께 와야 하는지**를 말한다.
P5 는 열려야 하는 기능이다 — 막는 것이 목적이 아니다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_USE_CASE = Path("src/application/use_cases/answer_store_query.py")

#: 이 유스케이스가 **가져도 되는** 포트. 모델을 부르는 것은 여기 없다.
_ALLOWED_PORTS = {"StoreQueryReaderPort", "QueryIntentClassifierPort"}

#: 모델 텍스트 생성을 뜻하는 이름들. 하나라도 유스케이스에 들어오면 봉인이 열린 것이다.
_MODEL_TEXT_MARKERS = ("ModelGateway", "ModelGatewayPort", "generate", "complete_text")


def _use_case_class() -> ast.ClassDef:
    tree = ast.parse(_USE_CASE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "AnswerStoreQueryUseCase":
            return node
    raise AssertionError("`AnswerStoreQueryUseCase` 를 못 찾았다 — 파서를 확인하라")


def test_the_use_case_holds_only_query_ports() -> None:
    """🚨 **봉인 본문** — 이 유스케이스는 모델에게 문장을 시키지 않는다.

    🥇 **이것이 빨개진다고 잘못된 것은 아니다.** P5 는 LLM 실답변을 여는 단계이고,
    여는 것이 목표다. 다만 **혼자 열려서는 안 된다** — 아래를 함께 확인하라:

      1. 🔴 **숫자 인용 검증기가 같은 커밋에 있는가** (PLAN_60 P5.2). 없으면 환각 방어가
         함께 사라진다 — 모델이 만든 문장의 모든 수치가 계산된 값으로 되짚혀야 한다.
      2. 검증기에 **뮤테이션 1회** — 없는 숫자를 심어 빨개지는지.
      3. 대화 경로 지출이 **월 예산에 쌓이는가** (P5.3).
      4. 이 파일의 봉인 설명을 *"열렸고, 대신 무엇이 지키는가"* 로 고쳐 적어라.
    """
    fields = {
        node.annotation.id
        for node in _use_case_class().body
        if isinstance(node, ast.AnnAssign) and isinstance(node.annotation, ast.Name)
    }
    # 🔒 양성 대조 — 파싱이 빗나가 빈 집합이면 아래 비교가 공허하다.
    assert fields, "유스케이스의 포트 필드를 하나도 못 읽었다 — 파서를 확인하라"
    assert fields == _ALLOWED_PORTS, (
        f"대화 유스케이스의 의존이 바뀌었다: {sorted(fields)}\n"
        f"기대: {sorted(_ALLOWED_PORTS)}\n"
        "모델을 부르는 포트가 들어왔다면 **봉인이 열린 것**이다 — docstring 의 4가지를 확인하라."
    )


def test_no_model_text_generation_leaks_into_the_use_case() -> None:
    """이름으로도 한 번 더 본다 — 포트 이름을 바꿔 우회하는 경로를 막는다.

    ⚠️ 필드 타입만 보면 `reader: StoreQueryReaderPort` 뒤에 모델이 숨어도 통과한다.
    소스 전체에서 모델 텍스트 생성의 흔적을 함께 확인한다.
    """
    source = _USE_CASE.read_text(encoding="utf-8")
    # 🔒 docstring 의 설명문에는 "모델" 이 정당하게 나온다 — **식별자**만 본다.
    tree = ast.parse(source)
    names = {
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(tree)
        if isinstance(node, (ast.Name, ast.Attribute))
    }
    leaked = sorted(marker for marker in _MODEL_TEXT_MARKERS if marker in names)
    assert leaked == [], (
        f"대화 유스케이스에 모델 텍스트 생성 흔적이 있다: {leaked}\n"
        "P5.2 — 숫자 인용 검증기를 **같은 커밋에** 넣었는지 확인하라."
    )


def test_the_citation_verifier_gap_is_registered() -> None:
    """🔴 **아직 없는 것을 등재한다** — 숫자 인용 검증기.

    🥇 이것이 빨개지면 검증기가 생겼다는 뜻이다. 그때 할 일: 이 등재를 지우고, 대신
    **검증기 자신을 지키는 테스트**(없는 숫자를 심으면 빨개지는가)를 남겨라.

    ⚠️ 등재를 지우기만 하고 그 테스트를 안 남기면, 검증기가 나중에 무력화돼도 조용하다.
    """
    hits = [
        path.as_posix()
        for root in ("src", "test")
        for path in Path(root).rglob("*.py")
        if "__pycache__" not in path.parts
        and path.name != Path(__file__).name
        and "numeric_citation" in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert hits == [], (
        f"숫자 인용 검증기로 보이는 것이 생겼다: {hits}\n"
        "이 등재를 지우고 **검증기를 지키는 테스트**로 바꿔라 — 없는 숫자를 심었을 때 "
        "빨개지는지(뮤테이션 1회)."
    )
