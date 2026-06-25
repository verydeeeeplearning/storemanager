"""OKF 역링크 인덱서 — 스펙 프리미티브 아님(자체 구현, 진단 B-6).

`[[concept_id]]` 링크를 스캔해 target → [sources] 역방향 인덱스를 만든다(증분 갱신 가능).
"""

from __future__ import annotations

from src.infrastructure.okf.validate import LINK_PATTERN


def extract_links(body: str) -> list[str]:
    """본문의 `[[target]]` 링크 target 목록(순서 보존)."""
    return list(LINK_PATTERN.findall(body))


def build_backlink_index(concepts: dict[str, str]) -> dict[str, list[str]]:
    """concept_id→body 맵에서 target→[sources] 역링크 인덱스를 만든다(sources 정렬)."""
    index: dict[str, list[str]] = {}
    for concept_id, body in concepts.items():
        for target in extract_links(body):
            index.setdefault(target, [])
            if concept_id not in index[target]:
                index[target].append(concept_id)
    return {target: sorted(sources) for target, sources in index.items()}
