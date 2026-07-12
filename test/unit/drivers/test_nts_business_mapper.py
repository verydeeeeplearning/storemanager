"""국세청 사업자등록 매퍼 계약 — odcloud JSON → BusinessRegistrationCheck (§9-11).

validate(data[].valid '01'/'02')·status(b_stt_cd 01계속/02휴업/03폐업) 정규화. 10자리·하이픈
제거, valid/mismatch/폐업 3케이스.
"""

from src.infrastructure.drivers.nts_business import (
    map_status_response,
    map_validate_response,
)

_TENANT = "11111111-1111-1111-1111-111111111111"


def test_validate_match_active():
    item = {
        "b_no": "123-45-67890",
        "valid": "01",
        "status": {"b_no": "1234567890", "b_stt": "계속사업자", "b_stt_cd": "01"},
    }
    check = map_validate_response(item, tenant_id=_TENANT)
    assert check.b_no == "1234567890"  # 하이픈 제거·10자리
    assert check.valid is True
    assert check.business_status == "active"
    assert check.representative_match is True
    assert check.start_date_match is True
    assert check.tenant_id == _TENANT


def test_validate_mismatch():
    item = {"b_no": "1234567890", "valid": "02", "status": {"b_stt_cd": "01"}}
    check = map_validate_response(item, tenant_id=_TENANT)
    assert check.valid is False  # 진위 불일치
    assert check.representative_match is False
    assert check.start_date_match is False


def test_validate_closed_business():
    item = {"b_no": "1234567890", "valid": "02", "status": {"b_stt_cd": "03"}}
    check = map_validate_response(item, tenant_id=_TENANT)
    assert check.business_status == "closed"  # 폐업


def test_status_codes_map_to_states():
    assert map_status_response({"b_no": "1", "b_stt_cd": "01"}).business_status == "active"
    assert map_status_response({"b_no": "1", "b_stt_cd": "02"}).business_status == "suspended"
    assert map_status_response({"b_no": "1", "b_stt_cd": "03"}).business_status == "closed"
    # status 조회는 진위 미확인 → valid None.
    assert map_status_response({"b_no": "1", "b_stt_cd": "01"}).valid is None


def test_status_unknown_when_unregistered():
    item = {"b_no": "9999999999", "b_stt_cd": "", "b_stt": "국세청에 등록되지 않은 사업자등록번호"}
    check = map_status_response(item)
    assert check.business_status == "unknown"  # 판정불가(자동통과 금지 대상)
    assert check.valid is None
