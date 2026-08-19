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

⚠️ **총 보유량만으로는 churn(올렸다 지웠다 반복)을 못 막는다** — 지웠다 올리면 재고가
제자리라 상한에 안 걸리는데 가공비는 매번 든다. 그래서 **흐름 상한**(rate limit)이
따로 있고, 그것은 `okf_ingest_jobs` 가 아니라 append-only 카운터
(`okf_upload_events`)를 센다 — 파기가 잡 행을 **지우기 때문**이다. 막으려던 남용이
카운터에서 사라지면 세는 의미가 없다.

세 축이 각자 다른 것을 막는다:

- **보유량**(`check_within_quota`) — 한 매장이 독차지하는 것
- **흐름**(`check_within_rate_limit`) — 한 매장이 몰아붓는 것(churn 포함)
- **지출 상한**(`OKF_INGEST_CEILING_KRW`) — 회사 전체가 새는 것

외부 의존 0(stdlib). 숫자는 호출자가 넘긴다 — 도메인은 env 를 읽지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.errors import InvalidValue, RateLimited

# 기본 상한. 자영업 매장의 매뉴얼·계약서·메뉴판 규모를 넉넉히 덮으면서, 한 매장이 회사
# 비용을 태울 수 없는 선. 운영값은 env 로 조정한다(`composition`).
DEFAULT_MAX_DOCUMENTS = 200
DEFAULT_MAX_TOTAL_BYTES = 500 * 1024 * 1024

# 흐름 상한(계획서 §3 step1 — per-tenant rate limit). 사람이 문서를 골라 올리는 속도를
# 훨씬 넘는 선이라 정상 사용은 닿지 않는다. 스크립트로 들이붓는 것만 걸린다.
DEFAULT_MAX_UPLOADS_PER_HOUR = 60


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


def check_within_rate_limit(
    recent_uploads: int,
    *,
    max_per_window: int = DEFAULT_MAX_UPLOADS_PER_HOUR,
) -> None:
    """최근 창 안의 업로드 수로 **흐름**을 막는다. 넘으면 `InvalidValue`.

    🔒 보유량 상한과 **다른 질문**이다. 보유량은 *"지금 얼마나 들고 있나"*, 이것은
    *"얼마나 빨리 밀어넣고 있나"* 다. 지웠다 올리기를 반복하면 앞엣것은 통과하고
    이것만 걸린다 — 그 경우가 정확히 이 함수가 있는 이유다.

    🔒 `check_within_quota` 와 같은 경계 규칙: **더한 뒤**로 판정한다.
    """
    if recent_uploads + 1 > max_per_window:
        # 🔒 `InvalidValue` 가 아니다 — 이것은 **기다리면 풀린다.** 셋(입력 오류·보유량
        #    초과·속도 초과)을 한 코드로 묶으면 화면이 "잠시 후 다시" 를 언제 말할지 모른다.
        raise RateLimited(
            f"업로드 속도 상한을 넘었다: 최근 1시간 {recent_uploads}건 "
            f"(상한 {max_per_window}건). 잠시 후 다시 시도하라."
        )
