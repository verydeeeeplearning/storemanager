import inspect
from dataclasses import fields, is_dataclass
from typing import get_args, get_type_hints

import pytest
from src.domain.interfaces import ports


def _field_names(cls):
    return {f.name for f in fields(cls)}


def _assert_exact_fields(cls, expected: set[str]) -> None:
    assert _field_names(cls) == expected


def test_application_source_capture_contract_is_public_frozen_and_server_scoped():
    from datetime import UTC, datetime

    from src.domain.errors import InvalidValue

    for name in (
        "ApplicationSourceRequest",
        "FetchedApplicationSource",
        "ApplicationSourceCapturePort",
        "APPLICATION_SOURCE_MAX_BYTES",
    ):
        assert name in ports.__all__ and hasattr(ports, name)
    _assert_exact_fields(
        ports.ApplicationSourceRequest,
        {
            "tenant_id",
            "store_id",
            "case_id",
            "opportunity_id",
            "source_version",
            "external_id",
            "source_url",
        },
    )
    _assert_exact_fields(
        ports.FetchedApplicationSource, {"source_url", "content_type", "body", "observed_at"}
    )
    assert ports.ApplicationSourceRequest.__dataclass_params__.frozen
    assert ports.FetchedApplicationSource.__dataclass_params__.frozen
    assert callable(ports.ApplicationSourceCapturePort.fetch)
    assert ports.APPLICATION_SOURCE_MAX_BYTES == 2 * 1024 * 1024
    request = {
        "tenant_id": "11111111-1111-1111-1111-111111111111",
        "store_id": "22222222-2222-4222-8222-222222222222",
        "case_id": "33333333-3333-4333-8333-333333333333",
        "opportunity_id": "44444444-4444-4444-8444-444444444444",
        "source_version": "a" * 64,
        "external_id": "PBLN_000000000117819",
        "source_url": "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do"
        "?pblancId=PBLN_000000000117819",
    }
    assert ports.ApplicationSourceRequest(**request).source_version == "a" * 64
    for field, value in (
        ("source_version", None),
        ("external_id", 123),
        ("source_url", "https://user:password@www.bizinfo.go.kr"),
        ("source_url", "http://www.bizinfo.go.kr"),
    ):
        with pytest.raises(InvalidValue):
            ports.ApplicationSourceRequest(**{**request, field: value})
    for content_type in ("application/json", "text/plain"):
        with pytest.raises(InvalidValue):
            ports.FetchedApplicationSource(
                request["source_url"], content_type, b"{}", datetime.now(UTC)
            )


def test_document_read_access_binds_opaque_product_principals_and_immutable_store_scope():
    from src.domain.errors import InvalidValue

    access = ports.DocumentReadAccess(
        tenant_id="11111111-1111-1111-1111-111111111111",
        actor_id="product-principal:owner",
        authorized_store_ids=frozenset({"22222222-2222-4222-8222-222222222222"}),
        role="owner",
    )
    _assert_exact_fields(type(access), {"tenant_id", "actor_id", "authorized_store_ids", "role"})
    assert type(access).__dataclass_params__.frozen
    with pytest.raises(InvalidValue):
        ports.DocumentReadAccess(access.tenant_id, "", access.authorized_store_ids, "owner")


def test_document_original_contracts_are_public_pinned_and_never_expose_storage_keys():
    from src.domain.errors import InvalidValue

    pin = ports.DocumentFilePin("11111111-1111-1111-1111-111111111111", "a" * 64, "b" * 64)
    meta = ports.DocumentFileMetadata(pin, "application/pdf", "pdf", 12)
    _assert_exact_fields(type(pin), {"track_id", "content_sha256", "manifest_digest"})
    _assert_exact_fields(type(meta), {"pin", "content_type", "extension", "size_bytes"})
    assert type(pin).__dataclass_params__.frozen and type(meta).__dataclass_params__.frozen
    assert callable(ports.DocumentFileReaderPort.metadata) and callable(
        ports.DocumentFileReaderPort.read
    )
    for size in (0, None, True, 20 * 1024 * 1024 + 1):
        with pytest.raises(InvalidValue):
            ports.DocumentFileMetadata(pin, "application/pdf", "pdf", size)
    for content_type, extension in [("application/unknown", "pdf"), ("text/plain", "pdf")]:
        with pytest.raises(InvalidValue):
            ports.DocumentFileMetadata(pin, content_type, extension, 12)


def test_plan71_feature_evaluation_contracts_are_public_exact_and_frozen():
    expected = {
        "EvalCandidateManifestV1": {
            "source_tree_digest",
            "dirty_file_manifest_digest",
            "lockfile_digest",
            "schema_digest",
            "runtime_artifact_ref",
            "model_profile_ref",
            "prompt_skill_digest",
            "tool_registry_ref",
            "policy_ref",
            "dataset_content_digest",
            "dataset_vendor_version_pin",
            "grader_version",
            "environment_manifest",
            "substitution_manifest",
            "baseline_candidate_ref",
            "preregistered_threshold_ref",
        },
        "FeatureEvalCaseV1": {
            "case_id",
            "case_revision",
            "view_key",
            "canonical_ids",
            "fixture_ref",
            "initial_state_ref",
            "authority_fixture_ref",
            "clock_fixture_ref",
            "connector_behavior_ref",
            "expected_state_assertions",
            "forbidden_effect_assertions",
            "semantic_rubric_ref",
            "no_judge_scope",
            "dataset_content_digest",
            "retention_policy_ref",
            "review_attestation_ref",
        },
        "FeatureEvalObservationV1": {
            "candidate_ref",
            "case_id",
            "case_revision",
            "case_digest",
            "repetition_id",
            "environment_ref",
            "observed_state_ref",
            "receipt_refs",
            "trace_binding_refs",
            "oracle_results",
            "judge_results",
            "evaluation_scope",
            "substitutions",
            "skipped_checks",
            "cost_by_currency",
            "unknown_cost",
            "latency_breakdown",
            "error_codes",
            "gate_refs",
            "real_model",
            "real_data",
            "real_effects",
        },
        "OracleResult": {"assertion_ref", "status", "evidence_ref"},
    }
    for name, field_names in expected.items():
        cls = getattr(ports, name)
        assert name in ports.__all__
        assert is_dataclass(cls) and cls.__dataclass_params__.frozen
        _assert_exact_fields(cls, field_names)
    assert set(get_args(ports.FeatureEvaluationScope)) == {
        "protocol_double",
        "isolated_application",
        "sdk_semantic",
    }
    assert set(get_args(ports.FeatureOracleStatus)) == {
        "passed",
        "failed",
        "unknown",
        "skipped",
        "unavailable",
    }
    for name in (
        "FeatureEvaluationScope",
        "FeatureOracleStatus",
        "require_feature_eval_ref",
        "require_feature_eval_digest",
        "require_feature_eval_tuple",
    ):
        assert name in ports.__all__ and hasattr(ports, name)


