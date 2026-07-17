"""자체 역링크 인덱서 (스펙 프리미티브 아님).

PLAN: PLAN_01 Phase 7 · 진단 B-6
GREEN: build_backlink_index — concept 링크에서 target→[sources] 역인덱스 생성.
"""

from src.infrastructure.okf.backlinks import build_backlink_index, extract_links


def test_okf_backlinks_indexer():
    concepts = {
        "a": "refers [[b]] and [[c]]",
        "b": "see [[c]]",
        "c": "leaf node",
    }
    index = build_backlink_index(concepts)
    assert index["c"] == ["a", "b"]  # a, b 모두 c를 가리킴(정렬)
    assert index["b"] == ["a"]
    assert "a" not in index  # 아무도 a를 가리키지 않음


def test_extract_links_preserves_order_and_dedup_per_index():
    assert extract_links("[[x]] [[y]] [[x]]") == ["x", "y", "x"]
    # 동일 source가 같은 target을 두 번 링크해도 인덱스엔 1회만.
    index = build_backlink_index({"src": "[[t]] [[t]]"})
    assert index["t"] == ["src"]
