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

import inspect

import pytest
import src.infrastructure.composition as composition
from src.infrastructure.composition import (
    OKF_INGEST_TENANT_ENV,
    build_okf_ingest_adapter,
    build_okf_ingest_run_context,
)

from test.support.composition_source import composition_source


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
    monkeypatch.setattr(composition.config, "_conn_factory", lambda _dsn: lambda: None)

    asked: list[bool] = []

    def _supplier(**_kw):
        asked.append(True)
        return None  # 조립은 계속 None — 여기서 보는 것은 **물어봤는가**다.

    monkeypatch.setattr(composition.runtime, "build_okf_ingest_run_context", _supplier)

    assert build_okf_ingest_adapter() is None
    assert asked == [True], "인입 조립이 run context 공급자를 부르지 않는다 — 적재 경로가 죽는다"


def test_the_ingest_capability_gap_is_registered_here_not_in_prose() -> None:
    """🔒 **공백을 센서로 등재한다** — 문서에 적으면 상태가 바뀌어도 아무도 안 고친다.

    ✅ **2026-08-18 — 이 공백은 결정 ⓑ 로 우회됐다.** 인입은 더 이상 durable 원장을 타지
    않으므로 `graph_runs` 행도 capability 도 필요 없다. 그래도 이 단언은 남긴다: 누군가
    카탈로그에 인입 종을 넣으려 하면, 그건 ⓑ 결정을 뒤집는 것이므로 멈춰서 확인해야 한다.

    ⚠️ 넣으려면 함께 필요한 것: 위임 정책 출처 확정 · readiness 요구 면제 ·
    `graph_runs` 수명주기(생성·claim·리스·해제) · `PlatformCorpusBudgetLedger` 철거 판단.
    """
    from src.domain.services.capability_catalog import CAPABILITY_CATALOG
    from src.infrastructure.composition import _OKF_INGEST_CAPABILITY

    # 양성 대조 — 카탈로그가 비어 있거나 이름이 바뀌어 검사가 공허해지지 않게 한다.
    assert "mon03" in CAPABILITY_CATALOG, "카탈로그 자체가 비었다면 아래 단언은 아무 뜻이 없다"

    assert _OKF_INGEST_CAPABILITY not in CAPABILITY_CATALOG, (
        f"{_OKF_INGEST_CAPABILITY!r}가 카탈로그에 생겼습니다. 이는 결정 ⓑ(2026-08-18)를 "
        "뒤집는 변경입니다 — 인입은 지금 `PlatformCorpusBudgetLedger` 로 돌고 있어 "
        "capability 가 필요 없습니다. 되돌리려면: (1) 위임 정책 출처 확정, "
        "(2) readiness 요구를 인입 종에서 면제, (3) `graph_runs` 수명주기 신설, "
        "(4) 플랫폼 원장 철거 여부 판단. — PLAN_32 A10"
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
        composition.runtime,
        "build_okf_ingest_run_context",
        lambda **_kw: called.append(True),
    )

    adapter = build_okf_ingest_adapter(
        conn_factory=lambda: None, embedder=lambda _text: [0.0] * 1536
    )

    assert adapter is not None
    assert called == [], "주입 임베더 경로가 예산 공급자를 끌어들이면 안 된다"


