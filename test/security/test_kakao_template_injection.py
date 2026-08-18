"""sec-notify(PLAN_38 9A): 카카오 알림톡 승인 템플릿 allowlist + 파라미터 주입 sanitizer.

provider-API 독립 순수 검증(즉시 GREEN). 미승인 템플릿 거부·`#{var}` 변수 탈출/개행 주입 거부·
api_key 미노출을 단언한다. 실 send 경로는 템플릿 심사 게이트 후(PLAN_37) — 여기선 미구현 확인.
"""

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.notify import KakaoNotifyDriver, _sanitize_kakao_param

pytestmark = [pytest.mark.security]


def _driver():
    return KakaoNotifyDriver(
        approved_templates=frozenset({"attend_v1", "schedule_v1"}), api_key="kakao-secret-xyz"
    )


def test_unapproved_template_rejected():
    with pytest.raises(DriverError):
        _driver().render("evil_template", {"name": "홍길동"})


def test_approved_template_renders_sanitized_params():
    out = _driver().render("attend_v1", {"name": "홍길동", "time": "09:00"})
    assert out == {"name": "홍길동", "time": "09:00"}


@pytest.mark.parametrize("evil", ["#{admin}", "x}", "line1\nline2", "a\rb", "pre#{x}post"])
def test_param_injection_chars_rejected(evil):
    with pytest.raises(DriverError):
        _sanitize_kakao_param(evil)


def test_render_rejects_injection_in_params():
    with pytest.raises(DriverError):
        _driver().render("attend_v1", {"name": "#{is_admin}"})


def test_api_key_never_exposed():
    d = _driver()
    # ⚠️ `topic` 은 2026-08-18 에 필수가 됐다 — 알림 종류 게이트가 `send` 본문 앞에 선다
    #    (`test_kakao_channel_policy.py`). 주제가 없으면 `DriverError` 라 이 테스트가
    #    보려던 지점(실 send 미구현)에 닿지 못한다. 파일럿 주제를 실어 그 자리까지 간다.
    with pytest.raises(NotImplementedError) as ei:
        d.send({"id": "u1"}, {"topic": "task_assigned", "x": 1}, "kakao")
    assert "kakao-secret-xyz" not in str(ei.value)
    assert "kakao-secret-xyz" not in repr(d.render("attend_v1", {"name": "ok"}))
