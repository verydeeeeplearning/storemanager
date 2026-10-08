# PLAN_70 Phase 2 실행 기록 - 인프라·스크립트 묶음 (PD1)

> 실행 순서: B1, B2, B7a, B3, B4, B5, P-a, B6a, B6b, B6c, B6d, B6e, B6g, B6h
> 남기는 묶음(사용자 결정): B7d(P2-Q6), B7j·B7o(P2-Q10), B6f(D-23·D-35)

## 묶음 B1
- 커밋: `4b0a237d` (14개 파일, 7 추가 65 삭제)
- 센서 변경 없음 (RED 단계 생략).
- 재확인: 9개 이름을 `git grep -nw` 로 다시 찾았고 정의 외 참조는 없었습니다. `_log`(tracing_tools.py)와 `_OPAQUE_REF`(customer_cases.py)는 같은 이름이 다른 모듈에도 있어 파일 경로로 구분했습니다.
- 지운 것: `_dig_int`(seed_qa_screens.py), `DOSSIER_JOB_KIND`(dossier_producer.py), `_run_item`(eval_promotion.py), `_EVENT_STATUSES`(pos_reconciliation.py), `SweepReport`와 미사용이 된 `Protocol` import(tick_maintenance.py), `_log`와 미사용이 된 `import logging`(tracing_tools.py), `Embedder` 별칭(okf/embedding.py, age_adapter.py 의 같은 이름 별칭은 그대로), `_inquiry_target`(internal_operations.py), `_OPAQUE_REF`(customer_cases.py).
- 고친 것: 웹 주석과 시험 설명 문자열 6곳이 인용하던 `_inquiry_target` 을 `inquiry_target_for` 로 정정했습니다(`web/app/work/support/page.tsx`, `web/components/SupportInquiry.tsx`, `web/lib/staff-nav.ts`, `web/lib/support-inquiry.ts` 2곳, `web/lib/support-inquiry.test.ts`). 코드 변경은 없습니다.
- 실행한 명령과 결과
  - `uv run ruff check`, `ruff format --check`(바꾼 py 9개): 통과 (tracing_tools.py 의 import 뒤 빈 줄 하나는 `ruff check --fix` 로 맞춤)
  - `mypy` 전체: 717 files 이슈 없음
  - `pytest` test_tick_maintenance, test/unit/observability, test_embedding_usage, test/unit/api, test_scripts_are_runnable, 센서 12개 파일: 1033 passed, 1 failed(기준선 실패 test_env_key_parity), 2 skipped
  - PG test_eval_promotion_api_pg, test_internal_operations_api_pg, test_customer_case_api_pg, test_pos_reconciliation_pg, test_dossier_producer_pg: 47 passed
  - vitest lib/support-inquiry.test.ts: 28 passed, eslint 5개 웹 파일: 통과
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 B2
- 커밋: `fc64bda7` (7개 파일, 5 추가 360 삭제)
- RED: `test_legacy_inventory.py` 의 `SUPABASE_SURFACES` 에서 `composition/__init__.py` 항목을 먼저 지우고 실행해 `test_every_supabase_surface_is_classified` 가 실패(1 failed, 20 passed)하는 것을 확인한 뒤 barrel 을 고쳤습니다.
- 재확인: `a2tmp/barrel.py`(AST 로 barrel 사용처 계수)를 HEAD 에서 다시 실행해 미사용 79개가 명세와 같은 것을 확인했습니다. 명세의 82개 목록에는 이름 문자열 패치 때문에 스크립트가 사용으로 센 3개(`_make_okf_gateway_embedder`, `build_knowledge_ingestion`, `state_db_dsn`)가 들어 있고, 이 셋은 `composition.runtime`, `composition.config` 속성을 패치하는 시험이라 barrel 이름이 아닙니다. 여기에 명세가 추가한 3개(`_sandbox_runtime_configured`, `build_datagokr_grant_driver`, `build_pos_sales_driver`)를 더해 85개를 import 블록과 `__all__` 에서 지웠습니다(507줄에서 337줄).
- 지운 정의: `parts.py` 의 `_MissingSensor`, `_TenantCapabilityRuntime`, `_outbox_dispatcher_configured`, `_object_storage_configured`, `_mcp_runtime_configured`, `_sandbox_runtime_configured`(143줄), `config.py` 의 `_app_env`와 미사용이 된 `canonical_app_env` import.
- 지운 시험: `test/unit/test_composition.py::test_sandbox_readiness_requires_profiles_within_reviewed_allowlists` 와 `_sandbox_runtime_configured` import. 이 시험은 호출처 없는 readiness 함수의 프로필 허용 목록 검사만 쟀습니다. 운영 경로에서 같은 규칙(요청 호스트가 `allowed_network_hosts` 의 부분집합, 자격 증명 참조가 `allowed_secret_refs` 에 있음)은 `sandbox/remote.py:944-950` 의 요청 시점 검사가 집행합니다. 보안 표시 시험 삭제는 없습니다.
- 고친 센서: `SUPABASE_SURFACES` 의 `composition/__init__.py` 항목 삭제. 주석 정정: `test/readiness/test_prod_assembly.py`, `test/security/test_trace_sink_destination.py`(삭제한 함수 이름 인용에 삭제 사실 표기).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(composition 패키지, 바꾼 시험 4개): 통과
  - `mypy` 전체: 717 files 이슈 없음
  - `pytest` test_composition, test/readiness, test/unit/deploy, test/unit/infrastructure, test/unit/runtime, test_tick_driver_composition, test_ingest_run_context, test_knowledge_local_storage, test_manager_demo_guard, test_dossier_action_coverage, test_documented_defaults_match_the_code, 센서 12개 파일: 1494 passed, 1 failed(기준선 실패 test_env_key_parity), 3 skipped
