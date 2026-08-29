"""리뷰 웹훅의 **등재된 공백** (PLAN_60 P6.3 · A13).

## 지금 상태

도메인 계약(`ingest_review_webhook`)·라우터(`create_review_webhook_router`)·시험은 있고
**Postgres 어댑터와 마이그레이션이 없다.** 그래서 `main.py` 가 `service=None` 으로 조립하고
라우트는 503 으로 fail-close 한다 — 조립은 성립하고 인입만 닫혀 있다.

## 왜 문서가 아니라 센서인가

*"어댑터는 나중에"* 를 계획서에만 적으면, 어댑터가 생기는 날 **여기를 배선해야 한다는
사실을 아무도 모른다.** 그러면 어댑터는 있는데 라우트는 계속 503 이고, 그 증상은
*"플랫폼이 안 보낸다"* 로 보인다([[readers-without-a-writer]] 의 거울상).

🔒 이 파일은 공백이 **메워지는 순간 빨개진다.** 실패 메시지가 다음 할 일을 지목한다.

## ⚠️ 왜 어댑터를 지금 쓰지 않았나 (2026-08-29)

이 기계에 테스트 Postgres 가 **없다**(Docker 컨테이너 0개 · 네이티브 설치 없음 · 레포에
compose 파일 없음). SQL 과 마이그레이션은 실행해 보지 않으면 검증이 0이고, 돌려보지 않은
것을 통과했다고 적지 않는다. 그래서 **DB 없이 검증되는 데까지** 만들고 여기서 멈췄다.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
_MIGRATIONS = _SRC / "infrastructure" / "persistence" / "migrations"

_ADAPTER_NAME = "PostgresReviewWebhookService"
_CONNECTION_TABLE = "review_connections"


def test_the_contract_and_route_exist() -> None:
    """🔒 양성 대조 — 공백을 재려면 **있는 쪽**이 실제로 있어야 한다.

    아래 두 검사는 *"없다"* 를 단언한다. 계약과 라우터까지 사라지면 그 단언들은 여전히
    통과하면서 아무것도 지키지 않는다.
    """
    use_case = (_SRC / "application" / "use_cases" / "phase2_growth.py").read_text(encoding="utf-8")
    router = (_SRC / "infrastructure" / "api" / "review_webhooks.py").read_text(encoding="utf-8")
    main = (_SRC / "infrastructure" / "api" / "main.py").read_text(encoding="utf-8")

    assert "def ingest_review_webhook(" in use_case
    assert "def create_review_webhook_router(" in router
    assert "create_review_webhook_router(service=None)" in main, (
        "라우터가 앱에 조립돼 있지 않다 — 계약만 있고 도달 불가면 공백이 한 층 내려간 것뿐이다"
    )


def test_the_postgres_adapter_does_not_exist_yet() -> None:
    """어댑터가 생기면 여기가 빨개진다 — 그때 할 일 세 가지를 메시지가 말한다."""
    found = [
        path.relative_to(_REPO_ROOT).as_posix()
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts and f"class {_ADAPTER_NAME}" in path.read_text("utf-8")
    ]
    assert found == [], (
        f"`{_ADAPTER_NAME}` 가 생겼다({found}). 좋은 소식이다 — 함께 할 일:\n"
        "  1. `main.py` 의 `create_review_webhook_router(service=None)` 을 실제 서비스로 배선\n"
        "  2. 실 Postgres 통합테스트 추가 (연결 조회·서명·멱등·RLS 격리)\n"
        "  3. 이 센서를 내리고 `PLAN_60` P6.3 을 닫는다"
    )


def test_the_connection_table_does_not_exist_yet() -> None:
    """마이그레이션도 같은 규칙이다 — 표가 생기면 배선을 강제한다."""
    found = [
        path.name
        for path in sorted(_MIGRATIONS.glob("*.sql"))
        if f"CREATE TABLE {_CONNECTION_TABLE}" in path.read_text("utf-8")
        or f"CREATE TABLE IF NOT EXISTS {_CONNECTION_TABLE}" in path.read_text("utf-8")
    ]
    assert found == [], (
        f"`{_CONNECTION_TABLE}` 마이그레이션이 생겼다({found}). 확인할 것:\n"
        "  · `webhook_secret_ref` 가 `cred://` 만 받는가 (원문 시크릿 금지)\n"
        "  · `UNIQUE (tenant_id, id)` — 복합 FK 가 테넌트를 함께 잡아야 한다\n"
        "  · 이벤트 멱등 표가 `(tenant_id, event_id)` 로 유일한가\n"
        "  · FORCE RLS"
    )


def test_the_migration_directory_is_actually_scanned() -> None:
    """🔒 위 검사가 **빈 디렉터리를 훑으며** 통과하지 않는지."""
    migrations = list(_MIGRATIONS.glob("*.sql"))
    assert len(migrations) >= 50, f"마이그레이션을 {len(migrations)}개만 찾았다 — 경로가 틀렸다"


def test_the_use_case_stays_pure() -> None:
    """🔒 순수성이 이 조각의 **검증 가능성**이다.

    DB 가 없는 기계에서 계약 전체를 시험할 수 있는 이유는 서명검증·정규화·영속이 전부
    주입되기 때문이다. 여기에 `psycopg` 나 인프라 import 가 들어오면 그 성질이 사라지고,
    그때부터 이 경로는 **DB 가 있어야만** 검증된다.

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