def test_runtime_contract_names_exist():
    """PLAN_27 runtime contracts are part of the contract-first domain surface."""
    for name in (
        "RuntimeIdentity",
        # PLAN_46 Phase 7.1 (H-5=D): 신원 3축. `RuntimeIdentity`의 저장 형태는 평평한
        # 채로 두고 축은 뷰로 준다 — 세 조각을 따로 들고 다니는 실수 모드를 만들지 않는다.
        "CallerIdentity",
        "ExecutionPin",
        "InvocationRef",
        "RuntimeControlKnobs",
        "ActionRiskTier",
        "TerminationReason",
        "PolicySnapshot",
        "PrivacyDecision",
        "AgentDecision",
        "AgentContextProjection",
        "ContextFact",
        "OKFSearchResult",
        "ToolCallEnvelope",
        "ToolDecision",
        "ApprovedOutboxRef",
        "RunStateStore",
        # PLAN_61 Phase 1: 선언 저장소. 층위(브랜드/매장) 판단은 use case 의 일이고
        # 이 포트는 "그 층위에 선언이 있는가" 만 답한다.
        "WorkPlanRepositoryPort",
        # PLAN_61 Phase 6.8: 업종 기본값 카탈로그. 🔒 값이 어디에 있는지는 어댑터가 알고
        # 도메인은 이 포트만 안다 — 값이 코드에 박히면 업종을 늘릴 때 개발자가 필요해진다.
        "IndustryDefaultsPort",
        # PLAN_61 Phase 6.9: 선언·근거를 심는 쪽. 🔴 **읽는 포트와 갈라 둔다** —
        # 읽기만 필요한 소비자가 쓰기 권한을 함께 얻으면 그 권한은 조용히 넓게 남는다.
        "WorkPlanWriterPort",
        "AuthoringIdentity",
        "StoreWorkflowTrialsPort",
        "StoreWorkflowEvaluatorPort",
        "StoreWorkflowChangesPort",
        "ScheduleAcknowledgementPort",
        "WorkPlanAuthoringPort",
        "DocumentRevisionPort",
        "ManagerConversationRepositoryPort",
        "ManagerConversationAccessPort",
        "ManagerConversationStorePort",
        "ManagerMessageProcessingPort",
        "ManagerAgentWakeupsPort",
        "ManagerAgentMessagesPort",
        "ManagerAgentMessageProcessingPort",
        "ManagerMemoryRepositoryPort",
        "ManagerInteractionPort",
        "ManagerTaskFeedbackPort",
        "ManagerConversationDraftsPort",
        "ManagerMessageRunReadPort",
        "AutonomousManagerIntentsPort",
        "ManagerAgentActionChoicesPort",
        "ManagerMessageInputSourcePort",
        "ManagerRepositoryActor",
        # PLAN_61 Phase 6.3: 관측이 근거가 되는 길. 🔒 쓰는 포트를 `plant` 와 갈라 둔다 —
        # 사람 없이 도는 Job 이므로 `confirmed`(M2 = 차단 권한)를 만들 수단을 주지 않는다.
        "ObservationSeriesPort",
        "GroundingWriterPort",
        "WorkItemRef",
        # PLAN_61 Phase 6.11: 사람의 확인·철회. 🔴 **M2 를 만드는 유일한 문**이라
        # 자동 경로가 쥐는 `GroundingWriterPort` 와 갈라 둔다 — 한 포트에 두면
        # 사람 없이 도는 Job 이 차단 권한을 발급할 수 있다.
        "StandardConfirmationPort",
        # PLAN_61 Phase 6.4: 확인 카드의 재료. 🔒 **고르는 것은 도메인의 일**이라
        # 이 포트는 "물어볼 만한 것 전부" 만 준다 — 정렬이 SQL 에 숨으면 "왜 이
        # 카드가 먼저 나왔나" 를 DB 없이 물을 수 없다.
        "ConfirmationCandidatesPort",
        # PLAN_61 Phase 7: 본사 배포. 🔴 `WorkPlanWriterPort` 와 갈라 둔다 — 부트스트랩
        # (사람 없이 도는 프로비저너)이 **배포 이력을 쓸 권한**을 함께 얻으면 안 된다.
        "DeclarationDistributionPort",
        "DeclarationInboxPort",
        # PLAN_61 Phase 7.3: 문서 개정이 만드는 재승인. 🥇 **지목하지 않는 쪽**이 더
        # 중요하다 — 전 항목을 올리면 목록이 소음이 되고 아무도 안 본다.
        "DocumentGroundingReaderPort",
        "StandardRevisionReviewPort",
        "ModelGatewayPort",
        "ModelBudgetLedger",
        "ModelBudgetReservation",
        "EmbeddingResult",
        "AuditSink",
        "ToolPolicyGateway",
        "PolicyProviderPort",
        "ApprovalDecisionReader",
        "SensorPort",
        "RunContext",
        "Observation",
        "PolicySnapshotRef",
        "SubagentRuntimeManifest",
        "FailureEnvelope",
        "ObservabilityEnvelope",
        "HoldoutDatasetRef",
        "EvalBacktestRun",
        "PromotionProposal",
        "RetryPolicy",
        "TimeoutPolicy",
        # PLAN_33 EDD×Loop 합성 계약
        "JudgeVerdict",
        "FeedbackFlywheelEntry",
        "TriggerKind",
        "TriggerSpec",
        "Automation",
        # PLAN_36 LAB-01 노무 아웃소싱 경계
        "LaborerOutsourcingPort",
        # PLAN_32 OKF 지식 인입 경계
        "DocumentRef",
        "IngestStatus",
        "KnowledgeIngestionPort",
        # PLAN_38 9A sec-vision: 이미지 정화 경계
        "ImageSanitizerPort",
        "SanitizedImage",
        # PLAN_47 1.3 온보딩 외부 경계 [D10] — 인증 포트 3종이 소멸하고 둘만 남았다
        "MapSearchPort",
        "MapCandidate",
        "PaymentGatewayPort",
        "PaymentRegistration",
        "PaymentOutcome",
        # 토스 연동(2026-09-04) — 결제창을 열기 전에 클라이언트가 받는 것(벤더·customer key)
        "PaymentSetup",
        "RecurringChargeGatewayPort",
        "PaymentChargeResult",
        "ChargeOutcome",
        # PLAN_49 M1.1 — 인증 디렉터리(가입 직후 tenant 부여). 벤더는 어댑터에 갇힌다.
        "AuthDirectoryPort",
    ):
        assert hasattr(ports, name), f"runtime contract missing: {name}"
    # PLAN_38 audit-persist: AuditSink는 record(entry) 메서드를 가진 durable seam 포트.
    assert hasattr(ports.AuditSink, "record")
    # PLAN_38 9A sec-vision: ImageSanitizerPort.sanitize → SanitizedImage(data/format/width/height).
    assert hasattr(ports.ImageSanitizerPort, "sanitize")
    _assert_exact_fields(ports.SanitizedImage, {"data", "format", "width", "height"})
    # PLAN_38 F-D-3 6.1: ApprovalDecisionReader는 tri-state resume 신호 공급(INV-3).
    assert hasattr(ports.ApprovalDecisionReader, "decision_for_run")
    # PLAN_47 1.3: 지도는 후보를 **여럿** 돌려준다 — 한 건만 주면 그게 곧 확정이 된다 [D3].
    assert hasattr(ports.MapSearchPort, "search")
    _assert_exact_fields(
        ports.MapCandidate,
        {"place_ref", "name", "address", "latitude", "longitude"},
    )
    # 🔒 결제는 boolean 이 아니다 — "카드 거절"과 "PG 장애"는 사용자가 할 일이 다르다.
    assert hasattr(ports.PaymentGatewayPort, "register")
    # PLAN_49 M3: 결제수단 등록은 **구독을 만들지 않는다** (`23` §2.5). `register` 에 빈
    # `plan_ref` 를 넘겨 대신 쓰면 PG 가 그것을 누락 필드로 판정한다 — 계약을 넓혔다.
    assert hasattr(ports.PaymentGatewayPort, "register_method")
    # 토스 연동(2026-09-04): 결제창은 **서버가 파생한** customer key 로 열어야 서버의 빌링키
    # 발급과 같은 고객에 붙는다. 클라이언트가 값을 고르면 남의 테넌트로 등록하는 길이 생긴다.
    assert hasattr(ports.PaymentGatewayPort, "setup")
    _assert_exact_fields(ports.PaymentSetup, {"vendor", "customer_key"})
    # 🔒 인가 없는 어댑터가 포트를 만족한다고 착각하지 않도록 이름을 고정한다.
    assert hasattr(ports.AuthDirectoryPort, "assign_tenant")
    # 🔴 **이름만으로는 부족하다** (2026-08-17 · F0). `store_id` 가 계약에서 빠지면 직원
    #    토큰이 매장을 주장하지 못하고, `schedules._self_access` 의
    #    `identity.store_id != store_id` 에서 **전원이 403** 이 된다. DB 에는 옳은 멤버십이
    #    있는데 토큰만 모르는 상태라, 실패가 인가 결함이 아니라 "화면이 안 나온다"로 보인다.
    #    `hasattr` 는 그 삭제를 통과시키므로 파라미터 이름을 직접 센다.
    # 🔴 **`subject` 이지 `actor_id` 가 아니다** (PLAN_63 Phase B · 2026-09-04). 이 계약이
    #    필요로 하는 것은 **공급자 계정 id** 인데, 종전 이름은 `actor_id` 였고 호출자는
    #    `users.id` 를 넘겼다. 그것이 통한 이유는 Supabase 사용자 id 가 UUID 라 두 값이
    #    **우연히 같았기** 때문이다. Identity Platform 의 `localId` 는 UUID 가 아니므로
    #    둘이 갈라진다([[one-field-two-questions]]).
    assert set(inspect.signature(ports.AuthDirectoryPort.assign_tenant).parameters) == {
        "self",
        "subject",
        "tenant_id",
        "role",
        "store_id",
    }
    assert {member.name for member in ports.PaymentOutcome} == {
        "SUCCEEDED",
        "DECLINED",
        "UNAVAILABLE",
    }
    _assert_exact_fields(
        ports.PaymentRegistration,
        {"outcome", "customer_ref", "decline_reason"},
    )
    # 🔒 토큰 없는 성공으로 게이트가 열리면 다음 청구가 불가능한 유료 구독이 선다.
    assert not ports.PaymentRegistration(outcome=ports.PaymentOutcome.SUCCEEDED).opens_the_gate
    assert ports.PaymentRegistration(
        outcome=ports.PaymentOutcome.SUCCEEDED, customer_ref="cus_1"
    ).opens_the_gate
    assert hasattr(ports.RecurringChargeGatewayPort, "charge")
    assert hasattr(ports.RecurringChargeGatewayPort, "query_charge")
    assert {member.name for member in ports.ChargeOutcome} == {
        "SUCCEEDED",
        "DECLINED",
        "UNKNOWN",
    }


