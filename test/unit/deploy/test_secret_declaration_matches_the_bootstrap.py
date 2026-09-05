"""Terraform 이 만드는 시크릿과 부트스트랩이 값을 넣는 시크릿이 같은 집합인가 (2026-09-05, CFG-6).

## 🔴 왜 두 자리가 갈라지면 조용한가

Terraform 은 **그릇만** 만든다(`modules/secrets/main.tf` 머리말: 값을 state 에 넣지 않는다).
값은 `deploy/gcp/bootstrap-production.sh` 가 넣는다. 즉 시크릿 하나가 실제로 쓰이려면 두
자리에 다 있어야 한다.

한쪽만 있으면 실패가 배포 시점이 아니라 **런타임의 조용한 결함**으로 나타난다. 그릇만 있고
값이 없으면 Cloud Run 이 빈 값을 마운트하고, 그 서비스는 뜨지만 해당 기능만 동작하지 않는다.
반대로 값만 넣으려 하면 스크립트가 없는 그릇에 쓰려다 죽는데, 그쪽은 최소한 시끄럽다.

⚠️ 이미 겪은 형태다. `bizinfo-crtfc-key` 를 migration SA 접근 목록에서 빠뜨리면 공고 인입
   Job 이 **매일 조용히 0건**을 수집한다. 0건은 이 배치에서 정상값이라 아무 신호도 없다
   (`envs/prod/main.tf` 의 주석이 그 사실을 적는다).

## 🔒 이 센서가 보는 것

Terraform 의 `all_secret_ids`(runtime · migration_only · ops_only)와 부트스트랩이 이름을
아는 시크릿을 대조한다.

🔴 **감사 CFG-6 의 수치는 틀렸다.** *"22개 중 5개만 다룬다"* 고 적혀 있었는데 실측
   2026-09-05 기준 부트스트랩은 **21개**를 안다. 실제 공백은 `ops-issue-tracker-token`
   하나이고, 그것은 아래 등재에 사유와 함께 있다. 처방을 크게 적으면 착수 규모를 잘못
   잡고, 잘못 잡은 규모는 착수를 미루게 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_TERRAFORM = _ROOT / "infra" / "terraform" / "envs" / "prod" / "main.tf"
_BOOTSTRAP = _ROOT / "deploy" / "gcp" / "bootstrap-production.sh"

_NOT_CREATED_BY_THE_BOOTSTRAP = {
    "ops-issue-tracker-token": (
        "ops 전용이다. D62-03 이 제품 런타임과 결함 원장의 경계를 긋고, `envs/prod/main.tf` 가 "
        "이 시크릿만 `ops_only_secret_ids` 로 떼어 제품 SA 에서 뺀다. 제품 부트스트랩이 "
        "이 값을 넣으면 그 경계가 스크립트 쪽에서 다시 흐려진다. 🔒 따라서 이것은 누락이 "
        "아니라 **의도된 분리**이고, 값 주입은 ops 쪽 절차가 소유한다."
    ),
}
"""Terraform 이 그릇을 만들지만 제품 부트스트랩은 값을 넣지 않는 시크릿.

🔒 면제가 아니라 **경계 선언**이다. 여기 넣으려면 왜 제품 부트스트랩이 다루면 안 되는지
   적어야 한다. 단순히 아직 안 넣은 것이라면 넣는 쪽이 맞다.