- 유지로 바뀐 항목: 없음. 남은 문제: 없음. 이 묶음은 barrel 이름만 지웠고 `build_nts_business_driver`, `_NTS_CRED_REF`, `_DATAGOKR_CRED_REF`, `_TOSSPLACE_CRED_REF`, `_CODEF_CRED_REF`, `build_datagokr_grant_driver`, `build_pos_sales_driver` 의 정의는 B7e, B7f, B7g 몫으로 남아 있습니다.

## 묶음 B7a
- 커밋: `18655d6c` (18개 파일, 19 추가 1137 삭제)
- RED: `test_donor_reachability.py` 의 `_AWAITING_CUTOVER` mcp 5개 항목을 먼저 지우고 실행해 `test_unreachable_donor_modules_match_the_intended_list` 가 실패(1 failed, 5 passed)하는 것을 확인한 뒤 파일을 지웠습니다.
- 재확인: 이름과 모듈 경로를 `git grep` 으로 다시 찾았고 정의, 서로의 import, 삭제 대상 시험 3개, 센서 문자열, 주석과 문서 외의 참조는 없었습니다. `.github`, `deploy`, `infra`, `scripts` 에서 이 모듈을 실행하는 곳은 없었습니다. `[[슬러그]]` 인용 수가 바뀌는지 확인했습니다(삭제한 파일의 `[[` 는 타입 표기뿐이라 memory-index 변경 없음).
- 지운 파일: `agents/mcp_seam.py`(268줄), `agents/mcp/__init__.py`, `handlers.py`, `server.py`, `agents/mcp_client.py`(합 506줄). 빈 디렉터리 `agents/mcp/` 의 `__pycache__` 도 정리했습니다. 시험 3파일: `test_mcp_tenant_scope_pg.py`(10개), `test_mcp_tier_gate.py`(8개), `test_mcp_handlers.py`(7개).
- 지운 보안 표시 시험 13개(P2-Q1): `test_mcp_tenant_scope_pg.py` 8개(`test_two_tenants_calling_the_same_store_id_do_not_see_each_other`, `test_an_unauthenticated_caller_gets_nothing`, `test_the_wrapper_is_async_so_a_blocking_tool_cannot_stall_the_loop`, `test_the_resolved_scope_reaches_the_worker_thread`, `test_a_transport_without_an_http_request_is_refused`, `test_every_donor_tool_is_tenant_scoped_no_exceptions`, `test_the_scope_resolver_uses_the_product_identity_path`, `test_a_verified_identity_without_a_tenant_is_refused`), `test_mcp_tier_gate.py` 5개(`test_high_tier_tools_never_execute_at_the_mcp_boundary`, `test_the_handler_is_not_even_called_when_denied`, `test_high_tier_with_an_issuer_returns_a_handle_instead_of_a_result`, `test_an_unregistered_tool_is_refused_rather_than_assumed_safe`, `test_the_registration_path_actually_applies_the_gate`). 대상이 사라져 같은 규칙을 다른 경로에서 잴 수 없습니다. `test_security_gate_scope.py` 기준선 상수는 고치지 않았습니다.
- 고친 센서와 문서: `_AWAITING_CUTOVER` 5개 항목(주석으로 삭제 사실 기록), `TESTING.md` 의 `test_mcp_tier_gate.py` 인용, `agents/tools/signal.py` docstring 과 `test_seam_span_ownership.py` 접합부 표의 인용. 접합부 하한 `>= 8` 은 10개에서 9개가 되어 통과합니다(낮추지 않음). 등급 3 계획 줄 끝에 제거 표기: PLAN_45(912, 928, 1202), PLAN_46(246), PLAN_51(1265), `REMAINING_WORK_20260906`(214 gcp-deploy-9, 217, 612 impl-mcp-1), `REMAINING_WORK_20260903`(84), `RESEARCH_gumloop_agent_design_plan66_20261004`(30).
- 건드리지 않은 것: `pyproject.toml` 의 `mcp>=1.29,<2` 직접 의존과 `uv.lock`(후속 B9, 실행 digest 번들 대상이라 별도 커밋).
- 실행한 명령과 결과
  - `ruff check src test`, `ruff format --check`(바꾼 py 3개): 통과
  - `mypy` 전체: 712 files 이슈 없음
  - `pytest test/unit/agents test/unit/mcp test/integration/agents` 와 센서 12개 파일: 1116 passed, 1 failed(기준선 실패 test_env_key_parity), 20 skipped
  - `pytest test/harness` 전체: 715 passed, 3 failed(기준선 실패 3건), 2 skipped
  - PG `test/integration/agents test/unit/agents`: 1008 passed, 2 skipped
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 B3
- 커밋: `8c4eb998` (14개 파일, 75 추가 333 삭제)
- 센서 변경 없음 (RED 단계 생략).
- 재확인: 이름을 `git grep -nw` 로 다시 찾았고 정의, 서로의 import, 해당 시험, 라이브 e2e 외의 참조는 없었습니다. `DEFAULT_RECURSION_LIMIT` 은 `agents/tick_driver.py` 에 별도 정의가 있어 파일 경로로 구분했습니다. `NullNotifier` 는 B5 몫이라 남겼습니다(`test_mcp_handlers.py` 는 B7a 에서 이미 사라짐).
- 지운 것: `apps.py` 의 `build_online_agent`, `online_run_config`, `DEFAULT_RECURSION_LIMIT`, `context.py` 의 `resolve_actor` 와 `ActorScopeViolationError` import, `notifier.py` 의 `FileNotifier` 와 미사용 `json`, `Path` import, `mappers.py` 의 `parse_judgment_response`, `parse_judgment_payload` 와 `json` import, `ledger_repo.py` 의 `read_deliveries`, `paths.py` 의 `SCRATCH_PREFIX`(속성 접근 2곳은 리터럴 `"/scratch/"` 로 치환).
- 다시 쓴 시험(보증 유지): `test_apps.py` 폭주 차단 시험을 `build_patrol_agent` 호출로 바꿈, `test_judgment_mapper.py` 의 후보 한 건 검증 19개를 `parse_candidate_args` 호출로 바꿔 유지(봉투 전용 7개만 삭제), 라이브 e2e 는 `structured["candidates"]` 를 순회해 `parse_candidate_args` 를 호출(수집만 확인), `test_delivery_ledger.py` 는 `read_deliveries` 대신 저장소를 직접 훑는 보조 함수로 배송 레코드 저장 보증을 유지하고 처분/배송 분리 시험에 배송 1건 저장 단언을 더함.
- 지운 시험(보안 표시 0개): `test_apps.py` 의 `TestBuildsARunnableAgent`(2), `TestRunConfig`(2), `test_runtime_actor.py` 의 `TestResolveActor`(4), `TestStoreAndActorAreBothEnforced`(1), `test_notifier.py` 의 `TestFileNotifier`(2), `test_file_io_error_is_wrapped`(1), `test_judgment_mapper.py` 의 봉투 전용 7개, `test_delivery_ledger.py` 의 `test_read_deliveries_ignores_disposition_records`(1).
- 명세와 달랐던 점: `read_deliveries` 는 명세가 '확신 낮음(쓰기만 하는 기록이 되는 것이 의도인지 확인 필요)'이라고 적은 항목입니다. 보류로 바꾸지 않고 지웠고, 쓰기 쪽 보증은 위 보조 함수로 유지했습니다. 사용자 확인이 필요하면 `ledger_repo.py` 에 함수 3줄을 복원하면 됩니다.
- 실행한 명령과 결과
  - `ruff check src test`, `ruff format --check`(바꾼 py 14개): 통과
  - `mypy` 전체: 712 files 이슈 없음
  - `pytest test/integration/agents test/unit/agents/infrastructure test/unit/agents/test_standard_check_judge.py` 와 센서 12개 파일: 373 passed, 1 failed(기준선 실패), 20 skipped
  - `pytest test --collect-only`: 11300 collected, 수집 오류 0
  - PG `test/unit/agents test/integration/agents test_agent_container_wiring`: 994 passed, 2 skipped
