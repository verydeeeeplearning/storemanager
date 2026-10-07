"""PLAN_40 플래그가 **배포 계약에 실려서** 실제 런타임에 도착하는가 (PLAN_49 M6.1 · D-1).

## 왜 이 센서가 생겼나 (실측 2026-08-17)

`backend-deploy.yml` 의 `runtime_env` 에 PLAN_40 플래그가 **한 개도 없었다.**
`Plan40FeatureFlags.from_env` 는 미설정을 `False` 로 접고(fail-closed), 게이트
미들웨어는 인증보다 **먼저** 걸린다(`main.py:320-332`). 그래서 그대로 배포하면
BFF 라우트 32개가 전부 `503 feature_disabled` 를 받는다.

들키지 않은 이유가 둘이다:

1. **화면이 "준비 중" 으로 그린다.** 장애로 보이지 않으니 아무도 신고하지 않는다.
2. **기존 env 센서의 사각지대다.** `test_env_key_parity.py` 는 AST 로 `os.getenv("NAME")`
   같은 **리터럴** 을 모으는데, 이 23개는 frozenset 을 순회하는 `env.get(name)` 이라
   리터럴이 없다. 코드에도 문서에도 다 있는데 **아무 센서도 짝을 보지 않았다.**

그래서 이 파일은 문자열 존재가 아니라 **왕복(round-trip)** 을 본다 — 렌더된 배포
문자열을 다시 `Plan40FeatureFlags` 에 먹여, 켜라고 한 것만 켜지는지 확인한다.
`[[existence-check-is-not-correctness]]` · `[[red-gate-hides-defects]]`
"""

from __future__ import annotations

from pathlib import Path

import pytest
from src.infrastructure.api.feature_flags import (
    PLAN40_CONNECTOR_FLAGS,
    PLAN40_FEATURE_FLAGS,
    Plan40FeatureFlags,
)
from src.infrastructure.api.plan40_deploy_env import (
    Plan40DeployEnvError,
    render_plan40_runtime_env,
)

WORKFLOW = Path(".github/workflows/backend-deploy.yml")
BOOTSTRAP = Path("deploy/gcp/bootstrap-production.sh")
PRODUCTION_ENV_EXAMPLE = Path("deploy/gcp/production.env.example")

_ALL_FLAGS = PLAN40_FEATURE_FLAGS | PLAN40_CONNECTOR_FLAGS


def _source() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _parse(block: str) -> dict[str, str]:
    """`|` 로 이어붙인 Cloud Run env 조각을 다시 매핑으로 되돌린다."""
    return dict(segment.split("=", 1) for segment in block.split("|"))


def test_the_vocabulary_is_not_empty() -> None:
    """열거가 0건이면 아래 전부가 **공허하게** 통과한다."""
    assert len(PLAN40_FEATURE_FLAGS) >= 10
    assert len(PLAN40_CONNECTOR_FLAGS) >= 5
    assert PLAN40_FEATURE_FLAGS.isdisjoint(PLAN40_CONNECTOR_FLAGS)


def test_every_known_flag_is_declared_explicitly() -> None:
    """23개 전부가 나와야 한다 — 빠진 이름은 배포 후 조용히 `False` 다.

    `--set-env-vars` 는 env 집합을 **통째로 교체**하므로, 여기 없는 이름은
    Cloud Run 에서 아예 사라진다. 그래서 끄는 것도 `=false` 로 **명시**한다.
    """
    block = render_plan40_runtime_env(products="none", connectors="none")
    assert set(_parse(block)) == _ALL_FLAGS


def test_the_rendered_block_round_trips_through_the_runtime_parser() -> None:
    """켜라고 한 것만 켜진다 — 배포 문자열 ↔ 런타임 파서의 왕복 대조.

    이 테스트가 이 파일의 핵심이다. 문자열이 있는지가 아니라, 그 문자열이
    **실제 게이트를 여는지**를 묻는다.
    """
    products = sorted(PLAN40_FEATURE_FLAGS)[:3]
    connectors = sorted(PLAN40_CONNECTOR_FLAGS)[:1]
    block = render_plan40_runtime_env(products=",".join(products), connectors=",".join(connectors))

    flags = Plan40FeatureFlags.from_env(_parse(block))
    enabled = {name for name in _ALL_FLAGS if flags.enabled(name)}
    assert enabled == set(products) | set(connectors)


def test_none_disables_every_flag_through_the_real_parser() -> None:
    block = render_plan40_runtime_env(products="none", connectors="none")
    flags = Plan40FeatureFlags.from_env(_parse(block))
    assert not any(flags.enabled(name) for name in _ALL_FLAGS)


def _declared_posture(name: str) -> str:
    """`production.env.example` 이 **실제로 적어 둔** 값. 재구성하지 않고 읽는다."""
    for line in PRODUCTION_ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise AssertionError(f"{name} 이 배포 예시에 없다 — 자세를 읽을 곳이 사라졌다")


