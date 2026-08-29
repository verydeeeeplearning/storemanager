"""Composition root."""

import json
from datetime import UTC, datetime

import pytest
import src.infrastructure.agents.config.container as container_module
from deepagents.backends.utils import create_file_data
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.persistence import paths
from src.infrastructure.agents.persistence.backend import searcher_permissions
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.agents.tools.retrieval import retrieval_tool_names


class TestBuildContainer:
    def test_wires_backend_routes(self) -> None:
        container = build_container(store=InMemoryStore())
        assert set(container.backend.routes) == set(paths.ROUTED_PREFIXES)

    def test_denies_agent_writes_to_ledger_and_shared(self) -> None:
        container = build_container(store=InMemoryStore())
        denied = {
            path for rule in container.permissions if rule.mode == "deny" for path in rule.paths
        }
        assert f"{paths.LEDGER_PREFIX}**" in denied
        assert f"{paths.SHARED_PREFIX}**" in denied

    def test_uses_the_injected_store(self) -> None:
        store = InMemoryStore()
        assert build_container(store=store).store is store

    def test_propagates_the_self_review_constraint(self) -> None:
        # 설계서 7.1 위반은 조립 시점에 터져야 한다. 런타임까지 가면 늦다.
        with pytest.raises(ValidationError):
            build_container(
                settings=Settings(analyst_model="deepseek:x", review_model="deepseek:x")
            )


class TestRetrievalWiring:
    def test_builds_one_tool_per_catalog_entry(self) -> None:
        container = build_container(store=InMemoryStore())
        assert {t.name for t in container.retrieval_tools} == retrieval_tool_names()

    def test_tenant_scope_covers_every_store_scoped_tool(self) -> None:
        # 목록이 어긋나면 어떤 툴은 스코프 주입 없이 지나간다.
        # online 툴은 모두 스코프 대상이어야 한다(부분집합). execute는 concierge가 더하므로
        # 스코프 대상이 online보다 넓다 — TenantScope는 실제 호출된 툴에만 주입하니 무해하다.
        container = build_container(store=InMemoryStore())
        assert {t.name for t in container.online_tools} <= container.tenant_scope.tool_names

    def test_execute_is_store_scoped_for_concierge(self) -> None:
        # execute도 매장 스코프다 — concierge가 이 툴을 더할 때 store_id가 주입돼야 한다.
        container = build_container(store=InMemoryStore())
        assert EXECUTE_TOOL in container.tenant_scope.tool_names

    def test_online_tools_are_retrieval_plus_signal(self) -> None:
        container = build_container(store=InMemoryStore())
        assert {t.name for t in container.online_tools} == (
            {t.name for t in container.retrieval_tools} | {container.signal_tool.name}
        )

    def test_freshness_window_comes_from_settings(self) -> None:
        store = InMemoryStore()
        container = build_container(settings=Settings(freshness_hours=48), store=store)
        assert container.settings.freshness_hours == 48

    def test_wired_tools_read_through_the_injected_store(self) -> None:
        # 조립이 끝난 툴이 실제로 그 스토어를 읽는지 확인한다. 배선이 어긋나면
        # 언제나 absent가 나오고, 그건 "없음"으로 오판된다.
        store = InMemoryStore()
        record = {
            "source_uri": "https://law.go.kr/x",
            "anchor": "제3조",
            "quote": "게시하여야 한다",
            "observed_at": datetime.now(UTC).isoformat(),
        }
        store.put(
            ("store", "store-001"),
            "/criteria/a.json",
            dict(create_file_data(json.dumps(record, ensure_ascii=False))),
        )

        container = build_container(store=store)
        tool = next(t for t in container.retrieval_tools if t.name == "retrieve_criteria")

        assert tool.invoke({"store_id": "store-001"})["status"] == "found"

    def test_catalog_entry_without_a_path_fails_at_assembly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 경로 없는 카탈로그 항목은 런타임에 조용히 빈 결과를 낸다. 조립에서 막는다.
        monkeypatch.setattr(
            container_module, "catalog_keys_without_paths", lambda: frozenset({"orphan"})
        )
        with pytest.raises(RuntimeError, match="orphan"):
            build_container(store=InMemoryStore())


class TestSearcherPermissions:
    def test_searcher_may_write_shared_cache(self) -> None:
        allowed = {
            path for rule in searcher_permissions() if rule.mode == "allow" for path in rule.paths
        }
        assert f"{paths.SHARED_PREFIX}**" in allowed

    def test_searcher_still_cannot_write_the_ledger(self) -> None:
        denied = {
            path for rule in searcher_permissions() if rule.mode == "deny" for path in rule.paths
        }
        assert f"{paths.LEDGER_PREFIX}**" in denied

    def test_shared_allow_precedes_ledger_deny_so_matching_is_unambiguous(self) -> None:
        # _check_fs_permission은 첫 매칭 규칙을 쓴다. 두 규칙의 경로가 겹치지 않아야 한다.
        rules = searcher_permissions()
        assert {p for rule in rules for p in rule.paths} == {
            f"{paths.SHARED_PREFIX}**",
            f"{paths.LEDGER_PREFIX}**",
        }
