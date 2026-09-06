"""제품 런타임과 운영 자동화의 아이덴티티 경계 (PLAN_62 Phase 2 · D62-03).

## 무엇을 지키는가

`.infra/spec.md` D-003 이 정한 경계다. 운영 자동화(`ops`)는 제품 런타임(`api`·`worker`)과
**다른 서비스 계정**을 쓰고, 서로의 시크릿을 읽지 못한다.

🔴 **경계가 사라지는 방식은 극적이지 않다.** 누가 악의로 여는 것이 아니라, 시크릿 하나를
추가하면서 접근 주체 목록에 계정을 하나 더 적는 것으로 열린다. 그 한 줄은 리뷰에서
자연스러워 보인다. 그래서 사람 눈이 아니라 테스트가 지킨다.

구체적으로 두 방향이다:

- 이슈 트래커 자격증명을 제품 SA 가 읽으면, 제품 런타임이 결함 원장을 쓸 수 있게 된다.
  그러면 제품 장애가 원장을 조작하는 경로가 생긴다.
- 제품 런타임 시크릿을 `ops` 가 읽으면, 운영 자동화가 테넌트 데이터에 닿는다.
  `ops` 는 결함을 다루는 자리이지 고객 데이터를 다루는 자리가 아니다.

## ⚠️ 이 센서의 한계

HCL 을 정식으로 파싱하지 않고 **우리가 작성한 목록 리터럴**을 읽는다. 표현을 크게 바꾸면
읽지 못한다. 그때는 조용히 통과하는 것이 아니라 **추출 실패로 빨개지도록** 만들었다
(각 추출 함수가 빈 결과를 거부한다). 판정 불가를 통과로 접는 것이 이 레포가 이미 겪은
실패 방식이다(`[[empty-criteria-reads-as-pass]]`).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ENV_MAIN = Path("infra/terraform/envs/prod/main.tf")
IDENTITY_MAIN = Path("infra/terraform/modules/identity/main.tf")

#: 서비스 계정 역할 키. 하나라도 늘거나 줄면 경계를 다시 판단해야 한다.
#:
#: 🔴 `kp` 는 감사(2026-09-03)가 연 자리다. 지식 플레인 VM 이 `migrate` 신원으로 돌고
#:    있었고, 그 계정은 주 DB 의 **소유자 롤 DSN**(`storeos-migration-dsn`)을 읽는다.
#:    Cloud SQL 이 AGE 를 지원하지 않아 지식 플레인만 자체 호스팅으로 남긴 것인데, 침해
#:    표면이 더 넓은 그 VM 에 좁은 쪽의 열쇠를 둔 셈이었다.
#: 🔒 **`kp` 가 읽어도 되는 시크릿은 하나도 없다.** 그 VM 은 Postgres 만 돌린다.
#:    아래 `test_secretless_accounts_read_nothing` 이 그것을 지킨다.
EXPECTED_ROLES: frozenset[str] = frozenset(
    {
        "deploy",
        "api",
        "worker",
        "ops",
        "web",
        "migrate",
        "tick",
        "kp",
        # 🔴 **샌드박스 두 신원** (PLAN_65 Phase 4). 제어 평면과 실행 평면을 나눈다.
        #    `sandbox_control` 은 원장을 적고 Job 을 치고, `sandbox_runner` 안에서는
        #    신뢰할 수 없는 코드가 돈다. 하나로 합치면 그 코드가 얻은 토큰이 원장
        #    데이터베이스와 Job 실행 권한까지 함께 들고 있게 된다.
        "sandbox_control",
        "sandbox_runner",
    }
)

#: 🔒 시크릿을 하나도 읽어서는 안 되는 주체. 목록이 아니라 **금지**다.
#:
#: 🔴 `sandbox_runner` 가 여기 있는 이유는 `kp` 와 다르다. `kp` 는 시크릿이 필요 없고,
#:    러너는 **시크릿을 주면 안 된다** - 그 컨테이너 안에서 도는 코드가 컨테이너의 env 를
#:    전부 읽을 수 있으므로, 거기 실린 시크릿은 실행된 코드에게 준 것과 같다.
SECRETLESS_ROLES: frozenset[str] = frozenset({"kp", "sandbox_runner"})

#: 제품 런타임 주체. 이들이 ops 전용 시크릿을 읽으면 안 된다.
PRODUCT_ROLES: frozenset[str] = frozenset({"api", "worker", "web", "migrate", "tick"})


def _list_literal(source: str, name: str) -> tuple[str, ...]:
    """`name = [ "a", "b" ]` 형태의 목록 리터럴을 뽑는다."""
    match = re.search(rf"{re.escape(name)}\s*=\s*\[(.*?)\]", source, re.DOTALL)
    assert match, (
        f"{name} 목록을 찾지 못했다. Terraform 표현이 바뀌었다면 이 추출기를 함께 고쳐라. "
        "판정 불가를 통과로 접지 않기 위해 여기서 실패시킨다."
    )
    values = tuple(re.findall(r'"([^"]+)"', match.group(1)))
    assert values, f"{name} 이 비어 있다"
    return values


def _map_values(source: str, name: str) -> tuple[str, ...]:
    """`name = { KEY = "value" }` 지도에서 값 쪽만 뽑는다.

    🔴 이 추출기는 **이 센서가 스스로 실명한 뒤에** 생겼다(2026-09-03). 런타임 시크릿
    목록을 `runtime_secret_ids = [...]` 에서 환경변수 이름과 짝지은 지도로 바꾸자
    `_list_literal` 이 그것을 못 찾았다.

    🥇 그때 이 파일은 **조용히 좁아지지 않고 실패했다.** 목록을 못 찾으면 통과가 아니라
    실패로 접기 때문이다([[refactor-blinds-the-sensor]] 의 반대 사례). 표현이 바뀔 수
    있다고 보고 판정 불가를 실패로 정해 둔 것이 실제로 값을 했다.
    """
    marker = f"\n  {name} = {{"
    assert marker in source, (
        f"{name} 지도를 찾지 못했다. Terraform 표현이 바뀌었다면 이 추출기를 함께 고쳐라."
    )
    start = source.index(marker) + len(marker) - 1
    depth = 0
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                block = source[start : index + 1]
                break
    else:  # pragma: no cover - 균형이 안 맞으면 파일이 이미 깨진 것이다
        raise AssertionError(f"{name} 지도의 끝을 찾지 못했다")
    values = tuple(re.findall(r'=\s*"([^"]+)"', block))
    assert values, f"{name} 이 비어 있다"
    return values


@pytest.fixture(scope="module")
def env_source() -> str:
    assert ENV_MAIN.is_file(), f"{ENV_MAIN} 가 없다"
    return ENV_MAIN.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def identity_source() -> str:
    assert IDENTITY_MAIN.is_file(), f"{IDENTITY_MAIN} 가 없다"
    return IDENTITY_MAIN.read_text(encoding="utf-8")


def test_the_service_account_roster_is_exactly_the_expected_set(identity_source: str) -> None:
    """서비스 계정 역할 키가 기대 집합과 같은가.

    늘어나면 새 주체가 생긴 것이고, 그 주체가 무엇을 읽어도 되는지 판단이 필요하다.
    줄어들면 어떤 워크로드가 남의 계정으로 도는 것이다.
    """
    block = re.search(r"service_accounts\s*=\s*\{(.*?)\n  \}", identity_source, re.DOTALL)
    assert block, "identity 모듈에서 service_accounts 지도를 찾지 못했다"
    roles = set(re.findall(r"^\s{4}(\w+)\s*=\s*\{", block.group(1), re.MULTILINE))
    assert roles == set(EXPECTED_ROLES), (
        f"서비스 계정 집합이 다르다.\n기대: {sorted(EXPECTED_ROLES)}\n실제: {sorted(roles)}\n"
        "계정을 더했다면 그 계정이 어떤 시크릿을 읽어도 되는지 먼저 정하고 "
        "`EXPECTED_ROLES` 와 PLAN_62 §4.1 을 함께 고쳐라."
    )


def test_ops_secrets_are_disjoint_from_product_secrets(env_source: str) -> None:
    """ops 전용 시크릿이 제품 시크릿 목록과 겹치지 않는가.

    겹치면 같은 항목이 두 목록에 들어가 접근 주체가 합쳐진다. 목록이 둘이면 언젠가
    갈라진다는 것의 반대편 함정이다.
    """
    runtime = set(_map_values(env_source, "runtime_secret_by_env"))
    migration_only = set(_list_literal(env_source, "migration_only_secret_ids"))
    ops_only = set(_list_literal(env_source, "ops_only_secret_ids"))

    assert ops_only.isdisjoint(runtime), (
        f"ops 전용 시크릿이 런타임 목록과 겹친다: {sorted(ops_only & runtime)}"
    )
    assert ops_only.isdisjoint(migration_only), (
        f"ops 전용 시크릿이 마이그레이션 목록과 겹친다: {sorted(ops_only & migration_only)}"
    )


def test_the_ops_identity_appears_only_in_the_ops_binding(env_source: str) -> None:
    """`ops` 계정이 접근 지도에서 자기 시크릿에만 나타나는가.

    🔴 이것이 D62-03 의 실체다. `local.sa["ops"]` 가 런타임 시크릿 항목에 한 번이라도
    들어가면 운영 자동화가 테넌트 데이터에 닿는다.
    """
    block = re.search(r"accessor_by_secret\s*=\s*merge\((.*?)\n  \)", env_source, re.DOTALL)
    assert block, (
        "accessor_by_secret 조립부를 찾지 못했다. 표현이 바뀌었다면 이 추출기를 함께 고쳐라."
    )
    body = block.group(1)

    ops_lines = [line for line in body.splitlines() if 'local.sa["ops"]' in line]
    assert len(ops_lines) == 1, (
        f'`local.sa["ops"]` 가 접근 지도에 {len(ops_lines)} 번 나타난다. '
        "정확히 한 번(ops 전용 시크릿)이어야 한다.\n" + "\n".join(ops_lines)
    )
    assert "ops_only_secret_ids" in ops_lines[0], (
        "ops 계정이 ops 전용이 아닌 시크릿에 바인딩돼 있다:\n" + ops_lines[0]
    )


def test_no_product_identity_reaches_the_ops_secret(env_source: str) -> None:
    """제품 주체가 ops 전용 시크릿에 닿지 않는가. 위 단언의 반대 방향이다.

    ## 🔴 이 단언은 한 번 거짓말을 했다 (2026-09-03, 뮤테이션으로 발견)

    처음에는 `\\[(.*?)\\]` 로 접근 주체 목록을 뽑았다. 그런데 주체 표현 자체가
    `local.sa["ops"]` 로 대괄호를 포함하므로, 비탐욕 매칭이 **첫 `]` 에서 끊겼다.**
    그래서 `[local.sa["ops"], local.sa["api"]]` 를 넣어도 추출된 문자열은
    `local.sa["ops"` 였고 단언은 **통과**했다.

    🥇 통과만 보고 넘어갔다면 이 센서는 계속 초록인 채로 아무것도 지키지 않았을 것이다.
    뮤테이션(경계를 일부러 깨고 빨개지는지 보는 것)이 그것을 드러냈다.
    `[[fixture-guarantees-what-the-test-asserts]]` 와 같은 계열의 실패다.

    이제는 **줄 단위**로 본다. 대괄호를 세지 않으므로 주체 표현이 바뀌어도 깨지지 않는다.
    """
    lines = [
        line for line in env_source.splitlines() if "for id in local.ops_only_secret_ids" in line
    ]
    assert lines, (
        "ops 전용 시크릿의 접근 주체 줄을 찾지 못했다. 표현이 바뀌었다면 이 추출기를 "
        "함께 고쳐라. 판정 불가를 통과로 접지 않기 위해 여기서 실패시킨다."
    )
    leaked = sorted(
        role for role in PRODUCT_ROLES for line in lines if f'local.sa["{role}"]' in line
    )
    assert not leaked, (
        f"제품 주체가 ops 전용 시크릿을 읽을 수 있다: {leaked}\n"
        "이슈 트래커 자격증명을 제품 SA 에 주면 제품 런타임이 결함 원장을 쓸 수 있게 된다.\n"
        + "\n".join(lines)
    )


def test_terraform_never_writes_secret_values(env_source: str) -> None:
    """시크릿 **값**을 만드는 리소스가 없는가.

    `google_secret_manager_secret_version` 을 선언하면 값이 Terraform state 에 평문으로
    들어간다. 그릇만 만들고 값은 사람이 넣는 것이 이 레포의 규율이다.
    """
    for path in Path("infra/terraform").rglob("*.tf"):
        source = path.read_text(encoding="utf-8")
        offenders = [
            line
            for line in source.splitlines()
            if line.lstrip().startswith('resource "google_secret_manager_secret_version"')
        ]
        assert not offenders, (
            f"{path} 가 시크릿 값을 선언한다. 값은 state 에 평문으로 들어간다:\n"
            + "\n".join(offenders)
        )


def test_secretless_accounts_read_nothing(env_source: str) -> None:
    """🔒 시크릿을 읽지 않기로 한 주체가 접근 지도에 등장하지 않는가.

    🔴 `kp` 는 지식 플레인 VM 의 신원이다. 그 VM 은 Postgres 만 돌리므로 GCP 시크릿을
    읽을 이유가 없다. 이전에는 그 자리에 `migrate` 가 있었고, 그 계정은 주 데이터베이스의
    **소유자 롤 DSN** 을 읽었다 — 자체 호스팅 VM 한 대가 뚫리면 관리형 DB 의 소유자
    권한까지 함께 넘어가는 배선이었다.

    ⚠️ 이 단언이 잡는 것은 악의가 아니라 **편의**다. 나중에 그 VM 에서 무언가를 읽어야 할
    때, 이미 있는 계정에 시크릿 하나를 더하는 것이 가장 쉬운 길로 보인다. 그 한 줄이
    경계를 지운다.
    """
    match = re.search(r"accessor_by_secret\s*=\s*merge\((.*?)\n  \)", env_source, re.DOTALL)
    assert match is not None, (
        "`accessor_by_secret = merge(...)` 를 찾지 못했다 — 추출이 낡았다.\n"
        "판정 불가를 통과로 접지 않는다([[empty-criteria-reads-as-pass]])."
    )
    block = match.group(1)

    # 🔒 양성 대조. 추출이 빗나가면 아래 금지 검사가 무엇이든 통과시킨다.
    for anchor in ("api", "worker", "migrate", "ops"):
        assert f'sa["{anchor}"]' in block, (
            f'접근 지도에서 앵커 sa["{anchor}"] 를 찾지 못했다 — 추출이 빗나갔다'
        )

    leaked = sorted(role for role in SECRETLESS_ROLES if f'sa["{role}"]' in block)
    assert leaked == [], (
        f"시크릿을 읽어서는 안 되는 주체가 접근 지도에 있다: {leaked}\n"
        "🔒 그 주체에게 정말 시크릿이 필요해졌다면, 이미 있는 계정에 얹지 말고 "
        "**무엇을 왜 읽는지** 먼저 정한 뒤 `SECRETLESS_ROLES` 에서 내려라."
    )
