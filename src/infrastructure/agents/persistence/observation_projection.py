"""제품 표 → 에이전트 관측 저장소 **단방향 투영**.

## 🔴 이것이 없는 동안 에이전트는 매장이 존재하지 않는다고 믿었다

`StoreObservations` · `StoreProfiles` 는 `agent_store` 를 읽는다. 그런데 그 네 접두사
(`/store/profile/` · `/store/criteria/` · `/store/operations/` · `/shared/notices/`)에
**쓰는 production 코드가 0건**이었다(실측 2026-08-25 · 2026-08-26 재확인, 표는 빈 상태).

결과가 예외가 아니라 **침묵**이라서 오래 갔다. 도구는 `absent` 를 돌려주고, 지시문은
그때 *"확인 불가 → 알리지 않음"* 을 택하도록 쓰여 있다. 즉 **설계대로 동작한 결과가
빈 화면**이었다([[readers-without-a-writer]]).

## 🔒 스토어는 사본이지 정본이 아니다

되돌려 쓰는 경로를 만들지 않는다. 만들면 제품 표와 에이전트 저장소 중 어느 쪽이
사실인지 아무도 모르게 된다.

## 🔒 `project()` 는 **전량 투영**이다 — 증분이 아니다

구획마다 문서 **하나**를 통째로 덮어쓴다. 사실 하나에 문서 하나를 만들면 제품에서
지운 것이 스토어에 남고, 에이전트가 **폐기된 기준으로 판정**한다.

⚠️ 그래서 일부만 넘겨 부르면 나머지가 **지워진다.** 부분 갱신이 필요해지면 구획별
메서드를 따로 열어라 — 이 함수에 "빈 목록은 무시" 를 더하지 마라. 그 순간 삭제를
표현할 방법이 사라지고, 위의 폐기-기준 문제가 조용히 돌아온다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final

from langgraph.store.base import BaseStore

from src.domain.agents.value_objects.ids import StoreId
from src.domain.services.korea_time import KST, kst_date
from src.infrastructure.agents.persistence import paths

__all__ = [
    "CriterionFact",
    "ManualCheckFact",
    "NoticeFact",
    "ObservationProjector",
    "StoreFact",
]

# 구획별 **단일** 문서 키. `split_route` 가 라우트 접두사를 떼고 남는 형태여야 한다
# (`/store/profile/` → `/profile/`). 🔒 조회기가 `startswith` 로 거르므로 접두사가
# 어긋나면 행은 쌓이는데 영원히 `absent` 다 — 그 조합이 가장 진단하기 어렵다.
_PROFILE_KEY: Final = f"{paths.split_route(paths.PROFILE_PREFIX)[1]}store.json"
_CRITERIA_KEY: Final = f"{paths.split_route(paths.CRITERIA_PREFIX)[1]}operations.json"
_OPERATIONS_KEY: Final = f"{paths.split_route(paths.OPERATIONS_PREFIX)[1]}manual-checks.json"
_NOTICES_KEY: Final = f"{paths.split_route(paths.NOTICES_PREFIX)[1]}collected.json"

_SHARED_NAMESPACE: Final[tuple[str, ...]] = ("shared",)


def _store_namespace(store_id: StoreId) -> tuple[str, ...]:
    return ("store", store_id.value)


@dataclass(frozen=True, slots=True)
class StoreFact:
    """판정 대상 매장. 이것이 없으면 `active=False` 라 어떤 판정도 나가지 않는다."""

    store_id: StoreId
    name: str
    business_types: tuple[str, ...] = ()
    attributes: dict[str, str] = field(default_factory=dict)
    active: bool = True


@dataclass(frozen=True, slots=True)
class CriterionFact:
    """매장이 지켜야 할 기준 한 줄.

    🔒 에이전트는 기준이 **없으면 행동하지 않는다**(`EXE01_INSTRUCTION`). 그러므로
    여기에 넣지 않은 규칙은 "지키지 않아도 되는 규칙" 이 아니라 **존재하지 않는 규칙**이다.
    """

    store_id: StoreId
    criterion_id: str
    title: str
    requirement: str
    source_uri: str
    effective_at: datetime


@dataclass(frozen=True, slots=True)
class ManualCheckFact:
    """사장님/직원이 실제로 제출한 점검 한 건.

    ⚠️ **제출된 것만** 담는다. "제출되지 않았다" 는 사실이 아니라 판정이고, 기준과
    대조해 에이전트가 도출한다 — 여기에 미제출 레코드를 넣으면 그 판정을 우리가
    대신 해 버리는 것이고, 그러면 *"AI 가 찾아냈다"* 가 거짓말이 된다.
    """

    store_id: StoreId
    manual_id: str
    received_at: datetime
    """서버가 찍은 수신 시각. **기한 판정은 이것으로 한다.**"""

    captured_at: datetime | None = None
    """클라이언트가 말한 촬영 시각. 인용문에만 싣고 **판정에 쓰지 않는다** —
    촬영 시각을 클라이언트가 정하면 마감 판정이 무의미해진다(`operations.py` 와 같은 이유)."""

    status: str = "submitted"
    """점주 판정(`PASS`·`INVALID`·`FAIL`) 또는 판정 전(`received`).

    🔒 `manual_checks.status` 하나만 읽으면 안 된다 — 판정은 별도 표에 쌓이고 원본은
       `received` 로 남는다. 미이행·재확인이 통째로 사라지고, 그것이 정확히 에이전트가
       재제출을 요청해야 할 대상이다.
    """


@dataclass(frozen=True, slots=True)
class NoticeFact:
    """수집된 외부 공고. 매장 무관 공용(`/shared/`)."""

    notice_id: str
    title: str
    summary: str
    source_uri: str
    observed_at: datetime


class ObservationProjector:
    """제품 사실을 에이전트가 읽는 모양으로 옮긴다."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def project(
        self,
        *,
        stores: Sequence[StoreFact],
        criteria: Sequence[CriterionFact] | None,
        manual_checks: Sequence[ManualCheckFact],
        notices: Sequence[NoticeFact],
    ) -> dict[str, int]:
        """전량 투영하고 **사실의 개수**를 돌려준다.

        문서 수가 아니라 사실 수를 세는 이유: 문서를 세면 언제나 4가 나와서 호출자가
        찍는 숫자가 아무 말도 하지 않는다.

        🔴 **`criteria=[]` 와 `criteria=None` 은 정반대다.**

        | 인자 | 뜻 | 결과 |
        |---|---|---|
        | `[]` | *"기준이 하나도 없다"* | 기존 기준을 **지운다** |
        | `None` | *"기준은 내 소관이 아니다"* | 기존 기준을 **그대로 둔다** |

        이 구분이 없으면 제품 writer 가 기준을 통째로 날린다 — 점검 기준에는 아직 제품
        표도 설정 화면도 없어서(`test_criteria_have_no_product_writer.py` 가 등재한 공백)
        읽어 올 곳이 없고, 그렇다고 빈 목록을 쓰면 시연 시드가 넣은 기준이 사라진다.
        ⚠️ 그 사고는 **조용하다** — 에이전트는 지시문대로 *"기준을 못 찾으면 그대로 두십시오"*
        를 택하고, 그것은 예외도 빈 배지도 아닌 정상 갈래다.

        Raises:
            ValueError: `stores` 에 없는 매장의 사실이 섞여 있을 때. 조용히 버리면
                그 매장의 점검이 통째로 사라지고, 증상은 *"에이전트가 아무 말도 안 한다"*
                하나뿐이라 원인에 닿을 수 없다.
        """
        known = {fact.store_id.value for fact in stores}
        _reject_unknown_stores(known, criteria or (), "criteria")
        _reject_unknown_stores(known, manual_checks, "manual_checks")

        counts = {"profile": 0, "criteria": 0, "operations": 0, "notices": 0}

        for store in stores:
            namespace = _store_namespace(store.store_id)
            self._put(namespace, _PROFILE_KEY, _profile_document(store))
            counts["profile"] += 1

            # 🔒 `None` 이면 **건드리지 않는다**(위 표). 여기서 빈 목록을 쓰면 제품
            #    writer 가 돌 때마다 시연·수동으로 넣은 기준이 사라진다.
            if criteria is not None:
                mine = [c for c in criteria if c.store_id == store.store_id]
                self._put(namespace, _CRITERIA_KEY, [_criterion_record(c) for c in mine])
                counts["criteria"] += len(mine)

            submitted = [m for m in manual_checks if m.store_id == store.store_id]
            self._put(namespace, _OPERATIONS_KEY, [_check_record(m) for m in submitted])
            counts["operations"] += len(submitted)

        self._put(_SHARED_NAMESPACE, _NOTICES_KEY, [_notice_record(n) for n in notices])
        counts["notices"] = len(notices)

        return counts

    def _put(self, namespace: tuple[str, ...], key: str, payload: Any) -> None:
        # 🔒 값의 모양은 `_to_evidence`/`_to_profile` 이 정한다: 본문은 **JSON 문자열**이고
        #    `content` 키 아래 있다. dict 를 그대로 넣으면 `json.loads` 가 죽는다.
        self._store.put(
            namespace,
            key,
            {"content": json.dumps(payload, ensure_ascii=False), "encoding": "utf-8"},
        )


