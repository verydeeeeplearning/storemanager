"""전역 법령 코퍼스 적재 이음매 — 예산 계정과 데이터 소유는 **다른 축**이다.

## 🔴 왜 이 파일이 생겼나 (2026-08-18 실측)

`AUDIT_remaining_plan_20260817.md` §10 은 법령 적재가 죽은 이유를 *"PLAN_39 가 임베딩에
ModelGateway 예산 회계를 강제하며 `run_context` 를 요구하게 됐는데 배치 호출부가 갱신되지
않았다"* 로 적는다. 그것은 맞지만 **절반**이다.

없는 `run_context` 를 만들어 넣어도 전역 적재는 여전히 실패한다. 두 조건이 서로 모순이다:

| 어디 | 무엇을 요구하나 |
|---|---|
| `_build_okf_adapter` | `run_context.identity.tenant_id` 가 **truthy** 여야 게이트웨이 |
| | 임베더를 만들고, 그 값이 `embedding_tenant_id` 로 그대로 간다 |
| `AgeOKFAdapter._embed_vec` | `tenant != self._embedding_tenant_id` 면 `ValueError` |
| `AgeOKFAdapter.upsert` | 전역 코퍼스는 `scope.tenant_id=''` → `tenant=''` |

즉 `'' != <truthy>` 라서 **전역 법령은 첫 조문에서 죽는다.** 두 검사 다 각각은 옳고,
합쳐 놓으면 전역 적재라는 경로 하나만 통과 불가가 된다.

🔒 **`embedding_tenant_id` 를 없애는 것이 답이 아니다.** 그 검사가 막는 것은 진짜다 —
테넌트 A 의 privacy 판정·예산·감사 신원으로 고정된 임베더가 테넌트 **B** 의 텍스트를
provider 로 보내는 것. 없애면 그 보호가 사라진다.

**갈라야 하는 것은 두 축이다.** *누가 비용을 내는가*(= 인입 잡의 테넌트)와 *그 데이터가
누구 것인가*(= 쓰기 scope)는 원래 다른 질문인데, 한 필드가 둘 다 답하고 있었다.
전역 코퍼스(`tenant=''`)는 **아무의 것도 아닌** 공개 법령이므로 A 의 신원으로 임베딩해도
다른 테넌트의 데이터가 새지 않는다. 그래서 **전역만** 예외로 연다.

⚠️ 그 예외는 **쓰기(writer) 어댑터에서만** 열린다. 검색 어댑터에서 `tenant=''` 는
"테넌트를 모르는 호출자" 라는 전혀 다른 뜻이라, 거기까지 열면 신원 없는 검색이 남의
게이트웨이 임베더를 타게 된다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.composition import _build_okf_adapter

from test.builders import make_run_context
from test.fakes import FakeTenantScope

_TENANT = "11111111-1111-1111-1111-111111111111"


class _ReachedWriter(Exception):
    """임베딩을 통과해 DB 쓰기까지 갔다는 신호 — 이 지점 도달이 곧 성공이다."""


def _probe_factory():
    def _factory():
        raise _ReachedWriter("embed 단계를 통과했다")

    return _factory


def _adapter(*, tenant_id: str):
    """production 조립 함수를 그대로 쓴다 — 손으로 `AgeOKFAdapter` 를 짜면
    `embedding_tenant_id=` 를 넘기는 **그 줄**을 검증하지 못한다."""
    return _build_okf_adapter(
        conn_factory=_probe_factory(),
        writer_conn_factory=_probe_factory(),
        embedder=lambda _text: [0.0] * 1536,
        run_context=make_run_context(tenant_id=tenant_id),
    )


def _law_concept() -> dict:
    return {
        "concept_id": "law:근로기준법:50",
        "title": "근로기준법 제50조(근로시간)",
        "body": "1주 간의 근로시간은 휴게시간을 제외하고 40시간을 초과할 수 없다.",
        "source_type": "law_ref",
    }


def test_the_global_law_corpus_can_be_ingested_under_a_paying_tenant() -> None:
    """🚨 정본 RED — 전역 법령 적재가 임베딩 단계에서 죽지 않아야 한다.

    비용은 인입 잡의 테넌트가 내고, 행은 전역(`tenant=''`)으로 남는다. 그 둘이 다르다는
    이유로 막히면 **법령 코퍼스를 적재할 방법이 아예 없다** — 실제로 없었다.
    """
    adapter = _adapter(tenant_id=_TENANT)
    assert adapter is not None

    with pytest.raises(_ReachedWriter):
        adapter.upsert(_law_concept(), FakeTenantScope(""), workspace="law_common")


def test_a_tenants_own_corpus_still_ingests() -> None:
    """양성 대조 — 원래 되던 것이 계속 돼야 한다(위 테스트가 공허하지 않다는 증거)."""
    adapter = _adapter(tenant_id=_TENANT)
    assert adapter is not None

    with pytest.raises(_ReachedWriter):
        adapter.upsert(_law_concept(), FakeTenantScope(_TENANT))


def test_one_tenants_embedder_still_refuses_another_tenants_text() -> None:
    """🔒 **보호는 살아 있어야 한다.** 전역을 열었다고 테넌트 간까지 열리면 안 된다.

    이것이 `embedding_tenant_id` 의 존재 이유다 — A 의 예산·privacy 판정으로 고정된
    임베더가 B 의 본문을 provider 에 보내는 것을 막는다.
    """
    other = "22222222-2222-2222-2222-222222222222"
    adapter = _adapter(tenant_id=_TENANT)
    assert adapter is not None

    with pytest.raises(ValueError, match="tenant mismatch"):
        adapter.upsert(_law_concept(), FakeTenantScope(other))
