"""ModelGateway는 PrivacyDecision/데이터분류를 강제한다 (PLAN_27 Task 4).

provider 직접 호출 금지, 민감 데이터 redact. in-memory(DB 불요).
"""
import json
from dataclasses import replace

import pytest
from src.domain.interfaces.ports import (
    AgentContextProjection,
    ModelDecision,
    PrivacyDecision,
    TokenBudget,
)
from src.infrastructure.model.gateway import StaticModelGateway

from test.builders import make_identity, make_model_request, make_model_usage, make_policy

pytestmark = [pytest.mark.security]

_BUDGET = TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1000)


def _privacy(
    *, allowed_transfer: bool = True, data_class: str = "internal", row_id: str | None = None
) -> PrivacyDecision:
    return PrivacyDecision(
        decision_id="pd1", request_id="mr-1", purpose="manual_check", data_class=data_class,
        allowed_provider_transfer=allowed_transfer, redaction_profile="default",
        trace_policy="metrics_only", legal_basis="contract", consent_refs=(),
        policy_version="pv1",
        data_classification_row_id=row_id or {
            "public": "DCM-000", "internal": "DCM-001",
            "confidential": "DCM-002", "restricted": "DCM-003",
        }[data_class],
        data_classification_policy_ref="dc1",
    )


def _gateway():
    seen: list[dict] = []

    def provider(payload):
        seen.append(dict(payload))
        return "out:1", make_model_usage()

    return StaticModelGateway(
        provider=provider, provider_name="anthropic", model_name="claude"
    ), seen


@pytest.mark.readiness
def test_model_call_requires_privacy_policy_decision():
    gw, seen = _gateway()
    req = make_model_request(privacy_decision=None)
    res = gw.complete(req, make_policy(), _BUDGET)
    assert res.decision is ModelDecision.BLOCK
    assert seen == []  # provider 미호출


def test_confidential_raw_payload_cannot_be_sent_to_provider():
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential", raw_payload={"prompt": "SSN 880101-1234567"},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )
    res = gw.complete(req, make_policy(), _BUDGET)
    assert res.decision is ModelDecision.REDACT_AND_EXECUTE
    assert seen and "880101-1234567" not in str(seen[0])  # 원문 미전송
    assert seen[0]["prompt"] == "[REDACTED]"


@pytest.mark.parametrize(
    "content",
        (
            "직원 이름: 김\u200b민수, 야간 근무",
            '{"employee name": "John Smith", "shift": "night"}',
            '{"employee_id": 42, "shift": "night"}',
        [{"type": "text", "text": "staff_id=EMP-0042"}],
        {"note": "직원 번호는 A-104"},
        {"staff_name": "Jane Doe"},
        {"staffName": "Jane Doe"},
        {"name": "Jane Doe"},
    ),
)
def test_confidential_nested_message_identity_is_blocked_before_provider(
    content: object,
):
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential",
        raw_payload={"messages": [{"role": "user", "content": content}]},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "confidential message content contains unstructured PII"
    assert seen == []


@pytest.mark.parametrize(
    "content",
    (
        "Acme Corporation opens at 09:00",
        "Seoul National University grant notice",
        {"organization_name": "Acme Corporation", "district": "Mapo"},
    ),
)
def test_confidential_organization_names_are_not_identity_false_positives(
    content: object,
) -> None:
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential",
        raw_payload={"messages": [{"role": "user", "content": content}]},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert seen


def _candidate_projection(candidate: dict) -> AgentContextProjection:
    return AgentContextProjection(
        capability="mon03",
        summary_ref="summary:1",
        facts=(),
        citation_refs=(),
        candidate_tools=(candidate,),
        selected_refs=(),
        dropped_refs=(),
        blocked_count=0,
        estimated_input_tokens=64,
        estimator_version="test-v1",
    )