- 유지로 바뀐 항목: 없음. 남은 문제(후속 후보, 지우지 않음): `src/domain/agents/errors.py` 의 `ActorScopeViolationError`(소비자 0), `StoreOsContext.actor` 필드(운영 읽기 0).

## 묶음 B4
- 커밋: `55ddd051` (5개 파일, 19 추가 311 삭제)
- 센서 변경 없음 (RED 단계 생략).
- 재확인: `PostgresDeepAgentJobService`, `_JOB_ROLES`, `_CANCELLABLE` 을 `git grep` 으로 다시 찾았고 정의, 시험 2곳, 주석 외의 참조는 없었습니다. dossier 취소는 `api/grants.py` `cancel_dossier` 의 인라인 SQL 이 합니다(PLAN_44:94 는 PLAN_44 가 지운 목록이라 그대로 맞음).
- 지운 파일: `src/infrastructure/api/deep_agent_jobs.py`(161줄).
- 시험(명세와 다르게 처리): 명세는 `test_deep_agent_jobs_pg.py` 의 시험 2개(보안 표시)를 통째로 지우라고 했으나 두 시험의 대부분이 살아 있는 `PostgresDeepAgentJobStore` 와 DB 계약(enqueue 멱등, 불변 권한 트리거, 타 테넌트 claim 거부, 재claim, 결과 불변, 이벤트 순서, 예산 예약의 worker 결속)이고 다른 시험에 그 계약이 없어서(`claim_next` 등은 이 파일에만 있음) 서비스 호출 부분만 뺐습니다. 첫 시험은 `api.get` 4건과 서비스용 membership 시드를, 둘째 시험은 서비스 `cancel` 과 그 뒤의 '취소 후 예약 거절', '취소 대 완료 경쟁' 단언을 지우고 `test_deep_agent_job_budget_reservation_is_bound_to_the_claiming_worker` 로 이름을 바꿨습니다. 보안 표시는 둘 다 유지했고 삭제한 보안 표시 시험 함수는 0개입니다(명세의 '3개에서 1개'와 다름). `test_security_gate_scope.py` 상수는 고치지 않았습니다.
- 고친 것: `test_deep_agent_job_state.py` 의 'is' 비교 시험(이름을 `test_the_runtime_store_reads_the_same_object_not_a_copy` 로 변경, `api_surface` 단언만 삭제, 런타임 저장소 쪽 'is' 단언 유지), 도메인 `deep_agent_job_state.py` 와 `agents/deep_agent_jobs.py` 의 'API 표면' 주석(삭제 사실 표기, `[[슬러그]]` 인용 유지).
- 보증 공백(사람이 판단): 서비스 취소가 맡던 '취소 후 예산 예약 거절'과 '취소 대 완료 경쟁'은 운영 취소 경로(`grants.py cancel_dossier`)에 대응 시험이 없습니다(`test_dossier_case_pg.py` 는 취소 상태까지만 잼).
- 실행한 명령과 결과
  - `ruff check src test`, `ruff format --check`(바꾼 py 4개): 통과
  - `mypy` 전체: 711 files 이슈 없음
  - `pytest test_deep_agent_job_state.py` 와 센서 12개 파일: 102 passed, 1 failed(기준선 실패), 2 skipped
  - PG `test_deep_agent_jobs_pg`, `test_dossier_producer_pg`, `test_dossier_runner_pg`, `test_dossier_case_pg`: 18 passed
