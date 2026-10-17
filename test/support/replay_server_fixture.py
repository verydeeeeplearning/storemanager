"""실제 C07 로컬 서버 시험 조립. 모델·읽기 원천은 합성, 멤버십·사용 이력은 PG입니다."""

import json
import os
from datetime import UTC, datetime
from typing import Any

import psycopg
from langgraph.store.memory import InMemoryStore
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.readonly_replay import build_readonly_replay_graph
from src.infrastructure.evaluation.agent_server import auth as auth
from src.infrastructure.evaluation.agent_server import configure_replay_server
from src.infrastructure.evaluation.agent_server import make_graph as make_graph
from src.infrastructure.evaluation.replay_auth import ReplayAuthorizer, ReplaySource
from src.infrastructure.evaluation.replay_ledger import PostgresReplayGrantLedger
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.unit.evaluation.test_readonly_replay import Reads, _read_tools

source = ReplaySource(**json.loads(os.environ["STOREOS_REPLAY_TEST_SOURCE"]))
ledger = PostgresReplayGrantLedger(
    lambda: psycopg.connect(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN",
            "postgresql://postgres:postgres@127.0.0.1:1/storeos_plan71_eval_unconfigured",
        )
    )
)
ledger.initialize()
authorizer = ReplayAuthorizer(
    key=os.environ["STOREOS_REPLAY_GRANT_KEY"].encode(),
    access=PostgresManagerConversationAccess(
        lambda: psycopg.connect(
            os.environ.get(
                "STOREOS_TEST_APP_DSN",
                "postgresql://app:app@127.0.0.1:1/storeos_plan71_eval_unconfigured",
            )
        )
    ),
    ledger=ledger,
    clock=lambda: datetime.now(UTC),
)


def resolve_source(run_id: str) -> ReplaySource:
    if run_id != source.run_id:
        raise PermissionDenied("unknown synthetic replay source")
    return source


def provide(config: Any, authority: Any, check: Any) -> Any:
    def profile(store: Any) -> dict[str, Any]:
        if store.value != authority.store_id:
            raise PermissionDenied("replay context belongs to another store")
        return {"menu": [], "sources": []}

    reads = Reads()
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_margin_evidence", {}),
            final_message("합성 원천을 확인했습니다."),
        ]
    )
    graph = build_readonly_replay_graph(
        build_container(store=InMemoryStore()),
        model=model,
        read_tools=_read_tools(reads),
        authority_check=check,
        profile_loader=profile,
    ).graph
    return graph


configure_replay_server(
    authorizer=authorizer, source_resolver=resolve_source, graph_provider=provide
)
