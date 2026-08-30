"""run 생산자를 여는 manifest를 **누가 조립하는가** (PLAN_54 C3 Phase 5).

## 무엇이 있었나 (실측 2026-08-22)

`graph_runs` 가 0행인 이유는 배선이 아니라 **설정**이었다(C1 Phase 6에서 등재).
`build_product_workflow_gateway()` 는 `RUNTIME_ARTIFACT_MANIFEST_JSON` 이 없으면
dev 에서 조용히 `None` 을 돌려준다. 그래서 물어야 할 다음 질문은 하나다 —
**그 JSON 은 누가 만드는가?**

답은 `.github/workflows/backend-deploy.yml` 의 **bash/jq 한 덩어리**였다. 결과 둘:

1. **로컬에서는 만들 수 없다.** jq 로 짜여 YAML 안에 박혀 있으니 개발자가 부를 수
   없고, 따라서 `/tick` → 에이전트 → 승인 사슬이 **로컬에서 한 번도 관통된 적이
   없다.** (C3 Phase 7 "관통 검증" 이 바로 여기서 막힌다.)
2. **어휘가 둘이다.** 스키마의 정본은 `artifacts.py`(파서)인데 jq 가 capability 목록·
   버전 허용값·필드 이름을 **다시 적어** 두었다. 이 레포가 반복해 겪은
   `[[one-field-two-questions]]` 의 사촌 — 한쪽만 바뀌면 조용히 갈라진다.

## 이 파일이 고정하는 것

조립을 **파서와 같은 층**으로 옮기고, 조립 결과를 **그 파서로 되읽어** 검증한다.
조립이 파서가 거부할 것을 만들어 낼 수 없다는 뜻이다 — 그러면 "배포 때 처음 알게 되는
manifest 오류" 가 구조적으로 불가능해진다.
"""

from __future__ import annotations

import json

import pytest
from src.infrastructure.runtime.artifact_manifest import (
    compose_runtime_artifact_manifest,
    render_manifest_from_env,
)
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactManifestError,
    load_runtime_artifact_manifest,
)

_DIGEST = "sha256:" + "a" * 64


def _artifact(capability: str = "mon03", **overrides: str) -> dict[str, str]:
    """검수된 입력 한 줄 — **`executable_digest` 가 없다.** 그것이 요점이다."""

    base = {
        "artifact_ref": f"{capability}-v1",
        "capability": capability,
        "graph_version": "graph-v1",
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "model_name": "deepseek-v4-flash",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }
    base.update(overrides)
    return base


def test_composition_stamps_this_revisions_digest_onto_every_artifact() -> None:
    """🔒 digest 는 **입력이 아니라 계산값**이다.

    사람이 손으로 적을 수 있게 두면 이미지와 manifest 가 갈라지고, 그 갈라짐은
    배포가 끝난 뒤 런타임에서야 드러난다.
    """

    raw = compose_runtime_artifact_manifest(
        [_artifact("mon03"), _artifact("peo01")],
        deployment_id="deploy-sha",
        executable_digest=_DIGEST,
    )

    manifest = load_runtime_artifact_manifest(
        raw, expected_deployment_id="deploy-sha", expected_executable_digest=_DIGEST
    )
    assert {artifact.capability for artifact in manifest.artifacts} == {"mon03", "peo01"}
    assert all(artifact.executable_digest == _DIGEST for artifact in manifest.artifacts)


def test_a_hand_pinned_digest_in_the_input_is_refused() -> None:
    """🔴 입력이 digest 를 들고 오면 **조립이 계산한 값과 조용히 다를 수 있다.**

    덮어써 주는 것도 답이 아니다 — 그러면 사람이 적은 값이 말없이 사라져,
    적은 사람은 자기가 고정했다고 믿는다.
    """

    with pytest.raises(RuntimeArtifactManifestError, match="executable_digest"):
        compose_runtime_artifact_manifest(
            [_artifact(executable_digest=_DIGEST)],
            deployment_id="deploy-sha",
            executable_digest=_DIGEST,
        )


