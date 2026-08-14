"""매장 프로필 어댑터.

`/store/profile/` 아래 문서를 읽어 적격 축의 입력을 만든다.

프로필이 없을 때가 문제다. 없다고 `active=True`로 가정하면 등록되지 않은 매장에
알림이 나가고, 그것이 오적격이다(설계서 13장에서 가장 치명적인 지표).
그래서 **없으면 비활성으로 본다** — 판정이 나가지 않는 쪽으로 기운다.
"""

from __future__ import annotations

import json
from typing import Any

from langgraph.store.base import BaseStore

from src.domain.agents.entities.store_profile import StoreProfile
from src.domain.agents.errors import MalformedObservationError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence import paths

_PROFILE_KEY_PREFIX = paths.split_route(paths.PROFILE_PREFIX)[1]


class StoreProfiles:
    """`StoreProfilePort` 구현."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def get(self, store_id: StoreId) -> StoreProfile:
        for item in self._store.search(("store", store_id.value)):
            if not item.key.startswith(_PROFILE_KEY_PREFIX):
                continue
            return _to_profile(store_id, item.key, item.value.get("content", ""))
        # 프로필이 없으면 판정 대상이 아니다. 모르는 매장에 알림을 보내지 않는다.
        return StoreProfile(store_id=store_id, active=False)


def _to_profile(store_id: StoreId, key: str, content: str) -> StoreProfile:
    try:
        payload: Any = json.loads(content)
    except json.JSONDecodeError as exc:
        msg = f"매장 프로필을 JSON으로 읽을 수 없습니다: {key} ({exc})"
        raise MalformedObservationError(msg) from exc

    if not isinstance(payload, dict):
        msg = f"매장 프로필이 객체가 아닙니다: {key}"
        raise MalformedObservationError(msg)

    raw_types = payload.get("business_types") or []
    if not isinstance(raw_types, list):
        msg = f"business_types는 배열이어야 합니다: {key}"
        raise MalformedObservationError(msg)

    attributes = payload.get("attributes") or {}
    if not isinstance(attributes, dict):
        msg = f"attributes는 객체여야 합니다: {key}"
        raise MalformedObservationError(msg)

    return StoreProfile(
        store_id=store_id,
        business_types=frozenset(str(t) for t in raw_types),
        attributes={str(k): str(v) for k, v in attributes.items()},
        active=bool(payload.get("active", True)),
    )
