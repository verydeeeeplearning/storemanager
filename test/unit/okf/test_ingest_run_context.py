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

    ✅ **2026-08-18 — 이 공백은 결정 ⓑ 로 우회됐다.** 인입은 더 이상 durable 원장을 타지
    않으므로 `graph_runs` 행도 capability 도 필요 없다. 그래도 이 단언은 남긴다: 누군가
    카탈로그에 인입 종을 넣으려 하면, 그건 ⓑ 결정을 뒤집는 것이므로 멈춰서 확인해야 한다.

    ⚠️ 넣으려면 함께 필요한 것: 위임 정책 출처 확정 · readiness 요구 면제 ·
    `graph_runs` 수명주기(생성·claim·리스·해제) · `PlatformCorpusBudgetLedger` 철거 판단.
    """
    from src.domain.services.capability_catalog import CAPABILITY_IDS
    from src.infrastructure.composition import _OKF_INGEST_CAPABILITY

    # 양성 대조 — 카탈로그가 비어 있거나 이름이 바뀌어 검사가 공허해지지 않게 한다.
    assert "mon03" in CAPABILITY_IDS, "카탈로그 자체가 비었다면 아래 단언은 아무 뜻이 없다"

    assert _OKF_INGEST_CAPABILITY not in CAPABILITY_IDS, (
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
    성질이 다른 셋이었고, **셋 다 production 호출자가 0건**이다:

    | 조각 | 벽 | 실행 경로 |
    |---|---|---|
    | enqueue (`build_knowledge_ingestion`) | 없음 — 잡 행 하나 쓰는 것이 전부 | ⬜ 호출자 0 |
    | 워커 (`ingest_text_job`) | ✅ **ⓑ 가 없앴다**(플랫폼 원장) | ⬜ 호출자 0 — entrypoint 부재 |
    | 라우트 노출 | 없음 (아래 정정) | ⏸️ **범위 판단** |

    🔴 **"ⓑ 로 해소" 라고 적었다가 한 칸 미끄러졌다.** ⓑ 가 없앤 것은 *벽*이지
    *실행 경로*가 아니다 — `ingest_text_job` 은 `embedding_func` 를 **인자로 받고**,
    그것을 넘겨 부르는 production 코드가 아직 없다(테스트만 부른다). 벽이 사라진 것과
    물건이 서 있는 것은 다르다.

    🔴 **셋째의 사유는 두 번 틀리게 적었다.** 처음엔 *"제품 기능 정체성이 없다 — OKF 는
    `F01~F10` 중 무엇도 아니다"* 라고 썼는데, 그건 **두 어휘를 섞은 것**이다:

    - `CAPABILITY_CATALOG` 의 `feature_ids` 는 **F01~F10 엄격** (capability 를 막던 불변식)
    - `PLAN40_FEATURE_FLAGS` 는 그렇지 않다 — 16개 중 **5개가 F-번호가 아니다**
      (`AUTOMATION_GRAPH_RUNS`·`DELEGATION_POLICY_EDIT`·`MANAGER_*`)

    둘 다 "feature" 라 불려서 옮겨 적었다. 즉 `KNOWLEDGE_CORPUS_UPLOAD` 같은 플래그를 더하는
    것은 **기존 어휘와 어긋나지 않는다.** 남은 것은 벽이 아니라 *"업로드 표면을 지을 것인가"*
    라는 범위 결정이다.
    """
    import ast
    from pathlib import Path

    from src.infrastructure.api.feature_flags import PLAN40_FEATURE_FLAGS

    # 🔒 두 어휘가 실제로 다르다는 것 — 이것이 위 정정의 근거다.
    non_numbered = {f for f in PLAN40_FEATURE_FLAGS if not (f[:1] == "F" and f[1:3].isdigit())}
    assert non_numbered, (
        "PLAN_40 플래그가 전부 F-번호가 됐다면 위 서술을 다시 보라 — 그때는 새 플래그를 "
        "더하는 것이 정말 어휘와 어긋난다."
    )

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

    # 양성 대조 — 정의가 사라졌다면 아래 "0건" 은 아무 뜻이 없다.
    composition_src = Path("src/infrastructure/composition.py").read_text(encoding="utf-8")
    assert "def build_knowledge_ingestion(" in composition_src, (
        "`build_knowledge_ingestion` 정의를 못 찾았다 — 이름이 바뀌었다면 이 센서를 갱신하라"
    )
    processor_src = Path("src/infrastructure/okf/ingest_processor.py").read_text(encoding="utf-8")
    assert "async def ingest_text_job(" in processor_src, (
        "`ingest_text_job` 정의를 못 찾았다 — 이름이 바뀌었다면 이 센서를 갱신하라"
    )

    assert not _production_callers("build_knowledge_ingestion"), (
        f"{sorted(_production_callers('build_knowledge_ingestion'))} 가 인입 큐를 조립한다 — "
        "업로드 표면을 짓기 시작한 것이다. 이제 확인하라: (1) 라우트를 "
        "`required_plan40_flag` 에 매핑했는가(안 하면 제품 게이트 없는 표면이다 — "
        "`test_plan40_route_gate_coverage`), (2) 그 플래그를 `PLAN40_FEATURE_FLAGS`·"
        "`production.env.example`·`.env.example` 에 함께 더했는가. — PLAN_32 A10"
    )

    assert not _production_callers("ingest_text_job"), (
        f"{sorted(_production_callers('ingest_text_job'))} 가 워커를 부른다 — entrypoint 가 "
        "생긴 것이다. 확인하라: (1) `embedding_func` 를 `build_okf_ingest_adapter` 에서 "
        "얻는가(다른 경로면 durable 원장에 걸려 `graph_runs` 부재로 죽는다 — 결정 ⓑ), "
        "(2) 배포 정의(Cloud Run Job)가 있는가, (3) 잡 실패가 어디에 보이는가. — PLAN_32 A10"
    )

    main_src = Path("src/infrastructure/api/main.py").read_text(encoding="utf-8")
    assert "okf" not in main_src.lower(), (
        "업로드 라우터가 mount 됐다 — 위 확인을 마쳤는지 보고 이 단언을 갱신하라."
    )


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
    monkeypatch.setattr(composition, "_conn_factory", lambda _dsn: lambda: None)
    monkeypatch.setattr(composition, "build_okf_ingest_run_context", lambda **_kw: object())

    passed: dict[str, object] = {}

    def _spy(**kwargs):
        passed.update(kwargs)
        return "adapter"

    monkeypatch.setattr(composition, "_build_okf_adapter", _spy)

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
