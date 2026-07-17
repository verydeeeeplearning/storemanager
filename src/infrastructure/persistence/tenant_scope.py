"""C5 Phase 1 테넌트 격리 — TenantScope 포트 구현 (SPEC §7.2, PLAN_01 §1.2).

backend-mediated path: 전용 non-superuser `app` role + 트랜잭션 로컬
`set_config('app.tenant_id', ..., true)`. RLS는 `current_setting('app.tenant_id', true)`로 강제하며
GUC 미설정 시 NULL → 0행(fail-closed). 트랜잭션 로컬이라 커넥션 풀에서 누수되지 않는다.

`service_role`(RLS 우회)은 worker 전용이며 명시 scope 주입 + audit가 필수다(SPEC §7.2·§D-4).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class GucTenantScope:
    """canonical 경로 — 트랜잭션 로컬 GUC로 RLS에 테넌트를 강제한다."""

    tenant_id: str
    actor_id: str | None = None
    actor_role: str | None = None

    def __post_init__(self) -> None:
        if (self.actor_id is None) != (self.actor_role is None):
            raise ValueError("actor_id and actor_role must be supplied together")
        if self.actor_id is not None and (
            not self.actor_id.strip() or not (self.actor_role or "").strip()
        ):
            raise ValueError("actor_id and actor_role must be non-empty")

    def apply(self, conn: Any) -> None:
        # is_local=true → 현재 트랜잭션에만 적용(풀링 누수 방지).
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (self.tenant_id,))
        if self.actor_id is not None:
            claims = {
                "sub": self.actor_id,
                "app_metadata": {"tenant_id": self.tenant_id, "role": self.actor_role},
            }
            conn.execute(
                "SELECT set_config('request.jwt.claims', %s, true)",
                (json.dumps(claims, separators=(",", ":")),),
            )


@dataclass(frozen=True)
class NoTenantScope:
    """테넌트 컨텍스트 없음 — GUC를 설정하지 않는다.

    RLS가 fail-closed(0행)임을 강제/검증하는 용도. tenant_id는 빈 문자열.
    """

    tenant_id: str = ""

    def apply(self, conn: Any) -> None:
        return None  # GUC 미설정 → current_setting('app.tenant_id', true)=NULL → 0행


@dataclass
class ServiceRoleScope:
    """worker 전용 — RLS 우회 role이 명시 tenant scope를 주입하도록 강제 + audit.

    RLS를 우회하므로(서버 superuser/BYPASSRLS) repo가 explicit `tenant_id` 술어를 반드시
    덧붙여야 한다(SPEC §7.2·§D-4). tenant_id 누락은 fail-closed로 거부한다.
    """

    tenant_id: str
    audit: list[dict[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.tenant_id:
            raise ValueError("ServiceRoleScope는 명시 tenant_id가 필수다 (SPEC §7.2 worker 경로)")

    def apply(self, conn: Any) -> None:
        # 우회 role이라 GUC가 아닌 explicit 술어로 격리(repo가 사용). audit 기록.
        self.audit.append({"action": "service_role_scope", "tenant_id": self.tenant_id})
