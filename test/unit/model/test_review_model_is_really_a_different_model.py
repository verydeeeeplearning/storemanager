"""근거 대조 슬롯이 **실제로 다른 모델**인가 (실측 2026-08-19, 사용자 결정으로 v4-pro).

## 🔴 무엇이 깨져 있었나

게이트웨이는 *"근거 대조는 판정과 다른 모델이어야 한다"* 를 지킨다. 그런데 검사가
`review_model == identity.model_name` — **문자열 비교**다. 설정은 이랬다:

    DEEPSEEK_MODEL=deepseek-chat          판정
    DEEPSEEK_REVIEW_MODEL=deepseek-reasoner  근거 대조

이름이 다르니 검사를 통과한다. 그런데 라이브로 재 보니 **둘 다 같은 모델**이었다:

    deepseek-chat     → deepseek-v4-flash
    deepseek-reasoner → deepseek-v4-flash

공급자가 모델을 v4 계열로 개편하며 옛 이름을 별칭으로 남긴 탓이다. 덤으로 추론은 이제
별도 모델이 아니라 **파라미터**(`thinking: {"type": "enabled"}`)이고 우리는 그것을 어디서도
보내지 않는다. 즉 기대한 두 성질(**다른 모델** · **추론**)이 둘 다 없었는데, 이름 층에서만
참이라 아무것도 빨개지지 않았다.

## 이 파일이 지키는 것 — 전부 **조용한** 실패 방식이다

1. 판정과 대조가 같은 이름이면 슬롯이 빈다(설계된 fail-closed).
2. 🔒 대조 모델이 allowlist 에 없으면 **정책층이 슬롯을 조용히 비운다**
   (`review_model not in allowed_models` → `None`). 오류가 아니라 **무신호**다.
3. 🔒 가격표에 없는 모델은 기본 요율로 **조용히** 떨어진다(`_rate_for` 는 prefix 매칭에
   실패하면 fallback). 요율이 틀리면 예산 회로차단기가 엉뚱한 시점에 걸린다.
4. 레거시 별칭을 대조 슬롯에 쓰면 (1)의 검사가 다시 거짓말을 하기 시작한다.

⚠️ **이 테스트는 이름이 가리키는 실체를 확인하지 못한다** — 그건 네트워크가 필요하다.
별칭 목록을 손으로 들고 있는 이유가 그것이고, 공급자가 이름을 또 개편하면 이 목록이
낡는다. 낡았는지 아는 방법은 하나뿐이다: **응답의 `model` 필드를 다시 재 보는 것.**
"""

from __future__ import annotations

import re
from pathlib import Path

from src.domain.services.model_pricing import _USD_PER_1M
from src.infrastructure.policy.static_policy_provider import (
    _DEFAULT_MODEL,
    _DEFAULT_REVIEW_MODEL,
)

ROOT = Path(__file__).resolve().parents[3]

#: 2026-08-19 실측으로 `deepseek-v4-flash` 로 해소된 옛 이름들. 이 이름들은 서로 달라
#: 보이지만 같은 모델이라, **대조 슬롯에 쓰면 자기검토가 된다**.
LEGACY_ALIASES = frozenset({"deepseek-chat", "deepseek-reasoner"})

#: 라이브 `GET /models` 가 돌려주는 실제 모델 ID.
#:
#: 🔴 **이 목록은 자란다 — 다시 재서 갱신한다.** 2026-08-19 실측에는 둘이었고,
#: 2026-08-31 재측에 **셋**이다 — 그 사이에 비전 모델이 생겼다.
#: ⚠️ *"이 공급자는 비전이 없다"* 를 상수에 적힌 지식으로 두면 **낡음이 설계가 된다.**
#:
#:     2026-08-19  deepseek-v4-flash · deepseek-v4-pro
#:     2026-08-31  + deepseek-v4-flash-vision-exp   ← 이미지 블록을 받는 유일한 모델
#:                                                    (앞의 둘은 HTTP 400)
#: 🔒 `-exp` 는 실험 딱지라 은퇴할 수 있다 — `test/e2e/test_deepseek_vision_live.py`
#: 가 라이브 목록을 직접 찍어 그것을 잡는다(여기는 설정 대조만 한다).
CANONICAL_MODELS = frozenset(
    {"deepseek-v4-flash", "deepseek-v4-pro", "deepseek-v4-flash-vision-exp"}
)


def _env_example() -> dict[str, str]:
    """`.env.example` 을 읽는다. 인라인 주석은 값이 아니다."""
    values: dict[str, str] = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, rest = line.partition("=")
        values[key.strip()] = re.split(r"\s+#", rest, maxsplit=1)[0].strip()
    return values


def _deploy_runtime_env() -> dict[str, str]:
    """프로덕션 Cloud Run 이 실제로 받는 env — `^|^` 로 이어 붙인 그 한 줄."""
    text = (ROOT / ".github" / "workflows" / "backend-deploy.yml").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if "DEEPSEEK_ALLOWED_MODELS=" in ln)
    pairs = [chunk for chunk in line.split("|") if "=" in chunk]
    return {k.strip(): v.strip() for k, _, v in (p.partition("=") for p in pairs)}