def test_the_output_can_never_break_the_pipe_delimited_deploy_env() -> None:
    """🔒 운반 수단이 계약의 일부다.

    배포는 `gcloud run deploy --set-env-vars "^|^A=1|B=2"` 로 값을 넘긴다. manifest 안에
    `|` 나 개행이 하나라도 들어가면 **env 문자열 전체가 다른 곳에서 잘린다** — 그 결과는
    "manifest 가 이상하다" 가 아니라 *엉뚱한 변수가 사라진 서버*다.

    ⚠️ 이 검사는 jq 판에 있었다. Python 으로 옮기면서 빠뜨리면 조립은 성공하고 배포가
       깨진다 — 옮김이 규칙을 잃는 전형적인 자리다.
    """

    with pytest.raises(RuntimeArtifactManifestError, match="single-line"):
        compose_runtime_artifact_manifest(
            [_artifact(artifact_ref="mon03|v1")],
            deployment_id="deploy-sha",
            executable_digest=_DIGEST,
        )

    clean = compose_runtime_artifact_manifest(
        [_artifact()], deployment_id="deploy-sha", executable_digest=_DIGEST
    )
    assert "|" not in clean and "\n" not in clean and "\r" not in clean


def test_composition_cannot_emit_what_the_running_image_would_reject() -> None:
    """🔒 **되읽기가 곧 검증이다.** 조립이 자기 규칙을 따로 적으면 어휘가 다시 둘이 된다.

    그래서 이 테스트는 조립이 무엇을 검사하는지 묻지 않고, *파서가 거부하는 것을 조립이
    내놓을 수 있는가* 만 묻는다.
    """

    with pytest.raises(RuntimeArtifactManifestError):
        compose_runtime_artifact_manifest(
            [_artifact("future_capability")],
            deployment_id="deploy-sha",
            executable_digest=_DIGEST,
        )

    with pytest.raises(RuntimeArtifactManifestError):
        compose_runtime_artifact_manifest(
            [_artifact(graph_version="graph-v9")],
            deployment_id="deploy-sha",
            executable_digest=_DIGEST,
        )

    with pytest.raises(RuntimeArtifactManifestError):
        compose_runtime_artifact_manifest([], deployment_id="deploy-sha", executable_digest=_DIGEST)


def test_composition_is_deterministic() -> None:
    """같은 입력이면 같은 바이트 — "manifest 가 바뀌었나" 가 대답 가능한 질문이 된다."""

    args = ([_artifact("mon03"), _artifact("exe01")], "deploy-sha", _DIGEST)
    first = compose_runtime_artifact_manifest(
        args[0], deployment_id=args[1], executable_digest=args[2]
    )
    second = compose_runtime_artifact_manifest(
        args[0], deployment_id=args[1], executable_digest=args[2]
    )
    assert first == second


def test_the_env_renderer_is_what_ci_and_local_dev_both_call() -> None:
    """🔒 진입점이 하나여야 CI 와 로컬이 같은 manifest 를 만든다.

    `deployment_id` 는 `SERVICE_VERSION` 이다 — 파서가 둘의 일치를 요구하므로
    (`expected_deployment_id`), 여기서 갈라지면 기동이 죽는다.
    """

    rendered = render_manifest_from_env(
        {
            "RUNTIME_ARTIFACTS_JSON": json.dumps([_artifact()]),
            "SERVICE_VERSION": "deploy-sha",
        },
        executable_digest=_DIGEST,
    )
    assert (
        load_runtime_artifact_manifest(rendered, expected_deployment_id="deploy-sha").deployment_id
        == "deploy-sha"
    )

    with pytest.raises(RuntimeArtifactManifestError, match="SERVICE_VERSION"):
        render_manifest_from_env(
            {"RUNTIME_ARTIFACTS_JSON": json.dumps([_artifact()])},
            executable_digest=_DIGEST,
        )

    with pytest.raises(RuntimeArtifactManifestError, match="RUNTIME_ARTIFACTS_JSON"):
        render_manifest_from_env({"SERVICE_VERSION": "deploy-sha"}, executable_digest=_DIGEST)