- 유지로 바뀐 항목: 없음.

## 묶음 B5
- 커밋: `9c5cb227` (이관, 파일 이름 변경 2개 포함)
- RED: 파일을 옮긴 뒤 ARCH-4 센서를 실행해 `PolicyProviderPort` 가 어댑터 없는 포트로 새로 잡히는 것을 확인했습니다(1 failed, 10 passed).
- 옮긴 것(시험 import 만 변경): `NullNotifier` -> `test/support/notifiers.py`, `sign_pos_webhook_envelope` -> `test/support/pos_webhook.py`, `InMemoryAuditSink`, `NullAuditSink` -> `test/support/audit_sinks.py`, `load_golden_dir`(파일째) -> `test/support/golden_loader.py`, `StaticPolicyProvider`(파일째, 시험 13개) -> `test/support/static_policy_provider.py`, `InMemorySandboxControlLedger` -> `test/support/sandbox_control_ledger.py`(원본과 클래스 본문 diff 로 동일 확인, 시험 4개 파일). `api/sandbox_control.py` 의 재수출과 `__all__` 항목 삭제, `_require` 는 Postgres 원장도 써서 `control_ledger.py` 에 남김.
- 명세와 달랐던 점(ARCH-4 처리안): 명세는 `PostgresPolicyProvider` 옆에 `TYPE_CHECKING` 적합 확인을 두라고 했으나 쓸 수 없었습니다. 운영 구현 `snapshot_for(identity, *, capability)` 가 필수 키워드 `capability` 를 받아 포트의 `snapshot_for(identity)` 를 만족하지 않기 때문입니다. 소비자 `kernel/capability_sensors.py:197` 도 `Any` 로 받은 provider 에 `snapshot_for(identity, capability=...)` 를 부르고, `src/` 에 이 포트를 타입으로 받는 곳은 없습니다. 그래서 `_PORTS_WITHOUT_AN_ADAPTER` 에 측정한 사실을 사유로 등재했습니다(어댑터 없는 포트 2개: `LaborerOutsourcingPort`, `PolicyProviderPort`).
- 문서: PLAN_65(80, 146), PLAN_32B(146)의 이름 인용에 이동 표기.
- 보안 표시 시험 삭제 없음.
- 실행한 명령과 결과
  - `ruff check src test`, `ruff format --check src test`: 통과
  - `mypy` 전체: 709 files 이슈 없음
  - `pytest` test/unit/policy, test/unit/api, test/unit/model, test/unit/kernel, test/unit/sandbox, test_golden_runner, test_signal_tool, test_pos_signed_envelope, 센서 12개 파일: 1243 passed, 1 failed(기준선 실패), 2 skipped
  - `pytest test/harness test/readiness`: 767 passed, 3 failed(기준선 실패 3건), 2 skipped
  - PG 이관 대상을 쓰는 통합 시험 12개 파일과 단위 시험 디렉터리: 525 passed
- 유지로 바뀐 항목: 없음. 남은 문제(사람이 판단): `PolicyProviderPort` 를 운영 시그니처(`capability` 키워드)로 고칠지 지울지(도메인 계약 결정).

