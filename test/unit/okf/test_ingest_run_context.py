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
        "(4) 🔴 **run 수명주기** — `graph_runs` 행 생성·claim·리스 갱신·해제. "
        "카탈로그 항목만 더하면 여전히 `run budget ledger unavailable` 로 죽는다"
        "(실측 2026-08-18). "
        "(5) `scripts/run_law_ingest.py` 실경로 스모크. — PLAN_32 A10"
    )


def test_a_capability_must_claim_a_product_feature_which_ingest_does_not_have() -> None:
    """🔒 **카탈로그는 "잡 종류" 레지스트리가 아니라 "제품 기능" 레지스트리다.**

    이것이 인입을 capability 로 만들 수 없는 **결정적** 이유다 — 판단이 아니라 도메인 불변식이다.
    `CapabilityDefinition.__post_init__` 이 요구한다:

    - `capability_id` 는 `mon03`·`exe01` 꼴 슬러그 (`okf_ingest` 는 **형식부터** 거부된다)
    - `feature_ids` 는 **비어 있을 수 없고** `F01`~`F10` 중이어야 한다

    플랫폼 코퍼스 적재는 그 열 기능 중 무엇도 아니다. 아무거나 적으면(예: `F06`) MON-03 의
    **위임 정책이 인입 잡에 얼어붙는다** — 라벨을 빌리는 것이 아니라 권한을 빌리는 것이다.

    ⚠️ 그러므로 인입을 durable ledger 위에 올리려면 **불변식을 바꿔야** 하고, 그것은 구현이
    아니라 제품 아키텍처 결정이다(PLAN_32 A10 · 소유자 판단).
    """
    import pytest as _pytest
    from src.domain.errors import InvalidValue
    from src.domain.services.capability_catalog import CAPABILITY_CATALOG, CapabilityDefinition

    # 양성 대조 — 실재하는 정의는 규칙을 만족한다(규칙 자체가 죽어 있지 않다).
    mon03 = CAPABILITY_CATALOG["mon03"]
    assert mon03.feature_ids and all(f.startswith("F") for f in mon03.feature_ids)

    # 🔴 기능 없는 capability 는 **만들 수 없다** — 이것이 벽의 정체다.
    with _pytest.raises(InvalidValue, match="feature_ids"):
        CapabilityDefinition(**{**vars(mon03), "feature_ids": ()})