def _reject_unknown_stores(
    known: set[str], facts: Sequence[CriterionFact | ManualCheckFact], label: str
) -> None:
    strays = sorted({f.store_id.value for f in facts} - known)
    if strays:
        msg = (
            f"{label} 에 `stores` 에 없는 매장이 있습니다: {strays}. "
            "투영은 `stores` 를 정본으로 삼습니다 — 같은 조회 범위로 읽어 넘기세요."
        )
        raise ValueError(msg)


def _profile_document(store: StoreFact) -> dict[str, Any]:
    return {
        "business_types": list(store.business_types),
        # 🔒 `_to_profile` 이 값을 `str()` 로 강제하므로 여기서 미리 맞춘다. 숫자를 넣으면
        #    읽는 쪽에서 조용히 문자열이 되어 왕복이 어긋난다.
        "attributes": {"매장명": store.name, **{k: str(v) for k, v in store.attributes.items()}},
        "active": store.active,
    }


def _criterion_record(criterion: CriterionFact) -> dict[str, str]:
    return {
        "source_uri": criterion.source_uri,
        "anchor": f"criterion:{criterion.criterion_id}",
        "quote": f"[기준] {criterion.title}: {criterion.requirement}",
        "observed_at": criterion.effective_at.isoformat(),
    }


