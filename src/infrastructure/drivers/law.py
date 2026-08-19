"""법제처 국가법령정보 어댑터 — lawService.do 응답 → LawText[] (PLAN_32B · 데이터소스 §10.3).

법령 조문 본문을 OKF `RuleReference` 근거로 적재하기 위한 fetch+정규화. **계산 미사용** —
법령은 인용·설명·"관련 조항" 링크 근거일 뿐(SPEC §6.3·§10.3). BizinfoDriver와 형제(BaseDriver로
조립: 회복탄력성·캐시·관측·egress·credential_ref 상속). OC키 raw 금지(`cred://`만, DCM-007).

law.go.kr lawService.do JSON 구조: {"법령": {"기본정보": {법령명_한글·법령ID·공포일자}, "조문":
{"조문단위": [{조문번호·조문제목·조문내용}, ...]}}}. 봉투/단건·리스트 변동은 방어적으로 흡수한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.driver_data import LawText
from src.infrastructure.drivers.base import BaseDriver, DriverRequest

_BASE = "https://www.law.go.kr"
LAW_HOST = "www.law.go.kr"
_SERVICE_PATH = "/DRF/lawService.do"
_SEARCH_PATH = "/DRF/lawSearch.do"
LAWSERVICE_API_URL = f"{_BASE}{_SERVICE_PATH}"


def _txt(value: Any) -> str:
    """법제처 응답 필드는 str|{"#text":..}|list 혼재 — 평탄한 문자열로 정규화."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        return _txt(value.get("#text") or value.get("content") or "")
    if isinstance(value, (list, tuple)):
        return " ".join(_txt(v) for v in value if v is not None).strip()
    return str(value).strip()


def _as_list(value: Any) -> list[Any]:
    """조문단위가 단건이면 dict, 다건이면 list — 항상 list로."""
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def map_law_article(
    article: Mapping[str, Any],
    *,
    law_id: str,
    source_url: str,
    promulgation_date: str | None,
) -> LawText | None:
    """조문단위 1건 → LawText. 조문(본칙)만 — 장/절 제목 줄(`조문여부="전문"`)은 건너뛴다.

    🔴 **이 docstring 은 2026-08-19 까지 거짓이었다.** 걸러낸다고 적어 두고 `조문여부` 를
    **한 번도 읽지 않았다.** 그래서 편/장/절 제목 줄이 조문인 것처럼 색인됐다 —
    에이전트가 *"제4장 급여"* 를 조문으로 인용할 수 있는 상태였다.

    실측(국민연금법 178행): `조문` 163 · `전문` 15. 그 15개가 헤더다. 그리고 헤더는
    **같은 조문키를 공유해서**(제4장 급여 · 제1절 통칙 둘 다 `0049000`) 저장에서 서로를
    덮어썼다 — 전14법령에서 26건. 🔒 **진짜 조문은 잃지 않았다**(별도 키 `0049001`).
    그래서 이것은 데이터 유실이 아니라 **코퍼스 오염**이었고, 고치는 방향은 cid 를
    바꾸는 것이 아니라 애초에 **넣지 않는 것**이다.

    ⚠️ 값이 **없으면 버리지 않는다.** 법제처 봉투는 형태가 흔들리므로, 모르는 모양을
    조용히 떨어뜨리면 조문이 사라진다. 아는 값(`전문`)만 명시적으로 제외한다.
    """
    kind = _txt(article.get("조문여부"))
    if kind and kind != "조문":
        return None
    body = _txt(article.get("조문내용"))
    article_no = _txt(article.get("조문번호"))
    if not article_no and not body:
        return None
    return LawText(
        law_id=law_id,
        article_no=article_no,
        title=_txt(article.get("조문제목")),
        body=body,
        source_url=source_url,
        promulgation_date=promulgation_date,
        article_key=_txt(article.get("조문키")),  # 유일 키(가지조문 충돌 방지)
    )