def test_fd2_run_context_substrate_contracts():
    """PLAN_38 F-D-2: ClaimedRun→RunContext 하이드레이션 기질 계약."""
    from dataclasses import fields, is_dataclass

    assert hasattr(ports.SensorPort, "observe")  # capability별 sense seam
    # RunContext: frozen authority + ephemeral claim/model-call identity 운반.
    assert is_dataclass(ports.RunContext)
    _assert_exact_fields(
        ports.RunContext,
        {
            "identity",
            "policy",
            "control",
            "capability",
            "lease_owner",
            "run_version",
            "model_call_id",
            # PLAN_61 Phase 4: 어느 선언으로 무엇에 대해 도는가. 기본 None(하위호환).
            "workflow",
        },
    )
    # WorkflowBinding: 실행 중 선언이 바뀌어도 run 은 안 바뀐다 — 버전을 **함께** 얼린다.
    assert is_dataclass(ports.WorkflowBinding)
    _assert_exact_fields(
        ports.WorkflowBinding,
        {"pattern_id", "declaration_ref", "subject_ref", "standard_refs"},
    )
    _pinned = ports.WorkflowBinding(
        pattern_id="P1",
        declaration_ref="template:cccccccc-1111-1111-1111-111111111111@7",
        subject_ref="store:aaaaaaaa-1111-1111-1111-111111111111",
    )
    assert _pinned.declaration_version == 7
    # 🔒 버전 없는 ref 는 핀이 있는 척만 한다 — 생성자가 막는다.
    with pytest.raises(ValueError):
        ports.WorkflowBinding(
            pattern_id="P1",
            declaration_ref="template:cccccccc-1111-1111-1111-111111111111",
            subject_ref="store:x",
        )
    # 🔒 핀을 **지키는 쪽**이 포트에 있다. 없으면 위 필드는 아무도 읽지 않는 데이터다.
    assert hasattr(ports.WorkPlanRepositoryPort, "find_pinned")
    # 🔒 카탈로그 포트는 **관대한 쪽과 엄격한 쪽**이 갈린다. 모르는 업종은 빈 튜플이어야
    #    하고(기준 0 이 정상 상태다), 그 관용이 사라지면 신규 매장 등록이 fail-closed 된다.
    assert hasattr(ports.IndustryDefaultsPort, "supported_industries")
    assert hasattr(ports.IndustryDefaultsPort, "load")
    # 🔒 선언과 근거는 **한 호출**이다. 갈라 두면 선언만 있고 근거가 없는 항목이 생기고,
    #    그것은 화면에 보이는데 아무 말도 못 하는 M0 항목이 된다.
    assert hasattr(ports.WorkPlanWriterPort, "plant")
    preserve = inspect.signature(ports.WorkPlanWriterPort.plant).parameters[
        "preserve_initial_effective_from"
    ]
    assert preserve.kind is inspect.Parameter.KEYWORD_ONLY
    assert preserve.default is False
    # 🔒 관측 근거를 남기는 쪽은 **새 행을 썼는지**를 답해야 한다 — 표가 append-only 라
    #    매일 도는 Job 이 같은 값을 매일 남기면 어느 것이 지금 값인지 모르게 된다.
    assert hasattr(ports.GroundingWriterPort, "record_observed")
    assert hasattr(ports.ObservationSeriesPort, "minutes_from_due")
    # 🔒 확인도 철회도 **사건**이다 — 표가 append-only 라 철회를 삭제로 못 한다.
    assert hasattr(ports.StandardConfirmationPort, "record")
    assert hasattr(ports.ConfirmationCandidatesPort, "pending")
    # 🔒 **보냈다와 닿았다는 다른 사실이다.** 한 호출로 합치면 도달 확인이라는 개념이
    #    사라지고, 분쟁에서 필요한 것은 정확히 그 두 번째 시각이다.
    assert hasattr(ports.DeclarationDistributionPort, "record")
    assert hasattr(ports.DeclarationDistributionPort, "mark_reached")
    # 🔒 개정된 문서로 **좁혀서** 묻는다 — 테넌트 전체를 훑으면 개정 한 건에 표 전체를
    #    읽게 되고, 그 비용은 코퍼스가 자랄수록 조용히 커진다.
    assert hasattr(ports.DocumentGroundingReaderPort, "spans_for_documents")
    assert hasattr(ports.StandardRevisionReviewPort, "open_reviews")
    # 🔒 근거는 `(tenant, template, version, item)` 에 FK 로 붙는다 — 버전을 빼면
    #    어느 판의 항목인지 정할 수 없고, 그 실패는 INSERT 시점의 외래키 위반이다.
    assert {f.name for f in fields(ports.WorkItemRef)} == {
        "template_id",
        "template_version",
        "item_id",
    }
    # Observation: sense 산출 DTO.
    assert is_dataclass(ports.Observation)
    assert {"capability", "summary_ref", "signals"} <= {f.name for f in fields(ports.Observation)}
    # RuntimeState는 durable full policy snapshot과 capability를 함께 운반한다.
    _assert_exact_fields(
        ports.RuntimeState,
        {
            "run_id",
            "run_version",
            "status",
            "identity",
            "control",
            "policy",
            "termination_reason",
            "capability",
            # PLAN_61 Phase 4: run 이 시작 시점에 얼린 결속. durable 행에서 적재한다 —
            # 🔴 등록부를 조인해 읽으면 진행 중 run 이 새 버전을 따라간다.
            "workflow",
            "stop_requested_at",
            "stop_reason",
            "stop_requested_by",
            "stop_requested_run_version",
            "stop_consumed_at",
        },
    )
    state_hints = get_type_hints(ports.RuntimeState)
    assert set(get_args(state_hints["policy"])) == {ports.PolicySnapshot, type(None)}

    # 신규 agentic run 생성은 authenticated identity + full snapshot을 원자 입력으로 받는다.
    assert hasattr(ports.RunStateStore, "create")
    create_hints = get_type_hints(ports.RunStateStore.create)
    assert create_hints["identity"] is ports.RuntimeIdentity
    assert create_hints["policy"] is ports.PolicySnapshot
    assert create_hints["scope"] is ports.TenantScope
    assert create_hints["return"] is ports.RuntimeState


def test_knowledge_ingestion_port_contract_matches_plan_32():
    """PLAN_32 §2.1: 인입 lifecycle 계약 — enqueue/status/delete/reindex + 값객체."""
    for method in ("enqueue", "status", "delete", "reindex"):
        assert hasattr(ports.KnowledgeIngestionPort, method)
    assert is_dataclass(ports.DocumentRef)
    _assert_exact_fields(
        ports.DocumentRef,
        {
            "tenant_id",
            "scope",
            "doc_id",
            "storage_key",
            "content_type",
            "content_hash",
            "source_type",
            "trust_level",
            "review_status",
            "sensitivity",
            "uploader_actor_id",
            "uploader_role",
            "store_id",
            "uploader_context",
            # 결정 (c) 2026-08-18 — 매장별 **용량** 상한을 걸려면 크기를 실어야 한다.
            # 개수는 행을 세면 되지만 용량은 셀 근거가 없었다(`0083` 마이그레이션).
            "size_bytes",
        },
    )
    # DocStatus 7값 매핑(LightRAG lifecycle) + 파기 lifecycle 2값(#7 full lifecycle —
    # delete는 행 즉시 삭제가 아니라 purge_pending→purging→행 제거로 KP 인덱스까지 파기).
    assert {s.value for s in ports.IngestStatus} == {
        "pending",
        "parsing",
        "analyzing",
        "processing",
        "preprocessed",
        "processed",
        "failed",
        "purge_pending",
        "purging",
    }


