"""제품 표면의 승인 준비를 outer graph run으로 바꾸는 production 생산자 (PLAN_47 B5).

## 왜 이 어댑터가 필요했나 (실측 2026-08-16)

`/tick`은 `graph_runs`에서 lease로 run을 claim한다(`kernel/run_queue.py`). 그런데 그 표에
행을 넣는 **production 경로가 하나도 없었다.** 큐가 영원히 비어 있으니 driver·도구·예산·
승인 배선이 전부 있어도 **한 번도 발화하지 않는다.**

의도된 경로는 이미 코드에 있었다. `api/schedules.py`의 F03 근무표 승인 준비는

    created = self._runtime.create_product_workflow(identity, capability="peo01", ...)

를 부르고 그 `run_id`를 `schedule_approval_runtime_links`에 묶는다. 그 링크는
`run_queue`의 claim 조건에도 들어간다(`authority_kind='product_preparation'`이면 링크 필수).
즉 소비자·큐·링크는 완성돼 있었다.

빠진 것은 **구현체 하나**였다. `create_product_workflow`는 `schedules.py:71`의 Protocol
선언과 `:2644`의 호출 두 곳에만 존재했고 **어떤 클래스도 구현하지 않았다.**
`build_schedule_service(runtime_gateway=...)`는 기본값 `None`이고 `api/main.py`는 인자 없이
부른다 → `self._runtime is None` → run 생성 분기가 **통째로 죽은 코드**였다.

## 경계

이 어댑터는 **번역만** 한다. 권한·정책·모델·버전을 스스로 정하지 않는다.

- `actor_id`/`role`은 `ProductIdentity`가 준 것을 그대로 넘긴다 — 지어내지 않는다.
- 정책 스냅샷은 `PostgresAgentRunFactory`가 `policy_provider`로 **생성 시점에 얼린다**.
  `/tick`은 그 언 스냅샷을 복원해 집행하므로, provider를 여기서 따로 만들면 집행 정책이
  갈라진다 — 반드시 `composition.build_runtime_policy_provider` 하나를 쓴다.
- `salt_version`은 배포 불변값이다(`RUNTIME_CANARY_SALT_VERSION`). 요청자가 못 정한다.
- 멱등: 같은 `idempotency_key`면 factory가 이미 언 run을 되돌려준다(rollout이 바뀌어도).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue


class PostgresProductWorkflowGateway:
    """`ScheduleApprovalRuntimeGateway` 구현 — 제품 준비 → frozen graph run."""

    def __init__(self, run_factory: Any, *, salt_version: str) -> None:
        if not isinstance(salt_version, str) or not salt_version.strip():
            raise ValueError("product workflow gateway requires a deployment salt version")
        self._runs = run_factory
        self._salt_version = salt_version

    def create_product_workflow(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        store_id: str,
        session_id: str,
        idempotency_key: str,
        authority_context: Mapping[str, str | int],
    ) -> dict[str, object]:
        """제품 준비 하나를 outer graph run 하나로 만든다(멱등).

        `store_id`는 **호출자가 준 준비(preparation)의 매장**이다. `identity.store_id`로
        덮어쓰지 않는다 — 본사 관리자는 자기 `store_id`가 비어 있어도 매장 준비를 승인한다.
        접근 권한은 이미 `schedules.py`가 `_access`로 검사한 뒤 여기 온다.
        """

        if not store_id or not store_id.strip():
            raise InvalidValue("product workflow run requires the preparation store")
        created = self._runs.create(
            tenant_id=identity.tenant_id,
            store_id=store_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
            session_id=session_id,
            capability=capability,
            idempotency_key=idempotency_key,
            salt_version=self._salt_version,
            authority_context=authority_context,
        )
        return {
            "run_id": created.run_id,
            "status": created.status,
            "assignment": created.assignment,
            "variant_ref": created.variant_ref,
            "model_name": created.model_name,
            "created": created.created,
        }
