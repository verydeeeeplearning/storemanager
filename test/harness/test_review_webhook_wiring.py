"""리뷰 웹훅 — **공백이 닫혔다** (PLAN_60 P6.3 · 진단 A13, 2026-08-29).

## 이 파일의 이력

처음 이 파일은 *"Postgres 어댑터와 마이그레이션이 **없다**"* 를 고정하고, 생기는 순간
빨개지며 세 가지를 지시했다:

  1. `main.py` 의 `create_review_webhook_router(service=None)` 을 실제 서비스로 배선
  2. 실 Postgres 통합테스트 추가 (연결 조회·서명·멱등·RLS 격리)
  3. 이 센서를 내리고 `PLAN_60` P6.3 을 닫는다

🥇 **그대로 작동했다.** 어댑터를 쓰자 빨개졌고 셋을 전부 하게 만들었다.

⚠️ 그리고 **차단 사유가 낡아 있었다.** 구 docstring 은 *"이 기계에 테스트 Postgres 가
없다(Docker 컨테이너 0개)"* 라고 적었는데, 같은 세션에서 실 PG 통합테스트를 계속 돌리고
있었다 — 없는 의존을 차단으로 적어 두면 그 항목은 아무도 다시 재지 않는다
([[missing-dependency-is-not-a-blocker]]).

## 이제 무엇을 지키나

공백의 부재가 아니라 **배선의 존재**를 센다. 되깨지는 방향이 조용하기 때문이다 —
어댑터가 남아 있어도 `main.py` 가 `service=None` 으로 돌아가면 라우트는 503 이고,
그 증상은 *"플랫폼이 안 보낸다"* 로 보인다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
_MIGRATIONS = _SRC / "infrastructure" / "persistence" / "migrations"

_ADAPTER_NAME = "PostgresReviewWebhookService"
_CONNECTION_TABLE = "review_connections"
_EVENT_TABLE = "review_webhook_events"


def test_the_contract_route_and_adapter_all_exist() -> None:
    """🚨 본문 — 계약 · 라우터 · 어댑터 · 조립이 **함께** 있어야 인입이 실제로 된다.

    🔴 하나만 빠져도 증상이 다르고 전부 조용하다:

    | 없는 것 | 증상 |
    |---|---|
    | 어댑터 | 라우트가 503 — *"기능이 없다"* |
    | 조립(`service=None`) | 어댑터는 있는데 여전히 503 |
    | 라우터 | 404 — *"연결이 없다"* 와 구별 안 됨 |
    """
    use_case = (_SRC / "application" / "use_cases" / "phase2_growth.py").read_text(encoding="utf-8")
    router = (_SRC / "infrastructure" / "api" / "review_webhooks.py").read_text(encoding="utf-8")
    main = (_SRC / "infrastructure" / "api" / "main.py").read_text(encoding="utf-8")

    assert "def ingest_review_webhook(" in use_case
    assert "def create_review_webhook_router(" in router
    assert f"class {_ADAPTER_NAME}" in router, "Postgres 어댑터가 사라졌다"
    assert "create_review_webhook_router(service=review_webhook_service)" in main, (
        "라우터가 `service=None` 으로 되돌아갔다 — 어댑터가 있어도 인입은 503 이다"
    )
    assert "build_review_webhook_service()" in main, "조립이 빌더를 부르지 않는다"


def test_the_adapter_does_not_reimplement_the_rules() -> None:
    """🥇 **어댑터가 use case 를 우회하지 않는다.**

    재생 창 · 스코프 대조 · 동의 · 중복 판정은 전부 순수 계약이 소유한다. 어댑터가
    그것을 다시 쓰면 계약을 시험해 얻은 보장이 통째로 무의미해지고, 두 벌의 규칙은
    **한쪽만 고쳐진 채로 둘 다 맞아 보인다**([[sync-list-cannot-count-itself]]).
    """
    router = (_SRC / "infrastructure" / "api" / "review_webhooks.py").read_text(encoding="utf-8")
    assert "ingest_review_webhook(" in router, "어댑터가 순수 계약을 부르지 않는다"
    for rule in ("max_age_seconds", "consent_granted !=", "occurred_at >"):
        assert rule not in router.split(f"class {_ADAPTER_NAME}", 1)[1], (
            f"어댑터가 규칙(`{rule}`)을 다시 구현한다 — 그 판정은 use case 것이다"
        )


def test_the_tables_exist_with_their_safety_constraints() -> None:
    """🔒 스키마가 지켜야 하는 것들 — 등재 센서의 체크리스트가 그대로 단언이 됐다.

    ⚠️ 멱등 유일성은 체크리스트가 적은 `(tenant_id, event_id)` 가 아니라
    **`(tenant_id, platform, event_id)`** 다. 이 레포의 기존 서명 인입
    (`pos_webhook_events`)이 공급자별로 잡고, 외부 id 공간은 플랫폼마다 다르기 때문이다 —
    전역 유일이면 네이버의 `12345` 가 구글의 `12345` 를 막고 그 거부는 200 `duplicate`
    로 나가 **조용하다**.
    """
    sql = "".join(path.read_text(encoding="utf-8") for path in sorted(_MIGRATIONS.glob("*.sql")))
    assert f"CREATE TABLE {_CONNECTION_TABLE}" in sql
    assert f"CREATE TABLE {_EVENT_TABLE}" in sql
    # 원문 시크릿 금지.
    assert "webhook_secret_ref text NOT NULL CHECK (webhook_secret_ref LIKE 'cred://%')" in sql
    # 복합 FK — 테넌트를 함께 잡는다.
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert (
        "FOREIGN KEY (tenant_id, connection_id) REFERENCES review_connections(tenant_id, id)" in sql
    )
    assert "UNIQUE (tenant_id, platform, event_id)" in sql
    # 동의는 기본 거짓 — 연결 생성이 동의를 뜻하지 않는다.
    assert "consent_granted boolean NOT NULL DEFAULT false" in sql
    assert "'review_connections','review_webhook_events'" in sql, "RLS 블록에 두 표가 없다"


def test_the_migration_directory_is_actually_scanned() -> None:
    """🔒 위 검사가 **빈 디렉터리를 훑으며** 통과하지 않는지."""
    migrations = list(_MIGRATIONS.glob("*.sql"))
    assert len(migrations) >= 50, f"마이그레이션을 {len(migrations)}개만 찾았다 — 경로가 틀렸다"


def test_the_use_case_stays_pure() -> None:
    """🔒 순수성이 이 조각의 **검증 가능성**이다.

    서명검증·정규화·영속이 전부 주입되기 때문에 DB 없이도 계약 전체를 시험할 수 있다.
    여기에 `psycopg` 나 인프라 import 가 들어오면 그 성질이 사라진다.

    ⚠️ `test_clean_arch_boundaries` 가 레이어 규칙을 이미 강제하지만, 그것은 *"application
    이 infrastructure 를 import 하지 않는다"* 이지 *"이 함수가 순수하다"* 가 아니다.
    """
    source = (_SRC / "application" / "use_cases" / "phase2_growth.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    target = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "ingest_review_webhook"
    )
    injected = {arg.arg for arg in target.args.kwonlyargs}
    for name in ("verify_signature", "normalize", "persist_if_absent"):
        assert name in injected, f"`{name}` 가 주입 인자에서 사라졌다 — 순수성이 깨진다"
