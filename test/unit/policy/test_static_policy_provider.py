"""StaticPolicyProvider — PolicyProviderPort Phase 1 구현 (PLAN_38 F-D-2 US-17).

tenant별 PolicySnapshot(budget_caps·provider_allowlist 포함)을 정적으로 구성. DB 불요.
"""

from src.domain.interfaces import ports
from src.infrastructure.policy.static_policy_provider import (
    _DEFAULT_MODEL,
    _DEFAULT_REVIEW_MODEL,
    StaticPolicyProvider,
)
from test.builders import make_identity


def test_is_policy_provider_port():
    assert isinstance(StaticPolicyProvider(), ports.PolicyProviderPort)


def test_snapshot_for_carries_tenant_and_allowlist():
    tenant_id = "22222222-2222-2222-2222-222222222222"
    snap = StaticPolicyProvider().snapshot_for(make_identity(tenant_id=tenant_id, model_name=None))
    assert snap.tenant_id == tenant_id
    assert snap.provider_allowlist == ("deepseek",)
    # 판정 모델 + 근거 대조 모델. review 슬롯이 `allowed_models`에 없으면 게이트웨이가
    # review 호출을 차단한다 — 정책이 허용한 모델만 돈다는 규칙은 라우트와 무관하다.
    assert snap.allowed_models == (_DEFAULT_MODEL, _DEFAULT_REVIEW_MODEL)


def test_budget_caps_have_token_and_turn_limits():
    snap = StaticPolicyProvider().snapshot_for(make_identity())
    assert snap.budget_caps["max_turns"] > 0
    assert snap.budget_caps["max_input_tokens"] > 0
    assert snap.budget_caps["max_cost_krw"] > 0
    assert snap.budget_caps["max_no_progress_turns"] > 0
    assert snap.budget_caps["max_repeated_tool_calls"] > 0
    assert snap.approval_thresholds["hitl_approval_timeout_ms"] == "259200000"


def test_hitl_timeout_override_is_frozen_in_snapshot_hash():
    identity = make_identity()
    default = StaticPolicyProvider().snapshot_for(identity)
    overridden = StaticPolicyProvider(hitl_approval_timeout_ms=86_400_000).snapshot_for(identity)

    assert overridden.approval_thresholds["hitl_approval_timeout_ms"] == "86400000"
    assert overridden.snapshot_hash != default.snapshot_hash


def test_embedding_route_is_frozen_separately_from_text_model():
    snap = StaticPolicyProvider(
        provider_allowlist=("deepseek", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    ).snapshot_for(make_identity(model_name=_DEFAULT_MODEL))

    assert snap.allowed_models == (_DEFAULT_MODEL, _DEFAULT_REVIEW_MODEL)
    assert snap.embedding_provider == "openai"
    assert snap.embedding_model == "text-embedding-3-small"


def test_conservative_delegation_authority_is_frozen_and_epoch_changes_hash():
    identity = make_identity()
    initial = StaticPolicyProvider(revocation_epoch=4).snapshot_for(identity)
    revoked = StaticPolicyProvider(revocation_epoch=5).snapshot_for(identity)

    assert initial.delegation_policy_ref == "delegation-policy:server-conservative-default"
    assert initial.delegation_policy_version == 1
    assert len(initial.delegation_policy_hash) == 64
    assert initial.compiled_authorization_digest.startswith("sha256:")
    assert initial.revocation_epoch == 4
    assert revoked.snapshot_hash != initial.snapshot_hash


def test_the_review_slot_is_frozen_separately_and_differs_from_the_analyst():
    """근거 대조 슬롯 — 판정 모델과 **다른 모델**로 고정된다 (PLAN_46 Phase 3).

    같은 모델이 자기 판정을 검토하면 통과율만 오른다(도너 설계서 7.1).
    """
    snap = StaticPolicyProvider().snapshot_for(make_identity(model_name=_DEFAULT_MODEL))

    assert snap.review_provider == "deepseek"
    # 🔒 리터럴을 복제하지 않는다 — 값의 정당성(별칭 금지·allowlist 포함·요율 존재)은
    #    `test/unit/model/test_review_model_is_really_a_different_model.py` 가 지킨다.
    assert snap.review_model == _DEFAULT_REVIEW_MODEL
    assert snap.review_model != _DEFAULT_MODEL  # 위에서 넘긴 판정 신원의 모델
    assert snap.review_model in snap.allowed_models


def test_configuring_the_reviewer_as_the_analyst_is_refused():
    """🔒 조립 시점에 거부한다 — 런타임 게이트웨이 차단보다 앞선 방어선."""
    import pytest

    with pytest.raises(ValueError, match="review model"):
        StaticPolicyProvider(review_model=_DEFAULT_MODEL)


def test_grounding_can_be_disabled_explicitly_and_then_the_slot_is_empty():
    """review 슬롯을 비우면 정책이 그 사실을 말한다 — 게이트웨이가 review 호출을 막는다."""
    snap = StaticPolicyProvider(review_model=None).snapshot_for(
        make_identity(model_name=_DEFAULT_MODEL)
    )

    assert snap.review_model is None
    assert snap.review_provider is None
    assert snap.allowed_models == (_DEFAULT_MODEL,)
