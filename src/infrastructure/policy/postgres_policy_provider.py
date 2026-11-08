"""Tenant-scoped production policy snapshots for newly-created agent runs.

The control-plane row is read exactly once at run creation.  The returned full
``PolicySnapshot`` is subsequently frozen with the run; resume/retry paths never
consult this adapter again.
"""

from __future__ import annotations

import datetime as datetime_types
import hashlib
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
    PolicySnapshot,
    RuntimeIdentity,
    ToolRegistryPort,
)
from src.domain.services.capability_catalog import require_capability
from src.domain.services.delegation_policy import declare_no_delegation
from src.domain.services.manager_agent_policy import compile_manager_internal_authority
from src.domain.services.observability import TRACE_RETENTION_CLASS_KEY
from src.domain.services.reminder_policy import ReminderPolicy
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_instructions import (
    MODEL_FREE_STAGES,
    manager_instruction,
)

ConnFactory = Callable[[], Connection]

# 🔒 **"무제한" 을 0 으로 쓰지 않는다.** 이 레포는 0 을 *닫힘*으로 쓰기로 못박았고
#    (`domain/services/knowledge_quota.py`), `budget_caps` 는 양의 정수만 받는다
#    (`tenant runtime budget caps must be positive integers`). 그래서 해제는 "큰 값" 으로
#    표현한다 — 이것은 예산 편성이 아니라 **runaway backstop** 이다.
#    ⚠️ int4 상한(2,147,483,647) 아래로 둔다 — 예산 컬럼이 int 다.
UNCAPPED_COST_KRW = 1_000_000_000

_DEFAULT_BUDGET_CAPS: Mapping[str, int] = {
    "max_turns": 200,
    "step_budget": 1_000,
    # 🔒 모델 API 의 실제 한계에 맞춘다(실측 2026-08-19). 입력은 DeepSeek v4 문맥창 1M,
    #    출력은 API 가 직접 말한 `[1, 393216]` 의 상단이다. 예전 값(20만/4만)은 근거
    #    없이 우리가 조인 것이었다.
    "max_input_tokens": 1_000_000,
    # 🔴 **호출당과 누적을 나눈다** (실측 2026-08-19). 예전엔 이 한 숫자가 두 질문에
    #    답했다 — *"한 번에 얼마나 뱉나"* 와 *"런 전체가 얼마나 뱉나"*. 게이트웨이는
    #    호출마다 호출당 상한 **전액**을 최악값으로 예약하므로(`_admission`), 두 값이
    #    같으면 첫 호출이 누적 상한을 통째로 먹고 **두 번째 호출이 영원히 못 들어간다.**
    #    실 워커에서 그대로 재현됐다: 호출 1 OK / 호출 2·3 `remaining model budget exhausted`.
    #    ⚠️ 이 등식은 2026-08-19 인상이 만든 것이 아니다 — 예전 값(40,000)도 같았다.
    #
    #    누적값은 지어내지 않고 **유도한다**: 호출당 상한 × `max_turns`. 정상 런은 절대
    #    닿지 않고, 망가진 루프는 여전히 유한한 벽에 부딪힌다.
    "max_output_tokens_per_call": 393_216,
    "max_output_tokens": 393_216 * 200,
    "max_cost_krw": UNCAPPED_COST_KRW,
    # ⚠️ 아래 둘은 **비용 상한이 아니라 퇴행 감지기**다. 진전 없는 턴과 같은 도구 반복은
    #    돈을 아끼려고 있는 것이 아니라 **망가진 루프를 멈추려고** 있다. 예산을 푼 지금
    #    오히려 이것이 유일한 runaway 제동이라, 없애지 않고 넉넉히 올렸다.
    "max_no_progress_turns": 20,
    "max_repeated_tool_calls": 30,
}


