"""승인 액션 노출 정책 — 언제 승인 버튼을 만들어도 되는가(진단 #21 · #15/#35 추출분).

이 규칙의 정본이 여기 하나여야 하는 이유는 **노출과 강제가 갈라지면 위험하기 때문**이다.
동일한 frozen timeout 판독 규칙이 네 곳에 있다:

| 지점 | 역할 | 무효 값일 때 |
|---|---|---|
| `infrastructure/kernel/run_state_store.py` | 정책 스냅샷 쓰기 게이트 | raise (저장 거부) |
| `application/run_context.py` | 런타임 knob 파생 | raise (실행 거부) |
| `infrastructure/kernel/approval_expiry.py` (SQL) | 만료 청소기 | **만료로 간주·종결** |
| `infrastructure/api/manager.py` | 승인 버튼 노출 | 버튼 숨김 |

앞의 셋은 `str(int(raw)) == raw` 왕복(또는 동등한 `^[1-9][0-9]{0,10}$`)으로 엄격했으나
노출 측만 `str.isdecimal()`이라 느슨했다 — 선행 0("0060000")과 비ASCII 숫자를 통과시켰다.
그 결과 **청소기가 만료로 종결하는 중인 승인에 버튼이 뜨는** 방향의 발산이 있었다(쓰기
게이트가 그런 값을 막고 있어 실사용 도달은 없었으나, 방어선이 겹치지 않는 상태였다).

따라서 여기서는 항상 **강제 측과 같은 엄격도**를 쓴다. 노출은 강제보다 느슨해선 안 된다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from src.domain.interfaces.ports.runtime_control import (
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.domain.value_objects.approval import ApprovalContract

_SHA256 = re.compile(r"^[0-9a-f]{64}$")

#: frozen delegation 참조를 가진 활성 스냅샷 스키마. 그 아래 버전은 보수적 종결만
#: 허용하고 새 승인 액션을 만들지 못한다.
#:
#: 🔒 **이 상수가 단일 출처다** (PLAN_54 C3 Phase 2). 이 숫자를 리터럴로 복제한 곳이
#:    네 군데였고(`run_state_store`·`approval_expiry` SQL 2곳·`run_queue`), v3→v4 로
#:    올릴 때 한 곳만 놓치면 증상이 조용하다 — 예를 들어 만료 SQL 이 `=3` 으로 남으면
#:    v4 run 의 승인은 **영원히 만료되지 않는다**(오류 없이, 로그 없이).
ACTIVE_SNAPSHOT_SCHEMA_VERSION = 4

#: A2(2인 승인) 계약을 요구하는 feature. 그 외는 A1이다.
A2_FEATURE_IDS = frozenset({"F07"})


def parse_frozen_timeout_ms(raw: object) -> int | None:
    """정책 스냅샷의 timeout 문자열을 강제 측과 **동일한 엄격도**로 판독한다.

    `str(int(raw)) == raw` 왕복을 요구하므로 선행 0·부호·공백·비ASCII 숫자가 모두
    거부된다(`int()`만 쓰면 "٦٠٠٠٠٠"·"0060000"이 통과한다). 무효면 None —
    호출부가 자기 계층의 실패 정책(raise / 숨김)을 정한다.
    """
    if not isinstance(raw, str):
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    if str(value) != raw:
        return None
    if not MIN_HITL_APPROVAL_TIMEOUT_MS <= value <= MAX_HITL_APPROVAL_TIMEOUT_MS:
        return None
    return value


def approval_expires_at(
    *,
    snapshot_schema_version: object,
    timeout_raw: object,
    approval_created_at: datetime,
) -> datetime | None:
    """승인의 만료 시각. 활성 스냅샷 + 유효 timeout일 때만 산출된다."""
    if snapshot_schema_version != ACTIVE_SNAPSHOT_SCHEMA_VERSION:
        return None
    timeout_ms = parse_frozen_timeout_ms(timeout_raw)
    if timeout_ms is None:
        return None
    return approval_created_at + timedelta(milliseconds=timeout_ms)


def approval_contract_for(feature_id: object) -> ApprovalContract:
    """승인 계약 등급. F07만 A2(2인 승인)이고 나머지는 A1이다."""
    return ApprovalContract.A2 if feature_id in A2_FEATURE_IDS else ApprovalContract.A1


@dataclass(frozen=True)
class ApprovalMint:
    """승인 액션을 만들어도 된다는 판정 결과.

    표현(라벨·문구)은 담지 않는다 — 그건 api가 DTO로 매핑할 몫이다.
    """

    contract: ApprovalContract
    preview_hash: str
    expires_at: datetime


def mint_approval_action(
    *,
    snapshot_schema_version: object,
    timeout_raw: object,
    approval_created_at: datetime,
    preview_hash: object,
    feature_id: object,
    now: datetime | None = None,
) -> ApprovalMint | None:
    """승인 액션 노출 판정. 하나라도 어긋나면 None(= 버튼 미노출)이다.

    미리보기 해시가 정규 sha256이어야 하는 이유는, 승인이 **본 내용에 결속**되지 않으면
    승인 후 페이로드가 바뀔 수 있기 때문이다.
    """
    expires_at = approval_expires_at(
        snapshot_schema_version=snapshot_schema_version,
        timeout_raw=timeout_raw,
        approval_created_at=approval_created_at,
    )
    if expires_at is None:
        return None
    if not isinstance(preview_hash, str) or not _SHA256.fullmatch(preview_hash):
        return None
    if now is not None and expires_at <= now:
        return None
    return ApprovalMint(
        contract=approval_contract_for(feature_id),
        preview_hash=preview_hash,
        expires_at=expires_at,
    )
