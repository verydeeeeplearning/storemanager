"""매장(테넌트)별 지식 문서 보유 상한 — 결정 (c) 의 남용 방어 (사용자, 2026-08-18).

## 결정이 무엇이었나

문서 가공비(임베딩)는 **회사가 부담**한다. 매장에 비용을 물리려면 제품 기능 번호
(`F01..F10`, 닫힌 열거 + 기능별 SLI)를 새로 만들어야 하는데, 그건 *"지식 인입의 서비스
수준 목표가 무엇인가"* 를 정하는 제품 판단이라 지금 하지 않기로 했다.

대신 **남용은 보유량으로 막는다.** 한 매장이 문서를 무한히 쌓아 회사 비용을 태우는 것을
개수·용량 두 상한이 막는다.

## 🔒 왜 "월 N건" 이 아니라 **총 보유량**인가

매장의 매뉴얼·계약서는 **흐름이 아니라 재고**다. 월 단위 창을 두면 시계·시간대·월 경계
버그를 사는 대신 얻는 것이 없다 — 막으려는 것은 "이번 달에 많이 올렸다" 가 아니라
"이 매장이 계속 쌓아 둔다" 이기 때문이다.

⚠️ **총 보유량만으로는 churn(올렸다 지웠다 반복)을 못 막는다.** 그 자리는 다른 장치가
맡는다 — 플랫폼 원장의 **지출 상한**(`OKF_INGEST_CEILING_KRW`)이 회사 전체 폭주를 막는
backstop 이다. 둘은 같은 것을 두 번 막는 것이 아니라 **다른 축**이다:
보유량 = 한 매장이 독차지하는 것 · 지출 상한 = 전체가 새는 것.

외부 의존 0(stdlib). 숫자는 호출자가 넘긴다 — 도메인은 env 를 읽지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.errors import InvalidValue

# 기본 상한. 자영업 매장의 매뉴얼·계약서·메뉴판 규모를 넉넉히 덮으면서, 한 매장이 회사
# 비용을 태울 수 없는 선. 운영값은 env 로 조정한다(`composition`).
DEFAULT_MAX_DOCUMENTS = 200
DEFAULT_MAX_TOTAL_BYTES = 500 * 1024 * 1024


@dataclass(frozen=True)
class TenantCorpusUsage:
    """지금 이 테넌트가 들고 있는 양.

    ⚠️ `total_bytes` 는 **아는 것만** 더한 값이다 — 크기 컬럼이 생기기 전 행은 NULL 이고
    합계에서 빠진다(`0083` 주석). 그만큼 상한이 관대해지지만 거짓 0 보다 낫다.
    """

    documents: int
    total_bytes: int


def check_within_quota(
    usage: TenantCorpusUsage,
    *,
    incoming_bytes: int,
    max_documents: int = DEFAULT_MAX_DOCUMENTS,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
) -> None:
    """새 문서 한 건을 더 받아도 되는지 판정한다. 넘으면 `InvalidValue`.

    🔒 **경계는 "더한 뒤"로 판정한다.** 지금 값이 상한 미만인지 묻는 것과, 더하고 나서도
    상한 이하인지 묻는 것은 다르다 — 전자는 마지막 한 건이 상한을 넘겨 들어온다.

    🔒 **0 은 무제한이 아니라 닫힘**이다. 인입 지출 상한이 같은 방향으로 정해져 있고
    (`PlatformCorpusBudgetLedger`), 한 레포 안에서 0 이 두 뜻이면 설정 실수가 반대로 난다.
    """
    if usage.documents + 1 > max_documents:
        raise InvalidValue(
            f"이 매장의 지식 문서 보유 상한을 넘었다: {usage.documents}/{max_documents}건. "
            "기존 문서를 파기한 뒤 다시 올려라."
        )
    if usage.total_bytes + incoming_bytes > max_total_bytes:
        raise InvalidValue(
            f"이 매장의 지식 문서 용량 상한을 넘었다: "
            f"{usage.total_bytes + incoming_bytes}/{max_total_bytes} 바이트."
        )
