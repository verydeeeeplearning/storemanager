"""조회 툴 — 판정 카탈로그에서 생성된다.

설계서 6장: LLM이 질의를 지어내면 매장 스코프 보장이 깨진다. 그래서 조회 가능한
것은 카탈로그에 선언된 것뿐이고, 툴 목록도 카탈로그에서 나온다.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore
from src.application.agents.services.catalog import JUDGMENT_CATALOG
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.external.clock import SystemClock
from src.infrastructure.agents.persistence.observation_repo import StoreObservations
from src.infrastructure.agents.tools.retrieval import (
    build_retrieval_tools,
    retrieval_tool_name,
    retrieval_tool_names,
)

from src.application.agents.use_cases.retrieve_observation import (  # isort: skip
    RetrieveObservationUseCase,
)

STORE_A = StoreId("store-001")

RECORD = {
    "source_uri": "https://law.go.kr/x",
    "anchor": "제3조 제1항",
    "quote": "영업시간을 게시하여야 한다",
}


def make_use_case_factory(
    store: InMemoryStore, freshness_hours: int = 24
) -> Callable[[StoreId], RetrieveObservationUseCase]:
    def factory(store_id: StoreId) -> RetrieveObservationUseCase:
        return RetrieveObservationUseCase(
            observations=StoreObservations(
                store=store, store_id=store_id, stale_sources=lambda: ()
            ),
            clock=SystemClock(),
            freshness=timedelta(hours=freshness_hours),
        )

    return factory


def seed(store: InMemoryStore, key: str, observed_at: str | None) -> None:
    from deepagents.backends.utils import create_file_data

    payload = {**RECORD, "observed_at": observed_at}
    store.put(
        ("store", STORE_A.value),
        key,
        dict(create_file_data(json.dumps(payload, ensure_ascii=False))),
    )


def tool_by_name(tools: list[BaseTool], name: str) -> BaseTool:
    return next(t for t in tools if t.name == name)


class TestToolsComeFromTheCatalog:
    def test_one_tool_per_catalog_entry(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        assert len(tools) == len(JUDGMENT_CATALOG)

    def test_tool_names_are_derived_from_catalog_keys(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        assert {t.name for t in tools} == retrieval_tool_names()

    def test_tool_names_helper_stays_in_sync_with_the_catalog(self) -> None:
        # 미들웨어가 이 목록으로 스코프 주입 대상을 고른다. 손으로 관리하면 어긋난다.
        assert retrieval_tool_names() == {retrieval_tool_name(k) for k in JUDGMENT_CATALOG}

    def test_every_tool_description_carries_the_catalog_description(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        for entry in JUDGMENT_CATALOG.values():
            assert (
                entry.description in tool_by_name(tools, retrieval_tool_name(entry.key)).description
            )

    def test_there_is_no_tool_outside_the_catalog(self) -> None:
        assert all(name.startswith("retrieve_") for name in retrieval_tool_names())


class TestToolResults:
    def test_returns_found_with_items(self) -> None:
        store = InMemoryStore()
        seed(store, "/criteria/a.json", datetime.now(UTC).isoformat())
        tools = build_retrieval_tools(make_use_case_factory(store))

        result = tool_by_name(tools, "retrieve_criteria").invoke({"store_id": STORE_A.value})

        assert result["status"] == "found"
        assert result["triggers_search"] is False
        assert result["items"][0]["anchor"] == "제3조 제1항"

    def test_exhaustive_empty_returns_absent_and_does_not_trigger_search(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        result = tool_by_name(tools, "retrieve_criteria").invoke({"store_id": STORE_A.value})
        assert result["status"] == "absent"
        assert result["triggers_search"] is False

    def test_best_effort_empty_returns_unknown_and_triggers_search(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        result = tool_by_name(tools, "retrieve_external_notice").invoke({"store_id": STORE_A.value})
        assert result["status"] == "unknown"
        assert result["triggers_search"] is True

    def test_stale_items_trigger_search_but_still_return_what_was_found(self) -> None:
        store = InMemoryStore()
        seed(store, "/criteria/a.json", (datetime.now(UTC) - timedelta(days=30)).isoformat())
        tools = build_retrieval_tools(make_use_case_factory(store))

        result = tool_by_name(tools, "retrieve_criteria").invoke({"store_id": STORE_A.value})

        assert result["status"] == "stale"
        assert result["triggers_search"] is True
        assert len(result["items"]) == 1

    def test_items_carry_the_three_required_anchors(self) -> None:
        store = InMemoryStore()
        seed(store, "/criteria/a.json", datetime.now(UTC).isoformat())
        tools = build_retrieval_tools(make_use_case_factory(store))

        item = tool_by_name(tools, "retrieve_criteria").invoke({"store_id": STORE_A.value})[
            "items"
        ][0]

        assert set(item) >= {"source_uri", "anchor", "quote"}


class TestScopeArgument:
    def test_store_id_is_a_declared_argument_so_middleware_can_inject_it(self) -> None:
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        for tool in tools:
            assert "store_id" in tool.args

    def test_rejects_an_identifier_that_could_escape_the_namespace(self) -> None:
        # 미들웨어가 항상 덮어쓰지만, 툴 자체도 스스로를 지킨다.
        tools = build_retrieval_tools(make_use_case_factory(InMemoryStore()))
        result = tool_by_name(tools, "retrieve_criteria").invoke({"store_id": "../other"})
        assert result["status"] == "error"
