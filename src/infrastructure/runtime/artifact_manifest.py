"""검수된 아티팩트 목록 → 이 리비전에 묶인 runtime artifact manifest (PLAN_54 C3 Phase 5).

## 왜 이 모듈이 생겼나 (실측 2026-08-22)

`graph_runs` 가 0행인 이유는 배선이 아니라 **설정**이다 —
`build_product_workflow_gateway()` 는 `RUNTIME_ARTIFACT_MANIFEST_JSON` 이 없으면 dev 에서
조용히 `None` 을 돌려주고, 그러면 `/tick` 이 claim 할 run 이 하나도 생기지 않는다
(`test/harness/test_agent_run_producer_wiring.py`).

그 JSON 을 만드는 코드는 **`.github/workflows/backend-deploy.yml` 의 jq 한 덩어리**뿐이었다.
결과가 둘이었다:

1. **로컬에서 만들 수 없다.** 그래서 `/tick` → 에이전트 → 승인 사슬이 로컬에서 한 번도
   관통된 적이 없다. 개발자가 생산자를 켤 방법 자체가 없었다.
2. **스키마 어휘가 둘이다.** 정본은 `artifacts.py`(파서)인데 jq 가 capability 목록·버전
   허용값·필드 이름을 다시 적었다. 한쪽만 바뀌면 조용히 갈라지고, 그 갈라짐은 배포가
   끝난 뒤 런타임에서야 드러난다.

## 경계

이 모듈은 **번역만** 한다. 무엇이 배포돼도 되는지는 정하지 않는다.

- 아티팩트 목록(어떤 capability 를 어느 버전으로 띄우는가)은 **검수된 입력**이다.
  배포에서는 `RUNTIME_ARTIFACTS_JSON`, 로컬에서는 이 모듈의 로컬 기본값이 그 자리다.
- `executable_digest` 는 **입력이 아니라 계산값**이다(`current_executable_digest()`).
  사람이 적을 수 있게 두면 이미지와 manifest 가 갈라진다.
- 스키마 검증은 **하지 않는다 — 되읽는다.** 조립 결과를 `load_runtime_artifact_manifest`
  로 다시 파싱해 통과해야만 돌려준다. 규칙을 여기 다시 적으면 어휘가 또 둘이 된다.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from src.infrastructure.runtime.artifacts import (
    MANIFEST_ARTIFACT_FIELDS,
    MANIFEST_SCHEMA_VERSION,
    RuntimeArtifactManifestError,
    load_runtime_artifact_manifest,
)

_DIGEST_FIELD = "executable_digest"

# 🔒 배포 env 는 `gcloud run deploy --set-env-vars "^|^A=1|B=2"` 로 넘어간다. manifest 안에
#    `|` 나 개행이 하나라도 들어가면 env 문자열이 **엉뚱한 곳에서 쪼개진다** — 증상은
#    "manifest 오류" 가 아니라 *변수 하나가 사라진 서버*라 원인을 가리키지 않는다.
_FORBIDDEN_IN_TRANSPORT = ("|", "\n", "\r")

# 아티팩트 dict 를 매번 같은 순서로 쓴다 — 입력 dict 의 삽입 순서가 달라도 같은 바이트가
# 나와야 "manifest 가 바뀌었나" 가 대답 가능한 질문이 된다.
_FIELD_ORDER: tuple[str, ...] = tuple(sorted(MANIFEST_ARTIFACT_FIELDS))


def compose_runtime_artifact_manifest(
    artifacts: Sequence[Mapping[str, Any]],
    *,
    deployment_id: str,
    executable_digest: str,
) -> str:
    """검수된 아티팩트 목록에 이 리비전의 digest 를 찍어 manifest JSON 을 만든다."""

    stamped: list[dict[str, Any]] = []
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, Mapping):
            raise RuntimeArtifactManifestError(f"artifact[{index}] must be an object")
        if _DIGEST_FIELD in artifact:
            raise RuntimeArtifactManifestError(
                f"artifact[{index}] must not carry {_DIGEST_FIELD} — the digest is computed "
                "from this image, and a hand-pinned one can silently disagree with it"
            )
        values = {**artifact, _DIGEST_FIELD: executable_digest}
        # 알 수 없는 키가 있으면 파서가 되읽기에서 거부한다 — 여기서 미리 지우지 않는다.
        ordered = {field: values[field] for field in _FIELD_ORDER if field in values}
        ordered.update({key: value for key, value in values.items() if key not in ordered})
        stamped.append(ordered)

    rendered = json.dumps(
        {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "deployment_id": deployment_id,
            "artifacts": stamped,
        },
        separators=(",", ":"),
    )
    if any(token in rendered for token in _FORBIDDEN_IN_TRANSPORT):
        raise RuntimeArtifactManifestError(
            "runtime artifact manifest must be single-line and free of '|' — the deploy env "
            "is pipe-delimited and would split elsewhere"
        )

    # 🔒 **되읽기가 곧 검증이다.** 조립이 파서가 거부할 것을 내놓을 수 없다.
    load_runtime_artifact_manifest(
        rendered,
        expected_deployment_id=deployment_id,
        expected_executable_digest=executable_digest,
    )
    return rendered


def render_manifest_from_env(
    env: Mapping[str, str],
    *,
    executable_digest: str | None = None,
) -> str:
    """CI 와 로컬이 **함께 부르는** 진입점.

    `deployment_id` 는 `SERVICE_VERSION` 이다 — 파서가 기동 시 둘의 일치를 요구하므로
    (`expected_deployment_id`), 여기서 갈라지면 조립이 아니라 **기동**이 죽는다.
    """

    raw = (env.get("RUNTIME_ARTIFACTS_JSON") or "").strip()
    if not raw:
        raise RuntimeArtifactManifestError("RUNTIME_ARTIFACTS_JSON is required")
    deployment_id = (env.get("SERVICE_VERSION") or "").strip()
    if not deployment_id:
        raise RuntimeArtifactManifestError("SERVICE_VERSION is required")
    try:
        artifacts = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeArtifactManifestError("RUNTIME_ARTIFACTS_JSON is not valid JSON") from exc
    if not isinstance(artifacts, list):
        raise RuntimeArtifactManifestError("RUNTIME_ARTIFACTS_JSON must be an array")

    if executable_digest is None:
        from src.infrastructure.runtime.executable_digest import current_executable_digest

        executable_digest = current_executable_digest()
    return compose_runtime_artifact_manifest(
        artifacts, deployment_id=deployment_id, executable_digest=executable_digest
    )


def main() -> int:
    try:
        sys.stdout.write(render_manifest_from_env(os.environ))
    except RuntimeArtifactManifestError as exc:
        print(f"runtime artifact manifest cannot be composed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised by the deploy workflow
    raise SystemExit(main())
