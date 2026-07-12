"""국세청 사업자등록 진위/상태 어댑터 — odcloud.kr(15081808) → BusinessRegistrationCheck (§9-11).

data.go.kr 국세청 API(host=api.odcloud.kr, POST+JSON). validate=진위확인(대표자·개업일·상호
일치), status=상태조회(계속/휴업/폐업). BizinfoDriver/LawDriver 형제(BaseDriver 조립 — 회복탄력성·
관측·egress·credential_ref 상속). serviceKey는 credential_ref(`cred://…`)로만(raw 거부).

⚠️ 진위(validate) 응답은 PII(대표자명·개업일)라 캐시에 남기지 않는다(no_cache). 실 응답 계약은
serviceKey 발급·라이브 확정 후 검증(human gate) — 확정 전 fake 위장 금지.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.errors import DriverError
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.driver_data import BusinessRegistrationCheck
from src.infrastructure.drivers.base import BaseDriver, DriverRequest

NTS_HOST = "api.odcloud.kr"
_VALIDATE_PATH = "/api/nts-businessman/v1/validate"
_STATUS_PATH = "/api/nts-businessman/v1/status"
NTS_VALIDATE_URL = f"https://{NTS_HOST}{_VALIDATE_PATH}"
NTS_STATUS_URL = f"https://{NTS_HOST}{_STATUS_PATH}"
_DEFAULT_DAILY_QUOTA = 100  # 일 조회 상한(운영계정 보호)

# b_stt_cd(사업 상태 코드) → 정규화 상태.
_STATUS_CODE_MAP: dict[str, str] = {
    "01": "active",  # 계속사업자
    "02": "suspended",  # 휴업자
    "03": "closed",  # 폐업자
}


def _normalize_bno(b_no: str) -> str:
    """사업자번호 정규화 — 하이픈·공백 제거, 숫자만(10자리 기대)."""
    return "".join(ch for ch in str(b_no) if ch.isdigit())


def _status_from_code(item: Mapping[str, Any]) -> str:
    """b_stt_cd(우선) 또는 b_stt 텍스트로 상태 코드를 정규화한다."""
    code = str(item.get("b_stt_cd") or "").strip()
    if code in _STATUS_CODE_MAP:
        return _STATUS_CODE_MAP[code]
    text = str(item.get("b_stt") or "").strip()
    if "계속" in text:
        return "active"
    if "휴업" in text:
        return "suspended"
    if "폐업" in text:
        return "closed"
    return "unknown"


def map_status_response(
    item: Mapping[str, Any], *, source_url: str = NTS_STATUS_URL, tenant_id: str | None = None
) -> BusinessRegistrationCheck:
    """상태조회 data[] 1건 → BusinessRegistrationCheck. 진위 미확인(valid=None), 상태만."""
    return BusinessRegistrationCheck(
        b_no=_normalize_bno(item.get("b_no", "")),
        valid=None,  # status 조회는 진위 확인 아님
        business_status=_status_from_code(item),  # type: ignore[arg-type]
        source_url=source_url,
        tenant_id=tenant_id,
    )


def map_validate_response(
    item: Mapping[str, Any], *, source_url: str = NTS_VALIDATE_URL, tenant_id: str | None = None
) -> BusinessRegistrationCheck:
    """진위확인 data[] 1건 → BusinessRegistrationCheck. valid '01'→True/'02'→False, 상태 포함."""
    valid_code = str(item.get("valid") or "").strip()
    valid: bool | None
    if valid_code == "01":
        valid = True
    elif valid_code == "02":
        valid = False
    else:
        valid = None
    status_obj = item.get("status") if isinstance(item.get("status"), Mapping) else {}
    status_map: Mapping[str, Any] = status_obj if isinstance(status_obj, Mapping) else {}
    b_no = (
        item.get("b_no")
        or (
            item.get("request_param", {}).get("b_no")
            if isinstance(item.get("request_param"), Mapping)
            else ""
        )
        or status_map.get("b_no", "")
    )
    # 진위 일치면 제공 식별정보(대표자·개업일)가 모두 일치한 것 — 개별 match True로 정규화.
    match: bool | None = True if valid is True else (False if valid is False else None)
    return BusinessRegistrationCheck(
        b_no=_normalize_bno(str(b_no)),
        valid=valid,
        business_status=_status_from_code(status_map) if status_map else "unknown",  # type: ignore[arg-type]
        representative_match=match,
        start_date_match=match,
        source_url=source_url,
        tenant_id=tenant_id,
    )


def _first_data_item(body: Mapping[str, Any]) -> dict[str, Any]:
    """odcloud 봉투 {data:[{...}]}에서 첫 항목. 없으면 빈 dict(판정불가→상위서 BLOCK)."""
    data = body.get("data") if isinstance(body, Mapping) else None
    if isinstance(data, list) and data and isinstance(data[0], Mapping):
        return dict(data[0])
    return {}


@dataclass
class NtsBusinessDriver:
    """국세청 사업자등록 진위/상태 조회 — BaseDriver 조립. serviceKey는 credential_ref만.

    validate(진위)는 PII 응답이라 no_cache. 일 한도 초과 시 DriverError.
    """

    base: BaseDriver
    daily_quota: int = _DEFAULT_DAILY_QUOTA
    calls_today: int = 0

    def _guard_quota(self) -> None:
        if self.calls_today >= self.daily_quota:
            raise DriverError(f"국세청 사업자조회 일 한도 초과 (quota={self.daily_quota})")
        self.calls_today += 1

    def validate(
        self,
        *,
        b_no: str,
        start_dt: str,
        p_nm: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
        tenant_id: str | None = None,
    ) -> BusinessRegistrationCheck:
        """진위확인 — 대표자명(p_nm)·개업일(start_dt)·사업자번호 일치 여부(PII, no_cache)."""
        self._guard_quota()
        normalized = _normalize_bno(b_no)
        request = DriverRequest(
            target_host=NTS_HOST,
            path=_VALIDATE_PATH,
            params={},
            arguments={"serviceKey": credential_ref},  # credential_ref만(raw 거부)
            method="POST",
            body={"businesses": [{"b_no": normalized, "start_dt": start_dt, "p_nm": p_nm}]},
        )
        result = self.base.call(
            request,
            cache_key=f"nts:validate:{normalized}",
            idempotency_key=f"nts:validate:{normalized}",
            normalizer=lambda body: map_validate_response(
                _first_data_item(body), tenant_id=tenant_id
            ),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
            no_cache=True,  # 진위 응답은 PII — 캐시 잔존 금지
        )
        check: BusinessRegistrationCheck = result.normalized
        return check

    def status(
        self,
        *,
        b_no: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
        tenant_id: str | None = None,
    ) -> BusinessRegistrationCheck:
        """상태조회 — 계속/휴업/폐업(진위 미확인)."""
        self._guard_quota()
        normalized = _normalize_bno(b_no)
        request = DriverRequest(
            target_host=NTS_HOST,
            path=_STATUS_PATH,
            params={},
            arguments={"serviceKey": credential_ref},  # credential_ref만(raw 거부)
            method="POST",
            body={"b_no": [normalized]},
        )
        result = self.base.call(
            request,
            cache_key=f"nts:status:{normalized}",
            idempotency_key=f"nts:status:{normalized}",
            normalizer=lambda body: map_status_response(
                _first_data_item(body), tenant_id=tenant_id
            ),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        check: BusinessRegistrationCheck = result.normalized
        return check
