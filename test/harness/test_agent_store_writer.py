"""`agent_store` 관측 저장소의 **production writer** 를 지킨다 (PLAN_60 P2.6 · 진단 A7).

## 이 파일의 전신은 *공백 등재* 였다

`test_agent_store_writer_gap.py` 가 *"투영기를 부르는 production 코드가 0건"* 이라는
사실을 센서로 들고 있었다(2026-08-29 실측: `src/` 0 · `scripts/` 1 · `test/` 0).
그 공백이 특히 나빴던 이유는 **데모에서는 동작했기** 때문이다 — 유일한 호출자가 시연
시드라, 데모를 본 사람과 프로덕션을 쓰는 사람이 **같은 코드에서 다른 제품**을 봤다.

writer 가 생겨 그 센서가 빨개졌고, 그 센서 자신이 지시한 대로(*"등재를 지우고 대신 그
호출자를 지키는 테스트를 남겨라"*) 이 파일로 바뀌었다.

## 무엇을 지키나 — 전신이 지목한 4가지

| # | 확인 | 여기서 |
|---|---|---|
| 1 | 투영이 **전량**인가 (일부만 넘기면 나머지가 지워진다) | `criteria=None` ≠ `[]` |
| 2 | **되돌려 쓰는 경로**를 만들지 않았는가 (스토어는 사본이다) | writer 가 제품 표에 쓰지 않는다 |
| 3 | 테넌트 스코프가 붙었는가 | 읽기·쓰기가 **같은 scope** 를 받는다 |
| 4 | 호출자를 지키는 테스트 | production 조립을 AST 로 고정 |

🔒 그리고 **읽는 쪽이 아직 배선돼 있는가** 를 함께 본다. 없으면 공백이 "해결" 이 아니라
기능 소멸로 닫힌다.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence import observation_refresh
from src.infrastructure.agents.persistence.observation_projection import (
    ObservationProjector,
    StoreFact,
)
from test.support.composition_source import composition_source

_WRITER = "src/infrastructure/agents/persistence/observation_refresh.py"
_PROJECTOR_MODULES = ("observation_projection", "observation_source")
_SELF = ("observation_projection.py", "observation_source.py")

#: 🔒 시연 시드는 **production 이 아니다.** 여기 한 줄 더하는 것은 *"이 경로는 제품이
#: 아니다"* 라는 선언이므로, 늘릴 때는 왜인지 적어라.
_NOT_PRODUCTION = {"scripts/seed/seed_cheongsolro9_demo.py"}


def _importers(root: str) -> list[str]:
    """`root` 아래에서 투영기를 import 하는 모듈 (정의 파일 자신은 제외)."""
    found: list[str] = []
    for path in sorted(Path(root).rglob("*.py")):
        if "__pycache__" in path.parts or path.name in _SELF:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                parts = [
                    (node.module or ""),
                    *((node.module or "") + "." + a.name for a in node.names),
                ]
            elif isinstance(node, ast.Import):
                parts = [a.name for a in node.names]
            else:
                continue
            # 🔴 **부분 문자열로 세지 않는다.** `build_observation_projection_worker` 라는
            #    함수 이름이 `observation_projection` 을 **포함**해서, 그 함수를 import 하는
            #    Job 스크립트가 투영기 호출자로 잘못 잡혔다([[grep-shaped-conclusions]]).
            #    점으로 끊어 **모듈 경로 조각**으로만 맞춘다.
            segments = {seg for part in parts for seg in part.split(".")}
            if segments & set(_PROJECTOR_MODULES):
                found.append(path.as_posix())
                break
    return found


def _store_fact(store_id: str) -> StoreFact:
    return StoreFact(
        store_id=StoreId(store_id),
        name="청솔로9 성수점",
        business_types=("카페",),
        attributes={"region": "서울 성동구"},
        active=True,
    )


_TENANT_STORE = "22222222-2222-4222-8222-222222222222"


def test_the_production_writer_exists_and_is_the_only_one() -> None:
    """🚨 **A7 의 본문** — production 에 쓰는 쪽이 있다.

    🥇 이것이 빨개지면 writer 가 사라진 것이다. 그때 `agent_store` 는 프로덕션에서 **비고**,
    에이전트는 지시문대로 *"확인 불가 → 알리지 않음"* 을 택한다 — 예외도 빈 배지도 없다.
    """
    writers = [p for p in _importers("src") if p not in _NOT_PRODUCTION]
    assert writers == [_WRITER], (
        f"production 투영기 호출자 집합이 바뀌었다: {writers}\n"
        f"기대: [{_WRITER!r}]\n"
        "늘었다면 두 곳이 같은 저장소를 쓰는 것이니 순서·멱등을 확인하라. 줄었다면 "
        "A7 공백이 되돌아온 것이다."
    )


def test_the_scanner_actually_walks_the_tree() -> None:
    """🔒 양성 대조 — 스캐너가 0파일을 훑으면 위 단언이 **저절로** 통과한다."""
    modules = [p for p in Path("src").rglob("*.py") if "__pycache__" not in p.parts]
    assert len(modules) >= 200, f"`src/` 에서 {len(modules)}개만 봤다 — 스캐너를 확인하라"
    assert _importers("scripts") == sorted(_NOT_PRODUCTION), (
        "시연 시드의 투영기 호출 상태가 바뀌었다 — 스캐너나 `_NOT_PRODUCTION` 을 확인하라"
    )


def test_criteria_none_leaves_existing_criteria_and_empty_list_clears_them() -> None:
    """🚨 **전신의 확인 ①** — 일부만 넘겨 부르면 나머지가 지워지는 함정.

    🔴 제품 writer 는 점검 기준을 읽어 올 곳이 없다(표도 설정 화면도 아직 없다 —
    `test_criteria_have_no_product_writer.py` 가 등재한 공백). 그렇다고 빈 목록을 넘기면
    시연·수동으로 넣은 기준이 **사라진다.**

    ⚠️ 그 사고는 조용하다 — 에이전트는 기준을 못 찾으면 그대로 두는 것이 정상 갈래다.
    그래서 `None`(내 소관 아님)과 `[]`(하나도 없음)을 갈랐다.
    """
    from src.infrastructure.agents.persistence.observation_projection import CriterionFact

    store = InMemoryStore()
    stores = [_store_fact(_TENANT_STORE)]
    seeded = [
        CriterionFact(
            store_id=StoreId(_TENANT_STORE),
            criterion_id="c1",
            title="냉장고 온도",
            requirement="5도 이하",
            source_uri=f"storeos://store/{_TENANT_STORE}/criteria/c1",
            effective_at=datetime(2026, 8, 29, tzinfo=UTC),
        )
    ]
    projector = ObservationProjector(store)
    projector.project(stores=stores, criteria=seeded, manual_checks=[], notices=[])

    def _criteria() -> Any:
        import json

        # 🔒 네임스페이스·키를 **투영기에서 가져온다.** 여기서 문자열로 다시 적으면 그 둘이
        #    갈릴 때 이 테스트가 *"기준이 없다"* 로 조용히 통과한다
        #    ([[sync-list-cannot-count-itself]]).
        from src.infrastructure.agents.persistence.observation_projection import (
            _CRITERIA_KEY,
            _store_namespace,
        )

        item = store.get(_store_namespace(StoreId(_TENANT_STORE)), _CRITERIA_KEY)
        assert item is not None, "투영기가 기준 문서를 만들지 않았다 — 키·네임스페이스 확인"
        return json.loads(item.value["content"])

    assert len(_criteria()) == 1, "양성 대조 실패 — 기준이 애초에 안 심겼다"

    # 🔒 `None` — 건드리지 않는다.
    projector.project(stores=stores, criteria=None, manual_checks=[], notices=[])
    assert len(_criteria()) == 1, (
        "`criteria=None` 인데 기준이 사라졌다 — production writer 가 매 tick 마다 "
        "기준을 날린다는 뜻이다"
    )

    # 🔒 `[]` — 지운다. 이 대조가 없으면 위 단언이 *"무엇을 넘겨도 안 지워진다"* 와 같다.
    projector.project(stores=stores, criteria=[], manual_checks=[], notices=[])
    assert _criteria() == [], "`criteria=[]` 가 기준을 지우지 않는다 — 두 인자가 같아졌다"


def test_the_writer_passes_none_not_an_empty_list(monkeypatch: Any) -> None:
    """🚨 그 구분을 **writer 가 실제로 쓴다**.

    ⚠️ 위 테스트는 투영기의 성질만 본다. writer 가 `[]` 를 넘기면 그 성질은 아무 소용이 없다.
    """
    seen: dict[str, Any] = {}

    class _Projector:
        def __init__(self, store: Any) -> None:
            seen["store"] = store

        def project(self, **kwargs: Any) -> dict[str, int]:
            seen.update(kwargs)
            return {"profile": 1, "criteria": 0, "operations": 0, "notices": 0}

    monkeypatch.setattr(observation_refresh, "ObservationProjector", _Projector)
    monkeypatch.setattr(
        observation_refresh, "read_store_facts", lambda _f, **_k: [_store_fact(_TENANT_STORE)]
    )
    monkeypatch.setattr(observation_refresh, "read_manual_check_facts", lambda _f, **_k: [])
    monkeypatch.setattr(observation_refresh, "read_notice_facts", lambda _f, **_k: [])

    sentinel = object()
    observation_refresh.refresh_observations(lambda: None, scope=sentinel, store="the-store")

    assert seen["criteria"] is None, (
        f"writer 가 기준을 {seen['criteria']!r} 로 넘긴다 — `[]` 면 매 tick 마다 지운다"
    )
    assert seen["store"] == "the-store", "투영기가 주어진 store 를 쓰지 않는다"


def test_every_read_gets_the_same_scope(monkeypatch: Any) -> None:
    """🚨 **전신의 확인 ③** — 읽기 셋이 **같은 스코프**를 받는다.

    🔴 RLS 는 예외가 아니라 **조용히 0행**을 준다. 하나만 스코프를 놓치면 그 종류의 사실만
    사라지고, 증상은 *"에이전트가 점검 얘기를 안 한다"* 하나뿐이다.
    """
    scopes: list[Any] = []

    def _record(_factory: Any, *, scope: Any) -> list[Any]:
        scopes.append(scope)
        return [_store_fact(_TENANT_STORE)] if not scopes[:-1] else []

    monkeypatch.setattr(observation_refresh, "read_store_facts", _record)
    monkeypatch.setattr(observation_refresh, "read_manual_check_facts", _record)
    monkeypatch.setattr(observation_refresh, "read_notice_facts", _record)
    monkeypatch.setattr(
        observation_refresh,
        "ObservationProjector",
        lambda _s: type("P", (), {"project": lambda _self, **_k: {}})(),
    )

    sentinel = object()
    observation_refresh.refresh_observations(lambda: None, scope=sentinel, store=object())

    assert len(scopes) == 3, f"읽기가 3번 일어나지 않았다: {len(scopes)}"
    assert all(s is sentinel for s in scopes), "읽기마다 다른 스코프를 쓴다 — RLS 가 갈린다"


def test_no_store_means_no_projection_and_no_exception(monkeypatch: Any) -> None:
    """🔒 매장 0곳은 **정상**이다 — 등록 전 테넌트가 그렇다.

    ⚠️ 시연 시드는 여기서 `SystemExit` 를 낸다. 그것은 *방금 12곳을 심었다* 는 전제가
    있기 때문이고, production 에는 그 전제가 없다. 같은 0을 두 곳이 다르게 읽어야 한다.
    """
    monkeypatch.setattr(observation_refresh, "read_store_facts", lambda _f, **_k: [])

    def _boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("매장이 0곳인데 투영을 시도했다")

    monkeypatch.setattr(observation_refresh, "ObservationProjector", _boom)
    counts = observation_refresh.refresh_observations(lambda: None, scope=object(), store=object())
    assert counts == {"profile": 0, "criteria": 0, "operations": 0, "notices": 0}


def test_the_writer_never_writes_back_to_product_tables() -> None:
    """🚨 **전신의 확인 ②** — 스토어는 **사본**이지 정본이 아니다.

    🔴 양방향이 되면 제품 표와 에이전트 저장소 중 어느 쪽이 사실인지 아무도 모른다.
    writer 모듈에 쓰기 SQL 이 있으면 그 경계가 무너진 것이다.
    """
    source = Path(_WRITER).read_text(encoding="utf-8")
    forbidden = [word for word in ("INSERT", "UPDATE ", "DELETE", "UPSERT") if word in source]
    assert forbidden == [], (
        f"writer 에 제품 표 쓰기로 보이는 것이 있다: {forbidden}\n"
        "관측 저장소는 제품 표의 **사본**이다 — 되돌려 쓰면 정본이 둘이 된다."
    )


def test_the_job_entry_point_reaches_the_writer() -> None:
    """🚨 **전신의 확인 ④** — 무엇이 그 writer 를 부르는가.

    🔴 **처음엔 `/tick` 에 배선했다가 되돌렸다.** `test_donor_reachability.py` 가 *"투영은
    tick 안에서 돌 일이 아니다 — run 하나가 자기 사실을 만들어 자기가 읽으면 관측이 아니라
    자기충족"* 이라고 이미 적어 두고 있었다. 그리고 그 판단이 옳다 — tick 안에서 하면
    `StoreObservations` 의 `freshness_hours` 창과 `stale_sources`(*"수집이 3주 멈췄다"* 를
    잡는 장치)가 **통째로 죽은 코드**가 된다.

    🔒 그래서 사슬을 고정한다: 스크립트 → 빌더 → 워커 → writer. 어느 고리가 끊겨도
    관측은 조용히 비고, 증상은 *"에이전트가 아무 말도 안 한다"* 하나뿐이다.
    """
    entry = Path("scripts/workers/refresh_agent_observations.py")
    assert entry.exists(), (
        "관측 투영 Job 진입점이 없다 — writer 가 있어도 **아무도 부르지 않는다**. "
        "형제: `scripts/workers/run_dossier_worker.py`"
    )
    source = entry.read_text(encoding="utf-8")
    assert "build_observation_projection_worker" in source, (
        "진입점이 워커 빌더를 부르지 않는다 — 사슬의 첫 고리가 끊겼다"
    )

    composition = composition_source()
    assert "def build_observation_projection_worker(" in composition, (
        "워커 빌더가 없다 — 진입점이 부를 대상이 사라졌다"
    )
    # 🔒 빌더가 실제로 writer 에 닿는가. 이름만 맞고 속이 비면 사슬은 끊긴 것이다.
    assert "refresh_observations" in composition, (
        "빌더가 `refresh_observations` 를 부르지 않는다 — 워커가 아무것도 옮기지 않는다"
    )


def test_the_readers_are_still_wired() -> None:
    """🔒 공백이 *"읽는 쪽마저 사라져서"* 닫히지 않도록.

    🔴 이게 없으면 누가 `StoreObservations` 배선을 걷어내도 위 테스트들이 초록이다 —
    그리고 그건 A7 이 해결된 것이 아니라 **기능이 사라진 것**이다.
    """
    wired = [
        path.as_posix()
        for path in Path("src").rglob("*.py")
        if "__pycache__" not in path.parts
        and "StoreObservations" in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert len(wired) >= 2, f"관측 읽기 배선이 {len(wired)}곳뿐이다: {wired}"
