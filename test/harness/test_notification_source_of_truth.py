"""알림의 **단일 원천** — 왜 ⓐ 가 불가능한가 (PLAN_60 P4.2).

## 판정해야 했던 것

계획서가 두 갈래를 열어 두었다:

> ⓐ 브리핑이 `notification_deliveries` 를 원천에 포함
> ⓑ `notify_in_app` 이 브리핑 원천 테이블에 착지

그리고 *"ⓑ 가 단일 원천 원칙을 지킨다"* 고 **선호**를 적었다. 선호는 근거가 아니다.
이 파일은 그 자리를 **측정으로** 닫는다.

## 🔴 측정 결과 — ⓐ 는 원칙 이전에 **스키마가 허락하지 않는다**

브리핑(`api/manager.py`)이 원천 테이블에서 **반드시 얻어야 하는 것이 둘** 있다:

| 필요한 것 | 어디에 쓰나 |
|---|---|
| `run_id` | 중복 제거 — `NOT EXISTS (approval_requests … run_id=run.run_id)` 가
  같은 사건의 두 카드를 막는다 |
| `store_id` | 스코프 — `run.store_id = ANY(%s::uuid[])` 로 **이 점주가 볼 매장**만 고른다 |

`notification_deliveries`(`0015_phase2_platform.sql:107`)에는 **둘 다 없다.**
컬럼은 `tenant_id · channel · template_id · target_ref · idempotency_key · status ·
provider_message_ref · created_at` 뿐이고, 이후 `ALTER` 도 0건이다.

따라서 ⓐ 를 그대로 하면:

1. 🔴 **중복을 막을 키가 없다.** 승인 요청 알림이 승인 카드와 나란히 두 개로 뜬다 —
   `notification-inbox.ts` 가 명시적으로 거부한 바로 그 상태(*"같은 사건이 두 개의 할
   일로 보인다"*).
2. 🔴 **매장을 가릴 수 없다.** 다점포 점주의 브리핑에 어느 매장 것인지 모르는 카드가
   섞인다. 이 레포는 *"다점포 점주에게 인건비는 늘 1호점이었다"* 를 이미 한 번 겪었다 —
   조용히 틀린 매장을 보여 주는 것은 오류 화면보다 나쁘다.

🥇 **그래서 판정은 ⓑ 이고, 이유는 원칙이 아니라 컬럼이다.** 원칙만으로 골랐다면 다음
사람이 *"원칙은 취향 아닌가"* 라고 되물을 수 있다. 컬럼은 되묻을 수 없다.

## ⚠️ 이 파일이 하지 않는 것

ⓑ 의 **구현**은 하지 않는다(P4.3·P4 GREEN 의 일이고, 그 코드는 지금 다른 작업이
잡고 있다). 여기서 고정하는 것은 **판정의 근거가 살아 있는가** 뿐이다 — 누가 두 컬럼을
더하면 ⓐ 가 가능해지고, 그때 이 판정을 **다시 해야** 한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_MIGRATIONS = Path("src/infrastructure/persistence/migrations")
_MANAGER = Path("src/infrastructure/api/manager.py")
_INBOX = Path("web/lib/notification-inbox.ts")

#: 브리핑이 원천 테이블에 요구하는 것. 없으면 그 테이블은 원천이 될 수 없다.
_BRIEFING_NEEDS = ("run_id", "store_id")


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


def test_the_delivery_log_cannot_be_a_briefing_source() -> None:
    """🚨 **P4.2 판정의 근거** — 두 컬럼이 없으므로 ⓐ 는 불가능하다.

    🔴 이것이 빨개지면 *"스키마가 바뀌어 ⓐ 가 가능해졌다"* 는 뜻이다. 좋은 소식일 수
    있지만 **자동으로 좋은 것은 아니다** — 그때 할 일:

      1. `notification-inbox.ts` 의 단일 원천 원칙을 다시 읽어라
      2. 중복 제거가 `run_id` 로 실제로 되는지 확인하라(있다고 되는 게 아니다)
      3. `store_id` 스코프가 브리핑의 매장 필터와 **같은 규칙**인지 확인하라
      4. 그 위에서 P4.2 판정(ⓐ vs ⓑ)을 **다시 하라** — 이 파일의 판정문도 함께 고친다
    """
    columns = _delivery_columns()
    # 🔒 양성 대조 — 파서가 빗나가 빈 집합을 돌려주면 아래 단언이 **저절로** 통과한다.
    assert "idempotency_key" in columns, f"파서가 컬럼을 놓쳤다: {sorted(columns)}"
    assert len(columns) >= 6, f"컬럼이 {len(columns)}개뿐이다 — 파싱을 확인하라"

    present = [need for need in _BRIEFING_NEEDS if need in columns]
    assert present == [], (
        f"`notification_deliveries` 에 {present} 가 생겼다.\n"
        "P4.2 는 *이 컬럼들이 없다*는 사실 위에서 ⓑ 를 골랐다. 근거가 바뀌었으므로 "
        "판정을 다시 해야 한다 — docstring 의 4단계를 따르라."
    )


def test_the_briefing_really_needs_those_two_columns() -> None:
    """🔒 위 판정이 **내 주장이 아니라 코드의 요구**임을 고정한다.

    ⚠️ 이게 없으면 `_BRIEFING_NEEDS` 는 그냥 내가 고른 두 단어다. 브리핑이 실제로
    그 둘로 중복 제거와 스코프를 하고 있다는 것을 소스에서 확인한다.
    """
    source = _MANAGER.read_text(encoding="utf-8")
    assert "NOT EXISTS (SELECT 1 FROM approval_requests pending " in source, (
        "브리핑의 중복 제거 절이 사라졌다 — P4.2 판정의 전제 절반이 없어졌다"
    )
    assert "run_id=run.run_id" in source, "중복 제거가 `run_id` 로 이뤄지지 않는다"
    assert "run.store_id=ANY(" in source, "브리핑이 `store_id` 로 매장을 가르지 않는다"


def test_the_single_source_principle_is_still_written_down() -> None:
    """알림함이 **별도 저장소가 아니라 브리핑의 뷰**라는 근거가 살아 있는가.

    🔴 이 원칙이 문서에서 사라지면 P4.2 판정은 근거 하나를 잃는다. 그리고 그 사라짐은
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
