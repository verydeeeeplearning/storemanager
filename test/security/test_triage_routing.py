"""PLAN_33 P3 (RED) — 트리아지 인박스 *런타임* 강제. awaiting_impl.

라우팅 규칙은 `automation.decide_triage_route`(GREEN)가 결정한다. 이 파일은 `AutomationInbox`
런타임(자동 발동 결과의 인박스 적재·자동제출금지·테넌트 격리)을 추적하는 RED 스텁이다.
구현=infrastructure/PLAN_07(AutomationInbox). 자동제출금지(T3)는 기존 test/security 계열과 정합.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_33 P3 / PLAN_07 AutomationInbox 런타임"),
]


def test_high_risk_automation_result_never_auto_commits():
    # R3/R4 자동 발동 결과는 AutomationInbox에 await_approval로 적재되고, commit은 사람만(T3).
    raise NotImplementedError("PLAN_07 AutomationInbox 자동제출금지 런타임 미구현")


def test_inbox_is_tenant_isolated():
    # AutomationInbox.list_pending(scope)는 해당 테넌트 항목만 반환(cross-tenant 0).
    raise NotImplementedError("PLAN_07 AutomationInbox 테넌트 격리 런타임 미구현")
