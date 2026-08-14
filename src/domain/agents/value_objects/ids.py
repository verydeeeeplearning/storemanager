"""식별자 값 객체.

`StoreId`는 `StoreBackend`의 namespace 튜플로, `CaseId`는 LangGraph의 `thread_id`로
그대로 흘러간다(설계서 8.1). 둘 다 신뢰 경계를 넘는 값이므로 생성 시점에 검증한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.domain.agents.errors import InvalidIdentifierError

_SAFE_IDENTIFIER = re.compile(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?\Z")
_MAX_LENGTH = 128


def _validate(raw: str, *, kind: str) -> str:
    if not isinstance(raw, str):
        msg = f"{kind}는 문자열이어야 합니다: {raw!r}"
        raise InvalidIdentifierError(msg)
    if len(raw) > _MAX_LENGTH:
        msg = f"{kind}가 너무 깁니다({len(raw)} > {_MAX_LENGTH}): {raw!r}"
        raise InvalidIdentifierError(msg)
    if not _SAFE_IDENTIFIER.match(raw):
        msg = (
            f"{kind}에 허용되지 않는 문자가 있습니다: {raw!r}. "
            "영숫자로 시작·끝나야 하며 내부에 '.', '_', '-'만 허용됩니다."
        )
        raise InvalidIdentifierError(msg)
    return raw


@dataclass(frozen=True, slots=True)
class StoreId:
    """매장 식별자. 모든 저장소 격리의 단위."""

    value: str

    def __post_init__(self) -> None:
        _validate(self.value, kind="StoreId")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class CaseId:
    """케이스 식별자. 대화 스레드 ID와 동일하다(설계서 8.1)."""

    value: str

    def __post_init__(self) -> None:
        _validate(self.value, kind="CaseId")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ActorId:
    """행위자 식별자. 점주·직원·전문가·시스템(배치)을 구분한다.

    런타임 컨텍스트로 주입되어 집행·승인 경계 판단의 주체가 된다.
    """

    value: str

    def __post_init__(self) -> None:
        _validate(self.value, kind="ActorId")

    def __str__(self) -> str:
        return self.value
