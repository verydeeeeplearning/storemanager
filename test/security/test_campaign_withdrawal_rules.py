"""P71-F038: 철회·수신거부 규칙이 대상 계산 경로에 연결돼 있는지 정적으로 고정한다.

동작의 증거는 `test/integration/test_campaign_withdrawal_pg.py` 가 실제 PG 상태로 낸다.
여기서는 **발송 경로가 생기기 전에** 지켜야 할 규칙, 즉 발송 쪽 메서드가 생기면 같은
재검사를 지나야 한다는 약속만 센서로 둔다.
"""

import ast
import inspect
import re

import pytest
from src.infrastructure.api import growth
from src.infrastructure.api.growth import PostgresGrowthService

pytestmark = [pytest.mark.security]

#: 캠페인을 실제로 내보낼 메서드가 가질 만한 이름(동사로 시작하는 경우)이다.
#: 지금은 하나도 없어야 하고, 생기면 발송 직전에 `withdrawn_profile_ids` 로
#: 얼린 대상을 다시 확인해야 한다.
_SEND_SIDE = re.compile(r"^_?(dispatch|send|deliver|publish)(_|$)")


def test_plan_creation_rechecks_the_opt_out_rate_and_the_frozen_audience() -> None:
    plan = inspect.getsource(PostgresGrowthService.create_campaign_plan)

    assert "opt_out_rate_blocks_campaign" in plan
    assert "_require_frozen_audience_still_contactable" in plan
    frozen = inspect.getsource(PostgresGrowthService._require_frozen_audience_still_contactable)
    assert "withdrawn_profile_ids" in frozen


def test_profile_save_resolves_opt_out_through_the_domain_rule() -> None:
    save = inspect.getsource(PostgresGrowthService.save_customer)
    resolve = inspect.getsource(PostgresGrowthService._resolve_profile_opt_out)

    assert "_resolve_profile_opt_out" in save
    assert "resolve_opt_out(" in resolve
    # 저장되는 값은 요청 값이 아니라 도메인 규칙이 정한 값이다.
    assert "effective_opted_out" in save
    assert "opted_out_at=EXCLUDED.opted_out_at" in save


def test_a_send_side_method_must_recheck_withdrawals_before_it_sends() -> None:
    tree = ast.parse(inspect.getsource(growth))
    send_side = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and _SEND_SIDE.search(node.name)
    ]
    for function in send_side:
        called = {
            node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            for node in ast.walk(function)
            if isinstance(node, ast.Call)
        }
        assert "withdrawn_profile_ids" in called, (
            f"{function.name} sends a campaign without rechecking withdrawals"
        )