def _check_record(check: ManualCheckFact) -> dict[str, str]:
    # ⚠️ 촬영 시각이 수신 시각과 다르면 **둘 다** 싣는다. 하나만 실으면 화면(촬영 시각으로
    #    정렬)과 에이전트(수신 시각으로 판정)가 서로 다른 시간을 말하면서 둘 다 옳게 된다 —
    #    시연에서 그 어긋남을 설명할 방법이 없다.
    shot = ""
    if check.captured_at is not None and check.captured_at != check.received_at:
        shot = f"(촬영 {_render_moment(check.captured_at)}) "
    return {
        "source_uri": f"storeos://store/{check.store_id.value}/operations",
        "anchor": f"manual-check:{check.manual_id}:{kst_date(check.received_at).isoformat()}",
        "quote": (
            f"[운영 기록] {check.manual_id} — {shot}{_render_moment(check.received_at)} 수신, "
            f"{_STATUS_LABELS.get(check.status, check.status)}"
        ),
        "observed_at": check.received_at.isoformat(),
    }


def _notice_record(notice: NoticeFact) -> dict[str, str]:
    return {
        "source_uri": notice.source_uri,
        "anchor": f"notice:{notice.notice_id}",
        "quote": f"[공고] {notice.title} — {notice.summary}",
        "observed_at": notice.observed_at.isoformat(),
    }


_STATUS_LABELS: Final[dict[str, str]] = {
    # 점주 판정(`manual_check_judgments.judgment`) — 화면이 쓰는 말과 같게 둔다.
    # 🔒 여기서 다른 낱말을 쓰면 에이전트의 인용문과 점검 현황 화면이 같은 사실을
    #    다른 이름으로 부른다. 점주는 그것을 **다른 사실**로 읽는다.
    "PASS": "통과",
    "INVALID": "재확인 필요",
    "FAIL": "미이행",
    # 판정 전. ⚠️ 통과가 아니다 — 아직 아무도 보지 않았다는 뜻이다.
    "received": "판정 전",
    "submitted": "제출됨",
}


def _render_moment(moment: datetime) -> str:
    """서울 달력의 날짜·시각.

    🔴 UTC 로 렌더하면 KST 00~09 시 제출이 **전날로 보인다.** 9시간만 틀리고 15시간은
    맞으므로 낮에 확인하면 영원히 정상이다([[timezone-boundary-defects]]).

    🔒 날짜는 `kst_date` 를 경유한다 — 자기 상수를 만들지 않기 위해서이기도 하고,
       tz 없는 시각을 거기서 거절하기 때문이기도 하다(조용히 UTC 로 가정하지 않는다).
    """
    day = kst_date(moment)
    clock = moment.astimezone(KST)
    return f"{day.month}월 {day.day}일 {clock:%H:%M}"
