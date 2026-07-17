"""VersionUnavailable는 DomainError 계층에 속해야 한다 (PLAN_38 domain-4).

감사 domain-4: ValueError만 상속하면 `except DomainError` rollup에서 누락된다.
이중상속으로 DomainError 진입 + 기존 `except ValueError`/pytest.raises 하위호환 유지.
"""

import pytest
from src.domain.errors import DomainError
from src.domain.services.async_handoff import VersionUnavailable, freeze_replay_versions

from test.builders import make_identity, make_policy_snapshot_ref


def test_version_unavailable_in_domain_hierarchy():
    assert issubclass(VersionUnavailable, DomainError)
    assert issubclass(VersionUnavailable, ValueError)  # 하위호환 유지
    assert VersionUnavailable.failure_class == "version_unavailable"


def test_freeze_unavailable_caught_by_except_domain_error():
    identity = make_identity(graph_version="graph-v1")
    policy_ref = make_policy_snapshot_ref()

    with pytest.raises(DomainError):
        freeze_replay_versions(
            identity, policy_ref, available_versions={"graph_version": frozenset()}
        )
