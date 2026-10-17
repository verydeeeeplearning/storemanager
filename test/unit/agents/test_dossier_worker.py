"""조사 워커 루프와 **얼어붙은 핀** 대조 (PLAN_60 P1.3).

여기서 지키는 것은 셋이다:

1. **순회 격리** — 한 테넌트의 실패가 나머지를 막지 않되 **조용히 넘어가지도 않는다**.
2. **권위 대조** — job 의 핀이 부모 run 의 얼어붙은 identity/policy 와 어긋나면 돌리지 않는다.
   그 목록은 `0033` 트리거가 INSERT 때 보는 것과 **같은 집합**이어야 한다.
3. **프롬프트 대조** — 매니페스트에는 해시만 있으므로 코드가 드리프트하면 잡힌다.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.dossier_graph_seam import (
    _PARENT_PINS,
    _POLICY_PINS,
    FrozenPinDossierGraphs,
    LeaseHeartbeat,
    _specialist_for,
    _verify_frozen_authority,
)
from src.infrastructure.agents.dossier_producer import DOSSIER_OUTPUT_SCHEMA, dossier_specialist
from src.infrastructure.agents.dossier_worker import DossierWorker

_MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "infrastructure"
    / "persistence"
    / "migrations"
    / "0033_deep_agent_jobs.sql"
)


# ── 순회 ──────────────────────────────────────────────────────────────────────


class _Runner:
    """job_id 를 차례로 돌려주고 소진되면 `None` — 실 러너의 계약과 같다."""

    def __init__(self, job_ids: list[str], *, boom: bool = False) -> None:
        self._ids = list(job_ids)
        self._boom = boom
        self.calls = 0

    def run_once(self, scope: Any) -> str | None:
        del scope
        self.calls += 1
        if self._boom:
            raise RuntimeError("tenant blew up")
        return self._ids.pop(0) if self._ids else None


def _worker(runners: dict[str, _Runner], *, jobs_per_tenant: int = 1) -> DossierWorker:
    return DossierWorker(
        tenant_ids=lambda: sorted(runners),
        scope_for=lambda tenant_id: f"scope:{tenant_id}",
        runner_for=lambda tenant_id, scope: runners[tenant_id],
        jobs_per_tenant=jobs_per_tenant,
    )


def test_a_failing_tenant_does_not_stop_the_sweep_and_is_not_silent() -> None:
    """실패를 격리하되 **센다**.

    🔒 실패를 0 으로 접으면 *"할 일이 없었다"* 와 구별되지 않는다 — 진입점이 그 구별로
    종료코드를 가른다.
    """
    runners = {"a": _Runner(["job-a"]), "b": _Runner([], boom=True), "c": _Runner(["job-c"])}
    report = _worker(runners).run_once()

    assert report["tenants"] == 3
    assert sorted(report["job_ids"]) == ["job-a", "job-c"]
    assert report["errors"] == ["b"], "실패한 테넌트가 보고서에 남지 않았다"


def test_an_empty_queue_stops_knocking() -> None:
    """집을 게 없으면 그 테넌트에서 **한 번만** 두드린다."""
    runner = _Runner([])
    report = _worker({"a": runner}, jobs_per_tenant=5).run_once()

    assert runner.calls == 1, f"빈 큐를 {runner.calls}번 두드렸다"
    assert report["completed"] == 0
    assert report["errors"] == []


def test_one_tenant_cannot_starve_the_others() -> None:
    """한 테넌트가 가져가는 수에 상한이 있다."""
    greedy = _Runner([f"job-{i}" for i in range(10)])
    report = _worker({"a": greedy, "b": _Runner(["job-b"])}, jobs_per_tenant=2).run_once()

    assert report["completed"] == 3, "상한이 걸리지 않았다"
    assert "job-b" in report["job_ids"], "뒤 테넌트가 굶었다"


@pytest.mark.parametrize("bad", [0, 11, 1.5])
def test_the_per_tenant_limit_is_bounded(bad: Any) -> None:
    with pytest.raises(ValueError):
        DossierWorker(
            tenant_ids=list, scope_for=str, runner_for=lambda t, s: None, jobs_per_tenant=bad
        )


# ── 권위 대조 ─────────────────────────────────────────────────────────────────


class _Identity:
    tenant_id = "tenant-1"
    graph_version = "g1"
    prompt_version = "p1"
    agent_version = "a1"
    model_name = "deepseek-v4-flash"
    tool_registry_version = "tr1"
    model_policy_version = "mp1"
    policy_version = "pv1"
    executable_digest = "sha256:" + "a" * 64


class _Policy:
    snapshot_hash = "hash-1"
    tool_registry_version = "tr1"
    model_policy_version = "mp1"
    policy_version = "pv1"
    allowed_models = ("deepseek-v4-flash",)


class _Ctx:
    identity = _Identity()
    policy = _Policy()
    capability = "mon03"


def _job(**overrides: Any) -> dict[str, Any]:
    spec = dossier_specialist()
    job: dict[str, Any] = {
        "job_id": "job-1",
        "tenant_id": "tenant-1",
        "parent_run_id": "run-1",
        "capability": "mon03",
        "graph_version": "g1",
        "prompt_version": "p1",
        "agent_version": "a1",
        "model_name": "deepseek-v4-flash",
        "tool_registry_version": "tr1",
        "model_policy_version": "mp1",
        "policy_version": "pv1",
        "policy_snapshot_hash": "hash-1",
        "executable_digest": _Identity.executable_digest,
        "output_schema_ref": "schema:mon03-dossier.v1",
        "specialist_manifest": [
            {
                "name": spec.name,
                "tool_names": list(spec.tool_names),
                "skill_name": spec.skill_name,
                "skill_sha256": hashlib.sha256(spec.skill_content.encode()).hexdigest(),
                "prompt_sha256": hashlib.sha256(spec.system_prompt.encode()).hexdigest(),
                "input_schema_ref": spec.input_schema_ref,
                "output_schema_ref": spec.output_schema_ref,
                "max_depth": 1,
                "memory_write_policy": "never",
            }
        ],
    }
    job.update(overrides)
    return job


def test_a_matching_job_passes_the_authority_check() -> None:
    """양성 대조 — 이것이 없으면 아래 음성들이 *무엇이든* 거부해도 통과한다."""
    _verify_frozen_authority(_job(), _Ctx())


@pytest.mark.parametrize(
    "column",
    [column for column, _ in _PARENT_PINS] + [column for column, _ in _POLICY_PINS],
)
def test_every_frozen_pin_is_actually_compared(column: str) -> None:
    """핀 하나씩 어긋뜨려 **각각** 거부되는지 본다.

    🔒 목록을 한 번에 검사하면 *"어느 핀도 실제로는 안 보는"* 구현이 통과한다 — 뮤테이션
    한 건이 잡히지 않는 자리를 파라미터화로 없앤다.
    """
    with pytest.raises(VersionUnavailable):
        _verify_frozen_authority(_job(**{column: "drifted"}), _Ctx())


def test_the_pin_list_matches_the_database_trigger() -> None:
    """🔒 트리거가 보는 필드와 워커가 보는 필드가 **같은 집합**이어야 한다.

    DB 는 enqueue 시점에, 워커는 실행 시점에 같은 것을 본다. 트리거에 필드가 하나 늘고
    여기가 안 늘면, 그 축은 **enqueue 후에 마음대로 바뀌어도 잡히지 않는다**
    (`[[sync-list-cannot-count-itself]]`).
    """
    sql = _MIGRATION.read_text(encoding="utf-8")
    start = sql.index("enforce_deep_agent_parent_freeze")
    body = sql[start : sql.index("deep_agent_job_transition")]
    identity_checked = set(re.findall(r"parent_identity ->> '(\w+)'", body))
    policy_checked = set(re.findall(r"parent_policy ->> '(\w+)'", body))
    # run_id·tenant_id 는 핀이 아니라 **결속**이라 따로 확인한다(아래 두 테스트).
    identity_checked -= {"run_id", "tenant_id"}
    policy_checked -= {"tenant_id"}
    executable_sql = (
        _MIGRATION.parent.parent / "contracts" / "0048_runtime_executable_digest_contract.sql"
    ).read_text(encoding="utf-8")
    assert "parent_identity ->> 'executable_digest'" in executable_sql
    identity_checked.add("executable_digest")

    assert identity_checked == {attribute for _, attribute in _PARENT_PINS}, (
        "트리거의 identity 대조와 워커의 `_PARENT_PINS` 가 갈라졌다"
    )
    assert policy_checked == {attribute for _, attribute in _POLICY_PINS}, (
        "트리거의 policy 대조와 워커의 `_POLICY_PINS` 가 갈라졌다"
    )


@pytest.mark.parametrize("digest", [None, "sha256:" + "b" * 64])
def test_a_job_with_a_different_executable_digest_is_refused(digest: str | None) -> None:
    with pytest.raises(VersionUnavailable, match="executable_digest"):
        _verify_frozen_authority(_job(executable_digest=digest), _Ctx())


def test_a_job_from_another_tenant_is_refused() -> None:
    with pytest.raises(VersionUnavailable):
        _verify_frozen_authority(_job(tenant_id="tenant-2"), _Ctx())


def test_a_model_dropped_from_the_allowlist_is_refused() -> None:
    """정책이 그 모델을 더 이상 허용하지 않으면 돌리지 않는다.

    ⚠️ 핀이 전부 맞아도 이건 따로 봐야 한다 — `model_name` 은 identity 와 같은데
    `allowed_models` 는 policy 쪽이라, 둘이 갈리는 순간이 실재한다.
    """

    class _NarrowPolicy(_Policy):
        allowed_models = ("deepseek-v4-pro",)

    class _NarrowCtx(_Ctx):
        policy = _NarrowPolicy()

    with pytest.raises(VersionUnavailable):
        _verify_frozen_authority(_job(), _NarrowCtx())


def test_a_non_mon03_parent_is_refused() -> None:
    class _Exe(_Ctx):
        capability = "exe01"

    with pytest.raises(VersionUnavailable):
        _verify_frozen_authority(_job(), _Exe())


# ── 프롬프트 대조 ─────────────────────────────────────────────────────────────


def test_the_specialist_matches_its_frozen_manifest() -> None:
    """양성 대조 — 코드의 specialist 가 매니페스트 핀과 맞는다."""
    specialist = _specialist_for(_job())
    assert specialist.name == dossier_specialist().name
    assert specialist.output_schema_ref == DOSSIER_OUTPUT_SCHEMA


def test_a_manifest_stored_as_json_text_is_accepted() -> None:
    """드라이버·픽스처에 따라 jsonb 가 문자열로 올 수 있다."""
    job = _job()
    job["specialist_manifest"] = json.dumps(job["specialist_manifest"])
    assert _specialist_for(job).name == dossier_specialist().name


@pytest.mark.parametrize("field", ["prompt_sha256", "skill_sha256", "name", "tool_names"])
def test_a_drifted_prompt_is_refused(field: str) -> None:
    """🔒 매니페스트에는 **해시만** 있다 — 본문은 코드가 정본이다.

    이 대조가 없으면 *"인가는 A 프롬프트로 받고 실행은 B 프롬프트로"* 가 조용히 성립한다.
    특히 `tool_names` 는 중요하다: 조사 specialist 에 도구가 붙으면
    `safe-fact:`/`document:approved:` 접두사 제약이 통째로 무의미해진다.
    """
    job = _job()
    job["specialist_manifest"][0][field] = ["web_search"] if field == "tool_names" else "drifted"
    with pytest.raises(VersionUnavailable):
        _specialist_for(job)


def test_an_unknown_output_schema_is_refused() -> None:
    """이 배포판이 모르는 스키마 버전의 job 은 돌리지 않는다."""
    graphs = FrozenPinDossierGraphs(
        resolve_context=lambda run_id, scope: _Ctx(),
        gateway=object(),
        scope="scope",
        store=object(),
        worker_id="w1",
    )
    with pytest.raises(VersionUnavailable):
        graphs(_job(output_schema_ref="schema:mon03-dossier-draft.v9"))


# ── 리스 하트비트 ─────────────────────────────────────────────────────────────


def test_the_heartbeat_extends_the_lease_at_every_model_boundary() -> None:
    """🔴 `assert_running` 은 production 호출자가 **0건**이었다(실측 2026-08-28).

    기본 리스는 120초다. 그보다 긴 초안은 리스가 만료돼 **다른 워커가 같은 job 을 다시
    집는다** — 두 초안이 같은 자리를 다툰다.
    """
    seen: list[dict[str, Any]] = []

    class _Store:
        def assert_running(self, **kwargs: Any) -> None:
            seen.append(kwargs)

    LeaseHeartbeat(store=_Store(), job_id="job-1", worker_id="w1", scope="s").before_model(
        {"messages": []}, None
    )
    assert seen == [{"job_id": "job-1", "worker_id": "w1", "scope": "s"}]


def test_losing_the_lease_stops_the_run() -> None:
    """소유권을 잃었으면 **계속 돌지 않는다** — 예외가 그대로 올라간다."""

    class _Store:
        def assert_running(self, **kwargs: Any) -> None:
            raise RuntimeError("lease lost")

    with pytest.raises(RuntimeError):
        LeaseHeartbeat(store=_Store(), job_id="job-1", worker_id="w1", scope="s").before_model(
            {"messages": []}, None
        )


def test_worker_projects_pending_and_new_results_without_reexecuting_completed_jobs():
    from types import SimpleNamespace

    from src.infrastructure.agents.dossier_result_projection import DossierProjectionReport

    events = []
    reports = iter(
        [
            DossierProjectionReport(projected=("old-case",)),
            DossierProjectionReport(
                projected=("new-case",), held=("held-case",), errors=("bad-case",)
            ),
        ]
    )

    def project(scope, *, limit):
        events.append(("project", scope, limit))
        return next(reports)

    worker = DossierWorker(
        tenant_ids=lambda: ["tenant"],
        scope_for=lambda tenant: tenant,
        runner_for=lambda tenant, scope: SimpleNamespace(
            run_once=lambda _: events.append(("run",)) or "new-job"
        ),
        result_projection=SimpleNamespace(run_once=project),
    )
    result = worker.run_once()
    assert events == [("project", "tenant", 1), ("run",), ("project", "tenant", 1)]
    assert result["job_ids"] == ["new-job"]
    assert result["projected_cases"] == ["old-case", "new-case"]
    assert result["projection_held"] == ["held-case"]
    assert result["projection_errors"] == ["bad-case"]
    assert result["errors"] == ["tenant"]
