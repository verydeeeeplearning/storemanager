"""DEP-02 로컬 배포 계약 센서.

Cloud Run 자체를 여기서 호출하지 않는다. 대신 후보를 만드는 workflow의 명령 순서를
검사해서 API·tick worker·Scheduler가 같은 릴리스 번들을 가리키는지 확인한다. 이 검사가
없으면 API만 새 revision으로 바뀌고 worker 또는 Scheduler는 이전 버전에 남는 조합이
배포 성공처럼 보인다.
"""

from __future__ import annotations

from pathlib import Path

WORKFLOW = Path(".github/workflows/backend-deploy.yml")
RUNTIME_TF = Path("infra/terraform/modules/runtime/main.tf")


def _source() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _section(source: str, start: str, end: str) -> str:
    return source.split(start, 1)[1].split(end, 1)[0]


def test_api_and_worker_are_required_candidate_targets() -> None:
    source = _source()
    required = _section(
        source,
        "for name in PROJECT_ID REGION",
        "; do",
    )
    assert "API_SERVICE" in required
    assert "WORKER_SERVICE" in required
    assert "WORKER_SERVICE: ${{ vars.GCP_WORKER_SERVICE || 'store-os-worker' }}" in source


def test_candidate_commands_share_digest_version_and_manifest() -> None:
    source = _source()
    rollout = _section(
        source,
        "- name: Deploy a zero-traffic candidate and verify it (API and worker)",
        "- name: Promote candidate, configure Scheduler, and smoke the active route",
    )

    # Both service deploys must consume the same immutable image output.
    api = rollout.split('gcloud run deploy "$API_SERVICE"', 1)[1]
    worker = rollout.split('gcloud run deploy "$WORKER_SERVICE"', 1)[1]
    for command in (api, worker):
        assert '"${{ steps.digest.outputs.ref }}"' in command
        assert "--no-traffic" in command

    assert "SERVICE_VERSION=${GITHUB_SHA}" in rollout
    assert "RUNTIME_ARTIFACT_MANIFEST_JSON=${RUNTIME_ARTIFACT_MANIFEST_JSON}" in rollout
    assert rollout.count('--set-env-vars "$runtime_env"') >= 2
    assert rollout.count('--set-secrets "$RUNTIME_SECRET_MAP"') >= 2
    assert 'echo "worker_candidate=' in rollout
    assert 'echo "worker_url=' in rollout
    assert "scripts/checks/smoke_worker_route.py" in rollout
    assert 'gcloud run jobs deploy "$worker_smoke_job"' in rollout
    assert 'gcloud run jobs execute "$worker_smoke_job"' in rollout
    assert "trap cleanup_worker_smoke EXIT" in rollout


def test_scheduler_and_tick_smoke_target_worker_url() -> None:
    source = _source()
    promote = _section(
        source,
        "- name: Promote candidate, configure Scheduler, and smoke the active route",
        "- name: Retire digest-less revisions",
    )
    assert '--uri "${{ steps.rollout.outputs.worker_service_url }}/tick"' in promote
    assert "smoke_worker_route.py" in promote
    assert "TARGET_URL=${{ steps.rollout.outputs.worker_service_url }}" in promote
    assert 'gcloud run jobs execute "$active_worker_smoke_job"' in promote
    assert "service_url }}/readyz" in promote

    terraform = RUNTIME_TF.read_text(encoding="utf-8")
    assert 'shared_image["worker"].uri}/tick' in terraform


def test_candidate_promotion_is_all_or_revert_guarded() -> None:
    source = _source()
    finalizer = _section(
        source,
        "- name: Restore production after failure or cancellation",
        "  notify:",
    )
    snapshot = _section(
        source,
        "- name: Capture immutable production rollback snapshot",
        "- name: Persist rollback snapshot",
    )
    promote = _section(
        source,
        "- name: Promote candidate, configure Scheduler, and smoke the active route",
        "- name: Retire digest-less revisions",
    )

    assert "worker-before.json" in snapshot
    assert "worker-before.yaml" in snapshot
    assert "worker-iam-before.json" in snapshot
    assert 'gcloud run services update-traffic "$API_SERVICE"' in promote
    assert 'gcloud run services update-traffic "$WORKER_SERVICE"' in promote
    assert "steps.worker_candidate.outcome" in finalizer or "WORKER_CANDIDATE_REVISION" in finalizer
    assert "always()" in finalizer
    assert "restore-production-snapshot.sh" in finalizer