## 묶음 P-a
- 커밋: `0d80a6a5` (삭제 없음, 시험 추가만 하는 선행 수정)
- 목적: B6a 가 `FsOKFAdapter` 시험을 지우면 주입 정책 안전 기본값의 한 갈래(값이 있으나 허용 집합 밖이면 quarantine)를 재던 유일한 시험이 사라집니다. 같은 갈래를 AGE 어댑터의 `_injection_policy` 쪽에 DB 없이 먼저 고정했습니다.
- 추가한 시험(`test/integration/test_okf_age_adapter.py`): `test_invalid_injection_policy_value_is_not_prompt_allowed`("unexpected", "ALLOW", "", None, 1 이 모두 quarantine, 파라미터 5개), `test_known_injection_policy_value_passes_through_unchanged`(allow, sanitize, quarantine, block 은 그대로 통과, 파라미터 4개, 항상 quarantine 을 돌려주는 함수에도 앞 시험이 통과하는 공허함을 막는 양성 대조).
- 센서 변경 없음. 보안 표시 시험 변경 없음.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `pytest test/integration/test_okf_age_adapter.py test/unit/okf`: 91 passed, 15 skipped(skip 은 그 시점에 kp-db 미가용). 이후 B6a 에서 임시 kp-db 로 다시 실행해 skip 0 으로 확인했습니다(B6a 항 참조).
- 발견(고치지 않음): `_injection_policy` 는 집합 소속 검사(`raw in {...}`)를 하므로 list 같은 비해시 값을 받으면 quarantine 이 아니라 `TypeError` 를 냅니다. 이 값은 AGE vertex 의 스칼라 속성에서 오므로 운영에서는 닿지 않아 시험에서 뺐고 코드도 바꾸지 않았습니다.
- 유지로 바뀐 항목: 없음.

## 묶음 B6a
- 커밋: `9ffaedf1`
- 지운 파일(전체): `src/infrastructure/okf/adapter.py`(157줄, `FsOKFAdapter`, `_SOURCE_TYPES`, `_INJECTION_POLICIES`, `_SnippetLen`, `OKFConceptView`, `_split_tags`, `_injection_policy`), `src/infrastructure/okf/validate.py`(60줄), `src/infrastructure/okf/backlinks.py`(24줄, `extract_links`, `build_backlink_index`), `test/integration/test_okf_adapter.py`(시험 2개), `test/unit/test_okf_backlinks.py`(시험 2개), `test/unit/test_okf_validate.py`(시험 2개).
- 재확인: `git grep -nw FsOKFAdapter` 와 세 모듈 이름의 import 는 지운 시험 파일과 계획 문서 인용뿐이었습니다. `age_adapter.py` 는 같은 이름 `_INJECTION_POLICIES`, `_injection_policy` 를 따로 정의해 지운 모듈에 의존하지 않습니다.
- 옮긴 것: 없음(원본은 운영 `AgeOKFAdapter`). 선행 조건 P-a 로 '잘못된 주입 정책 값' 보증을 AGE 쪽에 먼저 두었습니다.
- 고친 센서: 없음(RED 단계 생략). ARCH-4, 도달성, 레거시 인벤토리 센서는 새 위반을 내지 않았습니다. `test_testing_md_paths_exist` 때문에 `TESTING.md` P7 OKF 행에서 사라지는 시험 경로 3개를 뺐습니다.
- 문서: `TESTING.md` P7 행, `PLAN_01_foundation.md`(326, 327, 328, 332, 333, 334, 341, 378줄, 등급 3 접미사), `PLAN_27`(271줄), `PLAN_64`(55줄), `WORKLIST_remaining_phase1.md` A7 행, `test/harness/test_memory_citations_resolve.py` 머리말의 `backlinks.py` 인용에 삭제 사실 표기.
- 보안 표시 시험 삭제: 0개(세 시험 파일에 `@pytest.mark.security` 없음).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 706 files 이슈 없음
  - `pytest test/harness`(PG 환경 변수 없음): 715 passed, 3 failed(기준선 실패 3건), 2 skipped
  - 임시 kp-db(아래 환경 메모)에서 `pytest test/unit/okf test/integration/test_okf_age_adapter.py`: 106 passed, skip 0
- 환경 메모: 이 기계에는 `127.0.0.1:5432` 에 kp-db 가 없어 AGE 시험이 모두 skip 됩니다. 레포의 로컬 이미지 `storeos/kp-db:pg16-age-pgvector` 로 임시 컨테이너 `pd1-kp-db`(`127.0.0.1:55470`, 사용자 kp, 비밀번호 kp, 데이터베이스 kp, 로컬 전용)를 띄우고 `KP_DATABASE_URL=postgresql://kp:kp@127.0.0.1:55470/kp`, `KP_APP_DATABASE_URL=postgresql://kp_app:kp_app@127.0.0.1:55470/kp` 를 주어 실행했습니다. 작업이 끝나면 컨테이너를 지웁니다.
- 유지로 바뀐 항목: 없음.

## 묶음 B6b
- 커밋: `08b8bb07` ((a)부만 실행. (b)부는 유지로 바뀜)
- 지운 심볼: `src/infrastructure/okf/at_rest.py` 의 `_AUDIT_DDL`, `ensure_pgcrypto`, `ensure_source_audit_table`. 호출처는 시험 2파일뿐이었고 스키마 소유자는 `kp_migrations/0003`(테이블, 기본 키, RLS), `0005`(pgcrypto)입니다.
- 옮긴 것(시험 준비 단계): `test/integration/test_at_rest_pgcrypto.py` 의 `_kp_conn()` 과 `test/integration/test_okf_at_rest_wiring.py` 의 `kp` 픽스처가 `test/conftest.py::_apply_kp_migrations()` 를 호출합니다. kp-db 가 없을 때 skip 하는 동작은 유지(연결 실패가 먼저 skip).
- 주석: `test/okf_lightrag_stub.py` 의 지운 함수 인용에 '지금은 없는' 표기. 0003 마이그레이션 SQL 의 역사 주석은 마이그레이션 파일이라 고치지 않았습니다.
- 고친 센서: 없음(RED 단계 생략). 보안 표시 시험 삭제 0개.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바꾼 파일 4개): 통과
  - `mypy` 전체: 706 files 이슈 없음
  - 센서 12개 파일: 98 passed, 2 failed(기준선 실패), 2 skipped
  - kp-db 없이 두 시험 파일: 1 passed, 9 skipped(변경 전과 같은 skip 동작)
  - 임시 kp-db(`pd1-kp-db`)에서 `okf_source_audit` 표와 pgcrypto 확장을 지운 빈 상태로 두 시험 파일: 10 passed. 실행 뒤 표가 마이그레이션이 만든 모양(PK (tenant, doc_id), CHECK, 강제 RLS)임을 psql 로 확인했습니다. 변경 전 기준선도 같은 10 passed 였습니다.
