from dataclasses import asdict

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.api.automation import _policy_from_json as automation_policy
from src.infrastructure.api.eval_promotion import _policy_from_json as eval_policy
from test.builders import make_policy_snapshot_ref


@pytest.mark.parametrize("decode", (automation_policy, eval_policy))
def test_policy_carriers_require_the_complete_delegation_freeze(decode):
    frozen = asdict(make_policy_snapshot_ref())

    assert decode(frozen) == make_policy_snapshot_ref()
    with pytest.raises(InvalidValue, match="incomplete"):
        decode(
            {
                key: value
                for key, value in frozen.items()
                if key != "delegation_policy_ref"
            }
        )
    with pytest.raises(InvalidValue, match="delegation"):
        decode({**frozen, "compiled_authorization_digest": "legacy-default"})