def test_the_reviewed_production_posture_round_trips() -> None:
    """배포 예시가 선언한 자세가 실제 런타임 파서에서 재현되는가.

    🔴 **2026-08-18 — 이 테스트는 자세를 *검사*하는 대신 *정의*하고 있었다**(감사 §2).
    예전에는 `PLAN40_FEATURE_FLAGS` **전체**를 렌더해 놓고 그것을 "reviewed" 라 불렀다.
    그러면 배포 예시가 무엇을 켜든 상관없이 초록이다 — 사람 검토 전인 플래그가 예시에
    들어가도 잡을 센서가 없다는 것이 감사의 지적이었고, 원인이 정확히 이 재구성이다.

    이제 **파일을 읽는다.** 예시가 곧 주장이고, 주장이 바뀌면 여기가 그 변화를 본다.
    """
    products = _declared_posture("PLAN40_ENABLED_FEATURE_FLAGS")
    connectors = _declared_posture("PLAN40_ENABLED_CONNECTOR_FLAGS")

    # 양성 대조 — 빈 값이면 아래 비교가 공허해진다(렌더러도 빈 값을 거부하지만 명시한다).
    assert products and connectors, "배포 예시의 자세가 비었다 — 읽을 것이 없다"

    block = render_plan40_runtime_env(products=products, connectors=connectors)
    flags = Plan40FeatureFlags.from_env(_parse(block))
    enabled = {name for name in _ALL_FLAGS if flags.enabled(name)}

    expected = set() if products == "none" else set(products.split(","))
    if connectors != "none":
        expected |= set(connectors.split(","))
    assert enabled == expected, (
        f"배포 예시가 켜라고 한 것({sorted(expected)})과 런타임이 켜는 것"
        f"({sorted(enabled)})이 다르다"
    )


def test_no_outbound_connector_is_open_in_the_reviewed_posture() -> None:
    """🔒 **커넥터는 전부 닫혀 있어야 한다** — 하나라도 열리면 실제 고객·직원에게 나간다.

    각 커넥터는 자기 사업 검토(카카오 채널·템플릿 심사, POS 배선)를 통과해야 한다.
    특히 `CONNECTOR_KAKAO_EMPLOYEE_NOTIFY` 는 방금 만든 알림 채널 정책
    (`notification_channel_policy`)이 지키는 바로 그 경로이고, 그 정책 뒤의
    카카오 알림톡 드라이버는 PLAN_70 Phase 2 에서 지웠다(실 send 는 한 번도 구현되지 않았다).
    배포에서 열어도 발신 경로가 없다.
    """
    assert _declared_posture("PLAN40_ENABLED_CONNECTOR_FLAGS") == "none", (
        "커넥터가 배포 예시에서 열렸다. 해당 커넥터의 사업 검토가 끝났는지, 그리고 "
        "대응 드라이버가 실제로 구현됐는지 확인하고 이 단언을 갱신하라 — 지금 문구는 "
        "'외부로 나가는 것이 없다' 를 보증한다."
    )


def test_f09_rides_in_the_posture_only_because_runbook_execution_is_db_locked() -> None:
    """🔒 **결정 D-C 의 전제를 코드에 묶어 둔다** (감사 §2).

    `PLAN_43` 의 게이트는 원래 *"사람 검토 전 기능을 열지 않는다"* 였고 배포 예시는 이미
    `F09_INCIDENTS` 를 싣고 있었다 — 정면 충돌이었다. 해소는 **켜되 근거를 적는 것**이었다:
    위험한 하위경로(런북 자동실행)가 DB 권한으로 별도로 잠겨 있어, 켜져도
    "직원 신고 → 사람이 직접 종결" 까지만 돈다.

    ⚠️ 그 잠금이 풀리면 **근거가 사라지는데 플래그는 켜진 채로 남는다.** 그 조합을 여기서
    막는다. 잠금을 의도적으로 푸는 날에는 이 단언이 F09 를 자세에서 뺄지 함께 묻는다.
    """
    posture = _declared_posture("PLAN40_ENABLED_FEATURE_FLAGS")
    if "F09_INCIDENTS" not in posture.split(","):
        return  # 자세에서 빠졌다면 이 전제는 더 이상 필요 없다.

    migration = Path(
        "src/infrastructure/persistence/migrations/0058_f09_incident_lifecycle.sql"
    ).read_text(encoding="utf-8")
    assert "REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON incident_runbook_versions FROM app" in (
        migration
    ), (
        "런북 등록이 app 롤에 열렸는데 `F09_INCIDENTS` 는 여전히 배포 자세에 있다. "
        "D-C 가 F09 를 켠 근거가 바로 이 잠금이었다(감사 §2) — 잠금을 푼다면 "
        "`PLAN_00` 의 PLAN_43 행과 배포 예시를 함께 다시 판단하라."
    )


def test_an_unknown_flag_name_is_rejected() -> None:
    """오타는 **조용한 no-op** 이 되면 안 된다 — 그게 D-1 과 같은 실패 모양이다."""
    with pytest.raises(Plan40DeployEnvError, match="F05_MARGIN_GAURD"):
        render_plan40_runtime_env(products="F05_MARGIN_GAURD", connectors="none")


