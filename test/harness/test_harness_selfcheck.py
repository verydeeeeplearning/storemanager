"""하네스 self-check — 앱 구현 없이도 green인 유일한 백엔드 테스트.

'테스트 인프라(픽스처·페이크·계약·마커)가 살아있다'를 증명한다.
Playwright의 e2e/selftest 와 동형 역할. 여기서 검증하는 불변식(write-path·테넌트 격리·승인 role)은
실제 src 구현이 생기면 awaiting_impl 테스트가 동일 명세를 '진짜' 어댑터로 다시 검증한다.
"""

from __future__ import annotations

import filecmp
from pathlib import Path

import pytest
from src.domain.interfaces import ports
from test.fakes import (
    CrossTenantAccess,
    FakeTenantScope,
    IllegalTransition,
    InMemoryApprovalGate,
    InMemoryStateRepository,
    PermissionDenied,
)


def test_contracts_import():
    """contract-first 포트 표면이 존재한다 (PLAN_01 P1)."""
    for name in (
        "StateRepository",
        "ApprovalGate",
        "OKFPort",
        "NotifyPort",
        "Outbox",
        "TenantScope",
        "ModelGatewayPort",
        "ToolPolicyGateway",
        "PolicyProviderPort",
        "RuntimeIdentity",
        "RuntimeControlKnobs",
        "ActionRiskTier",
    ):
        assert hasattr(ports, name), f"포트 누락: {name}"


def test_fixtures_wire(make_actor, fake_state_repo, fake_approval_gate, tenant_a):
    """conftest 픽스처가 동작한다."""
    actor = make_actor(role="tenant", tenant_id=tenant_a)
    assert actor.role == "tenant"
    assert isinstance(fake_state_repo, InMemoryStateRepository)
    assert isinstance(fake_approval_gate, InMemoryApprovalGate)


def test_write_path_state_machine_invariant():
    """write-path 상태머신: 합법 전이 통과, 불법 전이 거부 (SPEC §5.5)."""
    gate = InMemoryApprovalGate()
    from test.fakes import FakeActor

    admin = FakeActor(id="a", role="tenant", tenant_id="t1")
    req = gate.stage({"kind": "okf", "diff": {}})
    result = gate.approve(req, admin)
    assert result["state"] == "committed"
    # 이미 committed → 추가 전이 불가
    with pytest.raises(IllegalTransition):
        gate._advance(gate._reqs[req], "approved")


def test_approval_requires_admin_role():
    """비-admin role은 approve 불가 (SPEC §4.4 role 재검증)."""
    gate = InMemoryApprovalGate()
    from test.fakes import FakeActor

    staff = FakeActor(id="s", role="staff", tenant_id="t1")
    req = gate.stage({"kind": "okf"})
    with pytest.raises(PermissionDenied):
        gate.approve(req, staff)


def test_tenant_isolation_invariant(tenant_a, tenant_b):
    """테넌트 A 스코프는 B의 행을 보지 못하고, B로 삽입할 수 없다 (SPEC §7.2)."""
    repo = InMemoryStateRepository()
    scope_a = FakeTenantScope(tenant_id=tenant_a)
    scope_b = FakeTenantScope(tenant_id=tenant_b)

    repo.insert("sales", {"id": "s1", "tenant_id": tenant_a, "amount": 100}, scope_a)
    repo.insert("sales", {"id": "s2", "tenant_id": tenant_b, "amount": 200}, scope_b)

    assert [r["id"] for r in repo.query("sales", {}, scope_a)] == ["s1"]
    assert [r["id"] for r in repo.query("sales", {}, scope_b)] == ["s2"]

    with pytest.raises(CrossTenantAccess):
        repo.insert("sales", {"id": "x", "tenant_id": tenant_b}, scope_a)


# ── .claude ↔ .codex/prompts 미러 불변식 ──────────────────────────────────
# AGENTS.md "에이전트 설정 동기화(불변식)"의 prose 권고를 코드 강제로 승격한다.
# 두 트리(Claude Code / Codex)가 같은 상대경로·같은 내용을 가져야 양쪽이 동일하게 동작한다.
# 한쪽만 추가/수정/삭제하면 이 센서가 CI에서 머지를 막는다.

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CLAUDE_ROOT = _REPO_ROOT / ".claude"
_CODEX_ROOT = _REPO_ROOT / ".codex" / "prompts"
_MIRRORED_SUBDIRS = ("agents", "commands", "skills")


def _mirror_relpaths(root: Path) -> set[str]:
    """root 아래 미러 대상 서브디렉터리의 모든 파일을 posix 상대경로 집합으로 수집."""
    found: set[str] = set()
    for sub in _MIRRORED_SUBDIRS:
        base = root / sub
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                found.add(path.relative_to(root).as_posix())
    return found


