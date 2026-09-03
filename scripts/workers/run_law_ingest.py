"""법령 코퍼스 인입 배치 진입점 — 법제처 → OKF `law_common` (PLAN_32 A10).

    uv run python scripts/workers/run_law_ingest.py

## 왜 이 파일이 생겼나 (실측 2026-08-18)

`run_grants_ingest.py`가 자기 docstring에 이렇게 적어 뒀다: *"⚠️ 자매 진입점 `ingest_law`
(법령 인입)는 아직 없다. OKF 어댑터 조립이 더 필요하고 PLAN_32 A10이 소유한다."*
그 "어댑터 조립이 더 필요하다"가 이것이다.

`AUDIT_remaining_plan_20260817.md` §10 은 적재 경로가 죽은 이유를 *"PLAN_39가 임베딩에
ModelGateway 예산 회계를 강제하며 `run_context`를 요구하게 됐는데 배치 호출부가 갱신되지
않았다"*로 적었다. 맞지만 **절반**이었다 — 없는 run context를 만들어 넣어도 전역 적재는
`AgeOKFAdapter._embed_vec`의 테넌트 대조에서 죽었다(전역 코퍼스는 `tenant=''`인데
`embedding_tenant_id`는 truthy여야 했다). 두 곳을 함께 열었다.

## 무엇이 필요한가

| env | 왜 |
|---|---|
| `LAW_OC` | 법제처 Open API 식별자. 없으면 fetch 자체가 불가 |
| `KP_DATABASE_URL` | kp-db **service-role writer**. 전역 행이라 app 롤은 RLS가 막는다 |
| `OPENAI_API_KEY` | 임베딩(1536차원 `text-embedding-3-small`로 스키마가 고정) |
| `OKF_INGEST_TENANT_ID` | 임베딩 **비용·감사를 귀속시킬** 테넌트. 데이터 소유자가 아니다 |
| `DATABASE_URL` | 그 테넌트의 정책·예산 원장이 있는 state DB |

## 종료 코드

| 코드 | 의미 |
|---|---|
| 0 | 적재 성공 |
| 1 | 적재 실패 — 예외이거나 **전 법령이 0조문** |
| 2 | 인입 어댑터 미조립(위 env 중 무엇이 빠졌다) — 실행하지 않았다 |

> 🔒 **"0조문"을 성공으로 세지 않는다.** 기업마당 인입은 공고가 없는 날이 있어 0건이
> 정상이지만, 법령은 **정적**이다. 전 법령 0조문은 "오늘은 법이 없었다"가 아니라 경로가
> 부러진 것이다. 여기서 0을 삼키면 이 배치는 자기 실패를 스스로 숨기는 잡이 된다.

> ⚠️ 부분 실패는 `ingest_corpus`가 법령별로 격리한다(실패한 법령만 0). 그 목록을 stdout에
> 그대로 싣는다 — 요약만 찍으면 14개 중 13개가 조용히 빠져도 초록으로 보인다.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.composition import (  # noqa: E402
    build_law_egress_policy,
    build_okf_ingest_adapter,
    ingest_corpus,
)
from src.infrastructure.okf.law_corpus import LAW_CORPUS, laws_for_tiers  # noqa: E402
from src.infrastructure.persistence.tenant_scope import NoTenantScope  # noqa: E402

_NOT_CONFIGURED = (
    "법령 인입 어댑터를 조립하지 못했습니다. 다음을 확인하십시오: "
    "LAW_OC · KP_DATABASE_URL · OPENAI_API_KEY · OKF_INGEST_TENANT_ID · DATABASE_URL. "
    "OKF_INGEST_TENANT_ID 는 임베딩 비용을 귀속시킬 플랫폼 테넌트이며 기본값이 없습니다."
)


def _selected_laws() -> tuple:
    """`LAW_INGEST_TIERS='1,2'`로 부분 적재. 미설정이면 manifest 전체(전14법령)."""
    raw = (os.environ.get("LAW_INGEST_TIERS") or "").strip()
    if not raw:
        return LAW_CORPUS
    tiers = tuple(part.strip() for part in raw.split(",") if part.strip())
    return laws_for_tiers(*tiers) if tiers else LAW_CORPUS


def _max_articles() -> int | None:
    """스모크용 상한. 미설정이면 **전 조문** — 운영 적재의 기본은 자르지 않는 것이다."""
    raw = (os.environ.get("LAW_INGEST_MAX_ARTICLES") or "").strip()
    return int(raw) if raw else None


def main(argv: Sequence[str] | None = None) -> int:
    del argv  # 인자를 받지 않는다 — 코퍼스 목록은 manifest가 소유한다.

    adapter = build_okf_ingest_adapter()
    if adapter is None:
        print(_NOT_CONFIGURED, file=sys.stderr)
        return 2

    laws = _selected_laws()
    # 🔴 **가져온 수와 저장된 수는 다르다** (실측 2026-08-19).
    #    전14법령 첫 적재가 2,014조문을 보고했는데 kp-db 에는 1,988행만 남았다(-26).
    #    저장이 `ON CONFLICT (cid) DO UPDATE` 라 같은 `concept_id` 는 **덮어쓴다** —
    #    실패가 아니라 침묵이고, 반환값만 보면 성공으로 보인다. 이 목록이 그것을 드러낸다.
    collisions: list[tuple[str, str, str, str]] = []
    try:
        counts = ingest_corpus(
            collisions=collisions,
            okf_adapter=adapter,
            # 🔒 전역 코퍼스다 — 테넌트 술어 없이 `law_common` 에 적재하고 모든 테넌트가 읽는다.
            scope=NoTenantScope(),
            laws=laws,
            policy=build_law_egress_policy(),
            max_articles=_max_articles(),
        )
    except Exception as exc:  # noqa: BLE001 - Job 경계에서 종류만 남긴다
        # 🔒 원본 메시지를 싣지 않는다 — 상류 예외에 크레덴셜 조각이 섞일 수 있다.
        print(f"법령 코퍼스 적재 실패 ({type(exc).__name__})", file=sys.stderr)
        return 1

    total = sum(counts.values())
    for name, count in counts.items():
        print(f"[law-ingest] {name}: {count}조문" + ("  ← 실패" if count == 0 else ""))
    print(f"[law-ingest] 법령 {len(counts)}건 · 총 {total}조문")

    if total == 0:
        print("법령 코퍼스 적재 0조문 — 경로가 부러졌습니다(법령은 정적입니다).", file=sys.stderr)
        return 1

    if collisions:
        # 🔒 **요약만 찍지 않는다.** 어느 조문이 어느 조문을 덮었는지 전부 싣는다 —
        #    개수만 보면 "26개" 가 무엇이었는지 영영 알 수 없다.
        print(
            f"[law-ingest] cid 충돌 {len(collisions)}건 — 그만큼의 조문이 덮어써졌습니다:",
            file=sys.stderr,
        )
        for law, cid, kept, lost in collisions:
            print(f"  {law}: {kept!r} ← {lost!r}  (cid={cid})", file=sys.stderr)
        print(
            f"[law-ingest] 가져온 {total}조문 중 {len(collisions)}건이 저장에서 사라졌습니다 "
            f"(실제 저장 ≈ {total - len(collisions)}).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - 진입점
    raise SystemExit(main(sys.argv[1:]))