- 유지로 바뀐 항목: (b)부 `decrypt_at_rest`, `read_source_document`. 명세가 감사용 열람 경로일 가능성 때문에 사용자 확인 뒤에 지우라고 적었고 확인을 받을 수 없어 지우지 않았습니다. `src/` 호출처는 0건이고 시험 2파일이 읽기 검증에 씁니다. 사용자가 감사 열람 기능 계획이 없다고 확인하면 시험의 읽기 검증을 `pgp_sym_decrypt` SQL 직접 질의로 바꾸고 지울 수 있습니다.

## 묶음 B6c
- 커밋: `b02f401d`
- 지운 파일·심볼: `src/infrastructure/agents/external/models.py` 전체(47줄, `ModelFactory`, `resolve_chat_model`, `build_review_model`, `build_model_grounding`), `test/unit/agents/infrastructure/test_models.py` 전체(시험 2개), `test_grounding_model.py` 의 `TestReviewSlotWiring`(시험 2개)과 그 import, `test_donor_reachability.py` 의 `_DELIBERATELY_UNUSED` 항목(dict 는 빈 목록으로 남김)과 쓰지 않게 된 `pytest` import.
- 삭제한 보안 표시 시험(P2-Q1): `test/harness/test_donor_reachability.py::test_the_gateway_bypassing_donor_model_builder_stays_unreachable` 1개(대상 모듈이 사라짐). 커밋 본문에 이름을 적었습니다.
- 재확인: `git grep -nw` 로 `src` import 0건, 시험 사용처는 명세가 적은 4곳(`test_models.py`, `test_grounding_model.py`, live e2e 2파일)과 일치했습니다.
- 옮긴 것: live e2e 2파일의 `build_review_model(Settings())` 를 `init_chat_model(Settings().review_model)` 직접 호출로 바꾸고, live 시험에서만 게이트웨이를 우회한다고 주석에 적었습니다.
- 고친 센서: `test_donor_reachability.py`(위), `test_agent_container_wiring.py` 의 `external/models.py` 면제 분기와 설명 정리(실패하지 않는 정리).
- RED: 센서를 먼저 목표 상태로 고친 뒤 `test_donor_reachability.py` 를 실행해 `test_unreachable_donor_modules_match_the_intended_list` 가 실패하는 것을 확인(1 failed, 4 passed)하고 모듈을 지웠습니다.
- 주석·문서: `grounding.py`(배선 담당을 `build_agent_grounding` 으로 정정), `model_seam.py`, `composition/parts.py`, `test_tick_driver_composition.py` 에 삭제 표시, `PLAN_46_donor_activation.md` 의 '도달성 센서가 우회를 막는다' 문장에 제거 사실 표기.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바꾼 py 9개): 통과
  - `mypy` 전체: 705 files 이슈 없음
  - 센서 12개 파일: 97 passed, 2 failed(기준선 실패), 2 skipped
  - `pytest test/unit/agents test/integration/agents` 와 live 시험 2파일(키 없어 skip): 968 passed, 21 skipped
- 유지로 바뀐 항목: 없음.
- 남은 문제(사람이 판단): 게이트웨이를 우회해 `init_chat_model` 을 직접 부르는 코드가 `src` 에 다시 생기는 것을 막던 센서가 이 묶음으로 없어졌습니다. 지금 `src` 의 `init_chat_model` 호출은 0건입니다. `src` 전체에서 직접 호출을 금지하는 센서를 둘지는 따로 판단이 필요합니다.

## 묶음 B6d
- 커밋: `45b0695a`
- 지운 심볼: `src/infrastructure/drivers/recurring_billing.py` 의 `TransportRecurringChargeGateway`, `classify_charge_result`, `ChargeTransportStatus`, `ChargeTransportResult`, `RecurringChargeTransport`(약 70줄)와 미사용이 된 import 4개(`Mapping`, `dataclass`, `Literal`, `Protocol`). 같은 파일의 `TossRecurringChargeGateway` 는 워커와 시험 3파일이 쓰므로 남겼습니다. 모듈 설명은 남는 어댑터에 맞게 고쳐 썼습니다.
- 지운 파일: `test/unit/drivers/test_recurring_billing.py`(시험 4개). 보안 표시 시험 0개.
- 재확인: 지운 이름의 `src`, `scripts` import 0건, 문서 인용 없음. 계획서에서 다중 결제사 계획을 찾지 못해 명세의 우려(공급자 중립 계층 전제)는 삭제로 진행했습니다.
- 옮긴 것: 없음. 고친 센서: 없음(RED 생략).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 705 files 이슈 없음
  - PG(55468) `pytest test/unit/drivers test/unit/test_recurring_billing_job.py test/integration/test_billing_worker_pg.py test_billing_http_acceptance_pg.py test_recurring_billing_pg.py test_billing_admission_pg.py`: 310 passed
  - `pytest test/unit/billing`: 11 passed
  - 센서 12개 파일: 97 passed, 2 failed(기준선 실패), 2 skipped