def _normalize_search(body: Mapping[str, Any]) -> list[dict[str, str]]:
    """lawSearch.do JSON → [{name, mst, law_id}]. 법령명으로 식별자(MST=법령일련번호) 회수."""
    sec = body.get("LawSearch") or body
    laws = sec.get("law") if isinstance(sec, Mapping) else None
    out: list[dict[str, str]] = []
    for law in _as_list(laws):
        if not isinstance(law, Mapping):
            continue
        out.append(
            {
                "name": _txt(law.get("법령명한글") or law.get("법령명_한글")),
                "mst": _txt(law.get("법령일련번호") or law.get("MST")),
                "law_id": _txt(law.get("법령ID")),
            }
        )
    return out


def _normalize_law(body: Mapping[str, Any]) -> list[LawText]:
    """lawService.do JSON → LawText[]. 법령 봉투에서 기본정보·조문단위를 추출한다."""
    law = body.get("법령") or body.get("LawService") or body
    if not isinstance(law, Mapping):
        return []
    raw_basic = law.get("기본정보")
    basic: Mapping[str, Any] = raw_basic if isinstance(raw_basic, Mapping) else {}
    law_id = _txt(basic.get("법령ID") or basic.get("법령명_한글") or law.get("법령ID"))
    promulgation = _txt(basic.get("공포일자")) or None
    source_url = f"{LAWSERVICE_API_URL}?OC=…&target=law&type=JSON&ID={law_id}"

    root = law.get("조문")
    units: Any = root.get("조문단위") if isinstance(root, Mapping) else root
    out: list[LawText] = []
    for unit in _as_list(units):
        if isinstance(unit, Mapping):
            mapped = map_law_article(
                unit, law_id=law_id, source_url=source_url, promulgation_date=promulgation
            )
            if mapped is not None:
                out.append(mapped)
    return out


@dataclass
class LawDriver:
    """법제처 법령 조문 수집 — BaseDriver로 조립. OC키는 credential_ref(`cred://…`)로만."""

    base: BaseDriver

    def _get(
        self,
        *,
        path: str,
        params: dict[str, str],
        credential_ref: str,
        cache_key: str,
        normalizer: Any,
        policy: PolicySnapshot | None,
        trace_id: str,
        span_id: str,
    ) -> Any:
        """공통 호출 — OC는 credential_ref(`cred://`)로만(raw 금지, DCM-007)."""
        request = DriverRequest(
            target_host=LAW_HOST,
            path=path,
            params=params,
            arguments={"oc": credential_ref},
        )
        result = self.base.call(
            request,
            cache_key=cache_key,
            idempotency_key=cache_key,
            normalizer=normalizer,
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        return result.normalized

    def search(
        self,
        *,
        law_name: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> list[dict[str, str]]:
        """법령명으로 식별자(MST 등) 조회 — lawSearch.do(target=law). fetch_law 선행 단계."""
        return list(
            self._get(
                path=_SEARCH_PATH,
                params={"target": "law", "type": "JSON", "query": law_name},
                credential_ref=credential_ref,
                cache_key=f"lawsearch:{law_name}",
                normalizer=_normalize_search,
                policy=policy,
                trace_id=trace_id,
                span_id=span_id,
            )
        )

    def fetch_law(
        self,
        *,
        credential_ref: str,
        law_id: str | None = None,
        mst: str | None = None,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> list[LawText]:
        """법령 ID 또는 MST로 조문 전문(target=law)을 받아 LawText[]로 정규화."""
        if not (law_id or mst):
            raise ValueError("law_id 또는 mst 중 하나는 필요(법령 식별자)")
        params: dict[str, str] = {"target": "law", "type": "JSON"}
        if law_id:
            params["ID"] = law_id
        if mst:
            params["MST"] = mst
        return list(
            self._get(
                path=_SERVICE_PATH,
                params=params,
                credential_ref=credential_ref,
                cache_key=f"law:{law_id or ''}:{mst or ''}",
                normalizer=_normalize_law,
                policy=policy,
                trace_id=trace_id,
                span_id=span_id,
            )
        )
