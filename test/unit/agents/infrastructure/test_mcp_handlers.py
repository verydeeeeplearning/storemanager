"""MCP 툴 사양 — 전송과 무관한 핸들러 코어.

MCP 서버(subprocess)는 이 사양을 얇게 감쌀 뿐이므로, 조회 로직은 여기서 InMemory로
hermetic 검증한다. in-process 툴과 **같은 핸들러 코어**를 쓰는지도 확인한다.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from langgraph.store.memory import InMemoryStore
from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.application.agents.use_cases.retrieve_observation import RetrieveObservationUseCase
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.external.clock import SystemClock
from src.infrastructure.agents.external.notifier import NullNotifier
from src.infrastructure.agents.mcp.handlers import build_retrieval_specs, build_signal_spec
from src.infrastructure.agents.mcp_client import store_os_http_config
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger, read_deliveries
from src.infrastructure.agents.persistence.observation_repo import StoreObservations
from src.infrastructure.agents.tools.retrieval import retrieval_tool_names
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL


def make_factory(store: InMemoryStore):  # type: ignore[no-untyped-def]
    def make(store_id):  # type: ignore[no-untyped-def]
        return RetrieveObservationUseCase(
            observations=StoreObservations(
                store=store, store_id=store_id, stale_sources=lambda: ()
            ),
            clock=SystemClock(),
            freshness=timedelta(hours=24),
        )

    return make


def seed_criteria(store: InMemoryStore, store_id: str) -> None:
    record = {
        "source_uri": "https://law.go.kr/x",
        "anchor": "제3조",
        "quote": "게시하여야 한다",
        "observed_at": datetime.now(UTC).isoformat(),
    }
    store.put(
        ("store", store_id),
        "/criteria/a.json",
        {"content": json.dumps(record, ensure_ascii=False), "encoding": "utf-8"},
    )


class TestRetrievalSpecs:
    def test_one_spec_per_catalog_entry(self) -> None:
        specs = build_retrieval_specs(make_factory(InMemoryStore()))
        assert {s.name for s in specs} == retrieval_tool_names()

    def test_handler_reads_the_injected_store(self) -> None:
        store = InMemoryStore()
        seed_criteria(store, "store-001")
        specs = build_retrieval_specs(make_factory(store))
        criteria = next(s for s in specs if s.name == "retrieve_criteria")
        assert criteria.run("store-001")["status"] == "found"

    def test_malformed_store_id_becomes_error_status_not_exception(self) -> None:
        specs = build_retrieval_specs(make_factory(InMemoryStore()))
        assert specs[0].run("bad/../id")["status"] == "error"


GOOD_SIGNAL_ARGS: dict[str, Any] = {
    "judgment_type": "eligibility",
    "criterion_source": "statutory",
    "claim": "영업시간 게시 의무 대상이다",
    "evidence": [
        {"source_uri": "https://law.go.kr/x", "anchor": "제3조", "quote": "게시하여야 한다"}
    ],
    "impact_score": 0.5,
    "store_id": "store-001",
    "case_id": "case-0001",
}


def make_emit(store: InMemoryStore) -> EmitSignalUseCase:
    """공유 store 위 원장에 배송을 남기는 유스케이스 — MCP 서버가 조립하는 것과 같은 모양."""
    return EmitSignalUseCase(
        notifier=NullNotifier(),
        ledger=StoreLedger(store),
        clock=SystemClock(),
        channel="console",
    )


class TestSignalSpec:
    def test_spec_name_matches_the_gate_tool_name(self) -> None:
        # 게이트는 이름으로 매칭한다 — 이름이 어긋나면 MCP 툴이 게이트를 우회한다.
        spec = build_signal_spec(make_emit(InMemoryStore()))
        assert spec.name == EMIT_SIGNAL_TOOL

    def test_handler_writes_a_delivery_to_the_shared_ledger(self) -> None:
        # MCP 경로도 원장에 배송을 남긴다 — in-process 경로와 같은 코어를 쓰기 때문.
        store = InMemoryStore()
        spec = build_signal_spec(make_emit(store))
        result = spec.run(**GOOD_SIGNAL_ARGS)
        assert result == {"status": "emitted", "case_id": "case-0001"}
        deliveries = list(read_deliveries(store, StoreId("store-001")))
        assert len(deliveries) == 1
        assert deliveries[0]["case_id"] == "case-0001"


class TestHttpConfig:
    def test_carries_server_key_and_streamable_http_url(self) -> None:
        conn = store_os_http_config("http://127.0.0.1:8000/mcp")["store-os"]
        assert conn["transport"] == "streamable_http"
        assert conn["url"] == "http://127.0.0.1:8000/mcp"

    def test_agent_side_config_carries_no_dsn(self) -> None:
        # 에이전트는 URL만 안다 — DSN(서버 소유)이 클라이언트 설정에 새어나오지 않는다.
        conn = store_os_http_config("http://host/mcp")["store-os"]
        assert "postgres" not in str(conn).lower()