def _allowlist(raw: str) -> set[str]:
    return {item.strip() for item in raw.split(",") if item.strip()}


def test_the_code_default_review_model_is_not_the_judge() -> None:
    assert _DEFAULT_REVIEW_MODEL != _DEFAULT_MODEL


def test_no_configured_model_is_a_legacy_alias() -> None:
    """판정 쪽도 정식 ID 여야 한다 (사용자 결정 2026-08-19).

    별칭은 두 가지로 배신한다. ① 이름이 달라도 같은 실체라 "다른 모델" 검사를 통과시키고,
    ② 공급자가 걷어내면 사라진다(라이브 모델 목록에 이미 **없다**). ①은 조용하고 ②는
    요란하지만, 조용한 쪽을 이미 한 번 맞았으므로 둘 다 막는다.
    """
    configured = {"code": {_DEFAULT_MODEL, _DEFAULT_REVIEW_MODEL}}
    for label, env in (("env.example", _env_example()), ("deploy", _deploy_runtime_env())):
        configured[label] = {env["DEEPSEEK_MODEL"], env["DEEPSEEK_REVIEW_MODEL"]} | _allowlist(
            env["DEEPSEEK_ALLOWED_MODELS"]
        )
    for label, models in configured.items():
        aliased = sorted(models & LEGACY_ALIASES)
        assert not aliased, f"{label} 이 레거시 별칭을 쓴다: {aliased}"
        unknown = sorted(models - CANONICAL_MODELS)
        assert not unknown, (
            f"{label} 에 라이브 모델 목록에 없는 이름이 있다: {unknown}. "
            f"공급자가 모델을 개편했다면 CANONICAL_MODELS 를 다시 재서 갱신하라."
        )


def test_the_review_slot_never_uses_a_legacy_alias() -> None:
    """🔒 별칭끼리는 이름만 다르다 — 그것이 이 결함의 정확한 형태였다."""
    assert _DEFAULT_REVIEW_MODEL not in LEGACY_ALIASES, (
        f"{_DEFAULT_REVIEW_MODEL!r} 는 레거시 별칭이라 판정 모델과 같은 실체로 해소될 수 "
        f"있다. 실제 모델 ID 를 써라: {sorted(CANONICAL_MODELS)}"
    )
    assert _DEFAULT_REVIEW_MODEL in CANONICAL_MODELS


def test_env_example_declares_a_distinct_review_model_and_allows_it() -> None:
    env = _env_example()
    judge, review = env["DEEPSEEK_MODEL"], env["DEEPSEEK_REVIEW_MODEL"]
    assert review != judge
    assert review not in LEGACY_ALIASES
    allowed = _allowlist(env["DEEPSEEK_ALLOWED_MODELS"])
    assert review in allowed, (
        "리뷰 모델이 allowlist 에 없다 — 정책층이 슬롯을 **조용히** 비운다(오류 아님)"
    )
    assert judge in allowed, "판정 모델이 allowlist 에 없으면 조립이 RuntimeError 로 죽는다"


def test_the_production_deploy_env_allows_its_own_review_model() -> None:
    """🔒 `.env.example` 이 옳아도 **프로덕션이 받는 것은 이 줄**이다 — 둘은 따로 논다."""
    env = _deploy_runtime_env()
    judge, review = env["DEEPSEEK_MODEL"], env["DEEPSEEK_REVIEW_MODEL"]
    allowed = _allowlist(env["DEEPSEEK_ALLOWED_MODELS"])
    assert review != judge
    assert review not in LEGACY_ALIASES
    assert {judge, review} <= allowed


def test_every_configured_model_has_a_real_price() -> None:
    """가격표에 없으면 기본 요율로 조용히 떨어진다 — 차단기가 엉뚱한 곳에서 걸린다."""
    configured = {_DEFAULT_MODEL, _DEFAULT_REVIEW_MODEL}
    for env in (_env_example(), _deploy_runtime_env()):
        configured |= {env["DEEPSEEK_MODEL"], env["DEEPSEEK_REVIEW_MODEL"]}
        configured |= _allowlist(env["DEEPSEEK_ALLOWED_MODELS"])
    missing = sorted(m for m in configured if m not in _USD_PER_1M)
    assert not missing, f"가격표에 없는 모델: {missing}"


def test_the_aliases_are_priced_as_what_they_actually_serve() -> None:
    """별칭이 v4-flash 로 해소되므로 **요율도 같아야** 한다.

    예전 `deepseek-chat` 요율(0.28/1.10)은 실제 청구(0.44/1.32)보다 낮아, 회로차단기를
    무르게 만들고 있었다. 싸게 잡는 실수는 비싸게 잡는 실수보다 나쁘다.
    """
    flash = _USD_PER_1M["deepseek-v4-flash"]
    for alias in LEGACY_ALIASES:
        assert _USD_PER_1M[alias] == flash, f"{alias} 요율이 실제 해소 대상과 다르다"
