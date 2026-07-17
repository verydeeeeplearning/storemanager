"""법제처 조문 어댑터 — lawService.do → LawText → OKF RuleReference (PLAN_02 Phase 4).

법제처 결과는 **근거(RuleReference)**로만 적재한다 — 계산 경로 아님(룰엔진은 PLAN_05 소관,
SPEC §6.3·리서치 §10.3). 따라서 LawRefDriver는 ModelGateway/계산에 의존하지 않고, fetch한
조문을 OKF concept(type=RuleReference)로 writer에 넘긴다. OC는 credential_ref로만 전달.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.driver_data import LawText
from src.infrastructure.drivers.base import BaseDriver, DriverRequest

_HOST = "www.law.go.kr"
_PATH = "/DRF/lawService.do"

# LawText를 OKF concept(RuleReference)로 적재하는 seam. concept dict → concept_id 반환.
OKFWriter = Callable[[Mapping[str, Any]], str]


def _normalize_law(body: Mapping[str, Any]) -> LawText:
    """lawService.do JSON 조문 → LawText. 한글/영문 키 모두 유연 처리."""
    law_id = str(body.get("법령ID") or body.get("lawId") or "")
    return LawText(
        law_id=law_id,
        article_no=str(body.get("조문번호") or body.get("articleNo") or ""),
        title=str(body.get("조문제목") or body.get("법령명_한글") or body.get("title") or ""),
        body=str(body.get("조문내용") or body.get("body") or ""),
        source_url=f"https://www.law.go.kr/DRF/lawService.do?ID={law_id}",
        promulgation_date=body.get("공포일자") or body.get("promulgationDate"),
    )


def _to_rule_reference(law: LawText) -> dict[str, Any]:
    """LawText → OKF concept(type=RuleReference). 근거 전용(계산 미사용)."""
    return {
        "type": "RuleReference",
        "title": f"{law.title} {law.article_no}".strip(),
        "body": law.body,
        "source_url": law.source_url,
        "law_id": law.law_id,
        "article_no": law.article_no,
        "promulgation_date": law.promulgation_date,
    }


@dataclass
class LawRefDriver:
    """법제처 조문 fetch + OKF RuleReference 적재. 계산/모델 의존 없음."""

    base: BaseDriver
    okf_writer: OKFWriter

    def fetch_and_store(
        self,
        *,
        oc_ref: str,
        law_id: str,
        jo: str | None = None,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> tuple[LawText, str]:
        params: dict[str, str] = {
            "target": "law" if jo is None else "lawjosub",
            "type": "JSON",
            "ID": law_id,
        }
        if jo is not None:
            params["JO"] = jo
        request = DriverRequest(
            target_host=_HOST,
            path=_PATH,
            params=params,
            arguments={"oc": oc_ref},  # OC는 credential_ref만(raw secret 거부)
        )
        result = self.base.call(
            request,
            cache_key=f"law:{law_id}:{jo}",
            idempotency_key=f"law:{law_id}:{jo}",
            normalizer=_normalize_law,
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        law: LawText = result.normalized
        concept_id = self.okf_writer(_to_rule_reference(law))
        return law, concept_id