def test_the_durable_ledger_requires_a_claimed_run_not_just_an_adapter() -> None:
    """🔒 **인입은 "어댑터를 조립하는 일"이 아니라 "run 이 되는 일"이다.**

    2026-08-18 에 실제로 조립해 임베딩까지 밀어 보고 나서야 드러났다 — 신원·정책·예산을
    다 갖춘 `RunContext` 로도 다음이 나온다:

        RuntimeError: OKF embedding blocked: run budget ledger unavailable

    `PostgresModelBudgetLedger.reserve` 가 `graph_runs` 에서 행을 `FOR UPDATE` 로 잡고
    **살아 있는 리스**와 **바이트 단위 identity/policy 일치**를 요구하기 때문이다.

    ⚠️ 이 사실이 계약에서 사라지면 A10 구현자는 "카탈로그에 한 줄 더하면 된다"로 읽는다.
    그래서 **요구 자체를 코드로 고정**한다 — SQL 이 이 조건을 잃으면 여기가 빨개진다.
    """
    from pathlib import Path

    source = Path("src/infrastructure/model/budget_ledger.py").read_text(encoding="utf-8")

    # 양성 대조 — 파일을 잘못 짚었거나 리팩터로 옮겨 갔으면 아래가 공허해진다.
    assert "class PostgresModelBudgetLedger" in source, "예산 원장 파일을 잘못 짚었다"

    # 🔴 **조각은 이 질의에만 있는 것이어야 한다.** 처음엔 `"lease_expires_at > now()"` 로
    #    썼는데, 그 문자열은 `deep_agent_jobs` 질의에도 있어서 graph_runs 쪽에서 지워도
    #    센서가 **통과했다**(뮤테이션으로 발각, 2026-08-18). 부분 문자열 센서는 그 문자열이
    #    파일에 몇 번 나오는지를 먼저 세야 한다.
    # 원장이 run 행을 **본다**는 사실(질의는 reserve/settle 두 군데라 2회 이상).
    assert source.count("FROM graph_runs") >= 1, (
        "예산 원장이 더 이상 `graph_runs` 를 조회하지 않는다 — 인입이 run 없이 임베딩할 수 "
        "있게 됐다면 위 gap 센서의 (4) 항목과 이 테스트를 함께 갱신하라."
    )

    # 🔒 **리스 생존 결속** — 이 조각의 제거가 곧 "claim 없이도 통과" 다. 파일에서 유일하므로
    #    뮤테이션이 실제로 이 단언을 죽이는 것을 확인했다(2026-08-18).
    claim = "AND lease_expires_at > now() AS claim_matches"
    assert source.count(claim) == 1, (
        f"{claim!r} 가 {source.count(claim)}회다(기대 1). 0이면 리스 생존 검사가 사라진 "
        "것이고, 2 이상이면 이 센서가 특정성을 잃어 뮤테이션을 놓치게 된다."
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


def test_the_upload_half_is_two_problems_not_one() -> None:
    """🔒 **A10 의 나머지 절반을 여기 적어 둔다** (실측 2026-08-18).

    계획서(§10①)는 *"업로드 API + 워커 배포"* 를 한 항목으로 적는다. 실제로 밀어 보니
    **성질이 다른 둘**이었다:

    | 반쪽 | 무엇이 필요한가 |
    |---|---|
    | enqueue (`build_knowledge_ingestion`) | `okf_ingest_jobs` 행을 쓰는 것이 전부 — |
    | | **예산·capability 의존 0.** 결정 없이 된다 |
    | 워커 (`ingest_processor`) | `embedding_func` 를 주입받는다 → |
    | | 위 gap 센서와 **같은 벽**(run·예산) |

    🔴 **그리고 셋째가 있다 — 라우트를 노출하려면 제품 기능 정체성이 필요하다.**
    게이트 미들웨어는 매핑 없는 경로를 통과시키므로(`main.py:359-370`) 플래그 없이 붙이면
    **아무 제품 게이트도 없는 표면**이 되고, 붙이려면 `PLAN40_FEATURE_FLAGS` 에 이름이
    있어야 하는데 OKF 는 F01~F10 중 무엇도 아니다. `okf_ingest` capability 가
    `feature_ids` 를 못 대는 것과 **같은 문제가 한 층 위에서** 반복된다.

    ⚠️ 그래서 enqueue 만 배선하는 것도 지금은 갈 곳이 없다 — 소비자(업로드 라우트)가
    그 결정 뒤에 있다. 이 테스트는 **셋을 한 항목으로 세지 않게** 한다.
    """
    import ast
    from pathlib import Path

    callers: set[str] = set()
    for path in Path("src").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - 방어
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "build_knowledge_ingestion":
                continue  # 정의 자신
            called = isinstance(node, ast.Name) and node.id == "build_knowledge_ingestion"
            attr = isinstance(node, ast.Attribute) and node.attr == "build_knowledge_ingestion"
            if called or attr:
                callers.add(str(path))

    # 양성 대조 — 정의가 사라졌다면 아래 "0건" 은 아무 뜻이 없다.
    composition_src = Path("src/infrastructure/composition.py").read_text(encoding="utf-8")
    assert "def build_knowledge_ingestion(" in composition_src, (
        "`build_knowledge_ingestion` 정의를 못 찾았다 — 이름이 바뀌었다면 이 센서를 갱신하라"
    )

    assert not callers, (
        f"{sorted(callers)} 가 인입 큐를 조립한다. 좋은 변화다 — 이제 확인하라: "
        "(1) 업로드 라우트가 `required_plan40_flag` 에 매핑됐는가(안 하면 제품 게이트 없는 "
        "표면이다 — `test_plan40_route_gate_coverage`), (2) 그 플래그가 어느 제품 기능인가, "
        "(3) 잡을 소비하는 워커의 임베딩이 run·예산을 어떻게 얻는가(위 gap 센서). — PLAN_32 A10"
    )

    main_src = Path("src/infrastructure/api/main.py").read_text(encoding="utf-8")
    assert "okf" not in main_src.lower(), (
        "업로드 라우터가 mount 됐다 — 위 세 확인을 마쳤는지 보고 이 단언을 갱신하라."
    )
