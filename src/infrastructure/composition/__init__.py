"""Composition root — env 기반으로 실 어댑터를 조립한다 (Clean Arch: DI는 여기서만).

도메인/애플리케이션은 포트(`ports` 패키지)에만 의존하고, 실제 구현 선택·배선은 이 패키지가
한다. 개발 환경은 일부 외부 exporter를 비활성화할 수 있지만, production 필수 dependency는
구성 누락 시 fail-closed한다.

🔴 **이 패키지는 세 조각으로 갈려 있고 의존 방향은 한쪽이다.**

- `config` : 설정·시크릿·DSN 을 읽는다. 다른 조각을 부르지 않는다.
- `parts` : 개별 어댑터와 작은 서비스를 만든다. `config` 만 부른다.
- `runtime` : 부품을 엮어 런타임을 세운다. 앞의 둘을 부른다.

경계는 관심사가 아니라 **호출 계층**이다. 관심사로 자르면 어느 조합에서도 순환이 생긴다 -
composition root 의 일이 관심사를 가로지르는 것이기 때문이다(실측 2026-09-05, ARCH-5).

⚠️ **테스트에서 이 패키지의 이름을 갈아 끼울 때는 정의가 사는 조각을 지목해야 한다.**
   `monkeypatch.setattr(composition, ...)` 로는 하위 조각의 전역이 바뀌지 않는다.
   `test/harness/test_composition_patch_targets_are_real.py` 가 이를 강제한다.
"""

from __future__ import annotations