def test_the_upload_half_is_two_problems_not_one() -> None:
    """🔒 **A10 의 나머지 절반** — 셋 중 둘이 닫혔다 (2026-08-18).

    계획서(§10①)는 *"업로드 API + 워커 배포"* 를 한 항목으로 적지만 성질이 다른 셋이다.
    이 테스트는 셋을 **한 항목으로 세지 않게** 하고, 각각이 어디까지 왔는지 고정한다.

    | 조각 | 상태 |
    |---|---|
    | 라우트 노출 (`/v1/knowledge/documents`) | ✅ `KNOWLEDGE_CORPUS_UPLOAD` 뒤 |
    | enqueue (`build_knowledge_ingestion`) | ✅ composition 이 조립한다 |
    | 워커 handler (`ingest_text_job`) | ✅ `ingest_handler` + 진입점 + 컨테이너 실행 검증 |

    🔴 **셋째의 사유를 두 번 틀리게 적었다가 고쳤다.** 처음엔 *"제품 기능 정체성이 없다 —
    OKF 는 `F01~F10` 중 무엇도 아니다"* 라고 썼는데 **두 어휘를 섞은 것**이었다:
    `CAPABILITY_CATALOG` 의 `feature_ids` 는 F01~F10 엄격이지만 `PLAN40_FEATURE_FLAGS` 는
    16개 중 5개가 F-번호가 아니다. 그래서 `KNOWLEDGE_CORPUS_UPLOAD` 를 더하는 것은 어휘와
    어긋나지 않았고, 실제로 그렇게 열었다.

    ⚠️ **벽이 사라진 것과 물건이 선 것은 다르다.** ⓑ 가 워커의 예산 벽을 없앴지만
    `ingest_text_job` 은 여전히 `embedding_func` 를 인자로 받고, 그것을 넘겨 부르는
    production 코드가 없다. 잡은 쌓이고 아무도 소비하지 않는 상태다 — 그것이 남은 하나다.
    """
    import ast
    from pathlib import Path

    from src.infrastructure.api.feature_flags import (
        PLAN40_FEATURE_FLAGS,
        required_plan40_flag,
    )

    # 🔒 두 어휘가 실제로 다르다는 것 — 위 정정의 근거이자 새 플래그가 정당한 이유.
    non_numbered = {f for f in PLAN40_FEATURE_FLAGS if not (f[:1] == "F" and f[1:3].isdigit())}
    assert non_numbered, "PLAN_40 플래그가 전부 F-번호가 됐다면 위 서술을 다시 보라"

    def _production_callers(name: str) -> set[str]:
        found: set[str] = set()
        for path in Path("src").rglob("*.py"):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:  # pragma: no cover - 방어
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
                    continue  # 정의 자신
                hit = (
                    (isinstance(node, ast.Name) and node.id == name)
                    or (isinstance(node, ast.Attribute) and node.attr == name)
                    or (isinstance(node, ast.alias) and node.name.rsplit(".", 1)[-1] == name)
                )
                if hit:
                    found.add(path.as_posix())
        return found

    # ① 라우트가 서 있고 **플래그 뒤에** 있다. 매핑 없이 붙이면 배포 자세가 이 경로에
    #    대해 아무것도 보증하지 않는다(`test_plan40_route_gate_coverage`).
    assert required_plan40_flag("POST", "/v1/knowledge/documents") == "KNOWLEDGE_CORPUS_UPLOAD"

    # ② enqueue 가 실제로 조립된다 — 방향이 **뒤집힌** 단언이다. 예전에는 "호출자 0건" 을
    #    지켰지만 이제는 배선이 사라지는 쪽이 회귀다.
    enqueue_callers = _production_callers("build_knowledge_ingestion")
    assert enqueue_callers, (
        "인입 큐를 조립하는 production 코드가 사라졌다 — 업로드 라우트가 잡을 못 만든다. "
        "`composition.build_knowledge_upload_service` 를 보라."
    )

    # ③ handler 도 섰다 — 방향이 **뒤집힌** 단언이다(2026-08-18).
    #
    #    이 자리는 원래 "호출자 0건" 을 지키며 *"handler 를 만들거든 셋을 확인하라"* 고
    #    묻던 공백 센서였다. 셋 다 확인했다:
    #      (1) 임베더는 `build_okf_ingest_callbacks` 가 `_make_okf_gateway_embedder` 로
    #          만든다 — 검색 어댑터와 **같은 함수**다(원장이 둘이면 상한이 두 배가 된다).
    #      (2) 컨테이너에서 실제로 돌렸다 — `lightrag-hku==1.5.4` + 실 kp-db 로 인입 4개
    #          테이블에 행이 남고 파기가 그것을 0으로 되돌리는 것을 확인했다.
    #      (3) 분기는 **MIME 문자열**을 본다(`text/plain` vs `application/pdf`). 도메인
    #          내부의 짧은 이름(`text`)으로 나눴으면 전 텍스트가 MinerU 로 갔다.
    #
    #    이제 사라지는 쪽이 회귀다 — 잡은 쌓이는데 색인이 안 되고, 그것은 실패가 아니라 침묵이다.
    assert _production_callers("ingest_text_job"), (
        "인입 handler 가 사라졌다 — 업로드가 만든 잡을 아무도 색인하지 않는다. "
        "`okf/ingest_handler.build_ingest_handler` 를 보라."
    )

    # ③-2 루프도 있어야 한다 — handler 만 있고 루프가 없으면 부르는 사람이 없다.
    worker_src = Path("src/infrastructure/okf/ingest_worker.py").read_text(encoding="utf-8")
    assert "def drain_ingest_jobs(" in worker_src, (
        "인입 drain 루프가 사라졌다 — 업로드가 만든 잡을 아무도 집지 않는다"
    )

    # 🔒 양성 대조 — 정의가 사라졌다면 위 단언들이 공허하다.
    composition_src = composition_source()
    assert "def build_knowledge_ingestion(" in composition_src
    processor_src = Path("src/infrastructure/okf/ingest_processor.py").read_text(encoding="utf-8")
    assert "async def ingest_text_job(" in processor_src