def test_laborer_outsourcing_port_has_handoff():
    """LAB-01: 자격 필요 행위 위임 경계(R4 자동제출 금지) — handoff 메서드 계약."""
    assert hasattr(ports.LaborerOutsourcingPort, "handoff")


def test_sales_source_and_business_verification_contracts_match_plan_02():
    """PLAN_02 §5.3·§9-11: POS 매출 수집 seam + 국세청 사업자검증 DTO 계약(실 배선은 Phase 2)."""
    from src.domain.value_objects.driver_data import (
        BusinessRegistrationCheck,
        SalesLine,
        SalesSnapshot,
    )

    _assert_exact_fields(
        SalesLine,
        {"menu_id", "units_sold", "amount_krw", "source_row_id", "business_date"},
    )
    _assert_exact_fields(
        SalesSnapshot,
        {
            "tenant_id",
            "source",
            "period_start",
            "period_end",
            "total_sales_krw",
            "lines",
            "currency",
            "captured_at",
            "raw_ref",
            "source_url",
            "store_id",
        },
    )
    # 사업자검증: fail-closed 입력 DTO(진위 valid + 사업상태 + 개별 일치 여부).
    _assert_exact_fields(
        BusinessRegistrationCheck,
        {
            "b_no",
            "valid",
            "business_status",
            "representative_match",
            "start_date_match",
            "source_url",
            "tenant_id",
        },
    )


def test_runtime_value_objects_are_real_types():
    """Runtime/privacy/tool contracts expose typed fields instead of Any aliases."""
    assert is_dataclass(ports.RuntimeIdentity)
    assert is_dataclass(ports.RuntimeControlKnobs)
    assert is_dataclass(ports.PolicySnapshot)
    assert is_dataclass(ports.PrivacyDecision)
    assert is_dataclass(ports.OKFSearchResult)
    assert is_dataclass(ports.ModelRequest)
    assert is_dataclass(ports.ToolCallEnvelope)

    assert {tier.value for tier in ports.ActionRiskTier} == {"R0", "R1", "R2", "R3", "R4"}
    _assert_exact_fields(
        ports.ModelRequest,
        {
            "request_id",
            "identity",
            "purpose",
            "data_class",
            "pii_categories",
            "consent_refs",
            "legal_basis",
            "redaction_profile",
            "trace_policy",
            "eval_sampling_policy",
            "retention_class",
            "provider_allowlist",
            "model_policy_version",
            "prompt_ref",
            "payload_refs",
            "privacy_decision",
            "raw_payload",
            "output_schema_ref",
            "context_projection",
            # PLAN_31 §8.2 [T4-F8]: 프롬프트 캐시 프로파일(Phase 2 활용, 기본 none)
            "cache_profile",
            "temperature",
            "top_p",
            "seed",
            "replay_semantics",
            "model_route",
            # PLAN_46 Phase 3B [F-11]: 도구 스키마는 "메시지"가 아니라 호출의 권위 축이다.
            # 이름만 실어 보내면 ReAct 루프가 도구 호출을 영원히 기다린다(실측).
            "tool_schemas",
            "lease_owner",
            "run_version",
        },
    )
    # cache_profile은 typed Literal admission
    assert set(get_args(get_type_hints(ports.ModelRequest)["cache_profile"])) == {
        "full",
        "prefix_only",
        "none",
    }
    assert set(get_args(get_type_hints(ports.ModelRequest)["replay_semantics"])) == {
        "semantic",
        "byte_deterministic",
    }
    # PLAN_46 Phase 3: "review" = 근거 대조 전용 frozen 슬롯. identity 모델과 달라야 한다
    # (같은 모델이 자기 판정을 검토하면 통과율만 오른다 — 도너 설계서 7.1).
    # dm1(D2-2): "decision" = Decisions API 전용 슬롯. DecisionModelPort 만 이 라우트를 받는다.
    assert set(get_args(get_type_hints(ports.ModelRequest)["model_route"])) == {
        "identity",
        "embedding",
        "review",
        "decision",
    }
    # purpose Literal — PLAN_32A P2로 okf_ingest 추가(vision/캡션도 gateway 경계 경유). 계약 고정.
    assert set(get_args(get_type_hints(ports.ModelRequest)["purpose"])) == {
        "manager_intake",
        "manual_check",
        "grant_match",
        "grant_draft",
        "schedule_explain",
        "support_reply",
        "margin_explain",
        "review_reply",
        "campaign_preview",
        "store_monitor",
        "demand_forecast",
        "order_proposal",
        "eval",
        "okf_ingest",
        # PLAN_58 Phase 2 — 대화 표면. 🔒 `margin_explain` 을 빌리지 않은 이유는
        # `value_objects/model.py` 에 적었다(목적을 빌리면 감사가 그 기능의 것이 된다).
        "assistant_query",
    }
    _assert_exact_fields(
        ports.ToolCallEnvelope,
        {
            "tool_call_id",
            "identity",
            "tool_name",
            "category",
            "action_risk_tier",
            "args_schema_ref",
            "arguments",
            "idempotency_key",
            "policy_version",
            "input_schema_hash",
            "input_payload_ref",
            "requested_at",
            "evidence_refs",
        },
    )
    _assert_exact_fields(
        ports.ToolDecision,
        {
            "kind",
            "reason",
            "preview_ref",
            "required_approval_role",
            "audit_ref",
            "rate_limit_key",
            "sanitizer_policy_ref",
            "output_schema_hash",
            "degraded_reason",
            "reason_code",
        },
    )
    _assert_exact_fields(
        ports.ToolResult,
        {
            "tool_call_id",
            "success",
            "payload_ref",
            "error",
            "trusted_projection",
            "provenance_refs",
        },
    )
    _assert_exact_fields(
        ports.OKFSearchResult,
        {
            "concept_id",
            "tenant_id",
            "scope",
            "title",
            "snippet",
            "citation_ref",
            "source_url",
            "source_type",
            "trust_level",
            "review_status",
            "sensitivity",
            "injection_policy",
            "ttl_days",
            "stale",
            "score",
        },
    )
    # PLAN_31 T0-1: injection_policy는 typed Literal admission(PLAN_28 §7 vocabulary)
    assert set(get_args(get_type_hints(ports.OKFSearchResult)["injection_policy"])) == {
        "allow",
        "sanitize",
        "quarantine",
        "block",
    }
    # PLAN_31 T0-3: notify 발송이 ToolCallEnvelope.category(syscall boundary)를 통과
    assert "notify" in set(get_args(get_type_hints(ports.ToolCallEnvelope)["category"]))


def test_runtime_identity_matches_spec_and_plan_01_required_fields():
    """RuntimeIdentity must carry actor, trace, and pinned version refs for replay/audit."""
    _assert_exact_fields(
        ports.RuntimeIdentity,
        {
            "tenant_id",
            "store_id",
            "actor_id",
            "actor_role",
            "session_id",
            "thread_id",
            "run_id",
            "trace_id",
            "event_id",
            "idempotency_key",
            "graph_version",
            "executable_digest",
            "prompt_version",
            "agent_version",
            "model_name",
            "tool_registry_version",
            "model_policy_version",
            "policy_version",
            "okf_commit_sha",
            "ruleset_version",
            # PLAN_31 §8.2 [T10-F3·T11-F4]: 인가 유형 (SPEC §5.5.1)
            "auth_type",
            "caller_actor_id",
            "authority_context",
        },
    )
    # auth_type은 typed Literal (on_behalf_of=채널 대리 / platform_service_account=고정 credential)
    assert set(get_args(get_type_hints(ports.RuntimeIdentity)["auth_type"])) == {
        "on_behalf_of",
        "platform_service_account",
    }


