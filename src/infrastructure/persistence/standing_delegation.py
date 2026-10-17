"""제안을 접수할 때 읽는 현재 위임 정책 (PLAN71 R2.1, RM-01).

제안과 접수는 한 트랜잭션이므로, 접수 여부를 정하는 정책 읽기도 같은 트랜잭션의 커서로 한다.
접수는 실제 효과이므로 정책을 읽은 뒤 쓰기 전에 철회가 확정되지 않도록 효과용 읽기
(`compile_for_effect_from_cursor`)로 정책 줄기에 공유 잠금을 잡는다. 잠금은 호출자의 트랜잭션이
끝날 때까지 유지된다(SEC-01).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from src.domain.services.standing_acceptance import (
    STANDING_ACCEPTANCE_ACTIONS,
    FeatureDelegation,
)
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)


class PostgresStandingDelegation:
    def read(
        self,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        feature_ids: Sequence[str],
        now: datetime,
    ) -> dict[str, FeatureDelegation]:
        """묶음에 들어 있는 기능마다 현재 위임을 읽는다. 지원하지 않는 기능은 읽지 않는다."""

        found: dict[str, FeatureDelegation] = {}
        for feature in sorted(set(feature_ids)):
            if feature not in STANDING_ACCEPTANCE_ACTIONS:
                continue
            policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                cur, tenant_id=tenant_id, store_id=store_id, feature_id=feature, now=now
            )
            found[feature] = FeatureDelegation(
                feature_id=feature,
                allowed=tuple(policy.allowed_a0_actions),
                forbidden=tuple(policy.forbidden_actions),
                policy_refs=tuple(policy.policy_refs),
                compiled_digest=policy.compiled_authorization_digest,
            )
        return found
