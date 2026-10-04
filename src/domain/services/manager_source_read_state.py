"""PLAN68 K07: 재확인 회차가 원천을 어떻게 읽었는지 판정한다.

coverage 는 자료가 얼마나 갖춰졌는지를 나타낸다. 반면 조회 상태는 회차가 원천을 읽고 이전
회차와 비교할 수 있었는지를 나타낸다. 따라서 조회 실패와 초기 기준 미확보는 '변화 없음'으로
집계하지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from enum import StrEnum
from hashlib import sha256

from src.domain.errors import InvalidValue


class SourceReadState(StrEnum):
    UNCHANGED = "read_unchanged"
    CHANGED = "read_changed"
    READ_FAILED = "read_failed"
    STALE = "stale"
    NO_BASELINE = "no_baseline"


def source_digest(watermarks: Mapping[str, str]) -> str:
    """원천별 watermark 의 정규화 digest. 원천 순서와 무관하고 값이 바뀌면 달라진다."""

    if not isinstance(watermarks, Mapping) or not watermarks:
        raise InvalidValue("a source digest needs at least one source watermark")
    for source, watermark in watermarks.items():
        if not isinstance(source, str) or not source.strip():
            raise InvalidValue("source digest keys must be source names")
        if not isinstance(watermark, str) or not watermark.strip():
            raise InvalidValue("source digest values must be non-empty watermarks")
    canonical = json.dumps(dict(watermarks), sort_keys=True, separators=(",", ":")).encode()
    return sha256(canonical).hexdigest()


def work_context_digest(data: Mapping[str, object]) -> str:
    """작업 맥락 투영의 digest. 원천 watermark 가 있으면 그 값으로, 없으면 맥락 전체로 만든다."""

    body = data.get("data") or {}
    if not isinstance(body, Mapping):
        raise InvalidValue("work context data must be a mapping")
    evidence = body.get("source_evidence") or []
    watermarks = {
        str(item["source_ref"]): str(item["watermark"])
        for item in evidence
        if item.get("source_ref") and item.get("watermark")
    }
    if not watermarks:
        canonical = json.dumps(body, sort_keys=True, default=str)
        watermarks = {"work_context": sha256(canonical.encode()).hexdigest()}
    return source_digest(watermarks)


def classify_source_read(
    *,
    read_failed: bool,
    coverage: str | None,
    digest: str | None,
    previous_digest: str | None,
) -> SourceReadState:
    """판정 순서는 조회 실패, 자료 오래됨, 기준 미확보, 비교 결과다."""

    if read_failed:
        return SourceReadState.READ_FAILED
    if digest is None:
        raise InvalidValue("a successful source read must carry its digest")
    if coverage == "stale":
        return SourceReadState.STALE
    if previous_digest is None:
        return SourceReadState.NO_BASELINE
    return SourceReadState.UNCHANGED if digest == previous_digest else SourceReadState.CHANGED


def counts_as_unchanged(state: SourceReadState) -> bool:
    return state is SourceReadState.UNCHANGED