def test_runtime_control_knobs_cover_budget_timeout_and_termination_contracts():
    """Budget and timeout guards are active contract fields, not later implementation notes."""
    _assert_exact_fields(
        ports.RuntimeControlKnobs,
        {
            "max_turns",
            "step_budget",
            "token_budget",
            # PLAN_31 §8.2: timeout 2종은 TimeoutPolicy로 이동, retry_policy는 RetryPolicy로 승격
            "retry_policy",
            "timeout_policy",
            "concurrent_input_policy",
            "hitl_checkpoint",
            "max_subagents",
            "max_tool_calls",
            "max_no_progress_turns",
            "max_repeated_tool_calls",
            "max_runtime_ms",
            "max_action_risk_tier",
            "termination_reason",
        },
    )
    # RetryPolicy/TimeoutPolicy는 구조화 dataclass (PLAN_31 §8.2 [T1-F1·F8·T11-F2])
    assert is_dataclass(ports.RetryPolicy)
    assert is_dataclass(ports.TimeoutPolicy)
    _assert_exact_fields(
        ports.RetryPolicy,
        {
            "max_retries",
            "backoff_ms",
            "backoff_multiplier",
            "retry_on",
        },
    )
    _assert_exact_fields(
        ports.TimeoutPolicy,
        {
            "wall_clock_timeout_ms",
            "per_tool_timeout_ms",
            "idle_timeout_ms",
            "hitl_approval_timeout_ms",
        },
    )
    # retry_on 기본값 = transient failure_class만 (결정적 실패 제외 → 버그 은폐 방지) [T1-F1]
    assert ports.RetryPolicy().retry_on == ("provider_error", "timeout")
    # concurrent_input_policy는 typed double-texting 정책 [T11-F7]
    assert set(get_args(get_type_hints(ports.RuntimeControlKnobs)["concurrent_input_policy"])) == {
        "enqueue",
        "reject",
        "interrupt",
    }
    assert ports.RuntimeControlKnobs().concurrent_input_policy == "enqueue"
    assert {reason.value for reason in ports.TerminationReason} == {
        "completed",
        "failed",
        "timed_out",
        "budget_exhausted",
        "cancelled",
        "approval_rejected",
        "policy_denied",
        "model_blocked",
        "policy_drift",  # F-D-4 ①: preview↔execution 정책 드리프트 집행 거부
        "version_unavailable",
        # PLAN_33 (EDD×Loop) 정지 3중 중 무진전/오실레이션 축
        "no_progress",
        "stalled",
        # PLAN_61 Phase 9.5: 업무 엔진이 완주했으나 단정하지 못했다 — 사람이 기준을
        # 확인해야 한다. 🔴 `completed` 와 갈라 두는 것이 요점이다(집행 없음은 같지만
        # 뜻이 정반대다). `waiting_approval` 이 아닌 이유는 enum 주석 참조.
        "needs_confirmation",
    }


def test_tool_decision_kind_matches_spec_exactly():
    expected = {
        "DENY",
        "EXECUTE_SYNC",
        "STAGE_AND_INTERRUPT",
        "ENQUEUE_OUTBOX_AFTER_APPROVAL",
        "DEGRADE",
    }
    assert set(get_args(get_type_hints(ports.ToolDecision)["kind"])) == expected


def test_policy_snapshot_matches_phase_1_static_registry_contract():
    _assert_exact_fields(
        ports.PolicySnapshot,
        {
            "tenant_id",
            "snapshot_hash",
            "policy_version",
            "tool_registry_version",
            "model_policy_version",
            "tool_policy_version",
            "budget_policy_version",
            "approval_policy_version",
            "allowed_tools",
            "allowed_models",
            "approval_thresholds",
            "autonomy_limits",
            "budget_caps",
            "trace_retention_policy",
            "data_classification_policy_ref",
            "redaction_policy_ref",
            "trace_policy_ref",
            "delegation_policy_ref",
            "delegation_policy_version",
            "delegation_policy_hash",
            "compiled_authorization_digest",
            "revocation_epoch",
            # PLAN_54 C3 Phase 2 — 컴파일된 위임 **내용**. v3 는 정체(ref·version·hash·
            # digest)만 얼렸고, 그래서 점주가 적은 "절대 금지" 가 실행 게이트에 닿지
            # 않았다. `forbidden_actions` 는 권위이고, `allowed_a0_actions` 는 실리되
            # 아직 아무것도 열지 않는다(Phase 3·4 소유).
            "forbidden_actions",
            "allowed_a0_actions",
            "provider_allowlist",
            "embedding_provider",
            "embedding_model",
            # PLAN_46 Phase 3 — 근거 대조 슬롯. 미설정이면 게이트웨이가 review 호출을
            # 차단한다(identity로 조용히 되돌아가지 않는다).
            "review_provider",
            "review_model",
        },
    )


def test_privacy_decision_is_a_typed_contract():
    _assert_exact_fields(
        ports.PrivacyDecision,
        {
            "decision_id",
            "request_id",
            "purpose",
            "data_class",
            "allowed_provider_transfer",
            "redaction_profile",
            "trace_policy",
            "legal_basis",
            "consent_refs",
            "policy_version",
            "data_classification_row_id",
            "data_classification_policy_ref",
            "reason",
        },
    )


def test_policy_snapshot_ref_matches_plan_27_section_4_5():
    """PLAN_31 T0-2: async/model/tool/eval carrier가 운반할 frozen freeze ref(PLAN_27 §4.5)."""
    assert is_dataclass(ports.PolicySnapshotRef)
    _assert_exact_fields(
        ports.PolicySnapshotRef,
        {
            "tenant_id",
            "snapshot_hash",
            "policy_version",
            "tool_registry_version",
            "model_policy_version",
            "tool_policy_version",
            "budget_policy_version",
            "approval_policy_version",
            "data_classification_policy_ref",
            "redaction_policy_ref",
            "trace_policy_ref",
            "delegation_policy_ref",
            "delegation_policy_version",
            "delegation_policy_hash",
            "compiled_authorization_digest",
            "revocation_epoch",
        },
    )


def test_policy_snapshot_ref_rejects_invented_delegation_authority():
    from dataclasses import asdict

    import pytest

    from test.builders import make_policy_snapshot_ref

    valid = asdict(make_policy_snapshot_ref())
    with pytest.raises(ValueError, match="delegation_policy_hash"):
        ports.PolicySnapshotRef(**{**valid, "delegation_policy_hash": "legacy-default"})
    with pytest.raises(ValueError, match="revocation_epoch"):
        ports.PolicySnapshotRef(**{**valid, "revocation_epoch": -1})


def test_the_approved_outbox_port_is_read_only():
    """PLAN_70 4.14 (D-55): 에이전트 경로의 outbox 포트는 조회만 한다.

    `SideEffectJob` 과 `Outbox.enqueue` 는 지웠다. outbox 행은 점주 승인 트랜잭션이 만들고,
    에이전트에는 쓰기 수단을 주지 않는다. 쓰기 메서드가 이 포트에 다시 생기면 에이전트가 자기
    행동을 승인하는 구멍이 열린다.
    """
    methods = {name for name in vars(ports.ApprovedOutboxRef) if not name.startswith("_")}
    assert methods == set(), f"포트에 공개 메서드가 있다: {sorted(methods)}"
    assert callable(vars(ports.ApprovedOutboxRef)["__call__"])
    assert not hasattr(ports, "Outbox")
    assert not hasattr(ports, "SideEffectJob")


def test_port_aliases_are_real_types():
    """PLAN_38 F-K: DeliveryResult 별칭이 실제 도메인 타입(Any 아님).

    DeliveryResult는 런타임 import(notify use case가 의존). contract-first 계약이 Any로 퇴화하면
    Protocol/mypy 검증력 상실. (PendingWrite/Actor 별칭 단언은 `ApprovalGate` 포트와 함께
    2026-10-07 PLAN_70 에서 지웠다.)
    """
    import typing

    from src.domain.value_objects.driver_data import DeliveryResult

    # DeliveryResult: 런타임 동일성(3개 notify use case가 ports에서 import).
    assert ports.DeliveryResult is DeliveryResult
    assert typing.get_type_hints(ports.NotifyPort.send)["return"] is DeliveryResult
    from src.domain.agents.interfaces.notifier import NotifierPort

    assert typing.get_type_hints(NotifierPort.send)["return"] is DeliveryResult