# 🔴 구 `composition.py` 가 **암묵적으로** 내주던 이름이다. 그 파일이 `batch_env` 에서
#    받아 두었을 뿐인데 `scripts/dev/run_local_dev_api.py` 가 여기서 가져간다. 분할하면서
#    빠뜨리면 그 진입점이 `ImportError` 로 죽는다 - 재수출로 계약을 유지한다.
from src.infrastructure.batch_env import ServiceConnFactory, resolve_service_dsn
from src.infrastructure.composition.config import (
    PROVIDER_CREDENTIAL_ENV,
    _conn_factory,
    _is_prod,
    _list_tenant_ids,
    _run_tenants,
    close_connection_pools,
    load_local_env,
)
from src.infrastructure.composition.parts import (
    OKF_INGEST_CEILING_ENV,
    OKF_INGEST_WORKER_ACTOR_ID,
    READY_TRACE_SINK_STATES,
    _build_platform_corpus_ledger,
    _checkpointer_ready,
    _default_agent_container,
    _default_agent_graph,
    _ingest_identity,
    _otlp_auth_headers,
    _outer_run_timing_from_env,
    _postgres_reachable,
    _trace_sink_configured,
    _validated_otlp_endpoint,
    build_agent_notifier,
    build_aggregate_saga_worker,
    build_automation_provisioner,
    build_automation_service,
    build_bizinfo_driver,
    build_bizinfo_egress_policy,
    build_control_plane_service,
    build_customer_case_service,
    build_dashboard_service,
    build_declaration_inbox_service,
    build_document_revision_service,
    build_finance_service,
    build_governance_service,
    build_grant_service,
    build_growth_service,
    build_incident_service,
    build_internal_operations_service,
    build_invitation_acceptance_service,
    build_invitation_service,
    build_law_driver,
    build_law_egress_policy,
    build_local_file_storage,
    build_manager_conversations_service,
    build_manager_service,
    build_map_search_adapter,
    build_notification_preference_service,
    build_observation_projection_worker,
    build_okf_ingest_vision,
    build_okf_openai_vision,
    build_onboarding_service,
    build_operation_session_service,
    build_pos_reconciliation_service,
    build_pos_webhook_service,
    build_product_action_stager,
    build_product_approval_service,
    build_product_identity_resolver,
    build_redacted_summary_service,
    build_remote_sandbox_from_env,
    build_review_webhook_service,
    build_run_executor,
    build_runtime_artifact_resolver,
    build_runtime_tool_registry,
    build_sandbox_control_from_env,
    build_schedule_service,
    build_standard_card_service,
    build_standard_observation_worker,
    build_storage_adapter,
    build_tick_auth_secret,
    build_tick_token_verifier,
    build_trace_exporter,
    build_user_scope_resolver,
    build_vision_gateway,
    build_work_plan_authoring_service,
    build_workspace_provisioning_service,
    resolve_at_rest_key,
    run_source_health_check,
)
from src.infrastructure.composition.parts import (
    build_manager_decision_repository as build_manager_decision_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_instruction_conflict_repository as build_manager_instruction_conflict_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_intelligence as build_manager_intelligence,
)
from src.infrastructure.composition.parts import (
    build_manager_intent_acceptance_repository as build_manager_intent_acceptance_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_intent_family_repository as build_manager_intent_family_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_intent_repository as build_manager_intent_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_intents_service as build_manager_intents_service,
)
from src.infrastructure.composition.parts import (
    build_manager_interpretation_repository as build_manager_interpretation_repository,
)
from src.infrastructure.composition.parts import (
    build_manager_message_input_source as build_manager_message_input_source,
)
from src.infrastructure.composition.parts import (
    build_manager_message_run_handoff as build_manager_message_run_handoff,
)
from src.infrastructure.composition.parts import (
    build_manager_message_settlement as build_manager_message_settlement,
)
from src.infrastructure.composition.parts import (
    build_manager_plan_preparer as build_manager_plan_preparer,
)
from src.infrastructure.composition.parts import (
    build_manager_plan_publication as build_manager_plan_publication,
)
from src.infrastructure.composition.parts import (
    build_manager_plan_results as build_manager_plan_results,
)
from src.infrastructure.composition.parts import (
    build_manager_plan_source as build_manager_plan_source,
)
from src.infrastructure.composition.parts import (
    build_manager_run_producer as build_manager_run_producer,
)
from src.infrastructure.composition.parts import (
    build_manager_work_evidence as build_manager_work_evidence,
)
from src.infrastructure.composition.parts import (
    build_process_manager_message as build_process_manager_message,
)
from src.infrastructure.composition.parts import (
    manager_message_worker_configured as manager_message_worker_configured,
)
from src.infrastructure.composition.parts import (
    manager_worker_delayed as manager_worker_delayed,
)
from src.infrastructure.composition.runtime import (
    _OKF_INGEST_CAPABILITY,
    ASSISTANT_MAX_COST_KRW,
    ASSISTANT_MAX_INPUT_TOKENS,
    ASSISTANT_MAX_OUTPUT_TOKENS,
    OKF_INGEST_TENANT_ENV,
    _build_default_agent_driver,
    _build_okf_adapter,
    _runtime_registry_ready,
    build_active_runtime_tracer,
    build_agent_kernel_tools,
    build_agent_tick_driver,
    build_assistant_model_context,
    build_assistant_service,
    build_authorized_tick_dispatcher,
    build_automation_event_worker,
    build_automation_scheduler,
    build_default_manager_intents_service,
    build_dossier_worker,
    build_eval_promotion_service,
    build_knowledge_retrieval,
    build_knowledge_upload_service,
    build_model_gateway,
    build_okf_adapter,
    build_okf_ingest_adapter,
    build_okf_ingest_callbacks,
    build_okf_ingest_run_context,
    build_operations_service,
    build_prepared_decision_driver,
    build_product_workflow_gateway,
    build_readiness_probe,
    build_runtime_live_dependency_probes,
    build_runtime_model_gateway,
    build_runtime_policy_provider,
    build_secure_mcp_runtime_from_env,
    build_tick_runtime,
    build_work_engine_supplier,
    ingest_bizinfo_grants,
    ingest_corpus,
    ingest_law,
    run_source_watch,
    trace_sink_ready,
)
from src.infrastructure.composition.runtime import (
    build_manager_interpretation_consumer as build_manager_interpretation_consumer,
)
from src.infrastructure.composition.runtime import (
    build_manager_plan_consumer as build_manager_plan_consumer,
)