"""


def _terraform_block(name: str) -> str:
    """`name = [...]` 또는 `name = {...}` 의 본문. 목록 파싱을 한 곳에 둔다."""
    text = _TERRAFORM.read_text(encoding="utf-8")
    start = text.index(name)
    closer = "]" if "[" in text[start : start + 200] else "}"
    return text[start : text.index(closer, start)]


def _declared_secret_ids() -> set[str]:
    """Terraform 이 만드는 시크릿 id 전체 (`all_secret_ids` 가 합치는 셋)."""
    runtime = set(re.findall(r'=\s*"([a-z0-9-]+)"', _terraform_block("runtime_secret_by_env")))
    migration = set(re.findall(r'"([a-z0-9-]+)"', _terraform_block("migration_only_secret_ids")))
    ops = set(re.findall(r'"([a-z0-9-]+)"', _terraform_block("ops_only_secret_ids")))
    return runtime | migration | ops


def _bootstrap_known_ids() -> set[str]:
    """부트스트랩이 이름으로 아는 시크릿 id.

    두 표기를 다 받는다. `RUNTIME_SECRET_IDS` 배열의 항목과 `readonly X_SECRET_ID="..."` 다.
    🔒 첨자가 아니라 이름으로 읽는 이유는 스크립트 주석이 적은 것과 같다 - 배열에서 항목
       하나를 빼면 첨자가 다른 시크릿을 가리키게 된다.
    """
    text = _BOOTSTRAP.read_text(encoding="utf-8")
    listed = set(re.findall(r"^\s{2}([a-z0-9-]+)\s*$", text, re.M))
    named = set(re.findall(r'readonly [A-Z_]+_SECRET_ID="([a-z0-9-]+)"', text))
    return listed | named


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    declared = _declared_secret_ids()
    known = _bootstrap_known_ids()
    assert len(declared) >= 20, f"Terraform 시크릿을 {len(declared)}개만 읽었다. 파서가 깨졌다"
    assert len(known) >= 18, f"부트스트랩 시크릿을 {len(known)}개만 읽었다. 표기가 바뀌었다"
    for probe in ("storeos-app-dsn", "payment-gateway-api-key"):
        assert probe in declared, f"{probe} 를 Terraform 쪽에서 못 찾는다"
        assert probe in known, f"{probe} 를 부트스트랩 쪽에서 못 찾는다"


def test_the_parsers_do_not_agree_by_being_equally_blind() -> None:
    """🔒 음성 대조. 두 파서가 **다른 파일**을 읽는지 확인한다.

    둘이 같은 것을 읽으면 아래 대조는 늘 참이 되고, 그 합의는 옳음이 아니다.
    """
    assert _TERRAFORM != _BOOTSTRAP, "두 경로가 같다"
    assert "ops-issue-tracker-token" in _declared_secret_ids(), (
        "Terraform 쪽에서만 나와야 하는 id 를 못 읽는다. 이 대조의 전제가 사라졌다."
    )
    assert "ops-issue-tracker-token" not in _bootstrap_known_ids(), (
        "부트스트랩이 ops 전용 시크릿을 알게 됐다. 아래 등재를 지우고 경계를 다시 판단하라."
    )


def test_every_declared_secret_gets_a_value_from_the_bootstrap() -> None:
    """🚨 **정본 RED**: 그릇만 만들고 값을 넣지 않으면 서비스는 뜨고 기능만 죽는다.

    🔴 Cloud Run 은 빈 시크릿을 그대로 마운트한다. 그러면 그 기능만 동작하지 않는데,
       기동 실패가 아니라 **부분 무동작**이라 배포 로그에는 아무것도 남지 않는다.
    """
    missing = sorted(
        _declared_secret_ids() - _bootstrap_known_ids() - set(_NOT_CREATED_BY_THE_BOOTSTRAP)
    )
    assert not missing, (
        f"Terraform 이 만드는데 부트스트랩이 값을 넣지 않는 시크릿: {missing}. "
        "`deploy/gcp/bootstrap-production.sh` 에 더하거나, 제품 부트스트랩이 다루면 안 되는 "
        "이유와 함께 `_NOT_CREATED_BY_THE_BOOTSTRAP` 에 등재하라."
    )


def test_the_bootstrap_does_not_create_secrets_terraform_never_declared() -> None:
    """🚨 **정본 RED**: 선언 없는 시크릿을 스크립트가 만들면 Terraform 이 그것을 모른다.

    그 시크릿은 접근 바인딩(`accessor_by_secret`) 밖에 있으므로 누가 읽을 수 있는지도
    코드로 판정할 수 없다.
    """
    known = _bootstrap_known_ids()
    declared = _declared_secret_ids()
    # 🔒 배열 항목 파서가 시크릿이 아닌 두 칸 들여쓴 줄까지 잡을 수 있으므로,
    #    시크릿 id 모양(하이픈 포함)만 대상으로 삼는다.
    stray = sorted(name for name in known - declared if "-" in name)
    assert not stray, (
        f"부트스트랩만 아는 시크릿: {stray}. Terraform 의 `all_secret_ids` 에 더하라. "
        "선언 밖에 있으면 접근 주체를 코드로 판정할 수 없다."
    )


def test_the_boundary_register_does_not_outlive_the_boundary() -> None:
    """🔒 부트스트랩이 그 시크릿을 다루기 시작했는데 등재가 남으면, 경계가 사라져도 조용하다."""
    stale = sorted(set(_NOT_CREATED_BY_THE_BOOTSTRAP) & _bootstrap_known_ids())
    assert not stale, (
        f"등재된 경계가 이미 무너졌다: {stale}. 부트스트랩이 이 시크릿을 다루기 시작했다면 "
        "`_NOT_CREATED_BY_THE_BOOTSTRAP` 에서 지우고 그 경계가 왜 열렸는지 적어라."
    )