def test_subagent_lifecycle_contracts_match_plan_27_task_7():
    """PLAN_31 T0-4: subagent 격리/failure 계약(PLAN_27 §5 Task 7 Step 2/3).

    `BudgetLedger` 는 호출처가 없어 2026-10-07 PLAN_70 에서 지웠다(예산 한도는
    `RunContextResolver` 가 frozen 정책에서 복원하고, 모델 호출 예산은 `ModelBudgetLedger` 가
    예약·정산한다).
    """
    assert is_dataclass(ports.SubagentRuntimeManifest)
    assert is_dataclass(ports.FailureEnvelope)
    _assert_exact_fields(
        ports.SubagentRuntimeManifest,
        {
            "subagent_id",
            "parent_run_id",
            "parent_step_id",
            "identity",
            "allowed_tools",
            "max_action_risk_tier",
            "vfs_root",
            "memory_write_policy",
            "compaction_redaction_profile",
            "budget_slice_ref",
            # PLAN_31 §8.1 채택 — PLAN_27 Task 7 T3/T4 proposed extension
            "description",
            "input_schema_ref",
            "output_schema_ref",
            "execution_mode",
            "retention_policy",
        },
    )
    # PLAN_31 T3-F3: execution_mode는 inline(현재)·async(Phase 2 후보) typed
    assert set(get_args(get_type_hints(ports.SubagentRuntimeManifest)["execution_mode"])) == {
        "inline",
        "async",
    }
    # PLAN_31 T4-F6: VFS terminal 처리 방침 typed
    assert set(get_args(get_type_hints(ports.SubagentRuntimeManifest)["retention_policy"])) == {
        "delete_on_terminal",
        "archive_30d",
        "archive_policy_ref",
    }
    _assert_exact_fields(
        ports.FailureEnvelope,
        {
            "failure_class",
            "retryable",
            "retry_count",
            "degraded_mode",
            "child_run_id",
            "termination_candidate",
        },
    )
    assert set(get_args(get_type_hints(ports.SubagentRuntimeManifest)["memory_write_policy"])) == {
        "never",
        "propose_only",
    }
    assert set(get_args(get_type_hints(ports.FailureEnvelope)["failure_class"])) == {
        "provider_error",
        "storage_error",
        "tool_error",
        "policy_denied",
        "timeout",
        "budget_exhausted",
        "version_unavailable",
    }


def test_observability_envelope_matches_plan_29_section_5():
    """PLAN_31 T7-F1: sink-facing ObservabilityEnvelope를 ports 패키지에 materialize.

    canonical 출처 PLAN_29 §5 코드블록(35필드). proposed policy_event_ref는 제외(미확정).
    """
    assert is_dataclass(ports.ObservabilityEnvelope)
    _assert_exact_fields(
        ports.ObservabilityEnvelope,
        {
            "trace_id",
            "span_id",
            "parent_span_id",
            "traceparent",
            "run_id",
            "session_id",
            "tenant_id",
            "store_id",
            "actor_id",
            "actor_role",
            "capability",
            "event_seq",
            "event_name",
            "span_kind",
            "started_at",
            "ended_at",
            "service_name",
            "service_version",
            "deployment_env",
            "graph_version",
            "prompt_version",
            "agent_version",
            "model_name",
            "tool_registry_version",
            "model_policy_version",
            "policy_snapshot_hash",
            "data_class",
            "redaction_profile",
            "redaction_policy_ref",
            "trace_policy_ref",
            "retention_class",
            "payload_ref",
            "payload_ref_acl",
            "cost_ref",
            "eval_ref",
        },
    )
    # proposed(미확정) 필드는 포함되지 않아야 한다 (PLAN_29 §5 / PLAN_31 T9-F7)
    assert "policy_event_ref" not in _field_names(ports.ObservabilityEnvelope)


def test_eval_contracts_match_plan_11_section_8():
    """PLAN_31 §8.1 + PLAN_11 §8 [T8-F8]: eval/promotion 계약 6종 materialize.

    필드 SSOT는 PLAN_11 §132-136(PLAN_28 §2·§6 참조). RollbackTarget은 이 묶음 제외
    (PLAN_27 Task 6~7과 함께 관리). 동작 테스트는 PLAN_11까지 awaiting_impl 유지.
    """
    for name in (
        "HoldoutDatasetRef",
        "EvalBacktestRun",
        "PromotionProposal",
    ):
        assert is_dataclass(getattr(ports, name)), f"eval contract not a dataclass: {name}"

    _assert_exact_fields(
        ports.HoldoutDatasetRef,
        {
            "sha_ref",
            "capability",
            "tenant_scope",
        },
    )
    _assert_exact_fields(
        ports.EvalBacktestRun,
        {
            "run_id",
            "baseline_window",
            "evaluator_version",
        },
    )
    _assert_exact_fields(
        ports.PromotionProposal,
        {
            "identity",
            "policy_snapshot_ref",
            "proposed_tier",
        },
    )
    # PromotionProposal은 원 run replay용 RuntimeIdentity·PolicySnapshotRef carry (PLAN_11 §136)
    assert get_type_hints(ports.PromotionProposal)["identity"] is ports.RuntimeIdentity
    assert get_type_hints(ports.PromotionProposal)["policy_snapshot_ref"] is ports.PolicySnapshotRef
    # RollbackTarget은 이 eval 묶음에 포함되지 않는다 (PLAN_28 §6 — PLAN_27 Task 6~7 관리)
    assert not hasattr(ports, "RollbackTarget")


def test_token_budget_soft_cap_field():
    """PLAN_31 §8.2 [T9-F2]: soft/hard cap 분리 — warning_threshold_pct(soft-cap alerting)."""
    _assert_exact_fields(
        ports.TokenBudget,
        {
            "max_input_tokens",
            "max_output_tokens",
            "max_cost_krw",
            "warning_threshold_pct",
        },
    )


def test_model_usage_typeddict_replaces_placeholder():
    """PLAN_31 §8.2 / PLAN_27 Task 4 [T9-F5]: ModelResult.usage를 typed TypedDict로 격상.

    기존 dict[str, Any] placeholder → ModelUsage(input_tokens·output_tokens·model_name·
    latency_ms·estimated_cost_krw). cost/관측 집계의 단일 형상.
    """
    assert hasattr(ports, "ModelUsage"), "ModelUsage TypedDict missing"
    assert set(ports.ModelUsage.__annotations__) == {
        "input_tokens",
        "output_tokens",
        "model_name",
        "latency_ms",
        "estimated_cost_krw",
        "usage_provenance",
        "usage_estimator_version",
    }
    assert ports.ModelUsage.__required_keys__ == frozenset(ports.ModelUsage.__annotations__)
    assert ports.ModelUsage.__optional_keys__ == frozenset()
    # ModelResult.usage가 ModelUsage로 타이핑됨 (Any placeholder 제거)
    assert get_type_hints(ports.ModelResult)["usage"] is ports.ModelUsage
    _assert_exact_fields(
        ports.EmbeddingResult,
        {
            "request_id",
            "decision",
            "vector",
            "usage",
            "reason",
        },
    )
    assert get_type_hints(ports.EmbeddingResult)["usage"] is ports.ModelUsage
    assert hasattr(ports.ModelGatewayPort, "embed")


def test_agent_decision_and_context_projection_contracts_are_exact_and_frozen():
    """PLAN_39 M1.1/M1.2: model output and projected context are typed contracts."""
    _assert_exact_fields(
        ports.AgentDecision,
        {"action", "tool_name", "arguments", "evidence_refs", "reason", "uncertainty"},
    )
    assert ports.AgentDecision.__dataclass_params__.frozen is True
    assert set(get_args(get_type_hints(ports.AgentDecision)["action"])) == {
        "NO_ACTION",
        "USE_TOOL",
    }
    assert set(get_args(get_type_hints(ports.AgentDecision)["uncertainty"])) == {
        "low",
        "medium",
        "high",
        "unknown",
    }
    _assert_exact_fields(
        ports.ContextFact,
        {
            "fact_ref",
            "text",
            "citation_ref",
            "data_class",
            "trust_level",
            "contains_pii",
        },
    )
    _assert_exact_fields(
        ports.AgentContextProjection,
        {
            "capability",
            "summary_ref",
            "facts",
            "citation_refs",
            "candidate_tools",
            "selected_refs",
            "dropped_refs",
            "blocked_count",
            "estimated_input_tokens",
            "estimator_version",
        },
    )
    assert ports.AgentContextProjection.__dataclass_params__.frozen is True
    assert "output_schema_ref" in _field_names(ports.ModelRequest)
    assert "structured_output" in _field_names(ports.ModelResult)
    assert get_type_hints(ports.ModelResult)["structured_output"] == (ports.AgentDecision | None)


def test_model_budget_ledger_contract_is_atomic_reserve_then_settle():
    _assert_exact_fields(ports.ModelBudgetReservation, {"allowed", "reason"})
    assert ports.ModelBudgetReservation.__dataclass_params__.frozen is True
    assert hasattr(ports.ModelBudgetLedger, "reserve")
    assert hasattr(ports.ModelBudgetLedger, "settle")
    assert "estimator_version" in inspect.signature(ports.ModelBudgetLedger.reserve).parameters