__all__ = [
    "ServiceConnFactory",
    "resolve_service_dsn",
    "ASSISTANT_MAX_COST_KRW",
    "ASSISTANT_MAX_INPUT_TOKENS",
    "ASSISTANT_MAX_OUTPUT_TOKENS",
    "OKF_INGEST_CEILING_ENV",
    "OKF_INGEST_TENANT_ENV",
    "OKF_INGEST_WORKER_ACTOR_ID",
    "PROVIDER_CREDENTIAL_ENV",
    "READY_TRACE_SINK_STATES",
    "_OKF_INGEST_CAPABILITY",
    "_build_default_agent_driver",
    "_build_okf_adapter",
    "_build_platform_corpus_ledger",
    "_checkpointer_ready",
    "_conn_factory",
    "_default_agent_container",
    "_default_agent_graph",
    "_ingest_identity",
    "_is_prod",
    "_list_tenant_ids",
    "_otlp_auth_headers",
    "_outer_run_timing_from_env",
    "_postgres_reachable",
    "_run_tenants",
    "_runtime_registry_ready",
    "_trace_sink_configured",
    "_validated_otlp_endpoint",
    "build_active_runtime_tracer",
    "build_agent_kernel_tools",
    "build_agent_notifier",
    "build_agent_tick_driver",
    "build_aggregate_saga_worker",
    "build_assistant_model_context",
    "build_assistant_service",
    "build_authorized_tick_dispatcher",
    "build_automation_event_worker",
    "build_automation_provisioner",
    "build_automation_scheduler",
    "build_automation_service",
    "build_bizinfo_driver",
    "build_bizinfo_egress_policy",
    "build_control_plane_service",
    "build_customer_case_service",
    "build_dashboard_service",
    "build_declaration_inbox_service",
    "build_default_manager_intents_service",
    "build_dossier_worker",
    "build_eval_promotion_service",
    "build_finance_service",
    "build_grant_service",
    "build_growth_service",
    "build_governance_service",
    "build_incident_service",
    "build_internal_operations_service",
    "build_invitation_acceptance_service",
    "build_invitation_service",
    "build_knowledge_retrieval",
    "build_knowledge_upload_service",
    "build_law_driver",
    "build_law_egress_policy",
    "build_local_file_storage",
    "build_manager_service",
    "build_manager_conversations_service",
    "build_map_search_adapter",
    "build_model_gateway",
    "build_notification_preference_service",
    "build_observation_projection_worker",
    "build_okf_adapter",
    "build_okf_ingest_adapter",
    "build_okf_ingest_callbacks",
    "build_okf_ingest_run_context",
    "build_okf_ingest_vision",
    "build_okf_openai_vision",
    "build_onboarding_service",
    "build_operation_session_service",
    "build_operations_service",
    "build_pos_reconciliation_service",
    "build_pos_webhook_service",
    "build_prepared_decision_driver",
    "build_product_action_stager",
    "build_product_approval_service",
    "build_product_identity_resolver",
    "build_product_workflow_gateway",
    "build_readiness_probe",
    "build_redacted_summary_service",
    "build_remote_sandbox_from_env",
    "build_sandbox_control_from_env",
    "build_review_webhook_service",
    "build_run_executor",
    "build_runtime_artifact_resolver",
    "build_runtime_live_dependency_probes",
    "build_runtime_model_gateway",
    "build_runtime_policy_provider",
    "build_runtime_tool_registry",
    "build_schedule_service",
    "build_secure_mcp_runtime_from_env",
    "build_standard_card_service",
    "build_standard_observation_worker",
    "build_storage_adapter",
    "build_tick_auth_secret",
    "build_tick_runtime",
    "build_tick_token_verifier",
    "build_trace_exporter",
    "build_user_scope_resolver",
    "build_vision_gateway",
    "build_work_engine_supplier",
    "build_work_plan_authoring_service",
    "build_document_revision_service",
    "build_workspace_provisioning_service",
    "close_connection_pools",
    "ingest_bizinfo_grants",
    "ingest_corpus",
    "ingest_law",
    "load_local_env",
    "resolve_at_rest_key",
    "run_source_health_check",
    "run_source_watch",
    "trace_sink_ready",
]