#: 🔒 실측 2026-09-05: agents 3 · commands 6 · skills 43 (양쪽 동일). 하한이지 목표가 아니다.
_MIRROR_FLOOR = {"agents": 2, "commands": 4, "skills": 30}


def test_the_mirror_scan_actually_sees_both_trees() -> None:
    """🔒 양성 대조 — 아래 미러 규칙 **셋 전부**가 `_mirror_relpaths` 의 결과에 얹혀 있다.

    🔴 실측 2026-09-05(SENSOR-8). 두 트리를 **동시에** 사라지게 만들자 세 규칙이 모두
       초록이었다. `only_claude` 도 `only_codex` 도 빈 집합이고, `shared` 도 비고,
       `skills/` 가 없으니 중첩 검사도 건너뛴다. AGENTS.md 가 불변식이라고 부르는 것이
       **아무것도 검사하지 않는 상태로** 초록이 된다.

    ⚠️ 한쪽만 사라지는 경우는 이미 트리 대조가 잡는다. 여기서 막는 것은 **양쪽이 함께**
       비거나, `_MIRRORED_SUBDIRS` 의 이름이 실제 디렉터리와 어긋나 그 구역이 양쪽에서
       똑같이 안 보이게 되는 경우다. 후자는 발산이 아니라 **실명**이라 색으로 드러나지 않는다.
    """
    for root, label in ((_CLAUDE_ROOT, ".claude"), (_CODEX_ROOT, ".codex/prompts")):
        for sub, floor in _MIRROR_FLOOR.items():
            base = root / sub
            assert base.is_dir(), (
                f"미러 대상 디렉터리 `{label}/{sub}` 가 없다. 이름이 바뀌었다면 "
                "`_MIRRORED_SUBDIRS` 도 함께 고쳐라 - 그러지 않으면 그 구역이 "
                "양쪽에서 똑같이 안 보이고 미러 검사는 초록으로 남는다."
            )
            count = len([path for path in base.rglob("*") if path.is_file()])
            assert count >= floor, (
                f"`{label}/{sub}` 에서 파일을 {count}개만 찾았다(하한 {floor}). "
                "이 상태에서 아래 미러 검사의 초록은 아무것도 뜻하지 않는다."
            )


def test_claude_codex_mirror_tree_parity():
    """.claude/{agents,commands,skills} 와 .codex/prompts/ 가 동일 상대경로 집합을 가진다."""
    only_claude = sorted(_mirror_relpaths(_CLAUDE_ROOT) - _mirror_relpaths(_CODEX_ROOT))
    only_codex = sorted(_mirror_relpaths(_CODEX_ROOT) - _mirror_relpaths(_CLAUDE_ROOT))
    assert not only_claude and not only_codex, (
        "미러 트리 발산 — 한쪽에만 존재하는 자산:\n"
        f"  .claude 에만: {only_claude}\n"
        f"  .codex/prompts 에만: {only_codex}\n"
        "한쪽을 추가/수정/삭제하면 다른 쪽도 같은 상대경로로 반영하라 (AGENTS.md)."
    )


def test_claude_codex_mirror_byte_identity():
    """미러된 각 자산 쌍이 바이트 동일하다 (내용 drift 차단)."""
    shared = sorted(_mirror_relpaths(_CLAUDE_ROOT) & _mirror_relpaths(_CODEX_ROOT))
    diverged = [
        rel
        for rel in shared
        if not filecmp.cmp(_CLAUDE_ROOT / rel, _CODEX_ROOT / rel, shallow=False)
    ]
    assert not diverged, (
        "미러 내용 발산 (바이트 불일치):\n  "
        + "\n  ".join(diverged)
        + "\n두 트리는 동일 내용이어야 한다. 한쪽만 수정하지 말 것 (AGENTS.md)."
    )


def test_skills_are_nested_not_flat():
    """skills/ 자산은 skills/<name>/SKILL.md 중첩 구조여야 한다 (flat 금지, AGENTS.md)."""
    for root in (_CLAUDE_ROOT, _CODEX_ROOT):
        skills_dir = root / "skills"
        if not skills_dir.exists():
            continue
        for entry in skills_dir.iterdir():
            if entry.name == "__pycache__":
                continue
            assert entry.is_dir(), (
                f"flat skill 금지: {entry.relative_to(_REPO_ROOT).as_posix()} — "
                "skills/<name>/SKILL.md 형태로 둘 것 (AGENTS.md)."
            )
