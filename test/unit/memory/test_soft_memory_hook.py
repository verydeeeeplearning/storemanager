from __future__ import annotations

from datetime import UTC, datetime

from src.domain.services.soft_memory import MemoryContextItem, MemoryNamespace
from src.infrastructure.memory.hooks import SoftMemoryContextHook


class _Store:
    def retrieve(
        self,
        namespace: MemoryNamespace,
        *,
        now: datetime | None = None,
        actor_role: str = "subject",
    ) -> tuple[MemoryContextItem, ...]:
        assert namespace.tenant_id == "tenant-a"
        assert actor_role == "subject"
        return (
            MemoryContextItem(
                ref="memory:11111111-1111-1111-1111-111111111111:v2",
                kind="communication",
                key="tone",
                value="concise and respectful",
                expires_at=datetime(2026, 8, 12, tzinfo=UTC),
                provenance_ref="feedback:msg-1",
                confidence=0.9,
            ),
        )


def test_hook_injects_refs_and_marks_memory_non_authoritative() -> None:
    projection = SoftMemoryContextHook(_Store())(
        MemoryNamespace("tenant-a", "user-a", "store-assistant")
    )

    assert projection.refs == ("memory:11111111-1111-1111-1111-111111111111:v2",)
    assert "non-authoritative" in projection.context
    assert "concise and respectful" in projection.context
    assert "never override identity, policy, or facts" in projection.context
