"""인입 `RunContext` 공급자 — **메커니즘이 있는데 공급자가 없던** 자리 (2026-08-18).

`_build_okf_adapter`는 run context 없이는 조용히 `None`을 돌려준다. 그 계약은 옳다 —
예산 회계 없이 provider를 부르면 안 된다. 문제는 **그 run context를 만드는 production
코드가 0건**이었다는 것이고, 그래서 `build_okf_ingest_adapter()`는 자격증명이 전부 있어도
언제나 `None`이었다. 법령 코퍼스 적재가 두 달 가까이 죽어 있었고 아무도 못 봤다.

같은 모양을 이 레포에서 이미 두 번 겪었다 — `InAppNotifyDriver.opt_out`(집합을 채우는
조립이 없어 수신거부가 영원히 불가), `tenant_memberships`(16곳에서 읽고 0곳에서 씀).
🔒 **그래서 여기서 고정하는 것은 "함수가 있다"가 아니라 "기본 경로가 그것을 부른다"이다.**
"""

from __future__ import annotations

import pytest
import src.infrastructure.composition as composition
from src.infrastructure.composition import (
    OKF_INGEST_TENANT_ENV,
    build_okf_ingest_adapter,
    build_okf_ingest_run_context,
)


def test_no_tenant_means_no_ingest_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 **기본값을 두지 않는다.** 아무 테넌트나 골라 넣으면 그 매장의 월 예산이 플랫폼
    코퍼스 적재로 조용히 소진된다. 미설정은 "적재 안 함"이지 "아무나 청구"가 아니다.
    """
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv(OKF_INGEST_TENANT_ENV, raising=False)

    assert build_okf_ingest_run_context() is None


def test_prod_refuses_to_start_without_a_paying_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    """양성 대조 — 위 `None`이 "조용한 비활성"으로 굳지 않게 한다.

    dev에서 `None`은 편의지만, prod에서 같은 침묵은 *"인입 Job이 매일 아무것도 안 하고
    초록으로 끝나는"* 상태다. 그건 실패가 아니라 **은폐**다.
    """
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv(OKF_INGEST_TENANT_ENV, raising=False)

    with pytest.raises(RuntimeError, match=OKF_INGEST_TENANT_ENV):
        build_okf_ingest_run_context()


def test_the_default_ingest_path_actually_asks_for_a_run_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🚨 **정본 RED** — 조립 기본 경로가 공급자를 부르는가.

    `build_okf_ingest_run_context`가 존재하기만 하고 아무도 부르지 않으면 적재 경로는
    여전히 죽어 있다. 그 상태가 정확히 지금까지의 상태였다.
    """
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("KP_DATABASE_URL", "postgresql://unused/kp")
    monkeypatch.setattr(composition, "_conn_factory", lambda _dsn: lambda: None)

    asked: list[bool] = []

    def _supplier(**_kw):
        asked.append(True)
        return None  # 조립은 계속 None — 여기서 보는 것은 **물어봤는가**다.

    monkeypatch.setattr(composition, "build_okf_ingest_run_context", _supplier)

    assert build_okf_ingest_adapter() is None
    assert asked == [True], "인입 조립이 run context 공급자를 부르지 않는다 — 적재 경로가 죽는다"


def test_the_ingest_capability_gap_is_registered_here_not_in_prose() -> None:
    """🔒 **공백을 센서로 등재한다** — 문서에 적으면 상태가 바뀌어도 아무도 안 고친다.

    적재 경로에 남은 마지막 한 겹은 배선이 아니라 **개념**이다. 정책 스냅샷은 capability로
    `feature_ids[0]`의 위임 정책을 컴파일하므로(`postgres_policy_provider.py:157-164`)
    남의 capability를 빌리면 그 기능의 위임 권한이 인입 잡에 얼어붙는다. 그런데 플랫폼
    코퍼스 적재는 테넌트의 기능이 아니라 `sensor_key`·`projector_key`·
    `readiness_requirements`를 줄 것이 없다.

    ⚠️ 이 테스트는 **빨개지려고 있다.** 카탈로그에 `okf_ingest`가 생기는 순간 실패하며
    나머지 배선(정책 출처·readiness 면제·인입 Job 배포)을 요구한다.
    """
    from src.domain.services.capability_catalog import CAPABILITY_IDS
    from src.infrastructure.composition import _OKF_INGEST_CAPABILITY

    # 양성 대조 — 카탈로그가 비어 있거나 이름이 바뀌어 검사가 공허해지지 않게 한다.
    assert "mon03" in CAPABILITY_IDS, "카탈로그 자체가 비었다면 아래 단언은 아무 뜻이 없다"

    assert _OKF_INGEST_CAPABILITY not in CAPABILITY_IDS, (
        f"{_OKF_INGEST_CAPABILITY!r}가 카탈로그에 생겼습니다. 이제 다음이 필요합니다: "
        "(1) `build_okf_ingest_run_context`의 카탈로그 가드 제거, "
        "(2) 인입 잡이 어느 위임 정책을 얼릴지 확정, "
        "(3) readiness 요구(sensor/projector)를 인입 종에서 면제, "
        "(4) `scripts/run_law_ingest.py` 실경로 스모크. — PLAN_32 A10"
    )


def test_an_injected_embedder_still_bypasses_the_supplier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 주입 임베더 경로는 건드리지 않는다.

    테스트·마이그레이션이 쓰는 길이고, `_build_okf_adapter`가 prod에서는 이미 금지한다.
    여기서 공급자를 부르면 DB도 정책도 없는 단위 테스트가 상태 DB를 찾아 나선다.
    """
    monkeypatch.setenv("APP_ENV", "dev")
    called: list[bool] = []
    monkeypatch.setattr(
        composition,
        "build_okf_ingest_run_context",
        lambda **_kw: called.append(True),
    )

    adapter = build_okf_ingest_adapter(
        conn_factory=lambda: None, embedder=lambda _text: [0.0] * 1536
    )

    assert adapter is not None
    assert called == [], "주입 임베더 경로가 예산 공급자를 끌어들이면 안 된다"
