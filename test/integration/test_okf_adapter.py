"""테넌트 스코프 검색·view, propose_patch staging-only, cross-tenant 0, 전역 bundle 금지.

PLAN: PLAN_01 Phase 7 · SPEC §6 · PLAN_31 T10-F9
GREEN: FsOKFAdapter가 scope 테넌트 dir + global만 스캔(타 테넌트 0건), propose는 staging만.
"""

from pathlib import Path

import pytest
from src.infrastructure.okf.adapter import FsOKFAdapter

from test.fakes import FakeTenantScope

pytestmark = [pytest.mark.integration]

_A = "tenant-a"
_B = "tenant-b"


def _write(path: Path, *, ctype: str, title: str, body: str = "", **fm: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [f"type: {ctype}", f"title: {title}"] + [f"{k}: {v}" for k, v in fm.items()]
    path.write_text("---\n" + "\n".join(header) + "\n---\n" + body, encoding="utf-8")


def test_okf_adapter_scoped_and_staging_only(tmp_path):
    root = tmp_path / "okf"
    _write(
        root / "tenants" / _A / "manual_a.md",
        ctype="manual",
        title="환불 규정",
        body="A 매장 환불 규정 [[law_x]]",
    )
    _write(
        root / "tenants" / _B / "manual_b.md",
        ctype="manual",
        title="환불 규정",
        body="B 매장 환불 규정",
    )
    _write(root / "global" / "law_x.md", ctype="law_ref", title="식품위생법", body="식품 위생")
    adapter = FsOKFAdapter(root)
    scope_a = FakeTenantScope(_A)

    # 테넌트 A 검색: 자기 concept만. 타 테넌트(B)는 cross-tenant라 결과 0건.
    hits = adapter.search("환불", None, None, scope_a)
    ids = {r.concept_id for r in hits}
    assert "manual_a" in ids
    assert "manual_b" not in ids  # cross-tenant 메모리 누수 0 (T10-F9)
    assert "law_x" not in ids  # "환불" 검색이 전역 bundle을 자동 주입하지 않음

    # type=law_ref 질의 시에만 global 접근. 여전히 타 테넌트 0.
    laws = adapter.search("", "law_ref", None, scope_a)
    assert {r.concept_id for r in laws} == {"law_x"}
    assert laws[0].scope == "global"

    # view: 자기 concept 가능, 타 테넌트 concept은 None(구조적 격리).
    assert adapter.view("manual_a", scope_a) is not None
    assert adapter.view("manual_b", scope_a) is None

    # propose_patch는 staging만 — PendingWriteId 반환, 파일은 commit되지 않음.
    target = root / "tenants" / _A / "manual_a.md"
    before = target.read_text(encoding="utf-8")
    pw_id = adapter.propose_patch("manual_a", {"title": "새 제목"}, "오타 수정")
    assert pw_id
    assert target.read_text(encoding="utf-8") == before  # 직접 commit 안 됨


def test_missing_or_invalid_injection_policy_defaults_quarantine(tmp_path):
    root = tmp_path / "okf"
    _write(root / "tenants" / _A / "missing.md", ctype="manual", title="missing", body="x")
    _write(
        root / "tenants" / _A / "invalid.md",
        ctype="manual",
        title="invalid",
        body="x",
        injection_policy="unexpected",
    )
    adapter = FsOKFAdapter(root)
    hits = {r.concept_id: r for r in adapter.search("", None, None, FakeTenantScope(_A))}
    assert hits["missing"].injection_policy == "quarantine"
    assert hits["invalid"].injection_policy == "quarantine"
