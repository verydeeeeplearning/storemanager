"""CSV 셀의 수식 실행 방어.

점주가 입력한 문자열(메뉴 이름, 품목 코드, 메모 등)이 `=`, `+`, `-`, `@`, 탭, 캐리지 리턴으로
시작하면 표 계산 프로그램이 수식으로 실행할 수 있다. 파일을 세무 담당자나 공급사에 넘기는
경로에서는 그런 셀 앞에 작은따옴표를 붙여 문자열로만 읽히게 한다.

내려보내는 CSV를 만드는 모든 모듈이 이 함수를 쓴다. 가져오기(읽기) 쪽 값은 바꾸지 않는다.
"""

from __future__ import annotations

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: str) -> str:
    """수식으로 읽힐 수 있는 시작 문자를 무력화한 문자열을 돌려준다."""

    if value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value