def test_the_ingest_assembly_hands_the_platform_ledger_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🚨 **정본 RED (홉 1)** — 결정 ⓑ 의 배선이 기본 인입 경로에 꽂혔는가 (2026-08-18).

    원장을 만드는 함수가 있는 것과 **조립이 그것을 쓰는 것**은 다르다. 이 레포는 그 차이로
    두 번 당했다(`InAppNotifyDriver.opt_out`, `tenant_memberships`).

    ⚠️ durable 원장이 넘어가면 `graph_runs` 행이 없어 첫 조문에서 죽는다 — 그것이 두 달
    가까이 이어진 상태였다.
    """
    from src.infrastructure.model.budget_ledger import PlatformCorpusBudgetLedger

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("KP_DATABASE_URL", "postgresql://unused/kp")
    monkeypatch.setattr(composition.config, "_conn_factory", lambda _dsn: lambda: None)
    monkeypatch.setattr(composition.runtime, "build_okf_ingest_run_context", lambda **_kw: object())

    passed: dict[str, object] = {}

    def _spy(**kwargs):
        passed.update(kwargs)
        return "adapter"

    monkeypatch.setattr(composition.runtime, "_build_okf_adapter", _spy)

    assert composition.build_okf_ingest_adapter() == "adapter"
    assert isinstance(passed.get("budget_ledger"), PlatformCorpusBudgetLedger), (
        f"인입이 {type(passed.get('budget_ledger')).__name__} 을 넘겼다. durable 원장이거나 "
        "None 이면 `graph_runs` 행이 없어 첫 조문에서 죽는다 — 결정 ⓑ 의 배선이 빠진 것이다."
    )


def test_the_gateway_actually_uses_the_injected_ledger(monkeypatch: pytest.MonkeyPatch) -> None:
    """🚨 **정본 RED (홉 2)** — 주입한 원장이 게이트웨이에 실제로 앉는가.

    홉 1 이 통과해도 게이트웨이가 그 인자를 무시하면 아무것도 안 바뀐다. 인자를 받아 놓고
    쓰지 않는 것은 이 레포에서 이미 겪은 모양이다.
    """
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    sentinel = object()
    gateway = composition.build_model_gateway(lambda: None, budget_ledger=sentinel)

    assert getattr(gateway, "budget_ledger", None) is sentinel, (
        "게이트웨이가 주입된 원장을 무시한다 — 인자만 받고 쓰지 않으면 배선이 없는 것과 같다"
    )


def test_the_default_gateway_still_gets_the_durable_ledger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 **탈출구가 기본값이 되면 안 된다.**

    주입하지 않은 모든 경로는 여전히 run 범위 durable 원장을 받아야 한다. 이것이 무너지면
    *"예산 없이 모델을 부르지 않는다"* 가 제품 전체에서 사라진다.
    """
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    gateway = composition.build_model_gateway(lambda: None)

    assert isinstance(getattr(gateway, "budget_ledger", None), PostgresModelBudgetLedger)


