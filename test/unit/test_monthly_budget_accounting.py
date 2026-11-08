"""월 지출 집계와 월 한도 차단을 확인한다 (PLAN_60 P5.3 · PLAN_66 BUD-01).

## 🔴 진단이 말한 공백보다 넓었다

진단 §12.2-3 은 *"**대화 경로** 지출이 월 예산에 안 쌓인다"* 로 적었다. 그 문장은 읽는
사람에게 **다른 경로는 쌓인다**는 뜻을 준다. 실측(2026-08-29)하면 아니었다:

| 무엇 | 고치기 전 |
|---|---|
| `monthly_model_budget_krw` 를 읽는 곳 | 둘 — 정책 provider·대시보드 |
| 대시보드의 `model_budget_usage_krw` | **하드코딩된 `None`** |
| 그 블록(`tenant_policy_quota`)을 읽는 화면 | **0개** — `web/` 전체에서 소비자가 없었다 |
| 기간 지출을 합산하는 질의 | **0건** — 기존 `sum` 2곳은 둘 다 한 run 안이다 |
| 비용으로 막는 자리 | **0곳** (`max_runs_per_day` = run **개수**만) |

🥇 즉 run 경로도 안 쌓였다. 행은 `model_budget_reservations` 에 남았지만 **아무도 월
단위로 합산하지 않았다.** 이름이 `monthly_*` 라서 읽는 사람은 반대를 가정한다.

⚠️ **처음에 읽는 곳을 하나로 셌다가 틀렸다.** `grep … | head -8` 이 두 번째 소비자를
잘라 냈다([[grep-shaped-conclusions]]). 그래서 이 파일은 열거를 손이 아니라 **테스트가**
하게 둔다.

## 현재 상태 — 회계와 월 한도 차단을 함께 확인합니다

- 대화(run 없음) → `model_spend_events`(0096) · run → `model_budget_reservations`
- 대시보드가 **둘을 합쳐** 이번 달(서울 기준) 사용액을 답한다
- PLAN_66 BUD-01의 월 예약 원장은 두 호출 경로와 모든 매장의 예약액을 합쳐 한도를 적용한다
- 모델 경계는 월 예산 초과를 `BudgetExhausted`로 전달하고, run 생성은 일일 run 개수를 제한한다

집계와 차단은 별도로 검사한다. 실제 월 한도·동시 예약·재시도는
`test/integration/test_tenant_monthly_budget_pg.py`, 모델 경계의 오류 전달은
`test/unit/agents/test_model_seam.py`가 검증한다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

_SRC: Final = Path(__file__).resolve().parents[2] / "src"
_COLUMN: Final = "monthly_model_budget_krw"

#: 이 컬럼을 **쓰는**(설정하는) 경로. 읽는 쪽을 세는 데서 제외한다.
_WRITERS: Final = {"control_plane.py"}


def _code_only(text: str) -> str:
    """주석·문자열을 뺀 **코드**만. 🔴 설명은 대상 안에 산다.

    이 파일의 첫 판은 원문을 그대로 세다가 `spend_ledger.py` 를 소비자로 셌다 — 그 파일은
    docstring 에서 이 컬럼을 **설명**할 뿐이다. 즉 검사가 코드가 아니라 산문을 세고 있었고,
    주석 한 줄만 지워도 결과가 바뀌었을 것이다.
    """
    import io
    import tokenize

    kept: list[str] = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in {tokenize.COMMENT, tokenize.STRING}:
                continue
            kept.append(token.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # 파싱 못 하는 파일은 원문으로 센다 — 조용히 빠지는 것보다 낫다.
        return text
    return " ".join(kept)


def _python_sources() -> tuple[tuple[Path, str], ...]:
    return tuple(
        (path, _code_only(path.read_text(encoding="utf-8")))
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts
    )


def _mentions_in_sql(text: str) -> bool:
    """이 컬럼을 **질의에서** 읽는가.

    🔒 판정 기준은 *"문자열 안에 있고 그 문자열이 SQL 처럼 생겼다"* 이다. docstring 은
    `SELECT` 를 담지 않으므로 산문 언급과 갈린다.
    """
    import io
    import tokenize

    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type is not tokenize.STRING or _COLUMN not in token.string:
                continue
            if "SELECT" in token.string or "UPDATE" in token.string or "INSERT" in token.string:
                return True
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return _COLUMN in text
    return False


def test_the_scanner_actually_walks_the_tree() -> None:
    """🔒 양성 대조 — 아래 단언들은 열거가 0건이어도 전부 참이 된다."""
    sources = _python_sources()
    assert len(sources) >= 200, f"src 를 {len(sources)}개만 봤다 — 스캔이 트리에 못 닿는다"
    assert any(
        _mentions_in_sql(path.read_text(encoding="utf-8"))
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts
    ), f"{_COLUMN} 를 질의하는 곳이 src 어디에도 없다 — 컬럼 이름이 바뀌었는지 확인하라"


def test_the_monthly_column_has_exactly_three_readers() -> None:
    """정책 표시·호출당 fold·월 admission은 각각 다른 소비자다."""
    # ⚠️ 컬럼은 **SQL 문자열 안**에 있으므로 여기서는 원문을 본다. 대신 주석·docstring 을
    #    가려내려고 `#` 로 시작하는 줄과 `"""` 블록 밖만 센다 — 그것을 정확히 하려면
    #    코드/산문 구분이 필요하고, 그 구분은 `_mentions_in_sql` 이 한다.
    readers = sorted(
        path.name
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts
        and path.name not in _WRITERS
        and _mentions_in_sql(path.read_text(encoding="utf-8"))
    )
    assert readers == ["dashboard.py", "monthly_budget.py", "postgres_policy_provider.py"], (
        f"{_COLUMN} 를 읽는 곳이 바뀌었다: {readers}. "
        "새 소비자가 생겼다면 그것이 집행인지 표시인지 확인하고 이 파일을 갱신하라."
    )


def test_the_policy_provider_still_folds_it_into_a_per_call_ceiling() -> None:
    """⚠️ **이름은 월간인데 이쪽 쓰임은 호출당**이다 — 회계가 생겨도 그 사실은 그대로다.

    `min(호출당 상한, 월 상한)` 은 *"한 번에 이보다 많이 쓸 수 없다"* 이지
    *"이번 달에 이보다 많이 쓸 수 없다"* 가 아니다.
    """
    provider = (_SRC / "infrastructure" / "policy" / "postgres_policy_provider.py").read_text(
        encoding="utf-8"
    )
    assert 'budget_caps["max_cost_krw"] = min(budget_caps["max_cost_krw"], monthly_cap)' in (
        provider
    ), "월 상한을 호출당 상한으로 접는 그 한 줄이 사라졌다 — 쓰임이 바뀌었는지 확인하라"


def test_the_dashboard_sums_both_spend_sources() -> None:
    """🔴 **원천이 둘이다.** 하나만 세면 사용액이 조용히 작게 나온다 — 오류가 아니라

    *"아직 여유가 있다"* 로 보이는 숫자다.
    """
    dashboard = (_SRC / "infrastructure" / "api" / "dashboard.py").read_text(encoding="utf-8")
    assert "model_budget_reservations" in dashboard, "run 경로 지출을 세지 않는다"
    assert "model_spend_events" in dashboard, "run 없는 경로(대화) 지출을 세지 않는다"
    assert '"model_budget_usage_krw": None' not in dashboard, (
        "월 사용액이 다시 하드코딩된 None 으로 돌아갔다 — "
        "그러면 '아직 안 썼다'와 '아무도 세지 않는다'가 같은 화면이 된다"
    )


def test_the_month_boundary_is_seoul_not_utc() -> None:
    """🔒 UTC 로 자르면 매월 1일 KST 00~09시에만 지난달 지출이 넘어온다.

    ⚠️ 그 창은 하루 9시간뿐이라 **낮에 확인하면 영원히 정상**으로 보인다
    ([[timezone-boundary-defects]]).
    """
    dashboard = (_SRC / "infrastructure" / "api" / "dashboard.py").read_text(encoding="utf-8")
    assert "datetime.now(KST)" in dashboard, "달의 경계를 서울 시각으로 자르지 않는다"


def test_the_spend_ledger_does_not_reimplement_the_reservation_rules() -> None:
    """🔒 판정의 정본은 하나다.

    `reserve` 의 규칙(상한 유효성·정책 핀 일치·중복)을 어댑터가 다시 쓰면 정본이 둘이
    되고, 갈리는 날의 증상은 *"어떤 호출만 예산 판정이 다르다"* 뿐이다
    ([[sync-list-cannot-count-itself]]).
    """
    ledger = (_SRC / "infrastructure" / "model" / "spend_ledger.py").read_text(encoding="utf-8")
    assert "InMemoryModelBudgetLedger" in ledger, "판정을 위임하지 않고 직접 구현했다"
    assert "ModelBudgetReservation(False" not in ledger, (
        "어댑터가 거부 판정을 스스로 만든다 — 규칙이 둘이 됐다"
    )


def test_settlement_failure_never_breaks_the_answer() -> None:
    """🔴 **돈은 이미 나갔다.** 정산은 provider 호출이 끝난 뒤라 비용은 이미 발생했다.

    거기서 예외를 올리면 사용자는 답을 못 받는데 요금은 청구된다. 삼키되 **조용하지 않게**.
    """
    ledger = (_SRC / "infrastructure" / "model" / "spend_ledger.py").read_text(encoding="utf-8")
    settle = ledger[ledger.index("def settle(") :]
    assert "except Exception" in settle and "_log.warning" in settle, (
        "정산 실패가 사용자 응답을 깨뜨리거나, 반대로 완전히 조용하다"
    )


def test_budget_failures_cover_daily_run_quota_and_monthly_cost_admission() -> None:
    """예산 오류 위치를 열거해 회계와 집행의 변경을 드러낸다.

    `model_seam`은 게이트웨이가 반환한 정확한 월 예산 초과 사유를 전달한다.
    `run_factory`는 일일 run 개수를 제한한다. 새 차단 경로가 생기면 정책을 대조한다.
    """
    raisers = sorted(
        path.name
        for path, text in _python_sources()
        # ⚠️ 여는 괄호를 빼고 센다 — `_code_only` 가 토큰을 공백으로 잇기 때문에
        #    원문의 `BudgetExhausted(` 가 `BudgetExhausted (` 가 된다.
        if "raise BudgetExhausted" in text and path.parts[-2] != "services"
    )
    assert raisers == ["model_seam.py", "run_factory.py"], (
        f"비용/쿼터로 막는 자리가 바뀌었다: {raisers}. "
        "현재 예산 정책과 동작 검사를 대조하고 이 파일을 갱신하라."
    )


def test_the_number_reaches_a_screen() -> None:
    """🔴 **아무도 못 보는 숫자는 회계가 아니다.**

    백엔드가 `tenant_policy_quota` 로 답하기 시작해도 그 키를 읽는 화면이 없으면 제품은
    여전히 *"이번 달 얼마 썼나"* 에 답하지 못한다 — 실제로 그랬다(2026-08-29 실측:
    `web/` 전체에서 이 블록의 소비자가 **0건**이었다). 백엔드만 고치고 끝내면 그 사실이
    어떤 스위트에서도 드러나지 않는다([[readers-without-a-writer]] 의 뒤집힌 형태).

    🔒 그리고 **`None` 과 `0` 을 갈라야 한다.** 집계가 없을 때 `0원` 을 그리면
       *"아직 안 썼다"* 로 읽혀서 **집계 부재가 정상처럼 보인다**.
    """
    root = _SRC.parent
    web = root / "web"
    dashboard = (_SRC / "infrastructure" / "api" / "dashboard.py").read_text(encoding="utf-8")
    # 🔒 2026-10-07 (PLAN_70 Phase 2 선행 P1): 이 칸의 집이 구 `[surface]` 의
    #    `SurfaceClient.tsx`(`agent-ops` 키) 에서 새 셸의 `/settings/policy` 로 옮겨 갔다.
    #    백엔드 키를 읽는 파서, 그 값을 가져오는 서버 로더, 그리는 카드, 카드를 얹는 쪽이
    #    넷으로 갈라져 있으므로 넷을 모두 본다 — 하나만 보면 "카드는 있는데 아무 화면도
    #    안 연다" 가 초록이다.
    parser = (web / "lib" / "model-spend.ts").read_text(encoding="utf-8")
    loader = (web / "lib" / "model-spend-server.ts").read_text(encoding="utf-8")
    card = (web / "components" / "ModelSpendCard.tsx").read_text(encoding="utf-8")
    page = (web / "app" / "settings" / "policy" / "page.tsx").read_text(encoding="utf-8")

    assert '"tenant_policy_quota": policy' in dashboard, (
        "백엔드가 정책·사용액을 내보내는 키가 바뀌었다 — 화면이 조용히 빈다"
    )
    # 🔴 **산문이 아니라 마크업을 센다.** 첫 판은 `"이번 달 모델 비용" in surface` 였는데
    #    같은 문구가 헬퍼의 주석에도 있어서, KPI 를 **화면에서 떼어 내도 초록**이었다
    #    (뮤테이션으로 확인). 그리는 형태로 물어야 그려지는 것을 본다.
    assert 'label="이번 달 모델 비용"' in card, "사용액 칸이 화면에서 사라졌다"
    assert "value={modelSpendLabel(usageKrw)}" in card, (
        "카드가 사용액을 라벨 함수에 통과시키지 않는다 — 집계 부재가 0원으로 그려질 수 있다"
    )
    assert "tenant_policy_quota" in parser and "model_budget_usage_krw" in parser, (
        "화면이 그 키를 읽지 않는다 — 백엔드는 답하는데 사용자는 못 본다"
    )
    assert "/v1/dashboard/overview" in loader, "서버 로더가 대시보드 개요를 부르지 않는다"
    assert "<ModelSpendCard" in page and "loadModelSpendUsage()" in page, (
        "새 셸의 어떤 화면도 이 카드를 열지 않는다 — 카드는 있는데 사용자는 못 본다"
    )
    assert "집계 없음" in parser, "집계 부재를 0원으로 그린다 — '아직 안 썼다'와 구별되지 않는다"


def test_the_spend_table_carries_no_actor() -> None:
    """🔒 **지출의 단위는 테넌트다.** 이 레포는 관측 경로에서 `actor_id` 를 내보내지

    않기로 이미 결정했다(`test_trace_schema.py`). 회계를 구실로 그 표면을 넓히지 않는다 —
    그 부재가 여기서는 **증거**다.
    """
    migration = (
        _SRC / "infrastructure" / "persistence" / "migrations" / "0096_model_spend_events.sql"
    ).read_text(encoding="utf-8")
    columns = migration[migration.index("CREATE TABLE model_spend_events") :]
    columns = columns[: columns.index(");")]
    assert not re.search(r"\bactor_id\b", columns), "지출 원장에 actor_id 가 들어갔다"
    assert "GRANT SELECT, INSERT ON model_spend_events TO app;" in migration, (
        "app 롤에 UPDATE·DELETE 가 열렸다 — 고칠 수 있는 지출 기록은 청구 근거가 아니다"
    )