def _string_list(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise InvalidValue(f"tenant policy {field} must be a list of non-empty strings")
    if len(value) != len(set(value)):
        raise InvalidValue(f"tenant policy {field} contains duplicates")
    return tuple(value)


class PostgresPolicyProvider:
    """Build a full fail-closed snapshot from one RLS-scoped policy row."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        registry: ToolRegistryPort | None = None,
        provider_allowlist: tuple[str, ...] = ("deepseek",),
        budget_caps: Mapping[str, int] | None = None,
        embedding_provider: str | None = None,
        embedding_model: str | None = None,
        review_model: str | None = None,
        platform_models: tuple[str, ...] = (),
        notification_reminder_policy: ReminderPolicy | None = None,
    ) -> None:
        if (embedding_provider is None) != (embedding_model is None):
            raise ValueError("embedding provider and model must be configured together")
        if embedding_provider is not None and embedding_provider not in provider_allowlist:
            raise ValueError("embedding provider must be in provider_allowlist")
        self._connect = conn_factory
        self._registry = registry or StaticToolRegistry()
        self._providers = tuple(provider_allowlist)
        self._budget_caps = dict(budget_caps or _DEFAULT_BUDGET_CAPS)
        self._embedding_provider = embedding_provider
        self._embedding_model = embedding_model
        self._review_model = review_model
        # 플랫폼이 테넌트 정책 행과 별개로 얼린 스냅샷에 더하는 모델(예: Decision 전용 모델).
        # 텍스트 호출은 판정 모델 이름이 정확히 일치해야 열리므로, 여기 있는 모델이 텍스트 모델로
        # 선택되지는 않는다.
        self._platform_models = tuple(platform_models)
        self._notification_reminder_policy = notification_reminder_policy or ReminderPolicy()
        if not self._notification_reminder_policy.minimum_interval.total_seconds().is_integer():
            raise InvalidValue("notification reminder policy requires whole seconds")

    def snapshot_for(self, identity: RuntimeIdentity, *, capability: str) -> PolicySnapshot:
        if not identity.model_name:
            raise InvalidValue("a frozen model is required before policy snapshot creation")
        if not capability.strip():
            raise InvalidValue("capability is required for tool-policy projection")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.snapshot_from_cursor(cur, identity, capability=capability)

    def platform_snapshot_for(self, identity: RuntimeIdentity, *, purpose: str) -> PolicySnapshot:
        """`platform_snapshot_from_cursor` 의 커넥션 진입점 — 배치가 직접 쓴다."""
        if not identity.model_name:
            raise InvalidValue("a frozen model is required before policy snapshot creation")
        if not purpose.strip():
            raise InvalidValue("purpose is required for a platform snapshot")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.platform_snapshot_from_cursor(cur, identity, purpose=purpose)

    def snapshot_from_cursor(
        self,
        cur: Any,
        identity: RuntimeIdentity,
        *,
        capability: str,
        feature_id: str | None = None,
        observe_now: Callable[[Any], datetime] | None = None,
    ) -> PolicySnapshot:
        """Read and freeze policy inside the caller's atomic run-create transaction."""
        if not capability.strip():
            raise InvalidValue("capability is required for tool-policy projection")
        return self._snapshot(
            cur,
            identity,
            capability=capability,
            purpose=None,
            feature_id=feature_id,
            observe_now=observe_now,
        )

    def platform_snapshot_from_cursor(
        self, cur: Any, identity: RuntimeIdentity, *, purpose: str
    ) -> PolicySnapshot:
        """플랫폼 배치용 스냅샷 — **capability 없이** 얼린다 (사용자 결정 2026-08-19).

        🔒 **별도 진입점인 것이 요점이다.** `snapshot_for(capability=None)` 처럼 기존
        경로를 느슨하게 열면, 실수로 `None` 을 넘긴 호출자가 **도구가 전부 빠진 스냅샷**을
        조용히 받는다. 탈출구가 기본값이 되면 안 되므로 이름으로 갈라 둔다.

        capability 가 하는 일은 정확히 둘이고, 플랫폼 배치에서는 둘 다 "없음" 이 정답이다:
        **도구 투영** → 빈 목록(= 전부 거부) · **위임 컴파일** → 부재 선언.
        """
        if not purpose.strip():
            raise InvalidValue("purpose is required for a platform snapshot")
        return self._snapshot(cur, identity, capability=None, purpose=purpose)

    @staticmethod
    def _delegation_feature(
        identity: RuntimeIdentity, features: tuple[str, ...], requested: str | None
    ) -> str:
        declared = identity.authority_context.get("manager_feature_id")
        if declared is not None and (not isinstance(declared, str) or declared not in features):
            raise InvalidValue("manager feature is outside capability scope")
        if requested is not None and (
            requested not in features or declared is not None and requested != declared
        ):
            raise InvalidValue("canonical manager feature differs from frozen producer context")
        if (
            len(features) > 1
            and identity.authority_context.get("manager_subject_kind")
            and requested is None
            and declared is None
        ):
            raise InvalidValue("manager multi-feature policy requires explicit workload feature")
        return requested or declared or features[0]

    def _snapshot(
        self,
        cur: Any,
        identity: RuntimeIdentity,
        *,
        capability: str | None,
        purpose: str | None,
        feature_id: str | None = None,
        observe_now: Callable[[Any], datetime] | None = None,
    ) -> PolicySnapshot:
        if not identity.model_name:
            raise InvalidValue("a frozen model is required before policy snapshot creation")
        manager_profile = None
        manager_interpret = False
        manager_agent = False
        no_delegation_purpose: str | None = None
        if capability == "mgr01":
            stage = identity.authority_context.get("manager_stage")
            if stage not in {"interpret", "plan", "recheck", "reassess", "round", "agent"}:
                raise InvalidValue("manager policy requires an explicit bounded stage")
            manager_profile = manager_instruction(
                str(stage), identity.authority_context.get("manager_feature_id")
            )
            if (
                identity.authority_context.get("manager_instruction_ref")
                != manager_profile.reference
            ):
                raise InvalidValue("manager policy instruction differs from compiled workload")
            manager_interpret = stage == "interpret"
            manager_agent = stage == "agent"
            if manager_interpret:
                no_delegation_purpose = "manager_intake"
            elif stage in MODEL_FREE_STAGES:
                # A K06 recheck and a responsibility round call no model or tool.
                no_delegation_purpose = f"manager_{stage}"
            if manager_interpret and (
                feature_id is not None
                or identity.authority_context.get("manager_feature_id") is not None
            ):
                raise InvalidValue("message interpretation cannot freeze a business feature")
        cur.execute(
            "SELECT monthly_model_budget_krw,max_runs_per_day,allowed_models,"
            "allowed_tools,hitl_approval_timeout_ms,updated_at FROM tenant_policies "
            "WHERE tenant_id=%s FOR SHARE",
            (identity.tenant_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise InvalidValue("tenant policy is not configured")

        allowed_models = _string_list(row["allowed_models"], "allowed_models")
        configured_tools = _string_list(row["allowed_tools"], "allowed_tools")
        if identity.model_name not in allowed_models:
            raise InvalidValue("the selected runtime model is not allowed by tenant policy")
        if not self._providers:
            raise InvalidValue("provider allowlist is empty")
        # 테넌트가 고른 모델이 앞에 그대로 남고, 플랫폼 모델은 뒤에 한 번만 붙는다.
        # 판정 모델(`identity`)과 검토 모델(`review_model`)의 허용은 위의 테넌트 목록으로만
        # 판단한다.
        frozen_models = allowed_models + tuple(
            model for model in self._platform_models if model not in allowed_models
        )
        hitl_timeout_ms = row["hitl_approval_timeout_ms"]
        if (
            type(hitl_timeout_ms) is not int
            or not MIN_HITL_APPROVAL_TIMEOUT_MS <= hitl_timeout_ms <= MAX_HITL_APPROVAL_TIMEOUT_MS
        ):
            raise InvalidValue("tenant HITL approval timeout is invalid")

        tools: dict[str, str] = {}
        # 🔒 **플랫폼 배치(capability 없음)는 도구를 하나도 갖지 않는다.** 빈 목록은
        #    "제한 없음" 이 아니라 **전부 거부**다 — `policy_hook` 이 목록에 없는 도구를
        #    "not in tenant allowlist" 로 막는다(집행 코드에서 확인, 가정이 아니다).
        if capability is not None:
            for name in configured_tools:
                canonical = self._registry.resolve(name, "")
                if canonical is None:
                    raise InvalidValue(f"tenant policy tool {name!r} is unknown")
                spec = self._registry.resolve(name, capability)
                if spec is None:
                    # Tenant policy is global, while each registry entry can be scoped to a
                    # capability.  Freeze the per-run intersection; a known tool intended for
                    # another capability must not make this run impossible to create.
                    continue
                if manager_profile is not None and name not in manager_profile.tool_names:
                    continue
                if manager_agent and spec.external_effect.requires_approval:
                    continue
                tools[name] = spec.action_risk_tier.value

        monthly_cap = int(row["monthly_model_budget_krw"])
        if monthly_cap <= 0:
            raise InvalidValue("tenant model budget is disabled")
        budget_caps = dict(self._budget_caps)
        budget_caps["max_cost_krw"] = min(budget_caps["max_cost_krw"], monthly_cap)
        if any(type(value) is not int or value <= 0 for value in budget_caps.values()):
            raise InvalidValue("tenant runtime budget caps must be positive integers")

        # 근거 대조 슬롯 (PLAN_46 Phase 3). 테넌트 정책이 허용하지 않거나 판정 모델과
        # 같으면 **비운다** — 그러면 게이트웨이가 review 호출을 차단하고, 근거를 대조하지
        # 못한 판정은 알림이 되지 않는다. 조용히 identity로 되돌아가지 않는 것이 요점이다.
        review_model = self._review_model
        if review_model is not None and (
            review_model not in allowed_models or review_model == identity.model_name
        ):
            review_model = None
        review_provider = self._providers[0] if review_model else None

        delegation: Any
        if manager_agent:
            specs = [self._registry.resolve(name, "mgr01") for name in tools]
            assert all(spec is not None for spec in specs)
            delegation = compile_manager_internal_authority(
                identity, [spec for spec in specs if spec is not None]
            )
        elif capability is None or no_delegation_purpose is not None:
            # Platform jobs and pre-work message interpretation have no business
            # delegation. Classification must not borrow the first F feature. A K06
            # recheck or a responsibility round calls no model or tool, so it has nothing
            # to delegate either.
            #    `compile_delegation_policy` 는 제품 기능(F01~F10)에 대한 에이전트 위임을
            #    컴파일한다. 플랫폼 배치는 위임할 것이 없으므로 F 번호를 빌리면 **그 기능의
            #    위임 권한이 배치에 얼어붙는다.** 근거는 `declare_no_delegation` docstring.
            delegation = declare_no_delegation(
                tenant_id=identity.tenant_id, purpose=no_delegation_purpose or purpose or ""
            )
        else:
            definition = require_capability(capability)
            checked_at = observe_now(cur) if observe_now is not None else datetime.now(UTC)
            if (
                not isinstance(checked_at, datetime_types.datetime)
                or checked_at.tzinfo is None
                or checked_at.utcoffset() is None
            ):
                raise InvalidValue("policy observation must be an aware datetime")
            delegation = PostgresDelegationPolicyRepository.compile_from_cursor(
                cur,
                tenant_id=identity.tenant_id,
                store_id=identity.store_id,
                feature_id=self._delegation_feature(identity, definition.feature_ids, feature_id),
                now=checked_at,
            )

        autonomy_limits = {
            "max_tool_calls": 8,
            "max_tool_calls_per_day": 1_000,
            "max_subagents": 3,
            "max_notification_reminders": self._notification_reminder_policy.max_repeats,
            "notification_reminder_interval_seconds": int(
                self._notification_reminder_policy.minimum_interval.total_seconds()
            ),
        }
        if manager_agent and identity.authority_context.get("manager_case_id"):
            cur.execute(
                "SELECT EXISTS(SELECT 1 FROM manager_cases WHERE tenant_id=%s "
                "AND store_id=%s AND case_id=%s AND feature_id='F07' AND owner_kind='agent' "
                "AND source_type IN ('manager_intent','manager_derived_task') "
                "AND effect_capability='INTERNAL_WRITE' "
                "AND lifecycle IN ('detected','assessing','planned','executing','monitoring')) "
                "AS inventory_write_case",
                (
                    identity.tenant_id,
                    identity.store_id,
                    identity.authority_context["manager_case_id"],
                ),
            )
            inventory = cur.fetchone()
            if inventory and inventory.get("inventory_write_case") is True:
                # Detail + stock, assign, verify both, record, answer and complete need nine calls.
                autonomy_limits["max_tool_calls"] = 12

        frozen_source = {
            "tenant_id": identity.tenant_id,
            "updated_at": row["updated_at"].isoformat(),
            "model": identity.model_name,
            "allowed_models": frozen_models,
            "allowed_tools": tools,
            "providers": self._providers,
            "embedding_provider": self._embedding_provider,
            "embedding_model": self._embedding_model,
            "review_provider": review_provider,
            "review_model": review_model,
            "versions": {
                "policy": identity.policy_version,
                "model_policy": identity.model_policy_version,
                "tool_registry": identity.tool_registry_version,
            },
            "budget_caps": budget_caps,
            "autonomy_limits": autonomy_limits,
            "max_runs_per_day": int(row["max_runs_per_day"]),
            HITL_APPROVAL_TIMEOUT_KEY: hitl_timeout_ms,
            "delegation_policy_ref": delegation.delegation_policy_ref,
            "delegation_policy_version": delegation.delegation_policy_version,
            "delegation_policy_hash": delegation.delegation_policy_hash,
            "compiled_authorization_digest": delegation.compiled_authorization_digest,
            "revocation_epoch": delegation.revocation_epoch,
            # 🔒 **해시에 포함한다** (PLAN_54 C3 Phase 2). 금지 목록이 바뀌었는데 스냅샷
            #    해시가 그대로면, 프리즈된 정책이 바뀐 사실을 아무도 알아채지 못한다.
            "forbidden_actions": list(delegation.forbidden_actions),
            "allowed_a0_actions": list(delegation.allowed_a0_actions),
            **(
                {
                    "manager_instruction_ref": manager_profile.reference,
                    "data_classification_policy_ref": "manager-dc-v1",
                    "trace_policy_ref": "metrics-only-v1",
                }
                if manager_profile is not None
                else {}
            ),
        }
        digest = hashlib.sha256(
            json.dumps(
                frozen_source,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        return PolicySnapshot(
            tenant_id=identity.tenant_id,
            snapshot_hash=f"sha256:{digest}",
            policy_version=identity.policy_version,
            tool_registry_version=identity.tool_registry_version,
            model_policy_version=identity.model_policy_version,
            tool_policy_version=f"tool-policy:{identity.policy_version}",
            budget_policy_version=f"budget-policy:{identity.policy_version}",
            approval_policy_version=f"approval-policy:{identity.policy_version}",
            data_classification_policy_ref="manager-dc-v1" if manager_profile else "dc1",
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="metrics-only-v1" if manager_profile else "trace-redacted-v1",
            delegation_policy_ref=delegation.delegation_policy_ref,
            delegation_policy_version=delegation.delegation_policy_version,
            delegation_policy_hash=delegation.delegation_policy_hash,
            compiled_authorization_digest=delegation.compiled_authorization_digest,
            revocation_epoch=delegation.revocation_epoch,
            # 🔴 여기서 **버려지고 있었다.** 컴파일된 위임 결정이 손에 있는데 ref·version·
            #    hash·digest 만 옮겨 실었고, 실행 게이트웨이는 점주의 금지 목록을 본 적이
            #    없었다(C1 Phase 1 의 "버려지던 여섯 필드" 와 같은 모양, 한 층 아래).
            forbidden_actions=delegation.forbidden_actions,
            allowed_a0_actions=delegation.allowed_a0_actions,
            allowed_tools=tools,
            allowed_models=frozen_models,
            approval_thresholds={
                "R3": "store_mgr",
                "R4": "tenant",
                HITL_APPROVAL_TIMEOUT_KEY: str(hitl_timeout_ms),
            },
            autonomy_limits=autonomy_limits,
            budget_caps=budget_caps,
            # 🔴 키를 상수로 맞춘다(M-1b). 여기는 `"retention_class"` 를 넣고 소비자
            #    (`runtime_trace._record_snapshot`)는 `"runtime"` 을 읽어서, 모든 span 의
            #    `retention_class` 가 정책이 아니라 **기본 상수**였다. 이름이 비슷해서
            #    양쪽 코드를 읽어도 어긋난 것이 보이지 않는다 — 그래서 상수를 공유한다.
            trace_retention_policy={TRACE_RETENTION_CLASS_KEY: "trace_standard"},
            provider_allowlist=self._providers,
            embedding_provider=self._embedding_provider,
            embedding_model=self._embedding_model,
            review_provider=review_provider,
            review_model=review_model,
        )


if TYPE_CHECKING:
    from src.domain.interfaces.ports import PolicyProviderPort

    def _provider_satisfies_the_port(provider: PostgresPolicyProvider) -> PolicyProviderPort:
        """타입 검사 전용. 운영 구현이 포트를 그대로 만족하는지 mypy 가 확인한다.

        PLAN_70 Phase 4.14: 포트는 `snapshot_for(identity)` 였고 운영 구현은 필수 키워드
        `capability` 를 받아 서로 맞지 않았다. 소비자가 `Any` 로 받아 아무도 몰랐다.
        """
        return provider
