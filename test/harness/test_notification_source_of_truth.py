"""알림의 **단일 원천** — ⓑ 의 모양을 고정한다 (PLAN_60 P4.2 → P4 GREEN).

## 이 파일의 이력 — 판정이 한 번 **다시** 이뤄졌다

처음 이 파일은 *"두 컬럼(`run_id`·`store_id`)이 **없으므로** ⓐ 는 불가능하다"* 를
고정했다. 그리고 스스로 이렇게 적어 두었다 — *"이것이 빨개지면 스키마가 바뀌어 ⓐ 가
가능해졌다는 뜻이다. 좋은 소식일 수 있지만 자동으로 좋은 것은 아니다."*

🥇 **그 장치가 정확히 제 몫을 했다.** P4 GREEN 이 `run_id` 를 추가하자 이 파일이 빨개졌고,
그래서 컬럼을 더한 사람이 판정문을 **읽고 다시 판단해야** 했다. 아래가 그 재판정이다.

## 재판정 (2026-08-29) — 판정은 그대로 ⓑ, 근거는 더 좁아졌다

  ⓐ 브리핑이 `notification_deliveries` 를 **원천 목록에 포함**
  ⓑ 에이전트 알림이 **브리핑이 이미 그리는 카드에 착지**

여전히 ⓑ 다. 그리고 이제 근거는 *"컬럼이 없다"* 가 아니라 **컬럼이 하나만 필요했다**
는 사실이다:

| 종전에 ⓐ 가 요구하던 것 | ⓑ 에서는 |
|---|---|
| `run_id` — 중복 제거 키 | **필요하다.** 카드와 짝짓는 유일한 키 → 추가됨 |
| `store_id` — 매장 스코프 | **필요 없다.** 카드 주인이 run 이라 `run.store_id` 가 가른다 |

🔒 **그래서 `store_id` 의 부재가 이제 판정의 증거다.** 알림이 스스로 스코프할 일이
없다는 것이 곧 *"이 표는 원천이 아니라 부속"* 이라는 뜻이다. 누가 `store_id` 를 더하면
그것은 ⓐ 로 미끄러지는 첫걸음이고, 아래 첫 테스트가 그때 빨개진다.

## ⚠️ 이 파일이 하지 않는 것

관통 검증은 하지 않는다 — `test/integration/test_briefing_agent_notification_pg.py`
(실 PG)와 `test/unit/api/test_progress_card_speaks.py`(카드 조립)가 그 몫이다. 여기서
고정하는 것은 **설계가 ⓑ 의 모양을 유지하는가** 뿐이다.
"""

from __future__ import annotations

import re
from pathlib import Path

_MIGRATIONS = Path("src/infrastructure/persistence/migrations")
_MANAGER = Path("src/infrastructure/api/manager.py")
_INBOX = Path("web/lib/notification-inbox.ts")

#: ⓑ 가 요구하는 유일한 컬럼 — 카드와 짝짓는 키.
_PAIRING_KEY = "run_id"
#: 있으면 ⓐ 로 미끄러지는 컬럼 — 알림이 **스스로 스코프**하기 시작했다는 뜻.
_SOURCE_ONLY = "store_id"