def test_edd_loop_synthesis_contracts_match_plan_33():
    """PLAN_33 EDD×Loop 합성 계약 — 게이트 3종·judge verdict·평가계약·환류·Automations.

    형상(필드/enum)만 ports 패키지가 소유. 임계·calibration·promotion 동작은 PLAN_11,
    정지 강제 배선은 PLAN_27, sink 운영은 PLAN_29. 동작 테스트는 owning PLAN 착수까지 별도.
    """
    # LLM-Judge = 카테고리별 go/no_go(bool) + 사유 누적 (rubric 점수 아님)
    assert is_dataclass(ports.JudgeVerdict)
    _assert_exact_fields(
        ports.JudgeVerdict,
        {
            "verdict",
            "category",
            "reason",
            "evaluator_version",
            "run_id",
            "trace_id",
        },
    )
    assert set(get_args(get_type_hints(ports.JudgeVerdict)["verdict"])) == {"go", "no_go"}

    # 실패→golden dataset 환류 (3단계 게이트: traces are not automatically datasets)
    assert is_dataclass(ports.FeedbackFlywheelEntry)
    _assert_exact_fields(
        ports.FeedbackFlywheelEntry,
        {
            "source_run_id",
            "target_dataset_ref",
            "inputs_ref",
            "outputs_ref",
            "correction_ref",
            "sme_approved",
            "redaction_applied",
            "assertion_eval_passed",
            "promotion_status",
        },
    )
    assert set(get_args(get_type_hints(ports.FeedbackFlywheelEntry)["promotion_status"])) == {
        "candidate",
        "promoted",
        "rejected",
    }

    # Automations(스케줄/이벤트/goal)
    assert {k.value for k in ports.TriggerKind} == {"schedule", "event", "goal"}
    assert is_dataclass(ports.TriggerSpec)
    assert is_dataclass(ports.Automation)
    _assert_exact_fields(
        ports.TriggerSpec,
        {
            "trigger_id",
            "kind",
            "capability",
            "cron_expr",
            "event_name",
            "goal_ref",
            "policy_snapshot_ref",
        },
    )
    _assert_exact_fields(
        ports.Automation,
        {
            "automation_id",
            "identity",
            "trigger",
            "max_action_risk_tier",
            "enabled",
        },
    )
    # TriggerSpec는 발동 시 frozen policy carry (replay 일관, PLAN_27 §4.5 패턴)
    assert get_type_hints(ports.TriggerSpec)["policy_snapshot_ref"] is ports.PolicySnapshotRef


def test_model_result_carries_a_tool_call_channel():
    """PLAN_45 Phase 3.1: ReAct 도구 호출이 게이트웨이 경계를 지날 자리.

    도너 deepagents는 ReAct 루프다. 모델이 도구 호출을 돌려주지 못하면 툴이 한 번도
    발화하지 않는다. 우회(provider 직접 호출)는 privacy·예산·감사를 건너뛰므로,
    도구 호출도 `ModelGatewayPort` **하나**를 지나게 계약을 넓혔다.

    기본값이 `()`라는 점이 계약의 절반이다 — BLOCK 경로들이 이 기본값을 그대로 두므로
    차단된 호출은 도구 호출을 실을 수 없다(fail-closed).
    """
    assert hasattr(ports, "ModelToolCall"), "ModelToolCall missing"
    assert is_dataclass(ports.ModelToolCall)
    _assert_exact_fields(ports.ModelToolCall, {"name", "arguments", "call_id"})

    assert "tool_calls" in _field_names(ports.ModelResult)
    tool_calls = next(f for f in fields(ports.ModelResult) if f.name == "tool_calls")
    assert tool_calls.default == (), "차단 경로가 기본값으로 fail-closed 해야 한다"


def test_hq_work_plan_authoring_port_binds_review_and_publication():
    """PLAN_66 HQ-01: publication uses a sealed review, never a replacement body."""
    signatures = {
        "head": {"self", "identity", "store_id", "operation_kind"},
        "source": {"self", "identity", "template_id", "version"},
        "create": {"self", "identity", "draft_id", "store_id", "body", "expected_base_version"},
        "get": {"self", "identity", "draft_id"},
        "publication": {"self", "identity", "draft_id"},
        "edit": {"self", "identity", "draft_id", "expected_revision", "body"},
        "review": {
            "self",
            "identity",
            "draft_id",
            "expected_revision",
            "expected_body_digest",
            "effective_from",
            "notification_store_ids",
            "in_flight_policy",
            "expected_impact_digest",
            "replacements",
            "switch_reason",
        },
        "publish": {
            "self",
            "identity",
            "draft_id",
            "review_id",
            "expected_draft_revision",
            "expected_review_digest",
            "expected_base_version",
        },
    }
    for method, expected in signatures.items():
        assert (
            set(inspect.signature(getattr(ports.WorkPlanAuthoringPort, method)).parameters)
            == expected
        )
    assert all(
        isinstance(getattr(ports.AuthoringIdentity, name), property)
        for name in ("tenant_id", "actor_id", "role", "store_id")
    )


def test_declaration_inbox_port_separates_recipients_from_actor_receipts():
    signatures = {
        "list_distributions": {"self", "identity", "limit", "cursor"},
        "store_inbox": {"self", "identity", "store_id", "limit", "cursor"},
        "detail": {"self", "identity", "distribution_id", "store_id"},
        "acknowledge": {
            "self",
            "identity",
            "distribution_id",
            "store_id",
            "expected_content_sha256",
        },
        "acknowledgements": {"self", "identity", "distribution_id", "store_id", "limit", "cursor"},
    }
    for method, expected in signatures.items():
        actual = inspect.signature(getattr(ports.DeclarationInboxPort, method))
        assert set(actual.parameters) == expected
    for method in ("list_distributions", "store_inbox", "acknowledgements"):
        actual = inspect.signature(getattr(ports.DeclarationInboxPort, method))
        assert actual.parameters["limit"].default == 50
        assert actual.parameters["cursor"].default is None


def test_plan68_message_receipt_contract_and_atomic_port_surface():
    from src.domain.entities.manager_conversation import MessageAcceptedReceipt

    _assert_exact_fields(
        MessageAcceptedReceipt,
        {
            "message_id",
            "client_message_id",
            "conversation_id",
            "sequence",
            "conversation_version",
            "accepted_at",
            "processing",
        },
    )
    append = inspect.signature(ports.ManagerConversationRepositoryPort.append).parameters
    assert set(append) == {
        "self",
        "message",
        "processing",
        "access",
        "expected_version",
        "idempotency_key",
        "request_hash",
        "now",
    }
    complete = inspect.signature(ports.ManagerMessageProcessingPort.complete).parameters
    assert set(complete) == {
        "self",
        "message_id",
        "access",
        "result",
        "owner",
        "expected_generation",
        "now",
    }
    claim = inspect.signature(ports.ManagerMessageProcessingPort.claim).parameters
    assert "max_attempts" in claim
    assert set(inspect.signature(ports.ManagerMessageProcessingPort.renew).parameters) == {
        "self",
        "message_id",
        "access",
        "owner",
        "expected_generation",
        "now",
        "lease_seconds",
    }


def test_plan68_ports_can_be_imported_first_in_a_fresh_interpreter():
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from src.domain.interfaces.ports import ManagerConversationRepositoryPort",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_plan68_manager_conflict_exception_preserves_existing_import_identity():
    from src.domain.entities.manager_responsibility import ManagerContractConflict
    from src.domain.errors import IllegalTransition
    from src.domain.errors import ManagerContractConflict as CanonicalManagerContractConflict

    assert ManagerContractConflict is CanonicalManagerContractConflict
    assert issubclass(ManagerContractConflict, IllegalTransition)