def test_the_ceiling_is_configurable_and_zero_closes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔒 상한은 env 로 조정하되 **0 은 무제한이 아니라 닫힘**이다."""
    monkeypatch.setenv(composition.OKF_INGEST_CEILING_ENV, "12345")
    assert composition._build_platform_corpus_ledger().ceiling_krw == 12345

    monkeypatch.setenv(composition.OKF_INGEST_CEILING_ENV, "0")
    assert composition._build_platform_corpus_ledger().ceiling_krw == 0

    monkeypatch.delenv(composition.OKF_INGEST_CEILING_ENV, raising=False)
    assert composition._build_platform_corpus_ledger().ceiling_krw > 0, (
        "미설정이 '닫힘' 이면 인입 잡이 조용히 아무것도 못 하고 초록으로 끝난다"
    )


def test_the_ingest_path_no_longer_needs_a_graph_run() -> None:
    """🔒 **ⓑ 의 핵심 사실을 문구가 아니라 코드로 고정한다** (2026-08-18).

    🔴 **같은 함정에 이 테스트를 쓰면서 두 번 빠졌다.**
    ① env docstring 의 낡은 서사를 문자열로 잡으려 했더니 **내 정정문이 옛 문구를 인용**해
       빨개졌다. ② 그래서 소스를 보는 쪽으로 바꿨더니 이번엔 **클래스 자기 docstring** 이
       `graph_runs` 를 언급해(무엇을 면제했는지 설명하느라) 또 빨개졌다.

    교훈은 이 레포에 이미 있었다 — `test_the_retired_vendor_names_stay_retired` 는 파일
    본문을 grep 하지 않고 **목록**을 본다(런북의 정정 기록이 옛 이름을 정당하게 인용하므로).
    **설명은 대상 안에 산다.** 그래서 docstring 을 걷어내고 **실행되는 코드만** 본다.

    ⚠️ 테넌트 env 의 "기본값 없음" 은 `test_no_tenant_means_no_ingest_adapter` 가, 예산이
    플랫폼 원장으로 간다는 사실은 `test_the_ingest_assembly_hands_the_platform_ledger_down`
    이 이미 고정한다 — 프로즈 센서를 더할 자리가 아니었다.
    """
    import ast

    from src.infrastructure.model.budget_ledger import PlatformCorpusBudgetLedger

    tree = ast.parse(inspect.getsource(PlatformCorpusBudgetLedger))
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef | ast.FunctionDef) and ast.get_docstring(node):
            node.body = node.body[1:]  # docstring 제거 — 설명은 검사 대상이 아니다
    code = ast.unparse(tree)

    # 양성 대조 — 걷어내고 나서도 실제 코드가 남아 있어야 한다.
    assert "def reserve" in code and "def settle" in code, "docstring 제거가 본문까지 지웠다"

    assert "graph_runs" not in code, (
        "플랫폼 원장이 `graph_runs` 를 보기 시작했다 — 그러면 ⓑ 가 무의미해지고 인입은 "
        "다시 run·capability 를 요구한다. 의도한 변경이라면 run 수명주기를 함께 만들어라."
    )


def test_the_worker_is_blocked_by_accounting_not_by_gcp() -> None:
    """🔴 **워커를 막는 것이 무엇인지 정확히 적어 둔다** (2026-08-18).

    나는 이것을 *"Cloud Run Job 정의라 GCP 자원 없이는 검증 불가"* 라고 적었다. **틀렸다** —
    `deploy/local/ingest-worker/Dockerfile` 이 이미 있고(로컬 CPU 스택), entrypoint 스크립트는
    평범한 파이썬이라 실 DB 로 테스트할 수 있다. 배포 *정의* 와 *코드* 를 섞은 문장이었다.

    진짜로 막는 것은 **회계 갈래**다:

    - 업로드 표면이 만드는 잡은 `scope="tenant"` 다(테넌트 문서).
    - 계획서 §7 R5·#18 은 *"테넌트 인입 예산 상한 초과 시 차단/큐잉"* 이라고 정한다 —
      즉 **테넌트가 회계 주체**다.
    - 그러려면 durable 원장이 요구하는 `graph_runs` 행이 필요하고, 그 행은 capability 를
      요구하며, capability 는 비어 있지 않은 `feature_ids` ∈ F01~F10 를 요구한다.
    - **카탈로그에 인입 종이 없다**(아래 단언). 만드는 것은 결정 ⓑ 의 근거를 되짚는 변경이라
      `test_a_capability_must_claim_a_product_feature_which_ingest_does_not_have` 가
      *멈춰서 확인하라* 고 세워 둔 자리다.

    ⚠️ **플랫폼 원장으로 우회하면 안 된다.** 그것은 `purpose="okf_ingest"` +
    `model_route="embedding"` 전역 코퍼스 전용이고, 테넌트 문서를 거기 태우면 계획서가
    정한 *테넌트 예산 상한* 이 통째로 무력해진다 — 남의 매장 문서 비용이 플랫폼 상한 하나에
    섞인다.

    ✅ **결정됨 (c)** — 사용자, 2026-08-18. 제시한 (a)/(b) 대신 **제3안**이 골라졌다:
    **가공비는 회사가 부담**하고(= ⓑ 의 플랫폼 원장을 테넌트 문서까지 확장), 한 매장이
    독차지하는 것은 **보유량 상한**(`domain/services/knowledge_quota.py`, 기본 200건·500MB)이
    막는다. 전체 폭주는 원장의 지출 상한이 맡는다 — 둘은 다른 축이다.

    🔒 **그래서 이 단언은 여전히 유효하다.** (c) 는 capability 를 만들지 **않는** 선택이다.
    카탈로그에 인입 종이 생기면 그것은 결정이 뒤집힌 것이므로 멈춰서 확인해야 한다.

    ✅ 워커는 배선됐다 — `scripts/workers/run_okf_ingest_worker.py`(2026-08-18).
    이 단언이 지키는 것은
    이제 *차단 사유* 가 아니라 **(c) 가 capability 를 만들지 않는 선택이었다는 것** 뿐이다.
    """
    import pathlib

    from src.domain.services.capability_catalog import CAPABILITY_CATALOG

    kinds = set(CAPABILITY_CATALOG)
    assert kinds, "카탈로그 열거가 비었다 — 아래 단언이 공허하다"
    ingestish = {k for k in kinds if "okf" in k or "ingest" in k or "knowledge" in k}
    assert not ingestish, (
        f"카탈로그에 인입 종이 생겼다: {sorted(ingestish)}. **결정 (c)는 capability 를 만들지 "
        "않는 선택이었다**(가공비=회사 부담 + 보유량 상한). 이것을 뒤집는 것이 맞다면 함께 "
        "하라 — (1) 새 `feature_ids` 번호와 그 **비즈니스 SLI 정의**, (2) 테넌트 예산 초과가 "
        "차단/큐잉 중 무엇으로 나타나는가(계획서 #18), (3) `knowledge_quota` 상한을 유지할지, "
        "(4) 이 센서 갱신."
    )

    # 🔒 반대편도 함께 고정한다 — 업로드가 만드는 잡은 실제로 테넌트 범위다. 이것이 위
    #    논증의 전제이고, 전역이었다면 플랫폼 원장이 정답이었다.
    knowledge_src = pathlib.Path("src/infrastructure/api/knowledge.py").read_text(encoding="utf-8")
    assert 'scope="tenant"' in knowledge_src, (
        "업로드가 만드는 잡의 scope 가 바뀌었다 — 회계 주체 논증을 다시 하라"
    )


def _run_ctx(monkeypatch: pytest.MonkeyPatch) -> object:
    """콜백 조립이 요구하는 최소 run context. 실제 검증은 `_make_okf_gateway_embedder` 가 한다."""
    from types import SimpleNamespace

    from src.domain.interfaces.ports import TokenBudget

    from test.builders import make_identity, make_policy

    ctx = SimpleNamespace(
        policy=make_policy(),
        identity=make_identity(),
        control=SimpleNamespace(
            token_budget=TokenBudget(max_input_tokens=1000, max_output_tokens=500, max_cost_krw=100)
        ),
    )
    monkeypatch.setattr(composition.runtime, "build_okf_ingest_run_context", lambda **_kw: ctx)
    return ctx


def test_the_worker_callbacks_share_one_ledger_and_one_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 **원장이 둘이면 상한이 둘이다** (2026-08-18).

    `OKF_INGEST_CEILING_KRW` 는 runaway backstop 인데, 임베딩과 추출 LLM 이 각자 원장을
    만들면 회사 전체 상한이 조용히 두 배가 된다. 각 조립이 개별로는 옳아 보이므로 이 결함은
    코드를 읽어서는 안 보인다 — 세는 것으로만 보인다.
    """
    monkeypatch.setenv("APP_ENV", "dev")
    _run_ctx(monkeypatch)

    ledgers: list[object] = []
    gateways: list[object] = []

    def _ledger():
        ledgers.append(object())
        return ledgers[-1]

    def _gateway(_factory, *, budget_ledger=None):
        gateways.append(budget_ledger)
        return object()

    monkeypatch.setattr(composition.parts, "_build_platform_corpus_ledger", _ledger)
    monkeypatch.setattr(composition.runtime, "build_model_gateway", _gateway)
    monkeypatch.setattr(
        composition.runtime, "_make_okf_gateway_embedder", lambda **kw: lambda _t: ([0.0], None)
    )

    callbacks = composition.build_okf_ingest_callbacks(state_conn_factory=lambda: None)

    assert callbacks is not None
    assert len(ledgers) == 1, f"원장을 {len(ledgers)}개 만들었다 — 상한이 그만큼 늘어난다"
    assert len(gateways) == 1, f"게이트웨이를 {len(gateways)}개 만들었다 — 지출이 갈린다"
    assert gateways[0] is ledgers[0], "게이트웨이가 플랫폼 원장을 안 받았다"


