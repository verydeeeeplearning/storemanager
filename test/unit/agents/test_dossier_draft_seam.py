"""초안은 참조로만 돌아온다 (PLAN_46 Phase 5.3).

0033은 `deep_agent_results`에 **본문을 넣지 않는다** — content-addressed 참조·digest·
bounded usage·provenance만 받는다. 본문이 Postgres에 들어가면 매장 데이터가 감사 테이블에
평문으로 쌓이고, 보존·파기 정책이 두 곳으로 갈린다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft

_JOB = {
    "tenant_id": "t-1",
    "job_id": "j-1",
    "input_ref": "dossier-input:sha256:abc",
    "context_projection": {"facts": [{"fact_ref": "safe-fact:1"}]},
}


class _Storage:
    def __init__(self) -> None:
        self.puts: list[tuple[str, bytes, str]] = []

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        self.puts.append((key, data, content_type))
        return key

    def get(self, key: str) -> bytes:
        for saved_key, data, _ in self.puts:
            if saved_key == key:
                return data
        raise KeyError(key)

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        return f"https://example/{key}"

    def exists(self, key: str) -> bool:
        return True


class _Graph:
    def __init__(self, state: Any) -> None:
        self.state = state
        self.seen: list[Any] = []

    def invoke(self, payload: Any) -> Any:
        self.seen.append(payload)
        return self.state


def _runner(state: Any, storage: _Storage | None = None) -> tuple[GraphDossierDraft, _Graph]:
    graph = _Graph(state)
    return GraphDossierDraft(graph_for=lambda _j: graph, storage=storage or _Storage()), graph


def test_the_draft_body_goes_to_storage_and_only_a_ref_comes_back() -> None:
    """🔑 본문은 Storage로, 돌아오는 것은 `storage:` 참조와 digest뿐이다."""
    storage = _Storage()
    runner, _ = _runner({"structured_response": {"claim": "요건 3항 충족"}}, storage)

    result = runner(_JOB)

    assert result.result_ref.startswith("storage:"), "store가 `storage:` 접두사를 강제한다"
    assert len(storage.puts) == 1
    key, data, content_type = storage.puts[0]
    assert key.startswith("t-1/"), "tenant prefix가 없으면 StoragePort 계약 위반이다"
    assert result.output_digest in key, "digest가 키에 없으면 동일 본문이 덮어써진다"
    assert content_type == "application/json"
    assert json.loads(data.decode())["claim"] == "요건 3항 충족"


def test_remote_result_materializes_without_starting_a_local_graph():
    storage = _Storage()
    runner, graph = _runner({}, storage)
    result = runner.materialize(_JOB, {"structured_response": {"claim": "remote"}})
    assert not graph.seen
    assert result.result_ref.startswith("storage:t-1/")
    assert len(storage.puts) == 1


def test_the_frozen_projection_is_what_the_model_sees() -> None:
    """🔒 실행 시점에 사실을 **다시 읽지 않는다**.

    무엇이 모델에 들어갔는지는 job에 얼어붙은 `context_projection`이 정본이다.
    실행 시점에 DB를 다시 읽으면 "무엇을 보고 이렇게 썼나"의 재구성이 깨진다.
    """
    runner, graph = _runner({"structured_response": {"ok": True}})
    runner(_JOB)

    payload = json.loads(graph.seen[0]["messages"][0]["content"])
    assert payload == _JOB["context_projection"]


def test_structured_output_wins_over_the_last_message() -> None:
    """🔑 구조화 출력이 있으면 그것이 정본이다 (`ToolStrategy` 경로).

    메시지 본문을 손으로 긁는 파서를 쓰지 않는다 — AGENTS.md 생태계 규약 1.
    """
    storage = _Storage()
    runner, _ = _runner(
        {
            "structured_response": {"claim": "구조화"},
            "messages": [type("M", (), {"content": "자유 텍스트"})()],
        },
        storage,
    )
    runner(_JOB)

    stored = json.loads(storage.puts[0][1].decode())
    assert stored == {"claim": "구조화"}, f"자유 텍스트가 정본이 됐습니다: {stored}"


@pytest.mark.security
def test_an_empty_graph_result_is_a_failure_not_an_empty_draft() -> None:
    """🚨 산출이 없으면 **실패**다 — 빈 초안을 완료로 위장하지 않는다.

    조용히 빈 문자열을 저장하면 job은 completed가 되고, 점주 화면에는 내용 없는
    초안이 뜬다. 실패는 실패로 남아야 재시도든 조사든 이어진다.
    """
    runner, _ = _runner({"messages": []})
    with pytest.raises(InvalidValue, match="no draft"):
        runner(_JOB)


@pytest.mark.security
def test_a_job_without_a_projection_never_reaches_the_model() -> None:
    """🚨 projection이 없으면 **모델을 부르지 않는다**.

    없는 채로 부르면 모델이 빈 컨텍스트에서 지어낸다 — 그것이 근거 없는 초안이다.
    """
    graph = _Graph({"structured_response": {}})
    runner = GraphDossierDraft(graph_for=lambda _j: graph, storage=_Storage())
    with pytest.raises(InvalidValue, match="projection"):
        runner({**_JOB, "context_projection": None})
    assert graph.seen == [], "projection이 없는데 그래프가 구동됐습니다"


def test_provenance_comes_from_the_job_not_from_the_run() -> None:
    """🔒 provenance는 job에 얼어붙은 입력 참조다 — 실행 시점에 지어내지 않는다."""
    runner, _ = _runner({"structured_response": {"ok": True}})
    assert runner(_JOB).provenance_refs == ("dossier-input:sha256:abc",)


def test_usage_is_reported_not_estimated() -> None:
    """⚠️ 계량은 보고된 값만 싣는다. 없으면 러너가 0으로 채운다.

    추정값을 measured처럼 남기면 예산 회계가 조용히 틀어진다.
    """
    runner, _ = _runner({"structured_response": {"ok": True}})
    assert runner(_JOB).usage is None

    reported, _ = _runner({"structured_response": {"ok": True}, "usage": {"input_tokens": 12}})
    assert reported(_JOB).usage == {"input_tokens": 12}