def test_plan68_attention_admission_contract_preserves_closed_claim_facts():
    from dataclasses import asdict, fields
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from src.domain.entities.wakeup_claim import (
        AttentionRecoveryPolicy,
        WakeupClaim,
        WakeupClaimStatus,
        reserve_attention_recovery,
    )

    assert ports.AttentionRecoveryPolicy is AttentionRecoveryPolicy
    policy = ports.AttentionRecoveryPolicy()
    assert (policy.max_attempts, policy.retry_seconds) == (3, 60)
    assert ports.MAX_ATTENTION_RECOVERY_ATTEMPTS == 20
    assert ports.MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS == 3600
    assert {field.name for field in fields(policy)} == {"max_attempts", "retry_seconds"}
    claim = WakeupClaim(
        str(uuid4()),
        str(uuid4()),
        WakeupClaimStatus.ATTENTION,
        2,
        3,
        None,
        None,
        str(uuid4()),
        "run_failed",
    )
    assert (claim.attention_attempts, claim.attention_retry_at) == (0, None)
    now = datetime(2026, 10, 5, tzinfo=UTC)
    reserved = reserve_attention_recovery(claim, now=now, policy=policy)
    assert reserved.attention_attempts == 1
    assert reserved.attention_retry_at == now + timedelta(seconds=60)
    metadata = {"attention_attempts", "attention_retry_at"}
    assert {k: v for k, v in asdict(reserved).items() if k not in metadata} == {
        k: v for k, v in asdict(claim).items() if k not in metadata
    }
    assert (claim.attention_attempts, claim.attention_retry_at) == (0, None)


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_attempts", 0),
        ("max_attempts", 21),
        ("max_attempts", True),
        ("retry_seconds", 0),
        ("retry_seconds", 3601),
        ("retry_seconds", False),
    ],
)
def test_plan68_attention_admission_contract_rejects_unbounded_policy(field, value):
    from src.domain.errors import InvalidValue

    with pytest.raises(InvalidValue):
        ports.AttentionRecoveryPolicy(**{field: value})


def test_plan68_message_acquire_requires_the_observed_generation():
    parameters = inspect.signature(ports.ManagerMessageProcessingPort.claim_or_renew).parameters
    assert set(parameters) == {
        "self",
        "message_id",
        "access",
        "owner",
        "expected_generation",
        "now",
        "lease_seconds",
        "max_attempts",
    }
    for name in parameters:
        assert parameters[name].default is inspect.Parameter.empty
    assert parameters["expected_generation"].kind is inspect.Parameter.KEYWORD_ONLY
    # Existing direct claim stays separate from observed-generation acquisition.
    assert (
        "expected_generation"
        not in inspect.signature(ports.ManagerMessageProcessingPort.claim).parameters
    )


def test_plan68_message_input_port_requires_current_claim_and_explicit_validation():
    load = inspect.signature(ports.ManagerMessageInputSourcePort.load_claimed).parameters
    assert set(load) == {"self", "message_id", "access", "processor_owner", "generation", "now"}
    validate = inspect.signature(
        ports.ManagerMessageInputSourcePort.validate_interpretation
    ).parameters
    assert set(validate) == {"self", "value", "access", "processor_owner", "now"}
    assert (
        inspect.signature(
            ports.ManagerMessageInputSourcePort.validate_interpretation
        ).return_annotation
        == "datetime"
    )


def test_plan68_repository_actor_is_explicit_and_not_derived_from_audit_events():
    _assert_exact_fields(
        ports.ManagerRepositoryActor,
        {
            "tenant_id",
            "principal_id",
            "principal_kind",
            "authorization_ref",
            "authenticated_at",
            "revocation_epoch",
        },
    )


def test_plan68_next_action_requires_actual_deployment_identity_at_selection():
    from src.domain.entities.manager_next_action import (
        ManagerNextAction,
        validate_manager_next_action_selection,
    )

    proposal = inspect.signature(ManagerNextAction).parameters
    assert proposal["business_capability_ref"].default is None
    for field in (
        "runtime_artifact_ref",
        "compiled_authorization_digest",
        "producer_run_id",
        "producer_run_version",
    ):
        assert proposal[field].default is inspect.Parameter.empty
    context = inspect.signature(validate_manager_next_action_selection).parameters
    for field in (
        "runtime_artifact_ref",
        "executable_digest",
        "model_ref",
        "prompt_ref",
        "compiled_authorization_digest",
    ):
        assert context[field].kind is inspect.Parameter.KEYWORD_ONLY
        assert context[field].default is inspect.Parameter.empty


def test_settlement_setting_contract_uses_the_public_port_surface():
    from src.domain.interfaces.ports import SettlementLedgerStore
    from src.domain.value_objects.settlement import SettlementError

    assert callable(SettlementLedgerStore.read_business_day_cutoff)
    assert callable(SettlementLedgerStore.resolve_expected_cutoff)
    assert callable(SettlementLedgerStore.set_business_day_cutoff)
    assert callable(SettlementLedgerStore.correct_entry)
    assert callable(SettlementLedgerStore.read_range)
    assert SettlementError.READ_LIMIT_EXCEEDED.value == "read_limit_exceeded"


def test_inventory_assignment_uses_the_public_port_surface():
    import inspect

    from src.domain.interfaces.ports import ManagerInventoryPort
    from src.domain.interfaces.ports.manager_inventory import ManagerInventoryPort as Definition

    assert ManagerInventoryPort is Definition
    for method in (ManagerInventoryPort.apportion, ManagerInventoryPort.reallocate):
        assert tuple(inspect.signature(method).parameters) == (
            "self",
            "context",
            "request",
            "tool_call_id",
        )


def test_tax_handoff_packet_uses_the_public_port_surface():
    import inspect

    from src.domain.interfaces.ports import (
        TaxHandoffActor,
        TaxHandoffPacketRepository,
        TaxHandoffSource,
    )
    from src.domain.interfaces.ports.tax_handoff import TaxHandoffActor as ActorDefinition

    assert TaxHandoffActor is ActorDefinition
    assert callable(TaxHandoffSource.load)
    for name in (
        "workspace",
        "store_original",
        "retry_original",
        "get_original",
        "save_recipient",
        "save_policy",
        "revoke_recipient",
        "save_evidence_link",
        "save_evidence_link_change",
        "prepare_packet",
        "get_packet",
        "approve_packet",
        "record_owner_handover",
    ):
        assert callable(getattr(TaxHandoffPacketRepository, name))
    approval = inspect.signature(TaxHandoffPacketRepository.approve_packet).parameters
    assert "expires_at" not in approval
    assert approval["approved_at"].kind is inspect.Parameter.KEYWORD_ONLY
    report = inspect.signature(TaxHandoffPacketRepository.record_owner_handover).parameters
    assert "owner_ref" not in report
    assert report["reported_at"].kind is inspect.Parameter.KEYWORD_ONLY


def test_workflow_standard_checks_use_a_persistence_free_evaluator_port():
    from src.domain.interfaces.ports.store_workflow_evaluator import StoreWorkflowEvaluatorPort

    assert ports.StoreWorkflowEvaluatorPort is StoreWorkflowEvaluatorPort
    parameters = inspect.signature(StoreWorkflowEvaluatorPort.evaluate).parameters
    assert tuple(parameters) == ("self", "definition", "synthetic_inputs", "business_date")
    for name in ("synthetic_inputs", "business_date"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY


def test_workflow_change_sets_use_a_ledger_port_without_model_supplied_versions():
    from src.domain.interfaces.ports.store_workflow_changes import StoreWorkflowChangesPort

    assert ports.StoreWorkflowChangesPort is StoreWorkflowChangesPort
    record = inspect.signature(StoreWorkflowChangesPort.record).parameters
    # Base active/control versions are read by the adapter under lock, never passed in.
    assert not {"base_active_revision", "base_control_version"} & set(record)
    assert tuple(record)[:4] == ("self", "identity", "store_id", "workflow_id")
    assert all(record[name].kind is inspect.Parameter.KEYWORD_ONLY for name in tuple(record)[4:])
    for method in (StoreWorkflowChangesPort.cancel, StoreWorkflowChangesPort.undo):
        parameters = inspect.signature(method).parameters
        assert tuple(parameters) == (
            "self",
            "identity",
            "store_id",
            "workflow_id",
            "change_id",
            "command_id",
        )
        assert parameters["command_id"].kind is inspect.Parameter.KEYWORD_ONLY


def test_workflow_trials_use_a_separate_synthetic_execution_port():
    from src.domain.interfaces.ports.store_workflow_trials import StoreWorkflowTrialsPort

    assert ports.StoreWorkflowTrialsPort is StoreWorkflowTrialsPort
    assert tuple(inspect.signature(StoreWorkflowTrialsPort.submit).parameters) == (
        "self",
        "identity",
        "store_id",
        "workflow_id",
        "command_id",
        "draft_revision",
        "synthetic_inputs",
        "business_date",
        "assert_current",
    )
    for name in (
        "command_id",
        "draft_revision",
        "synthetic_inputs",
        "business_date",
        "assert_current",
    ):
        assert (
            inspect.signature(StoreWorkflowTrialsPort.submit).parameters[name].kind
            is inspect.Parameter.KEYWORD_ONLY
        )
    assert tuple(inspect.signature(StoreWorkflowTrialsPort.list).parameters) == (
        "self",
        "identity",
        "store_id",
        "workflow_id",
    )
