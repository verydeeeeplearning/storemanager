"""매장 프로필.

관측 1-A(매장 정합정보). 적격 축의 입력이다.

폐업·휴업한 매장에까지 알림이 나가면 그건 오적격이고, 설계서 13장이 가장 치명적이라고
표시한 지표가 바로 오적격률이다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from src.domain.agents.value_objects.ids import StoreId

_EMPTY: Mapping[str, str] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class StoreProfile:
    """적격 판정에 쓰이는 매장 사실."""

    store_id: StoreId

    business_types: frozenset[str] = field(default=frozenset())
    """업종 코드. 업종별 판정 규칙이 여기에 걸린다."""

    attributes: Mapping[str, str] = field(default=_EMPTY)
    """면적·좌석수 등 부가 사실. 값의 해석은 규칙이 한다."""

    active: bool = True
    """영업 중인가. 폐업·휴업이면 어떤 판정도 적격이 아니다."""
