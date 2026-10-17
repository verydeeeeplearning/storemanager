"""P71-F027 유스케이스: 세무 담당자 전달 파일 만들기.

읽기만 한다. 파일을 만들어 돌려줄 뿐 어디에도 보내지 않으며, 전달은 점주가 직접 한다.
권한과 트랜잭션은 `TaxHandoffSource` 구현이 책임진다.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.tax_handoff import TaxHandoffActor, TaxHandoffSource
from src.domain.services.korea_time import kst_date
from src.domain.services.tax_handoff import (
    TaxHandoff,
    build_handoff,
    render_csv,
    validate_period,
)

_BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class TaxHandoffFile:
    handoff: TaxHandoff
    file_name: str
    content_bytes: bytes
    content_sha256: str

    @property
    def byte_size(self) -> int:
        return len(self.content_bytes)


class TaxHandoffService:
    def __init__(self, source: TaxHandoffSource, *, clock: Callable[[], datetime]) -> None:
        self._source = source
        self._clock = clock

    def build(
        self,
        actor: TaxHandoffActor,
        *,
        store_id: str,
        period_start: date,
        period_end: date,
    ) -> TaxHandoffFile:
        validate_period(period_start, period_end)
        if period_end > kst_date(self._clock()):
            raise InvalidValue("tax handoff period must not include days that have not happened")
        source = self._source.load(
            actor, store_id=store_id, period_start=period_start, period_end=period_end
        )
        handoff = build_handoff(source)
        # 표 계산 프로그램이 한글을 깨뜨리지 않도록 BOM을 붙인다. 해시는 내려받는 바이트 기준이다.
        content = _BOM + render_csv(handoff).encode("utf-8")
        return TaxHandoffFile(
            handoff=handoff,
            file_name=f"tax-handoff-{period_start.isoformat()}_{period_end.isoformat()}.csv",
            content_bytes=content,
            content_sha256=hashlib.sha256(content).hexdigest(),
        )