- 유지로 바뀐 항목: 없음.
- 남은 문제: 결제사를 늘릴 계획이 생기면 삭제한 공급자 중립 계층은 git 이력에서 복원해야 합니다.

## 묶음 B6e
- 커밋: `b0cee70b`
- 지운 심볼: `src/infrastructure/mcp/integration.py` 의 `RoutingToolPolicyGateway`, `langchain_tools_from_mcp_manifest` 와 미사용이 된 import(`Mapping`, `BaseTool`, `StructuredTool`, `PreparedToolCall`, `ToolPolicyGateway`, `MCPRegistryManifest`, `Any`), `mcp/__init__.py` 의 재수출과 `__all__` 항목 2개.
- 재확인: `src`, `scripts` 사용처 0건(재수출만 있었음). 문서 인용은 `docs/audits/review_plan51_critic.md` 의 과거 검토 기록뿐이라 고치지 않았습니다.
- 고친 시험: `test/unit/mcp/test_integration.py`. 명세대로 함수를 분리해 `CompositeToolRegistry` 단언만 남기고(`test_composite_registry_has_one_authority_owner`) 라우팅 단언과 보조 클래스 `_Policy` 를 지웠고, 껍데기 생성 시험(`test_manifest_produces_only_pinned_langchain_tool_shells`)을 지웠습니다. 나머지 시험 4개는 유지. 보안 표시 시험 삭제 0개.
- 고친 센서: 없음(RED 생략).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 705 files 이슈 없음
  - `pytest test/unit/mcp test/unit/kernel test/unit/deploy test/readiness test/security`: 1165 passed, 122 skipped
  - 센서 12개 파일: 97 passed, 2 failed(기준선 실패), 2 skipped
- 유지로 바뀐 항목: 없음.

## 묶음 B6g
- 커밋: `3a88dcd1`
- 지운 심볼: `src/infrastructure/billing/policy.py` 의 `recurring_charge_request_from_period_input` 와 `__all__` 항목, `billing/__init__.py` 의 재수출 import 와 `__all__` 항목. 워커(`collection_worker.py:236`)는 DB 행에서 `RecurringChargeRequest(**row)` 를 직접 만들어 이 어댑터를 쓰지 않았고 `src`, `scripts` 호출처는 0건이었습니다.
- 고친 시험: `test/integration/test_billing_policy_pg.py` 의 import 한 줄과 `test_app_role_reads_own_policy_and_snapshot_but_cannot_write` 안의 어댑터 호출·단언 3줄. 시험 함수는 지우지 않았고 나머지 단언(이력 수정 거부)은 그대로입니다. 보안 표시 시험 삭제 0개. 같은 매핑 내용은 domain 시험 `test/unit/billing/test_billing_policy.py:129` 의 `to_recurring_charge_kwargs()` dict 단언이 이미 가집니다(명세가 확인하지 못했다고 적은 부분을 확인).
- 고친 센서: 없음(RED 생략).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 705 files 이슈 없음
  - PG(55468) `pytest test/integration/test_billing_policy_pg.py test/unit/billing test/integration/test_billing_worker_pg.py test/integration/test_recurring_billing_pg.py`: 41 passed
  - 센서 12개 파일: 97 passed, 2 failed(기준선 실패), 2 skipped
- 유지로 바뀐 항목: 없음.
- 남은 문제: `BillingPeriodChargeInput.to_recurring_charge_kwargs`(`src/domain/services/billing_policy.py:516`)는 이 어댑터가 사라져 `src` 호출처가 0건이 되고 domain 시험만 부릅니다. 명세 범위 밖이라 지우지 않았습니다.

## 묶음 B6h
- 커밋: `ef7f8fa8`
- 지운 파일: `src/infrastructure/drivers/law_ref.py`(92줄, `LawRefDriver`), `test/integration/test_law_ref.py`(시험 2개). 보안 표시 시험 삭제 0개. 재확인: `src` import 0건. 운영 법령 수집은 `composition/parts.py::build_law_driver` 가 조립하는 `drivers/law.py` 의 `LawDriver` 입니다.
- 보증 이관 확인: 지운 두 번째 시험의 '원본 OC 키 거부'는 `BaseDriver` 의 공통 규칙이고, 운영 `LawDriver` 에 대한 같은 거부 시험이 `test/integration/test_law_driver.py:61` 에 있어 보증은 남습니다.
- 문서: `TESTING.md` P4 행에서 시험 파일 경로를 빼고 삭제 사실을 적었습니다. 처음에 지운 경로를 산문에 남겼더니 `test_testing_md_paths_exist` 와 `test_entry_points_cite_paths_that_exist` 가 새로 실패했고(4 failed), 파일 이름 없이 고쳐 97 passed 로 돌아왔습니다. `PLAN_02_drivers.md`(113, 115, 166, 168, 170줄 부근)에 등급 3 접미사를 덧붙였습니다.
- 고친 센서: 없음(RED 생략).
- 실행한 명령과 결과
  - `ruff check src test`: 통과
  - `mypy` 전체: 704 files 이슈 없음
  - 센서 12개 파일: 97 passed, 2 failed(기준선 실패), 2 skipped
  - `pytest test/unit/drivers test/integration/test_law_okf_ingest.py test/unit/okf`: 348 passed, 3 skipped