def test_a_connector_cannot_ride_in_the_product_list() -> None:
    """계층 혼동은 오류다 — 외부 write 커넥터가 제품 목록으로 새어 들어오면 안 된다."""
    connector = sorted(PLAN40_CONNECTOR_FLAGS)[0]
    with pytest.raises(Plan40DeployEnvError, match="connector"):
        render_plan40_runtime_env(products=connector, connectors="none")


def test_a_product_flag_cannot_ride_in_the_connector_list() -> None:
    product = sorted(PLAN40_FEATURE_FLAGS)[0]
    with pytest.raises(Plan40DeployEnvError, match="product"):
        render_plan40_runtime_env(products="none", connectors=product)


@pytest.mark.parametrize(
    "products",
    ["", "   ", "MANAGER_CASES_READ,MANAGER_CASES_READ", "MANAGER_CASES_READ,,F09_INCIDENTS"],
    ids=["empty", "blank", "duplicate", "empty-token"],
)
def test_malformed_lists_are_rejected(products: str) -> None:
    """빈 값은 '전부 끄기'가 아니다 — 미설정과 구분되지 않으므로 `none` 을 요구한다."""
    with pytest.raises(Plan40DeployEnvError):
        render_plan40_runtime_env(products=products, connectors="none")


def test_the_block_is_single_line_and_delimiter_safe() -> None:
    """`^|^` 구분자 계약을 깨면 Cloud Run 이 env 를 통째로 잘못 자른다."""
    block = render_plan40_runtime_env(
        products=",".join(sorted(PLAN40_FEATURE_FLAGS)), connectors="none"
    )
    assert "\n" not in block and "\r" not in block
    segments = block.split("|")
    assert len(segments) == len(_ALL_FLAGS)
    for segment in segments:
        name, _, value = segment.partition("=")
        assert name in _ALL_FLAGS, segment
        assert value in {"true", "false"}, segment
    assert segments == sorted(segments), "결정론적 순서여야 diff 가 읽힌다"


def test_the_deploy_workflow_carries_the_flag_block_into_runtime_env() -> None:
    """배포가 실제로 이 블록을 candidate revision 에 싣는가."""
    source = _source()

    assert "PLAN40_ENABLED_FEATURE_FLAGS: ${{ vars.PLAN40_ENABLED_FEATURE_FLAGS }}" in source
    assert "PLAN40_ENABLED_CONNECTOR_FLAGS: ${{ vars.PLAN40_ENABLED_CONNECTOR_FLAGS }}" in source

    required = source.split("for name in ", 1)[1].split("; do", 1)[0]
    assert "PLAN40_ENABLED_FEATURE_FLAGS" in required
    assert "PLAN40_ENABLED_CONNECTOR_FLAGS" in required

    assert "python -m src.infrastructure.api.plan40_deploy_env" in source
    assert "PLAN40_RUNTIME_ENV=" in source

    rollout = source.split("- name: Deploy a zero-traffic candidate", 1)[1].split(
        "- name: Promote candidate", 1
    )[0]
    runtime_env = rollout.split('runtime_env="', 1)[1].split('"\n', 1)[0]
    assert "${PLAN40_RUNTIME_ENV}" in runtime_env


def test_the_flag_block_is_rendered_before_the_rollout_consumes_it() -> None:
    """생산 step 이 소비 step 보다 앞서야 한다 — 순서가 뒤집히면 빈 값이 실린다."""
    source = _source()
    assert source.index("python -m src.infrastructure.api.plan40_deploy_env") < source.index(
        "- name: Deploy a zero-traffic candidate"
    )


def test_every_flag_stays_documented_in_the_local_env_template() -> None:
    """24번째 플래그가 생겨도 `.env.example` 이 따라오는가.

    `test_env_key_parity.py` 는 AST 로 리터럴 키를 모으는데 이 23개는 frozenset 을
    순회하는 `env.get(name)` 이라 **리터럴이 없다** — 그 센서의 사각지대다.
    여기서 어휘를 정본 삼아 문서를 대조한다.
    """
    documented = {
        line.split("=", 1)[0].strip()
        for line in Path(".env.example").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert _ALL_FLAGS <= documented, f"미문서 플래그: {sorted(_ALL_FLAGS - documented)}"


def test_bootstrap_publishes_the_flag_variables() -> None:
    """운영자가 콘솔에서 손으로 넣지 않도록 bootstrap 이 vars 를 발행한다."""
    bootstrap = BOOTSTRAP.read_text(encoding="utf-8")
    example = PRODUCTION_ENV_EXAMPLE.read_text(encoding="utf-8")

    for name in ("PLAN40_ENABLED_FEATURE_FLAGS", "PLAN40_ENABLED_CONNECTOR_FLAGS"):
        assert f"{name}=''" in example or f"{name}='" in example, name
        assert bootstrap.count(name) >= 3, f"{name}: allowlist·검증·발행 셋 다 필요하다"