def test_the_worker_callbacks_carry_the_vision_func_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """⚠️ `None` 이면 표·이미지가 **조용히 캡션 없이** 지나간다(richness-first 와 어긋난다)."""
    monkeypatch.setenv("APP_ENV", "dev")
    _run_ctx(monkeypatch)
    monkeypatch.setattr(composition.runtime, "build_model_gateway", lambda *_a, **_kw: object())
    monkeypatch.setattr(
        composition.runtime, "_make_okf_gateway_embedder", lambda **kw: lambda _t: ([0.0], None)
    )

    callbacks = composition.build_okf_ingest_callbacks(state_conn_factory=lambda: None)

    assert callbacks is not None
    assert callbacks.vision_model_func is not None
    assert callbacks.llm_model_func is not None
    assert callbacks.embedding_dim == 1536


def test_the_worker_callbacks_fail_closed_when_the_embedder_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 절반만 조립해 돌려주지 않는다 — 진입점이 그것을 들고 claim 하면 재시도 예산을 태운다."""
    monkeypatch.setenv("APP_ENV", "dev")
    _run_ctx(monkeypatch)
    monkeypatch.setattr(composition.runtime, "build_model_gateway", lambda *_a, **_kw: object())
    monkeypatch.setattr(composition.runtime, "_make_okf_gateway_embedder", lambda **kw: None)

    assert composition.build_okf_ingest_callbacks(state_conn_factory=lambda: None) is None


def test_the_worker_callbacks_fail_closed_without_a_run_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setattr(composition.runtime, "build_okf_ingest_run_context", lambda **_kw: None)

    assert composition.build_okf_ingest_callbacks(state_conn_factory=lambda: None) is None


def test_the_platform_snapshot_path_replaced_the_capability_wall() -> None:
    """🔴 **어제 이 자리에 "벽이 아직 서 있다" 는 센서를 뒀고, 오늘 그 벽을 없앴다.**

    그런데 그 센서는 **계속 통과했다** — 단위 테스트 환경엔 state DSN 이 없어 빌더가
    *다른 이유로* `None` 을 돌려주기 때문이다. 통과하는데 아무것도 지키지 않는 상태이므로
    다시 썼다([[refactor-blinds-the-sensor]] — 오늘 두 번째다).

    이제 지키는 것은 **선택 ②의 실체**다(사용자 결정 2026-08-19):
    인입은 capability 를 주장하지 않고 **플랫폼 스냅샷**을 쓰며, 위임은 컴파일되지 않고
    **부재가 선언**된다.
    """
    source = composition_source()

    assert "platform_snapshot_for(identity, purpose=" in source, (
        "인입이 플랫폼 스냅샷 경로를 떠났다 — capability 를 다시 주장한다면 F01~F10 중 "
        "무엇을, 어떤 SLI 로 답하는지 함께 정하라(그래서 ②를 골랐다)."
    )
    assert "snapshot_for(identity, capability=_OKF_INGEST_CAPABILITY)" not in source, (
        "capability 경로가 되살아났다 — 카탈로그에 없으면 조립이 언제나 None 이 된다"
    )


def test_the_platform_snapshot_declares_no_delegation_and_no_tools() -> None:
    """🔒 **부재 선언이 탈출구가 아님을 고정한다.**

    위임 부재는 *권한 없음*이지 무제한이 아니다. 이 둘이 함께 성립해야 한다:
    위임 ref 가 `not-a-delegated-run` 이고, **도구 목록이 비어 있다**
    (빈 목록은 `policy_hook` 에서 *"not in tenant allowlist"* 로 전부 거부된다).
    """
    from src.domain.services.delegation_policy import (
        NO_DELEGATION_POLICY_REF,
        declare_no_delegation,
    )

    declared = declare_no_delegation(tenant_id="t-1", purpose="okf_ingest")

    assert declared.delegation_policy_ref == NO_DELEGATION_POLICY_REF
    assert declared.delegation_policy_version >= 1, (
        "`PolicySnapshot` 이 양의 정수를 요구한다 — 0 으로 종류를 표현하려던 것이 틀렸다"
    )
    assert len(declared.delegation_policy_hash) == 64, "해시는 실값이어야 한다"

    # 🔒 목적이 바뀌면 지문도 바뀐다 — 상수를 박으면 서로 다른 배치가 감사에서 뭉친다.
    other = declare_no_delegation(tenant_id="t-1", purpose="something_else")
    assert other.delegation_policy_hash != declared.delegation_policy_hash

    # 🔒 도구 없음 — 프로바이더가 capability 없을 때 목록을 비운다.
    provider_src = _Path("src/infrastructure/policy/postgres_policy_provider.py").read_text(
        encoding="utf-8"
    )
    assert "if capability is not None:" in provider_src, (
        "플랫폼 스냅샷이 도구를 투영하기 시작했다 — 빈 목록이어야 전부 거부다"
    )


from pathlib import Path as _Path  # noqa: E402