def _delivery_columns() -> set[str]:
    """`notification_deliveries` 의 현재 컬럼 — 최초 `CREATE` + 이후 모든 `ALTER`."""
    columns: set[str] = set()
    create_seen = False
    for path in sorted(_MIGRATIONS.glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        block = re.search(r"CREATE TABLE notification_deliveries \((.*?)\n\);", sql, re.DOTALL)
        if block:
            create_seen = True
            for line in block.group(1).splitlines():
                name = line.strip().split(" ")[0].strip(",")
                # ⚠️ 제약절을 컬럼으로 세지 않는다. 지금은 `UNIQUE` 하나라 무해하지만,
                #    제약이 늘면 아래 `len(columns) >= 6` 양성 대조가 **컬럼이 하나도
                #    없어도** 통과하게 된다 — 대조군이 스스로 공허해지는 형태다.
                if name and name.isidentifier() and not name.isupper():
                    columns.add(name)
        # 🔒 이후 `ALTER TABLE … ADD COLUMN` 도 센다. 최초 스키마만 보면 나중에 더해진
        #    컬럼을 놓치고, 그러면 이 판정이 **낡은 채로 초록**이다.
        for added in re.finditer(
            r"ALTER TABLE notification_deliveries\s+ADD COLUMN(?: IF NOT EXISTS)?\s+(\w+)",
            sql,
        ):
            columns.add(added.group(1))
    assert create_seen, "`notification_deliveries` 의 CREATE TABLE 을 못 찾았다 — 파서 확인"
    return columns


def test_the_delivery_log_is_a_companion_not_a_source() -> None:
    """🚨 **재판정의 본문** — 짝짓는 키는 있고, 스스로 스코프하는 키는 없다.

    🔴 `store_id` 가 생기면 빨개진다. 그때 할 일:

      1. `notification-inbox.ts` 의 단일 원천 원칙을 다시 읽어라
      2. 새 컬럼이 **무엇을 스코프하려는지** 물어라 — 브리핑은 이미 `run.store_id` 로
         가른다. 두 번째 스코프 규칙이 생기면 둘이 어긋나는 날 조용히 틀린 매장이 뜬다
      3. 그 위에서 ⓐ/ⓑ 를 **다시 판정하고** 이 파일의 판정문도 함께 고쳐라
    """
    columns = _delivery_columns()
    # 🔒 양성 대조 — 파서가 빗나가 빈 집합을 돌려주면 아래 단언이 **저절로** 통과한다.
    assert "idempotency_key" in columns, f"파서가 컬럼을 놓쳤다: {sorted(columns)}"
    assert len(columns) >= 6, f"컬럼이 {len(columns)}개뿐이다 — 파싱을 확인하라"

    assert _PAIRING_KEY in columns, (
        "`run_id` 가 사라졌다 — 알림을 카드에 얹을 키가 없다. "
        "그러면 A9(알림이 사람에게 안 닿음)로 되돌아간다."
    )
    assert _SOURCE_ONLY not in columns, (
        "`notification_deliveries` 에 `store_id` 가 생겼다.\n"
        "ⓑ 에서는 매장을 `run.store_id` 가 가르므로 이 컬럼은 필요 없다. 생겼다는 것은 "
        "이 표를 **원천으로** 쓰려 한다는 신호다 — docstring 의 3단계를 따르라."
    )


def test_the_briefing_reads_it_as_a_lateral_on_runs_not_as_its_own_source() -> None:
    """🥇 **ⓑ 는 스키마가 아니라 질의의 모양이다.**

    컬럼이 맞아도 브리핑이 이 표에서 **따로 카드를 뽑기 시작하면** 그 순간 ⓐ 다 —
    같은 사건이 두 개의 할 일로 보이고, 그것이 알림함이 거부한 바로 그 상태다.

    🔒 그래서 결속 방식을 고정한다: `run.run_id` 에 붙은 LATERAL 이어야 한다.
    """
    source = _MANAGER.read_text(encoding="utf-8")
    assert "notification_deliveries note WHERE note.tenant_id=run.tenant_id" in source, (
        "브리핑이 알림을 run 에 붙여 읽지 않는다 — 별도 원천이 됐는지 확인하라"
    )
    assert "note.run_id=run.run_id" in source, "알림이 run 과 짝지어지지 않는다"
    assert "note.target_ref=%s" in source, (
        "알림을 **보는 사람**으로 거르지 않는다. 이 질의는 role `app` 으로 돌아 "
        "테넌트 정책만 타므로, 이 절이 없으면 다른 점주의 알림이 조용히 샌다."
    )


def test_the_briefing_still_dedupes_and_scopes_by_the_run() -> None:
    """🔒 ⓑ 가 기대는 두 성질 — 중복 제거와 매장 스코프가 **run 쪽에** 있다.

    ⚠️ 이게 없으면 위 판정은 그냥 내가 고른 문장이다. 브리핑이 실제로 `run_id` 로
    중복을 막고 `store_id` 로 매장을 가른다는 것을 소스에서 확인한다.
    """
    source = _MANAGER.read_text(encoding="utf-8")
    assert "NOT EXISTS (SELECT 1 FROM approval_requests pending " in source, (
        "브리핑의 중복 제거 절이 사라졌다 — ⓑ 판정의 전제 절반이 없어졌다"
    )
    assert "run_id=run.run_id" in source, "중복 제거가 `run_id` 로 이뤄지지 않는다"
    assert "run.store_id=ANY(" in source, "브리핑이 `store_id` 로 매장을 가르지 않는다"


def test_the_single_source_principle_is_still_written_down() -> None:
    """알림함이 **별도 저장소가 아니라 브리핑의 뷰**라는 근거가 살아 있는가.

    🔴 이 원칙이 문서에서 사라지면 판정은 근거 하나를 잃는다. 그리고 그 사라짐은
    조용하다 — 주석은 테스트를 깨뜨리지 않는다.
    """
    inbox = _INBOX.read_text(encoding="utf-8")
    assert "동일 사건 1카드" in inbox or "두 개의 할 일" in inbox, (
        "알림함의 단일 원천 근거가 사라졌다 — 별도 알림 저장소를 만들기 전에 "
        "왜 안 만들었는지를 먼저 읽어야 한다"
    )
    assert "/v1/notifications" in inbox, (
        "*백엔드 알림 엔드포인트를 만들지 않았다*는 기록이 사라졌다 — 그 자리가 비면 "
        "다음 사람이 만들고, 만드는 순간 원칙이 깨진다"
    )
