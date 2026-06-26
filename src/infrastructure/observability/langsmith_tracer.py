"""LangSmith tracer — env-gated run 기록 (PLAN_29 §5 · IMPL_TRAJECTORY D2).

LANGSMITH_TRACING이 켜졌을 때만 run을 기록한다(기본 off → 호출 0). 최소 식별 메타(run_id·tenant·
capability·정책 버전)만 보내고 payload/PII는 보내지 않는다(trace redaction 경계와 정합). client는
composition root에서 주입(langsmith.Client) — 미설정/off면 no-op. 도메인/포트만 참조(Clean Arch).
"""

from __future__ import annotations

from typing import Any

from src.domain.interfaces.ports import ObservabilityEnvelope


class LangSmithTracer:
    """ObservabilityEnvelope의 최소 메타를 LangSmith run으로 기록. off/client 없음 → no-op."""

    def __init__(self, *, client: Any | None = None, enabled: bool = False) -> None:
        self._client = client
        self._enabled = enabled

    def record_run(self, envelope: ObservabilityEnvelope) -> bool:
        """run 1건 기록. off 또는 client 없음 → no-op(False). PII/payload 미전송."""
        if not self._enabled or self._client is None:
            return False
        self._client.create_run(
            name=envelope.capability,
            inputs={},  # 빈 inputs — payload/PII 미전송(최소 메타 정책). 실 API 필수 인자.
            run_id=envelope.run_id,
            run_type="chain",
            extra={
                "tenant_id": envelope.tenant_id,
                "capability": envelope.capability,
                "policy_snapshot_hash": envelope.policy_snapshot_hash,
                "graph_version": envelope.graph_version,
            },
        )
        return True
