"""제품 표 → `agent_store` **production writer** (PLAN_60 P2.6 · 진단 A7).

## 🔴 여태 이 경로를 도는 production 코드가 0건이었다

`ObservationProjector`(쓰는 규칙)도 `observation_source`(읽는 곳)도 있는데, 둘을 이어
실제로 부르는 곳은 **시연 시드 하나뿐**이었다(실측 2026-08-29, AST). 그래서:

| 환경 | `agent_store` | 에이전트가 보는 것 |
|---|---|---|
| 시연 | 시드가 채운다 | 매장·점검·공고를 안다 |
| production | **빈다** | 도구가 `absent` 를 돌려주고 지시문이 *"알리지 않음"* 을 택한다 |

⚠️ **부재보다 나쁘다** — 같은 코드가 환경에 따라 다른 제품이 되고, 둘 다 조용하다
([[readers-without-a-writer]]).

## 🔒 기준(`CriterionFact`)은 **건드리지 않는다**

넷 중 셋만 제품 표에서 읽을 수 있다. 점검 기준은 표도 설정 화면도 아직 없고, 그 공백은
이미 등재돼 있다(`test_criteria_have_no_product_writer.py`). 그러니 여기서 빈 목록을
넘기면 시연·수동으로 넣은 기준을 **지운다** — 그래서 `criteria=None`(= 내 소관이 아니다)
을 넘긴다. `project()` 가 그 둘을 갈라 준다.

## 🔒 스코프를 들고 다닌다

RLS 는 예외가 아니라 **조용히 0행**을 준다. 스코프가 안 서면 빈 저장소가 성공적으로
만들어지고, 증상은 *"에이전트가 아무 말도 안 한다"* 하나뿐이다. 읽기와 쓰기가 **같은
스코프 객체**를 쓴다 — 따로 만들면 한쪽만 고쳤을 때 읽기는 0행인데 쓰기는 성공한다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.infrastructure.agents.persistence.observation_projection import ObservationProjector
from src.infrastructure.agents.persistence.observation_source import (
    read_manual_check_facts,
    read_notice_facts,
    read_store_facts,
)

__all__ = ["refresh_observations"]

ConnFactory = Callable[[], Any]


def refresh_observations(conn_factory: ConnFactory, *, scope: Any, store: Any) -> dict[str, int]:
    """제품 표의 사실을 `agent_store` 로 투영하고 **사실 수**를 돌려준다.

    🔒 **멱등이다.** `project` 는 키 기반 `put` 으로 전량 덮어쓰므로 몇 번을 돌려도 같은
    상태가 된다 — tick 마다 불러도 안전하다.

    🔒 **매장이 0곳이어도 예외를 내지 않는다.** 시드와 달리 여기서는 *"이 테넌트에 아직
    매장이 없다"* 가 정상이다(등록 전). 시드가 `SystemExit` 를 내는 것은 방금 12곳을
    심었기 때문이고, 그 전제가 여기에는 없다.

    ⚠️ 다만 **0을 조용히 넘기지는 않는다** — 돌려주는 개수로 호출자가 판단하게 한다.
    """
    stores = read_store_facts(conn_factory, scope=scope)
    if not stores:
        return {"profile": 0, "criteria": 0, "operations": 0, "notices": 0}

    return ObservationProjector(store).project(
        stores=stores,
        # 🔴 `[]` 가 아니라 `None` 이다 — 빈 목록은 기존 기준을 **지운다**(위 docstring).
        criteria=None,
        manual_checks=read_manual_check_facts(conn_factory, scope=scope),
        notices=read_notice_facts(conn_factory, scope=scope),
    )
