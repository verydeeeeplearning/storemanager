"""In-memory 테스트 더블(페이크) — 포트 계약(src/domain/interfaces/ports.py)의 최소 구현.

목적:
  1) 하네스 self-check가 '테스트 로직'을 실제로 검증할 수 있게 한다(실제 src 없이도 green).
  2) 실제 어댑터(src/infrastructure)가 생기면 conftest 픽스처만 그쪽으로 교체한다
     (Clean Arch 의존성 역전).

페이크는 계약의 **불변식**(테넌트 격리·write-path 상태머신·승인 role 재검증)을 인코딩한다.
실제 RLS/DB 강제와 동치는 아니지만, 테스트가 검사하는 '행위 명세'를 표현한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ── write-path 상태머신 (SPEC §5.5 / PLAN_01 P1) ──
WRITE_PATH_TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"staged"},
    "staged": {"approved", "rejected"},
    "approved": {"committed"},
    "committed": set(),
    "rejected": set(),
}
ADMIN_ROLES = {"platform", "tenant"}  # commit/approve 가능 role (SPEC §5.4)


class IllegalTransition(Exception):
    """write-path 불법 전이."""


class PermissionDenied(Exception):
    """RBAC/role 위반."""


class CrossTenantAccess(Exception):
    """테넌트 격리 위반 (SPEC §7.2)."""


@dataclass(frozen=True)
class FakeActor:
    id: str
    role: str
    tenant_id: str
    store_scope: tuple[str, ...] = ()


@dataclass(frozen=True)
class FakeTenantScope:
    tenant_id: str

    def apply(self, conn: object) -> None:  # no-op (실제는 set_config GUC)
        return None


@dataclass
class InMemoryStateRepository:
    """테넌트 스코프를 강제하는 메모리 repo — RLS 행위 명세의 페이크."""

    rows: list[dict] = field(default_factory=list)

    def insert(self, entity: str, row: dict, scope: FakeTenantScope) -> dict:
        # WITH CHECK 동치: 다른 테넌트로 삽입 금지
        if row.get("tenant_id") not in (None, scope.tenant_id):
            raise CrossTenantAccess(
                f"insert tenant_id={row.get('tenant_id')} != scope {scope.tenant_id}"
            )
        stored = {**row, "tenant_id": row.get("tenant_id", scope.tenant_id), "_entity": entity}
        self.rows.append(stored)
        return stored

    def query(self, entity: str, filter: dict, scope: FakeTenantScope) -> list[dict]:
        # USING 동치: 자기 테넌트(또는 전역 NULL) 행만 보인다
        out = []
        for r in self.rows:
            if r["_entity"] != entity:
                continue
            if r["tenant_id"] not in (None, scope.tenant_id):
                continue
            if all(r.get(k) == v for k, v in filter.items()):
                out.append(r)
        return out


@dataclass
class _Request:
    req_id: str
    pw: dict
    state: str = "staged"


@dataclass
class InMemoryApprovalGate:
    """propose(staging) → admin approve/reject. role 재검증 + 상태머신 강제."""

    _reqs: dict[str, _Request] = field(default_factory=dict)
    _seq: int = 0
    audit: list[dict] = field(default_factory=list)

    def stage(self, pw: dict) -> str:
        self._seq += 1
        req_id = f"req-{self._seq}"
        self._reqs[req_id] = _Request(req_id=req_id, pw=pw, state="staged")
        self.audit.append({"action": "stage", "req": req_id})
        return req_id

    def approve(self, req_id: str, approver: FakeActor) -> dict:
        if approver.role not in ADMIN_ROLES:
            raise PermissionDenied(f"role {approver.role} cannot approve")  # SPEC §4.4 재검증
        req = self._reqs[req_id]
        self._advance(req, "approved")
        self._advance(req, "committed")
        self.audit.append({"action": "commit", "req": req_id, "actor": approver.id})
        return {"req_id": req_id, "state": req.state}

    def reject(self, req_id: str, approver: FakeActor, reason: str) -> None:
        if approver.role not in ADMIN_ROLES:
            raise PermissionDenied(f"role {approver.role} cannot reject")
        self._advance(self._reqs[req_id], "rejected")
        self.audit.append({"action": "reject", "req": req_id, "reason": reason})

    @staticmethod
    def _advance(req: _Request, to: str) -> None:
        if to not in WRITE_PATH_TRANSITIONS[req.state]:
            raise IllegalTransition(f"{req.state} -> {to}")
        req.state = to
