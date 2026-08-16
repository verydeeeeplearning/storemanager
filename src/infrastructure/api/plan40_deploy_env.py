"""PLAN_40 플래그를 Cloud Run runtime env 조각으로 렌더한다 (PLAN_49 M6.1 · D-1).

## 왜 이 모듈이 있나 (실측 2026-08-17)

`backend-deploy.yml` 의 `runtime_env` 에 PLAN_40 플래그가 **한 개도 없었다.**
`Plan40FeatureFlags.from_env` 는 미설정을 `False` 로 접고(fail-closed), 게이트
미들웨어는 인증보다 **먼저** 걸린다. 그대로 배포하면 BFF 라우트 32개가 전부
`503 feature_disabled` 를 받고 화면에는 *"준비 중"* 으로 그려진다 — 장애로
보이지 않아서 아무도 신고하지 않는다.

🔒 **어휘의 출처는 하나다.** 워크플로 bash 가 23개 이름을 다시 적으면 목록이 둘이
되고, 플래그를 추가할 때 한쪽만 바뀐다. 그래서 배포는 `feature_flags.py` 를 그대로
읽는 이 모듈을 **호출**한다(`python -m ...`) — `executable_digest` 와 같은 방식이다.

🔒 **끄는 것도 `=false` 로 명시한다.** `gcloud run deploy --set-env-vars` 는 env 집합을
통째로 **교체**하므로 여기 없는 이름은 Cloud Run 에서 사라진다. 동작은 어차피
fail-closed 로 같지만, 배포된 상태를 워크플로만 보고 **설명할 수 있어야** 한다.

🔒 **빈 값은 '전부 끄기'가 아니다.** 미설정과 구분되지 않기 때문이다. 전부 끄려면
`none` 이라고 **말해야** 한다 — 침묵이 동작이 되는 것을 막는다.

러너에는 의존성이 설치돼 있지 않다. 여기서 stdlib 밖을 import 하면 배포 검증
step 이 그 자리에서 죽는다.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable, Mapping

from src.infrastructure.api.feature_flags import (
    PLAN40_CONNECTOR_FLAGS,
    PLAN40_FEATURE_FLAGS,
)

#: 전부 끄겠다는 **명시적** 표명. 빈 문자열은 받지 않는다.
DISABLE_ALL = "none"

PRODUCT_ENV_VAR = "PLAN40_ENABLED_FEATURE_FLAGS"
CONNECTOR_ENV_VAR = "PLAN40_ENABLED_CONNECTOR_FLAGS"


class Plan40DeployEnvError(ValueError):
    """배포 플래그 선언이 검토된 어휘와 맞지 않는다."""


def render_plan40_runtime_env(*, products: str, connectors: str) -> str:
    """켤 플래그 목록 둘을 받아 `NAME=true|NAME=false` 조각을 만든다.

    반환 문자열은 `gcloud run deploy --set-env-vars "^|^..."` 의 `|` 구분자 계약을
    따르는 단일 라인이며, 이름 순으로 정렬돼 있어 배포 diff 를 읽을 수 있다.
    """

    enabled = _select(products, PLAN40_FEATURE_FLAGS, tier="product") | _select(
        connectors, PLAN40_CONNECTOR_FLAGS, tier="connector"
    )
    names = sorted(PLAN40_FEATURE_FLAGS | PLAN40_CONNECTOR_FLAGS)
    return "|".join(f"{name}={'true' if name in enabled else 'false'}" for name in names)


def render_from_env(env: Mapping[str, str]) -> str:
    """배포 워크플로가 넘긴 두 변수에서 조각을 만든다."""

    return render_plan40_runtime_env(
        products=_require(env, PRODUCT_ENV_VAR),
        connectors=_require(env, CONNECTOR_ENV_VAR),
    )


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name)
    if value is None:
        raise Plan40DeployEnvError(
            f"{name} is required; use '{DISABLE_ALL}' to state that every flag stays off"
        )
    return value


def _select(raw: str, vocabulary: frozenset[str], *, tier: str) -> frozenset[str]:
    other = "connector" if tier == "product" else "product"
    foreign = PLAN40_CONNECTOR_FLAGS if tier == "product" else PLAN40_FEATURE_FLAGS

    value = raw.strip()
    if not value:
        raise Plan40DeployEnvError(
            f"{tier} flag list is empty; use '{DISABLE_ALL}' to disable every {tier} flag"
        )
    if value == DISABLE_ALL:
        return frozenset()

    selected: set[str] = set()
    for token in value.split(","):
        name = token.strip()
        if not name:
            raise Plan40DeployEnvError(f"{tier} flag list contains an empty entry: {raw!r}")
        if name in foreign:
            raise Plan40DeployEnvError(
                f"{name} is a {other} flag and cannot be enabled through the {tier} list"
            )
        if name not in vocabulary:
            raise Plan40DeployEnvError(
                f"{name} is not a known {tier} flag; expected one of {_render(vocabulary)}"
            )
        if name in selected:
            raise Plan40DeployEnvError(f"{name} is listed twice in the {tier} flag list")
        selected.add(name)
    return frozenset(selected)


def _render(names: Iterable[str]) -> str:
    return ", ".join(sorted(names))


def main() -> int:
    try:
        print(render_from_env(os.environ))
    except Plan40DeployEnvError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised by the deploy workflow
    raise SystemExit(main())
