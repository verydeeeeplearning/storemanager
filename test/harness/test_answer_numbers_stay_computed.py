"""대화 답변의 **숫자는 모델이 만들지 않는다** — 봉인은 열렸고, 이것이 그 자리를 지킨다.

## ✅ 봉인은 2026-08-29 에 열렸다 (PLAN_60 P5.1 · PLAN_58 3.5)

그전까지 `AnswerStoreQueryUseCase` 는 포트를 **둘만** 받았고(`reader`·`classifier`) 답변
문장은 전부 계산된 값 위의 f-string 이었다. 환각 방어가 프롬프트가 아니라 **구조**로 서
있었던 셈이다. 지금은 `phrasing` 이 그 문장을 사람의 말로 다시 쓴다.

## 🔒 그런데 보장은 프롬프트로 옮겨 가지 않았다

순서가 바뀌었을 뿐 여전히 구조가 막는다:

| 그때 | 지금 |
|---|---|
| 모델은 문장을 만들지 못한다 | 모델은 **계산이 끝난 뒤에만** 문장을 만든다 |
| 숫자는 f-string 이 만든다 | 숫자는 **여전히** 계산이 만든다 |
| — | 다시 쓴 문장에 **인용 안 된 숫자가 있으면 버린다** |

이 파일이 그 셋을 고정한다. 🔴 **어느 하나라도 빠지면 환각 방어가 통째로 사라지고,
증상은 오류가 아니라 *"그럴듯한 문장"* 이라 아무도 말하지 않는다.**

## ⚠️ 이 파일이 빨개진다면

기능이 망가진 것이 아니라 **누군가 방어를 옮겼거나 없앴다**는 뜻이다. 옮겼다면 이
파일을 새 자리로 따라가게 고쳐라 — 지우지 마라.
"""

from __future__ import annotations

import ast
from pathlib import Path

_USE_CASE = Path("src/application/use_cases/answer_store_query.py")
_VERIFIER = Path("src/domain/services/numeric_citation.py")
_VERIFIER_TEST = Path("test/unit/domain/test_numeric_citation.py")

#: 이 유스케이스가 **가져도 되는** 포트.
#: 🔒 `phrasing` 이 여기 있는 것이 봉인이 열렸다는 사실 자체다 — 늘어나면 무엇이 더
#:    들어왔는지 확인하라(특히 *계산 앞*에 서는 것).
_ALLOWED_PORTS = {"StoreQueryReaderPort", "QueryIntentClassifierPort", "AnswerPhrasingPort"}


def _use_case_tree() -> ast.Module:
    return ast.parse(_USE_CASE.read_text(encoding="utf-8"))


def _use_case_class() -> ast.ClassDef:
    for node in ast.walk(_use_case_tree()):
        if isinstance(node, ast.ClassDef) and node.name == "AnswerStoreQueryUseCase":
            return node
    raise AssertionError("`AnswerStoreQueryUseCase` 를 못 찾았다 — 파서를 확인하라")


def _method(name: str) -> ast.FunctionDef:
    for node in _use_case_class().body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"`{name}` 을 못 찾았다 — 파서를 확인하라")


def test_the_use_case_holds_only_these_ports() -> None:
    """포트가 늘면 **무엇이 더 들어왔는지** 확인하게 만든다."""
    fields = {
        node.annotation.id
        for node in _use_case_class().body
        if isinstance(node, ast.AnnAssign) and isinstance(node.annotation, ast.Name)
    } | {
        node.annotation.left.id
        for node in _use_case_class().body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.annotation, ast.BinOp)
        and isinstance(node.annotation.left, ast.Name)
    }
    # 🔒 양성 대조 — 파싱이 빗나가 빈 집합이면 아래 비교가 공허하다.
    assert fields, "유스케이스의 포트 필드를 하나도 못 읽었다 — 파서를 확인하라"
    assert fields == _ALLOWED_PORTS, (
        f"대화 유스케이스의 의존이 바뀌었다: {sorted(fields)}\n기대: {sorted(_ALLOWED_PORTS)}"
    )


def test_the_model_never_stands_in_front_of_the_computation() -> None:
    """🚨 **본문 ①** — 문장 작성기는 숫자가 정해진 **뒤에만** 불린다.

    🔴 앞에 서면 *"근거 없는 숫자"* 가 다시 가능해진다. 그 배치는 타입으로는 똑같아
       보이고 테스트도 대부분 통과하므로, **호출 위치**를 직접 본다.
    """
    users = [
        node.name
        for node in _use_case_class().body
        if isinstance(node, ast.FunctionDef)
        and any(
            isinstance(inner, ast.Attribute)
            and inner.attr == "phrasing"
            and isinstance(inner.value, ast.Name)
            and inner.value.id == "self"
            for inner in ast.walk(node)
        )
    ]
    assert users == ["_phrase"], (
        f"`self.phrasing` 을 쓰는 메서드가 {users} 다 — `_phrase` 하나여야 한다. "
        "계산 경로 안에서 모델을 부르면 숫자가 모델을 거친다."
    )


def test_the_use_case_itself_drops_uncited_numbers() -> None:
    """🚨 **본문 ②** — 막는 자리는 어댑터가 아니라 여기다.

    ⚠️ 어댑터도 같은 검사를 하지만 그것은 **로그용**이다. 여기서 빠지면 검사하지 않는
       어댑터를 꽂는 순간 지어낸 숫자가 그대로 나간다.
    """
    phrase = ast.unparse(_method("_phrase"))
    assert "uncited_numbers" in phrase and "cited_numbers" in phrase, (
        "유스케이스가 인용 검증을 하지 않는다 — 어댑터에만 맡기면 보장이 아니다"
    )


def test_refusals_and_unknowns_are_never_rephrased() -> None:
    """🔒 **본문 ③** — 권한·부재에 대한 진술은 말투를 바꾸면 뜻이 바뀐다.

    *"권한이 없어요"* 가 *"곧 보여드릴게요"* 가 되면 점주는 기다린다.
    """
    phrase = ast.unparse(_method("_phrase"))
    assert "AnswerKind.ANSWER" in phrase, (
        "다시 쓰기가 답변 종류를 가리지 않는다 — 거절·UNKNOWN 까지 모델이 고쳐 쓴다"
    )


def test_the_citation_verifier_exists_and_is_guarded() -> None:
    """🔴 검증기 **자신**이 지켜지는지 본다.

    이 파일의 전신은 *"검증기가 아직 없다"* 를 등재하고 있었고, 그 등재를 지우기만 하고
    검증기를 지키는 테스트를 안 남기면 나중에 무력화돼도 조용하다.
    """
    assert _VERIFIER.exists(), f"{_VERIFIER} 가 없다 — 인용 검증기가 사라졌다"
    assert _VERIFIER_TEST.exists(), f"{_VERIFIER_TEST} 가 없다 — 검증기를 지키는 것이 없다"
    guard = _VERIFIER_TEST.read_text(encoding="utf-8")
    assert "test_a_fabricated_number_is_caught" in guard, (
        "검증기 테스트에서 **지어낸 숫자를 잡는지** 묻는 케이스가 사라졌다"
    )
    assert "test_rounding_is_not_citation" in guard, (
        "반올림을 인용으로 봐주기 시작하면 화면의 숫자와 대화의 숫자가 갈린다"
    )
