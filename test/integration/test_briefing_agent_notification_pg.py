"""에이전트가 한 말이 **점주 화면에 닿는가** — 실 Postgres 관통 (PLAN_60 P4 · 진단 A9).

## 🔴 무엇이 틀려 있었나

`notification_deliveries` 는 writer 가 셋인데 **reader 가 0건**이었다. 게다가 그 부재가
주석 한 줄로 가려져 있었다 — `drivers/notify.py` 가 *"인앱은 이 행이 곧 전달이다
(대시보드가 읽는다)"* 라고 적어 두었지만 `web/` 에도 `api/` 에도 읽는 곳이 없었다.
확인하러 온 사람은 그 문장에서 되돌아간다([[readers-without-a-writer]] 의 거울상).

그리고 소비 지점은 한 겹 더 조용했다: `_progress_item` 이 카드 제목을 **하드코딩**해서,
에이전트가 무슨 말을 하든 점주가 보는 것은 늘 *"자동으로 처리하고 있습니다"* 였다.
즉 알림은 **저장까지 되고 문구만 버려졌다.**

## 🔒 왜 fake 가 아니라 실 PG 인가

이 경로의 실패는 전부 **조용한 0행**이다:

| 틀리는 곳 | 증상 |
|---|---|
| `target_ref` 인자 순서 | tenant_id 로 사람을 비교 → 0행 |
| RLS(`tenant_isolation`) | 역할이 틀리면 0행 |
| `status`·`title IS NOT NULL` 절 | 조인은 되고 문구만 빈다 |

셋 다 예외를 내지 않고 **종전 문구로 되돌아갈 뿐**이다. fake 는 세 개 모두 통과시킨다
([[wiring-exists-vs-wiring-runs]]).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.delivery_stage import DeliveryStage
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.notification_delivery_stage import (
    PostgresDeliveryStageRecorder,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "notify-owner"
_COOWNER = "notify-coowner"
_RUN = "51000000-0000-0000-0000-000000000001"
_RUN_QUIET = "51000000-0000-0000-0000-000000000002"

_TITLE = "재고가 사흘 뒤 떨어집니다"
_BODY = "원두 소비 속도가 지난주보다 빨라 목요일 오전에 소진됩니다."
_GENERIC = "자동으로 처리하고 있습니다"


def _deliver(pg_admin, *, run_id, target, title=_TITLE, body=_BODY, status="delivered") -> str:
    delivery_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO notification_deliveries("
        "id,tenant_id,channel,template_id,target_ref,idempotency_key,status,run_id,title,body) "
        "VALUES (%s,%s,'app','agent_signal',%s,%s,%s,%s,%s,%s)",
        (delivery_id, DB_TENANT_A, target, f"key-{delivery_id}", status, run_id, title, body),
    )
    return delivery_id


@pytest.fixture
def _seed(pg_admin):
    now = datetime.now(UTC)
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A store')",
        (DB_STORE_A, DB_TENANT_A),
    )
    for actor in (_OWNER, _COOWNER):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A),
        )
    for run_id in (_RUN, _RUN_QUIET):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,status,capability,updated_at) "
            "VALUES (%s,%s,%s,'running','mon03',%s)",
            (run_id, DB_TENANT_A, DB_STORE_A, now),
        )


@pytest.fixture
def client_context(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "coowner": ProductIdentity(DB_TENANT_A, _COOWNER, "owner", DB_STORE_A),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            manager_service=PostgresManagerService(app_conn_factory),
        )
    )


def _cards(client_context, token: str) -> list[dict]:
    response = client_context.get(
        "/v1/manager/briefings/today",
        headers={"Authorization": f"Bearer {token}"},
        params={"storeId": DB_STORE_A},
    )
    assert response.status_code == 200, response.text
    briefing = response.json()
    return [*briefing["decision_items"], *briefing["in_progress_items"]]


def test_the_agent_message_reaches_the_owner_card(client_context, pg_admin) -> None:
    """🚨 **P4.1 본문** — 에이전트가 말한 것이 점주 카드에 그대로 보인다.

    ⚠️ 진단은 **소비 지점에서** 한다. 행이 들어갔는지가 아니라, 점주가 여는 화면의
    JSON 에 그 문장이 있는지를 본다([[parser-discards-what-backend-sends]]).
    """
    _deliver(pg_admin, run_id=_RUN, target=_OWNER)

    card = next(c for c in _cards(client_context, "owner") if c["id"] == f"run:{_RUN}")
    assert card["title"] == _TITLE, f"카드가 에이전트의 제목을 버렸다: {card['title']!r}"
    assert card["one_line_impact"] == _BODY
    assert card["agent_work_summary"] == _BODY


def test_a_run_without_a_message_keeps_the_generic_wording(client_context) -> None:
    """🔒 양성 대조 — 알림이 없으면 종전 문구다.

    🔴 이게 없으면 위 단언이 *"항상 이 제목"* 과 구별되지 않는다. 그리고 조용한 0행은
    정확히 이 모습으로 나타난다 — 조인이 실패해도 카드는 멀쩡해 보인다.
    """
    card = next(c for c in _cards(client_context, "owner") if c["id"] == f"run:{_RUN_QUIET}")
    assert card["title"] == _GENERIC


def test_the_notification_does_not_create_a_second_card(client_context, pg_admin) -> None:
    """🚨 **P4.3** — 같은 사건이 두 개의 할 일로 보이지 않는다.

    알림함(`web/lib/notification-inbox.ts`)이 명시적으로 거부한 상태다:
    *"알림을 따로 쌓으면 같은 사건이 브리핑에 한 번, 알림함에 한 번 — 두 개의 할 일"*.

    🥇 ⓑ 를 고른 이유가 여기서 보인다 — 새 카드를 만들지 않으므로 중복이 **원리적으로**
    불가능하다. 이 테스트는 그 성질이 유지되는지를 지킨다.
    """
    before = [c["id"] for c in _cards(client_context, "owner")]
    _deliver(pg_admin, run_id=_RUN, target=_OWNER)
    # 같은 run 에 두 번째 알림까지 넣는다 — 최신 하나만 얹혀야 한다.
    _deliver(pg_admin, run_id=_RUN, target=_OWNER, title="더 최근 소식", body="본문도 새것")

    after = [c["id"] for c in _cards(client_context, "owner")]
    assert after == before, f"알림이 카드를 늘렸다: {sorted(set(after) - set(before))}"
    assert after.count(f"run:{_RUN}") == 1


@pytest.mark.security
def test_another_owner_does_not_see_a_notification_addressed_to_someone_else(
    client_context, pg_admin
) -> None:
    """🔒 행위자 격리는 **질의가** 한다 — RLS 가 아니다.

    🔴 `notification_self_read`(`target_ref = app.current_actor_id()`)는 역할
    `authenticated` 용이고 이 질의는 `app` 으로 돈다. 즉 `tenant_isolation`(테넌트만)만
    걸리므로, `target_ref` 절을 빼면 같은 테넌트의 다른 점주 알림이 **조용히** 샌다.
    """
    _deliver(pg_admin, run_id=_RUN, target=_OWNER)

    card = next(c for c in _cards(client_context, "coowner") if c["id"] == f"run:{_RUN}")
    assert card["title"] == _GENERIC, "다른 사람 앞으로 온 알림이 샜다"
    assert _BODY not in str(card)


def test_a_queued_delivery_is_not_reported_as_reached(client_context, pg_admin) -> None:
    """⚠️ `queued` 는 **아직 안 닿았다**. 그것을 카드에 얹으면 화면이 앞서 나간다.

    `runtime/tool_execution.py` 가 외부 채널용으로 `queued` 행을 만든다 — 그 행이
    인앱 카드로 새면 점주는 나가지도 않은 알림을 받은 것으로 읽는다.
    """
    _deliver(pg_admin, run_id=_RUN, target=_OWNER, status="queued")

    card = next(c for c in _cards(client_context, "owner") if c["id"] == f"run:{_RUN}")
    assert card["title"] == _GENERIC


def test_a_run_linked_delivery_cannot_be_wordless(pg_admin) -> None:
    """🥇 **문구 없는 알림은 조인에 성공하고도 아무것도 바꾸지 못한다.**

    그 상태가 제일 위험하다 — 행은 있고 화면은 종전 그대로라 *"연결은 됐는데 왜 안
    보이지"* 를 며칠 뒤에 묻게 된다. DB CHECK 로 애초에 못 들어가게 막는다.
    """
    with pytest.raises(CheckViolation):
        _deliver(pg_admin, run_id=_RUN, target=_OWNER, title="", body="")


def test_a_delivery_without_a_run_is_a_registered_gap(client_context, pg_admin) -> None:
    """🔒 **등재된 공백** — run 없이 생기는 전달은 이 경로로 뜨지 않는다.

    근무표 확정 알림(`runtime/schedule_approval.py:479`)이 그렇다. 카드의 주인이
    `graph_runs` 라서 짝지을 run 이 없으면 얹을 자리가 없다.

    ⚠️ 이것을 *"닿는다"* 로 세지 않는다. 공백을 문서 대신 테스트로 적어 두면, 누군가
    그 알림에 run 을 결속시키는 순간 이 단언이 빨개져 **판단을 강제**한다
    ([[register-gaps-as-sensors]]).
    """
    pg_admin.execute(
        "INSERT INTO notification_deliveries("
        "id,tenant_id,channel,template_id,target_ref,idempotency_key,status) "
        "VALUES (%s,%s,'app','schedule_confirmed:v1',%s,'runless-key','queued')",
        (str(uuid4()), DB_TENANT_A, _OWNER),
    )

    titles = {c["title"] for c in _cards(client_context, "owner")}
    assert titles == {_GENERIC}, (
        "run 없는 전달이 카드에 떴다. 좋은 소식일 수 있지만 자동으로 좋은 것은 아니다 — "
        "어느 매장 것인지 가릴 키가 없으므로, 띄우려면 스코프부터 정해야 한다."
    )


# ── P71-F014 전달 단계: 카드는 알림이 어디까지 갔는지 구별해 말한다 ────────────────────────


def _card(client_context, run_id: str) -> dict:
    return next(c for c in _cards(client_context, "owner") if c["id"] == f"run:{run_id}")


def test_a_published_message_is_app_published_not_read(client_context, pg_admin) -> None:
    """앱에 게시된 문구는 '게시됨'이다. 점주가 보았다는 뜻으로 읽히지 않는다."""
    _deliver(pg_admin, run_id=_RUN, target=_OWNER)

    assert _card(client_context, _RUN)["agent_note_delivery_stage"] == "app_published"


def test_a_card_without_a_message_makes_no_delivery_claim(client_context) -> None:
    assert _card(client_context, _RUN_QUIET)["agent_note_delivery_stage"] is None


def test_a_queued_delivery_gives_no_stage_because_nothing_is_shown(
    client_context, pg_admin
) -> None:
    """`queued` 는 카드에 오르지 않으므로 어떤 단계도 주장하지 않는다. 도달로 세지 않는다."""
    _deliver(pg_admin, run_id=_RUN, target=_OWNER, status="queued")

    card = _card(client_context, _RUN)
    assert card["title"] == _GENERIC
    assert card["agent_note_delivery_stage"] is None


def test_the_stage_moves_to_read_only_after_the_owner_opens_it(
    client_context, pg_admin, app_conn_factory
) -> None:
    delivery_id = _deliver(pg_admin, run_id=_RUN, target=_OWNER)
    recorder = PostgresDeliveryStageRecorder(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A)
    opened_at = datetime.now(UTC)

    # 다른 점주가 열어도 열람이 아니다.
    assert not recorder.record(
        scope,
        delivery_id=delivery_id,
        stage=DeliveryStage.READ,
        at=opened_at,
        recipient_ref=_COOWNER,
    )
    assert _card(client_context, _RUN)["agent_note_delivery_stage"] == "app_published"

    assert recorder.record(
        scope,
        delivery_id=delivery_id,
        stage=DeliveryStage.READ,
        at=opened_at,
        recipient_ref=_OWNER,
    )
    assert _card(client_context, _RUN)["agent_note_delivery_stage"] == "read"


def test_an_unconfirmed_outcome_is_shown_as_unknown_not_as_reached(
    client_context, pg_admin, app_conn_factory
) -> None:
    delivery_id = _deliver(pg_admin, run_id=_RUN, target=_OWNER)
    PostgresDeliveryStageRecorder(app_conn_factory).record(
        GucTenantScope(DB_TENANT_A),
        delivery_id=delivery_id,
        stage=DeliveryStage.UNKNOWN,
        at=datetime.now(UTC),
    )

    assert _card(client_context, _RUN)["agent_note_delivery_stage"] == "unknown"
