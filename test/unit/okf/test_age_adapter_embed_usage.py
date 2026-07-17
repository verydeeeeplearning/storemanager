"""AgeOKFAdapter._embed_vec는 bare-list/tuple 임베더를 모두 정규화하고 usage_sink로 비용을 흘린다.

DB 미접촉(순수 정규화 헬퍼만 검증). bare-list 하위호환(기존 kp fake) 유지. (PLAN_38 F-A-embed)
"""

from types import SimpleNamespace

import pytest
from src.infrastructure.okf.age_adapter import AgeOKFAdapter


def _adapter(embedder, sink=None):  # noqa: ANN001, ANN202
    return AgeOKFAdapter(conn_factory=lambda: None, embedder=embedder, usage_sink=sink)


def test_embed_vec_normalizes_bare_list():
    adapter = _adapter(lambda _t: [0.1, 0.2, 0.3])
    assert adapter._embed_vec("q") == "[0.1,0.2,0.3]"


def test_embed_vec_normalizes_tuple_and_forwards_usage():
    usages: list = []
    usage = {
        "input_tokens": 5,
        "output_tokens": 0,
        "model_name": "m",
        "latency_ms": 0,
        "estimated_cost_krw": 7,
    }
    adapter = _adapter(lambda _t: ([0.4, 0.5], usage), sink=usages.append)

    assert adapter._embed_vec("q") == "[0.4,0.5]"
    assert usages == [usage]  # 측정값이 sink로 흐름


def test_embed_vec_bare_list_does_not_call_sink():
    usages: list = []
    adapter = _adapter(lambda _t: [0.1], sink=usages.append)

    adapter._embed_vec("q")

    assert usages == []  # bare-list는 usage 없음 → sink 미호출(하위호환)


def test_run_bound_embedder_rejects_other_tenant_before_provider_call():
    calls: list[str] = []
    adapter = AgeOKFAdapter(
        conn_factory=lambda: None,
        embedder=lambda text: calls.append(text) or [0.1],
        embedding_tenant_id="tenant-a",
    )

    with pytest.raises(ValueError, match="embedding tenant mismatch"):
        adapter.search("query", None, None, SimpleNamespace(tenant_id="tenant-b"))

    assert calls == []