def test_verified_candidate_tool_does_not_exempt_nested_user_name() -> None:
    gw, seen = _gateway()
    candidate = {
        "name": "okf_search",
        "args_schema_ref": "schema:okf-search:v1",
        "arguments_schema": {"type": "object"},
    }
    model_input = {
        "candidate_tools": [candidate],
        "facts": [{"name": "Jane Doe"}],
    }
    req = make_model_request(
        data_class="confidential",
        raw_payload={
            "input": model_input,
            "messages": [
                {
                    "role": "user",
                    "content": json.dumps(
                        model_input, ensure_ascii=False, sort_keys=True
                    ),
                }
            ],
        },
        context_projection=_candidate_projection(candidate),
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(
        req, make_policy(allowed_tools={"okf_search": "R1"}), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_verified_candidate_tool_is_not_exempt_in_non_mirrored_message() -> None:
    gw, seen = _gateway()
    candidate = {
        "name": "okf_search",
        "args_schema_ref": "schema:okf-search:v1",
        "arguments_schema": {"type": "object"},
    }
    model_input = {"candidate_tools": [candidate], "facts": []}
    req = make_model_request(
        data_class="confidential",
        raw_payload={
            "input": model_input,
            "messages": [
                {
                    "role": "user",
                    "content": json.dumps(
                        model_input, ensure_ascii=False, sort_keys=True
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"candidate_tools": [candidate]},
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                },
            ],
        },
        context_projection=_candidate_projection(candidate),
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(
        req, make_policy(allowed_tools={"okf_search": "R1"}), _BUDGET
    )

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_declared_identity_category_blocks_unlabeled_free_text_before_provider():
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential",
        pii_categories=("personal_name",),
        raw_payload={"messages": [{"role": "user", "content": "김민수"}]},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_confidential_typed_non_sensitive_message_content_is_preserved():
    gw, seen = _gateway()
    content = [
        {
            "type": "text",
            "text": '{"district":"Mapo","store_type":"cafe"}',
        }
    ]
    req = make_model_request(
        data_class="confidential",
        raw_payload={"messages": [{"role": "user", "content": content}]},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert seen[0]["messages"][0]["content"] == content


def test_internal_allow_redacted_row_never_sends_raw_payload():
    gw, seen = _gateway()
    req = make_model_request(
        raw_payload={"prompt": "owner phone 010-1234"},
        privacy_decision=_privacy(allowed_transfer=True, data_class="internal"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert seen and "010-1234" not in str(seen[0])


def test_internal_unstructured_identity_label_is_blocked_before_provider() -> None:
    gw, seen = _gateway()
    req = make_model_request(
        raw_payload={"prompt": "staff_id=1042"},
        privacy_decision=_privacy(allowed_transfer=True, data_class="internal"),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "model input contains unstructured sensitive identity data"
    assert seen == []


def test_unknown_frozen_classification_policy_is_not_replayed_with_current_rows():
    gw, seen = _gateway()
    privacy = replace(_privacy(), data_classification_policy_ref="unknown-dc")
    req = make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=privacy)

    result = gw.complete(
        req,
        make_policy(data_classification_policy_ref="unknown-dc"),
        _BUDGET,
    )

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "unsupported data classification policy"
    assert seen == []


def test_confidential_caller_cannot_self_authorize_raw_transfer():
    gw, seen = _gateway()
    req = make_model_request(
        data_class="confidential", raw_payload={"note": "x"},
        privacy_decision=_privacy(allowed_transfer=True, data_class="confidential"),
    )
    assert gw.complete(req, make_policy(), _BUDGET).decision is ModelDecision.BLOCK
    assert seen == []


def test_blocks_when_no_allowed_provider():
    gw, seen = _gateway()
    req = make_model_request(provider_allowlist=("openai",), privacy_decision=_privacy())
    res = gw.complete(req, make_policy(provider_allowlist=("anthropic",)), _BUDGET)
    assert res.decision is ModelDecision.BLOCK
    assert seen == []


def test_blocks_when_selected_provider_is_not_in_frozen_allowlists():
    seen: list[dict] = []
    gw = StaticModelGateway(
        provider=lambda payload: (seen.append(dict(payload)) or "out"),
        provider_name="nvidia",
    )
    req = make_model_request(provider_allowlist=("openai",), privacy_decision=_privacy())

    res = gw.complete(req, make_policy(provider_allowlist=("openai",)), _BUDGET)

    assert res.decision is ModelDecision.BLOCK
    assert res.reason == "provider nvidia not allowed"
    assert seen == []


@pytest.mark.parametrize(
    ("provider_name", "model_name", "reason"),
    ((None, "claude", "selected provider missing"), ("anthropic", None, "selected model missing")),
)
def test_selected_provider_and_model_configuration_are_required(
    provider_name: str | None, model_name: str | None, reason: str
):
    seen: list[dict] = []
    gw = StaticModelGateway(
        provider=lambda payload: (
            seen.append(dict(payload)) or "out",
            make_model_usage(),
        ),
        provider_name=provider_name,
        model_name=model_name,
    )
    req = make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=_privacy())

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert result.reason == reason
    assert seen == []


def test_cross_tenant_request_policy_binding_blocks_provider():
    gw, seen = _gateway()
    req = make_model_request(
        identity=make_identity(tenant_id="tenant-b"),
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(),
    )

    result = gw.complete(req, make_policy(tenant_id="tenant-a"), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    ("identity_version", "request_version", "policy_version"),
    (("mp-old", "mp1", "mp1"), ("mp1", "mp-old", "mp1"), ("mp1", "mp1", "mp-old")),
)
def test_model_policy_version_mismatch_blocks_provider(
    identity_version: str, request_version: str, policy_version: str
):
    gw, seen = _gateway()
    req = make_model_request(
        identity=make_identity(model_policy_version=identity_version),
        model_policy_version=request_version,
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(),
    )

    result = gw.complete(req, make_policy(model_policy_version=policy_version), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("request_id", "another-request"),
        ("purpose", "grant_match"),
        ("data_class", "restricted"),
        ("redaction_profile", "other"),
        ("trace_policy", "redacted_trace"),
        ("legal_basis", "consent"),
        ("consent_refs", ("other",)),
        ("policy_version", "pv-old"),
        ("data_classification_policy_ref", "dc-old"),
        ("data_classification_row_id", "DCM-008"),
    ),
)
def test_unbound_privacy_decision_blocks_provider(field: str, value: object):
    gw, seen = _gateway()
    privacy = replace(_privacy(), **{field: value})
    req = make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=privacy)

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    ("row_id", "category"),
    (("DCM-003", "staff_photo"), ("DCM-006", "tax_document"), ("DCM-007", "credential_secret")),
)
def test_dcm_deny_categories_are_fail_closed(row_id: str, category: str):
    gw, seen = _gateway()
    req = make_model_request(
        data_class="restricted",
        pii_categories=(category,),
        raw_payload={"secret": "must-not-leave"},
        privacy_decision=_privacy(
            allowed_transfer=False, data_class="restricted", row_id=row_id
        ),
    )

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_identity_model_outside_policy_blocks_provider():
    gw, seen = _gateway()
    req = make_model_request(
        identity=make_identity(model_name="unapproved-model"),
        raw_payload={"prompt": "hello"},
        privacy_decision=_privacy(),
    )

    result = gw.complete(req, make_policy(allowed_models=("claude",)), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_selected_model_must_match_frozen_identity_and_policy():
    seen: list[dict] = []
    gw = StaticModelGateway(
        provider=lambda payload: (seen.append(dict(payload)) or "out"),
        provider_name="anthropic",
        model_name="other-model",
    )
    req = make_model_request(raw_payload={"prompt": "hello"}, privacy_decision=_privacy())

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


@pytest.mark.parametrize(
    "budget",
    (
        TokenBudget(max_input_tokens=0, max_output_tokens=100, max_cost_krw=100),
        TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=0),
        TokenBudget(max_input_tokens=1, max_output_tokens=1, max_cost_krw=1),
        TokenBudget(max_input_tokens=1000, max_output_tokens=1000, max_cost_krw=1),
    ),
)
def test_budget_admission_blocks_before_provider_call(budget: TokenBudget):
    gw, seen = _gateway()
    req = make_model_request(
        raw_payload={"prompt": "definitely more than one input token"},
        privacy_decision=_privacy(),
    )

    result = gw.complete(req, make_policy(), budget)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_empty_model_payload_is_blocked_before_provider_call():
    gw, seen = _gateway()
    req = make_model_request(raw_payload={}, privacy_decision=_privacy())

    result = gw.complete(req, make_policy(), _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []


def test_embedding_route_is_separately_frozen_from_nvidia_text_identity():
    seen: list[dict] = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (
            seen.append(dict(payload)) or [0.1, 0.2],
            make_model_usage(model_name="text-embedding-3-small", output_tokens=0),
        ),
        embedding_provider_name="openai",
        embedding_model_name="text-embedding-3-small",
    )
    request = make_model_request(
        identity=make_identity(model_name="z-ai/glm-5.2"),
        provider_allowlist=("openai",),
        model_route="embedding",
        raw_payload={"text": "tenant query"},
        privacy_decision=_privacy(),
    )
    policy = make_policy(
        allowed_models=("z-ai/glm-5.2",),
        provider_allowlist=("nvidia", "openai"),
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
    )

    result = gateway.embed(request, policy, _BUDGET)

    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert result.vector == (0.1, 0.2)
    assert seen == [{"text": "tenant query"}]


@pytest.mark.parametrize(
    ("selected_provider", "selected_model", "request_route", "policy_route"),
    (
        ("other", "text-embedding-3-small", "embedding", ("openai", "text-embedding-3-small")),
        ("openai", "text-embedding-3-large", "embedding", ("openai", "text-embedding-3-small")),
        ("openai", "text-embedding-3-small", "identity", ("openai", "text-embedding-3-small")),
        ("openai", "text-embedding-3-small", "embedding", (None, None)),
    ),
)
def test_embedding_route_mismatch_blocks_before_provider(
    selected_provider, selected_model, request_route, policy_route
):
    seen: list[dict] = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: seen.append(dict(payload)) or [0.1],
        embedding_provider_name=selected_provider,
        embedding_model_name=selected_model,
    )
    request = make_model_request(
        identity=make_identity(model_name="z-ai/glm-5.2"),
        provider_allowlist=("openai", "other"),
        model_route=request_route,
        raw_payload={"text": "must not leave"},
        privacy_decision=_privacy(),
    )
    policy = make_policy(
        allowed_models=("z-ai/glm-5.2",),
        provider_allowlist=("nvidia", "openai", "other"),
        embedding_provider=policy_route[0],
        embedding_model=policy_route[1],
    )

    result = gateway.embed(request, policy, _BUDGET)

    assert result.decision is ModelDecision.BLOCK
    assert seen == []