- 커밋 메시지 정정: 처음 커밋(`a1d2c791`)의 본문에 이관 보증을 부정확하게 적어 `git commit --amend` 로 메시지만 고쳤습니다(스테이지에 다른 변경이 없는 것을 `git diff --cached` 로 확인한 뒤 실행). 해시가 `ef7f8fa8` 로 바뀌었습니다.
- 유지로 바뀐 항목: 없음.

## 종합 시험 결과
- 실행: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security`(PG, kp-db 환경 변수 없음, 마지막 커밋 `ef7f8fa8` 기준). 결과 3 failed, 7649 passed, 125 skipped(448초).
- 실패 3건은 모두 기준선 실패입니다: `test/harness/test_env_key_parity.py::test_src_env_reads_are_documented_in_env_example`(`MANAGER_RESPONSIBILITIES_ENABLED` 미문서), `test/harness/test_security_gate_scope.py::test_the_baseline_has_not_drifted_far_behind_reality`(기준선 표류, P2-Q1 에 따라 상수는 고치지 않음), `test/harness/test_tracked_binary_assets_stay_bounded.py::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling`. 이 묶음들이 새로 만든 실패는 0건입니다.
- `ruff check src test scripts`: 통과. `ruff format --check src test scripts`: 1911 files already formatted. `mypy` 전체: 704 source files 이슈 없음.
- 커밋 14개(묶음당 1개, 실행 순서): B1 `4b0a237d`, B2 `fc64bda7`, B7a `18655d6c`, B3 `8c4eb998`, B4 `55ddd051`, B5 `9c5cb227`, P-a `0d80a6a5`, B6a `9ffaedf1`, B6b `08b8bb07`, B6c `b02f401d`, B6d `45b0695a`, B6e `b0cee70b`, B6g `3a88dcd1`, B6h `ef7f8fa8`. 되돌린 묶음은 없습니다.
- 환경 메모: 묶음별 센서 확인에는 12개 파일 묶음을 썼고, B6b 이후에는 `test_clean_arch_boundaries`, `test_composition_patch_targets_are_real`, `test_declared_surface_has_a_runtime_path`, `test_donor_reachability`, `test_entry_points_cite_paths_that_exist`, `test_harness_selfcheck`, `test_legacy_inventory`, `test_memory_citations_resolve`, `test_testing_md_counts_match_collection`, `test_testing_md_paths_exist`, `test_env_key_parity`, `test_security_gate_scope` 로 고정했습니다(기준선 실패 2건 포함이라 항상 2 failed 였습니다). 이 기계에는 kp-db 가 없어 `storeos/kp-db:pg16-age-pgvector` 로컬 이미지로 임시 컨테이너 `pd1-kp-db`(127.0.0.1:55470)를 띄워 B6a, B6b 의 AGE 와 at-rest 시험을 skip 없이 실행했고, 마치고 컨테이너를 지웠습니다.

사람이 판단할 항목(명세와 달랐거나 새로 보인 것)
1. B6b (b)부(`decrypt_at_rest`, `read_source_document`)는 감사용 열람 경로일 가능성 때문에 사용자 확인 전이라 지우지 않았습니다. 확인되면 시험의 읽기 검증을 `pgp_sym_decrypt` SQL 질의로 바꾸고 지울 수 있습니다.
2. B5 `PolicyProviderPort`: 운영 구현 `PostgresPolicyProvider.snapshot_for(identity, *, capability)` 가 포트 시그니처 `snapshot_for(identity)` 를 만족하지 않아 TYPE_CHECKING 적합 확인을 둘 수 없었고 `_PORTS_WITHOUT_AN_ADAPTER` 에 측정한 사유로 등재했습니다. 포트를 운영 시그니처로 고칠지 지울지는 도메인 계약 결정입니다.
3. B4: 명세가 지우라던 보안 표시 시험 2개는 살아 있는 store, DB 계약을 함께 재서 서비스 호출 부분만 뺐습니다. 그 결과 운영 dossier 취소 경로(`api/grants.py::cancel_dossier`)에는 '취소 후 예약 거절'과 '취소 대 완료 경쟁'을 재는 시험이 없는 공백이 남습니다.
4. B6c: 게이트웨이 우회 `init_chat_model` 직접 호출을 `src` 에서 막던 센서가 없어졌습니다(현재 `src` 호출 0건). `src` 전체 금지 센서를 둘지 판단이 필요합니다.
5. B6g: `BillingPeriodChargeInput.to_recurring_charge_kwargs` 는 `src` 호출처가 0건이 됐습니다(domain 시험만 부름).
6. B3 에서 명세가 확신하지 못한 `read_deliveries` 도 지웠습니다(호출처 0건 확인). B3 `ActorScopeViolationError`, `StoreOsContext.actor` 는 고아 후보로 남아 있습니다.
7. P-a: `_injection_policy` 는 list 같은 비해시 값을 받으면 `TypeError` 를 냅니다. AGE 속성은 스칼라라 운영에서 닿지 않아 고치지 않았습니다.
