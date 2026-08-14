"""근거.

설계서 12장 계약: 모든 evidence에 `source_uri` + `anchor` + `quote`가 필수다.
셋 중 하나라도 비면 ReviewGate가 `no_evidence`로 자동 기각한다(Phase 4).

여기서 형식을 강제해 두면, 게이트에 도달하기 전에 이미 절반이 걸러진다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.errors import MissingEvidenceAnchorError


@dataclass(frozen=True, slots=True)
class Evidence:
    """출처가 앵커까지 특정된 인용 한 조각."""

    source_uri: str
    """근거가 나온 곳. 법령 URL, 공고 URL, 내부 저장소 URI."""

    anchor: str
    """출처 안에서의 위치. 조·항 번호, 공고 항목번호."""

    quote: str
    """원문 발췌. 요약이 아니라 그대로."""

    observed_at: datetime | None = None
    """관측 시각. `None`이면 신선도를 확인할 수 없다는 뜻이고, stale로 취급된다."""

    def __post_init__(self) -> None:
        for field_name in ("source_uri", "anchor", "quote"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                msg = (
                    f"Evidence.{field_name}가 비었습니다. "
                    "출처 앵커 3종(source_uri/anchor/quote)은 전부 필수입니다(설계서 12장)."
                )
                raise MissingEvidenceAnchorError(msg)
