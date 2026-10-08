# PLAN_70 Phase 2 실행 기록 (PC): 도메인·애플리케이션 묶음 C8a ~ C13

작성 시작: 2026-10-07. 묶음을 마칠 때마다 갱신합니다. 커밋 꼬리말은 시스템 지침에 따라 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 입니다.

## 진행 상태

| 묶음 | 상태 | 커밋 |
|---|---|---|
| C8a | 완료 | `a1fe1fdb` |
| C8b | 완료 | `e0425e62` |
| C9 | 완료 | `7e0f349c` |
| C10 | 완료 | `c4dbea2b` |
| C11 | 완료 | `d8299db7` |
| C12 | 완료 | `3d4821d6` |
| C13 + B7b + B7c | 완료 | `d0463bfc` |
| 종합 실행 | 완료 | (커밋 없음) |

## 묶음 C8a
- 커밋: `a1fe1fdb` (25개 파일, 71 추가 1862 삭제)
- 센서 변경 없음 (RED 단계 생략). 이 묶음의 이름은 REG, DONOR 등 어느 센서 사전에도 없고, REG 의 사유 문장 84-93행(주차 적립 설명)은 C2 에서 이미 사라져 있었습니다. use case 모듈 수는 42개로 변함이 없습니다(`use_cases/` 파일을 지우지 않음).
- 재확인: 명세의 이름 약 60개를 `git grep -nw` 로 다시 찾았고 정의, import, 해당 시험, 문서 외의 참조는 없었습니다. `test_f07_inventory_proposal_security.py` 는 `execute_approved_order` 문자열이 API 원문에 없는지만 보므로(함수를 import 하지 않음) 그대로 통과합니다. `Campaign` 은 `api/growth.py` 가 쓰므로 지우지 않았습니다.
- 지운 함수: foundations 7개(`onboard_tenant`, `set_tenant_policy`, `move_store`, `merge_brand`, `issue_break_glass`, `use_break_glass`, `dispatch_kakao`), growth 6개(`publish_google_reply`, `publish_instagram`, `run_kakao_campaign`, `campaign_approval_payload_hash`, `build_monitor_alerts`, `research_location`)와 콜백 타입 4개, operations 9개(`execute_approved_order`, `cancel_approved_order`, `order_approval_payload_hash`, `prepare_tax_review_package`, `build_staff_workspace`, `build_manager_view`, `_require_scope`, `_require_monitoring_consent`)와 콜백 타입 2개, `attendance_classifier.crosscheck`. `enforce_quota` 는 D-02 보류라 남겼습니다.
- 지운 값 객체: 명세의 연쇄 항목 전부(`TenantOnboarding`, `Membership`, `StorePlacement`, `BreakGlassGrant`, Kakao 계열 5개와 `_KAKAO_INJECTION`, `CampaignDispatch`, `WeatherForecast`, `SeasonEvent`, `MonitorAlert`, 발주 집행 3개, 세무 4개, 직원·점주 관련 7개와 `_coerce_objection`)와 `margin.ParkingReserve`(C2 에서 소비자가 하나 남아 이번에 고아가 됨).
- 명세에 없던 연쇄 삭제(소비자가 사라져 고아가 된 것)
  - `phase2_growth.make_monitor_alerts`: 유일한 호출자가 `build_monitor_alerts` 였고 인자 타입이 삭제 대상 엔티티였습니다.
  - `value_objects/approval.ExactApproval` 과 `_SHA256`: 지운 함수들만 쓰던 값 객체였습니다(`git grep` 결과 정의 외 참조 0건, 명세에는 언급 없음). `ApprovalContract` 와 `canonical_payload_hash` 는 소비자가 많아 유지하고 모듈 docstring 을 고쳤습니다.
  - 남긴 고아 후보: `domain/errors.ExecutorRequired`. 소비자가 0이 되었으나 오류 어휘(PLAN_38 app-3 이 도입)이고 명세 범위 밖이라 이번에 지우지 않았습니다. 후속에서 지울지 정하면 됩니다.
- 지운 시험 21개(수집 23건, 보안 표시 0개)와 보조 6개(`_campaign_approval`, `_order_approval`, `_tax_input`, `_membership`, `_work_item`). 명세는 20개로 적었으나 `test_kakao_template_parameter_injection_is_rejected`(파라미터 3)가 `KakaoMessage` 를 직접 시험해 함께 지웠습니다.
- 고친 시험: `test_onboard_policy_and_raw_secret_boundary` 를 `test_tenant_policy_credential_ref_and_raw_secret_boundary` 로 바꿔 `TenantPolicy` 규칙과 `assert_no_raw_secrets` 단언을 남겼습니다. growth 시험 4개(인스타그램, 히트맵, 입지 시나리오, 교차 테넌트)는 지운 함수 구간만 빼고 이름을 정확하게 바꿨고, 입지 시험은 `research_location` 대신 도메인 함수 `make_location_brief` 를 직접 불러 `simulate_location_scenario` 와 `ResearchSubagentContract` 정책 단언을 유지합니다.
- 추가한 시험 1개: 세무 시험 안에 있던 '신고·제출 진입점 이름이 없다'(`submit*`, `file_tax*`) 단언을 `test_operations_module_has_no_tax_filing_or_submission_entrypoint` 로 남겼습니다(제품 SPEC 의 '신고·제출 자동화 0건' 계약).
- 문서: 제품 SPEC §9.2, §9.3 옆에 개정 문단 2개를 추가했습니다(P2-Q5, 원문 문장은 지우지 않음). 등급 3 계획 줄 끝에 제거 표기: PLAN_08(2), PLAN_18(2), PLAN_20(2), PLAN_22(4), PLAN_35(2), PLAN_40, PLAN_60, PLAN_00, PLAN_05B, `TESTING.md` PLAN_09, PLAN_20 행, `REMAINING_WORK_20260906.md` 의 impl-fn-orphan-1, impl-unwired-2 항목. `docs/audits`, `docs/reviews`, `docs/research` 의 옛 인용은 과거 기록이라 고치지 않았습니다.
- 실행한 명령과 결과
  - `ruff check src test/unit/phase2 test/unit/peo02`: 통과. `ruff format --check`: 687 files already formatted
  - `mypy` 전체: 736 files 이슈 없음
  - `pytest test/unit/phase2 test_f07_inventory_proposal_security.py test_attendance_classifier.py`: 42 passed (삭제 전 64 passed, 수집 23건 삭제와 1건 추가)
  - `pytest` SENS 9개 파일과 `test/unit/phase2`, `test/unit/peo02`, `test_contract_enum_label_parity.py`, `test_review_webhook_wiring.py`: 225 passed
  - `pytest test/harness test/unit/domain test/unit/application test/unit/api test/unit/customer test/unit/operations test_plan40_local_feature_loops.py test/evals`: 3294 passed, 3 failed(기준선 실패 3건), 2 skipped
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 C8b
- 커밋: `e0425e62` (5개 파일, 16 추가 244 삭제)
- 센서 변경 없음 (RED 단계 생략).
- 지운 코드: `customer_cases.py` 의 `intake_manual_inquiry`, `intake_review_issue`, `prepare_review_reply_draft`, `_review_scope`, `__all__` 3줄, 쓰이지 않게 된 import. 모듈 docstring 에 삭제 사실을 적었습니다.
- 지운 보안 표시 시험 2개(P2-Q1): `test_customer_case_scope.py::test_review_intake_rejects_authenticated_scope_mismatch`, `::test_customer_case_safe_projection_does_not_retain_raw_review_text`. 이 파일의 보안 시험은 3개에서 1개(`test_case_transition_rejects_cross_store_even_with_correct_tenant`)가 됐습니다. 두 번째 시험이 지키던 '원문이 케이스에 남지 않는다'는 살아 있는 `intake_manual_customer_case` 가 원문 인자를 받지 않아 같은 방식으로 옮길 수 없고, 라우트의 redacted_body_ref 경계와 `test_customer_case_persistence_security.py`, `test_customer_case_api_pg.py` 가 계속 잽니다. `OTHER_TENANT` 상수와 `intake_review_issue`, `Review` import 도 정리했습니다.
- 명세와 달랐던 점: 명세는 단위 시험 2개(`test_review_intake_reuses_gro01_source_and_draft_without_resolving_case`, `test_manual_inquiry_is_distinct_from_internal_inquiry_and_stores_only_redacted_ref`)도 지우라고 했으나 지우지 않고 살아 있는 경로로 옮겼습니다. 앞의 것은 '초안 상태 케이스는 일반 전이로 RESOLVED 가 될 수 없고 typed evidence helper 가 필요하다'는 도메인 규칙(`customer_case.py:527`)을 이 시험만 재고 있었습니다(`git grep 'typed evidence'` 로 확인). 뒤의 것은 제품 접수 함수 `intake_manual_customer_case` 의 유일한 단위 시험이 됩니다. 따라서 지운 시험 함수는 보안 2개뿐이고(명세는 4개), 단위 시험 2개는 이름을 `test_drafted_case_cannot_resolve_without_its_typed_evidence_helper`, `test_manual_customer_case_inquiry_stores_only_redacted_ref` 로 바꾸고 `_manual_case`, `_draft` 보조와 `intake_manual_customer_case(case_type=INQUIRY)` 를 쓰게 했습니다. 다만 리뷰 초안(`draft_review_reply`)이 만드는 '불편' 문구 단언은 `test_growth.py` 가 이미 잽니다.
- `test_plan40_local_feature_loops.py` 의 `intake_manual_inquiry` 호출을 `intake_manual_customer_case(case_type=CustomerCaseType.INQUIRY)` 로 바꿨습니다(명세 지시).
- 문서: 다른 계획과 계약 문서에는 이 이름 인용이 없었고 `REMAINING_WORK_20260906.md` impl-fn-orphan-1 의 C8a 제거 표기에 두 함수를 추가했습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(src, test/unit/customer, test/security, `test_plan40_local_feature_loops.py`): 통과
  - `mypy` 전체: 736 files 이슈 없음
  - `pytest test/unit/customer test_customer_case_scope.py test_customer_case_persistence_security.py test_plan40_local_feature_loops.py` 와 SENS 9개 파일, `test/unit/api`: 887 passed, 1 skipped
  - PG `test_customer_case_api_pg.py`, `test_customer_case_persistence_security.py`: 9 passed
- use case 모듈 수: 42개 그대로. 유지로 바뀐 항목: 위 단위 시험 2개(삭제에서 이관으로). 남은 문제: 없음.

## 묶음 C9
- 커밋: `7e0f349c` (14개 파일, 파일 삭제 8개)
- RED: REG 센서 `test_declared_surface_has_a_runtime_path.py` 의 `_UNWIRED_USE_CASES` 에서 `notify_payment_obligation` 항목을 먼저 지우고 실행해 `test_no_new_use_case_is_left_without_a_caller` 가 실패(1 failed, 10 passed)하는 것을 확인한 뒤 파일을 지웠습니다.
- 재확인: 4개 파일의 이름을 `git grep` 으로 다시 찾았고 정의, 서로의 import, 해당 시험 4개 파일, 센서 문자열 외의 참조는 없었습니다. `LAB01_REVIEW_PATHS`(14개 경로), `test/readiness`, `scripts`, `.github` 에 이 4개 파일의 인용은 없습니다.
- 지운 파일: `use_cases/notify_payment_obligation.py`, `domain/entities/payment_obligation.py`, `domain/services/payment_obligation.py`, `domain/services/payment_obligation_notice.py`.
- 지운 시험 4개 파일(함수 12개, 보안 표시 0개): `test_payment_obligation_sweep.py`(1), `test_notify_payment_obligation.py`(3), `test_payment_obligation_skip_completed.py`(3), `test_payment_obligation_forecast.py`(5).
- 고친 센서: REG 항목 1개, ② 묶음 건수(3건에서 2건), 도메인 기호 설명 문장, 독스트링의 ②(3)을 ②(2)로.
- 건드리지 않은 것: `payment_obligations` 표(`0013`, `0015` 마이그레이션, `supabase_repo.py`, `test/conftest.py` 의 표 목록)는 DB 명세 몫입니다.
- 문서: 등급 3 줄 끝에 제거 표기. `PLAN_36` Phase 8 의 구현 GREEN 줄과 테스트 줄, `PLAN_00` 의 PLAN_36 행 2곳, `WORKLIST_remaining_phase1` D4, `PLAN_64:294`, `REMAINING_WORK_20260906` impl-unwired-2. PLAN_36 의 'DRAFT/대기'(`DEFAULT_LEAD_DAYS`, 의무 범위, 완료 상태 공급원) 줄은 결정 대기 기록이라 그대로 두었습니다.
- 실행한 명령과 결과
  - `ruff check src test`: 통과. `ruff format --check`: 통과
  - `mypy` 전체: 732 files 이슈 없음
  - `pytest test/unit/lab01 test/unit/application` 와 SENS 9개 파일: 366 passed
- use case 모듈 수(센서 함수 `_use_case_modules` 로 센 값): 42개에서 41개. 하한 `>= 40` 은 낮추지 않았습니다(C11 에서 38개가 됩니다).
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 C10
- 커밋: `c4dbea2b` (21개 파일, 49 추가 623 삭제)
- RED: 시험 파일 3개를 먼저 지우자 `TESTING.md` 경로 인용 센서 2개가 실패하는 것을 확인했고, 그 뒤 `TESTING.md` 를 고쳐 통과시켰습니다.
- 지운 파일: `src/domain/services/flywheel.py`(`is_promotable`, `assert_promotion_consistency`), `gate_placement.py`(`validate_gate_placement`), `progress.py`(`detect_no_progress`, `ProgressSignal`).
- 지운 ports 타입 9개: `EvaluatorVersion`, `JudgeCalibrationReport`, `EvalRubricRegistry`, `GateType`, `EnforcementMode`, `EvaluationContract`, `EvalLayerSpec`, `EvalLoopLevel`, `AutomationInbox`. `ports/__init__.py` 의 import 블록과 `__all__` 에서 18줄을 지웠습니다(이중 등재 양쪽).
- 남긴 타입(P2-Q6): Langfuse 평가 어댑터가 쓰는 `EvalBacktestRun`, `HoldoutDatasetRef`, `PromotionProposal`, `JudgeVerdict`와 `FeedbackFlywheelEntry`, `ReviewJob`, `TriggerKind`, `TriggerSpec`, `Automation`. `TerminationReason.NO_PROGRESS`, `STALLED` 값도 남겼습니다.
- 지운 함수: `async_handoff.build_review_job`(유일한 호출처가 시험이었고 미사용 import 3개를 함께 정리).
- 지운 시험(보안 표시 0개): 파일째 3개(`test_inward_promotion_invariant.py` 5개, `test_gate_placement.py` 6개, `test_progress.py` 7개), 함수 2개(`test_async_identity_handoff.py::test_review_job_cannot_reopen_parent_run`, `test_runtime_state_machine.py::test_no_progress_detection_terminates_run`). `test_runtime_contracts.py` 는 삭제된 타입의 이름 확인과 필드 확인 8곳을 고쳤습니다.
- 문서: `TESTING.md` 11곳 수정, PLAN_33 줄 끝 제거 표기 6곳과 개정 문단 1개, PLAN_27 개정 문단 2개, PLAN_28, PLAN_11 개정 문단, PLAN_46(2), PLAN_25, PLAN_07 줄 끝 제거 표기, `TECH_SPEC.md` 의 `eval_automation.py` 클래스 수(17에서 9)와 합계(87에서 79). 같은 표의 다른 행은 실제 클래스 수와 이미 어긋나 있어(예: `ports/` 전체 클래스 수) 그대로 두었습니다.
- 확인된 사실: PLAN_27 이 인용하는 `test/unit/kernel/test_run_budgets.py` 는 레포에 없습니다. 따라서 무진전/오실레이션 정지 센서는 이번 묶음 이전부터 존재하지 않았고, PLAN_27 개정 문단에 그 사실을 적었습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(변경한 .py 6개): 통과
  - `mypy` 전체: 729 files 이슈 없음
  - `pytest test_runtime_contracts, test_domain_import_order, test_gate_placement_runtime, test_langfuse_eval_runner, test_promotion_gate_single_owner, test_automation, test_triage_routing, test_clean_arch_boundaries, test_testing_md_paths_exist, test_entry_points_cite_paths_that_exist, test_declared_surface_has_a_runtime_path, test_donor_reachability`: 109 passed
  - PG(55468) `test_runtime_state_machine.py`, `test_async_identity_handoff.py`: 12 passed
- use case 모듈 수: 41개 그대로(`use_cases/` 파일을 지우지 않음).
- 남은 문제(다음 작업으로 넘김): `ReviewJob`(ports)은 `build_review_job` 삭제로 `src/` 생성자가 없어졌고 정의, `__init__` 재수출, `test_runtime_contracts.py` 의 필드 확인만 남았습니다. `ExecutorRequired`(C8a에서 기록)와 함께 고아 후보로 기록합니다.

## 묶음 C11
- 커밋: `d8299db7` (파일 삭제 8개, 신규 1개)
- RED: 센서 3개(`test_declared_surface_has_a_runtime_path.py`, `test_work_plan_supersedes_manual.py`, `test_distribution_engine_gaps.py`)를 먼저 고쳐 실행하자 `test_no_new_use_case_is_left_without_a_caller`, `test_manual_consumers_are_exactly_the_registered_ones` 가 실패(2 failed)했고, 그 뒤 파일을 지웠습니다.
- 재확인: 4개 이름을 `git grep -nw` 로 다시 찾았고 정의, 서로의 import, 해당 시험 5개 파일, 센서 문자열 외의 `src/` 참조는 없었습니다. `docs/release/plan68/evidence` 의 freeze, qualification JSON 이 4개 경로를 담고 있으나 읽는 센서가 없고 당시 실행의 기록이라 고치지 않았습니다.
- 지운 파일: `use_cases/distribute_declaration.py`(`distribute_declaration`, `DistributionResult`), `use_cases/distribute_manual.py`, `use_cases/draft_declaration_from_document.py`, `domain/services/declaration_draft.py`.
- 지운 시험: 파일째 4개(함수 23개, `test_declaration_distribution.py` 6, `test_in_flight_policy.py` 4, `test_manual_distribute.py` 1, `test_declaration_drafting.py` 12)와 `test_declaration_distribution_authority.py` 의 보안 표시 시험 4함수(수집 5건). 보안 시험 이름(P2-Q1): `test_non_admin_cannot_distribute`(staff, agent), `test_nothing_is_written_when_the_role_is_refused`, `test_cannot_distribute_into_another_tenant`, `test_a_store_manager_passes_commit_but_still_cannot_distribute`. 같은 규칙(역할 거부, 거절 시 쓰기 없음, 타 테넌트 거부, 점장 거부)을 `work_plan_authoring.py` 의 `_require_hq` 경로에서 재는 시험은 찾지 못했습니다. PLAN_66 의 개정 문단에 이 공백을 적었습니다.
- 유지로 바뀐 항목: 명세가 지우라고 한 보안 시험 5개 중 `test_the_app_role_cannot_write_a_rollout_directly` 는 use case 를 부르지 않고 앱 롤의 직접 INSERT 를 RLS 가 막는지만 SQL 로 재므로 남겼습니다. 따라서 이 파일은 보안 시험 3개(RLS 1, GRANT 2)로 줄고 머리말을 고쳤습니다.
- 옮긴 것: `_brand_plan`, `_item` 을 `test/support/brand_plan.py`(`brand_plan`)로 옮기고 `test_hq_publication_integrity_pg.py` 의 import 를 바꿨습니다.
- 고친 센서: REG `_UNWIRED_USE_CASES` 에서 3개 항목 삭제(② 묶음 0건, ④ 묶음 1건으로 설명 수정), use case 하한 `>= 40` 을 `>= 30` 으로 낮춤. `test_work_plan_supersedes_manual.py` 에서 `distribute_manual.py` 항목과 주석 삭제. `test_distribution_engine_gaps.py` 에서 `_AWAITING_CALLER` 와 그것만 도는 시험 삭제, `_DEFINED_IN` 2개 삭제.
- 문서: PLAN_61 개정 문단 3개('지우지 말고 남긴다' 결정 철회 포함, 원문 유지)와 줄 끝 제거 표기 13곳, PLAN_66 개정 문단 2개와 E18 표기, PLAN_03, PLAN_00, PLAN_64, `REMAINING_WORK_20260906`, plan66 `hq-implementation-map.md`, `T1_document_revision_recheck.md` 줄 표기. 센서가 요구해 `docs/release/plan66/review-findings.json` 의 삭제된 시험 인용을 `removed_file` 과 `superseded` 로 바꿨고(`hq-c704-local-evidence.json` 의 선례와 같은 형식), `docs/agents/memory-index.md` 의 `list-agreement-is-not-correctness` 인용 수(14에서 13)와 머리말 총 인용 수(872에서 871)를 고쳤습니다. 삭제한 시험에 `[[슬러그]]` 인용이 1건 있었기 때문입니다.
- 실행한 명령과 결과
  - `uv run ruff check`, `ruff format --check`(변경한 .py 6개): 통과. 주의: 전역 `ruff`(0.15.0)와 프로젝트 `uv run ruff`(0.15.20)의 결과가 다릅니다(`test_hq_publication_integrity_pg.py` 의 `client` 재정의 F811 이 전역에서만 나옴). 프로젝트 기준은 `uv run` 이며, C10 의 ruff 는 전역으로 돌렸으므로 종합 확인에서 `uv run ruff` 로 다시 확인합니다.
  - `uv run mypy` 전체: 725 files 이슈 없음
  - `pytest test/harness test/unit/application test/unit/api test/unit/domain test/unit/agents test/unit/lab01 test/unit/customer`: 4145 passed, 3 failed(기준선 실패 3건), 2 skipped
  - PG `test_declaration_distribution_authority.py`, `test_hq_publication_integrity_pg.py`, `test_declaration_inbox_pg.py`: 41 passed
- use case 모듈 수(센서 함수로 센 값): 41개에서 38개. 미배선 use case 3개(`confirm_schedule`, `notify_deadline`, `run_labor_eligibility`).
- InFlightSessionPort 확인(요청 사항): `PostgresInFlightSessions` 는 `src/`, `test/` 어디에도 생성하는 곳이 없어 정의만 남은 고아가 되었습니다(B7n). `InFlightSessionPort` 는 그 어댑터의 docstring 인용만 남았습니다. 그 인용 때문에 ARCH-4(`_PORTS_WITHOUT_AN_ADAPTER` 계산)에 신규 위반이 생기지 않았습니다. B7n 에서 어댑터를 지우면 인용이 사라져 센서가 새 위반을 내므로, 포트와 `ports/__init__.py` 2곳, `test_runtime_contracts.py` 의 이름 확인(93행)과 메서드 확인(285행)을 같은 커밋에서 지우면 등재가 필요 없습니다. `DeclarationDistributionPort` 의 `record`, `known_targets` 소비자도 사라졌지만 `PostgresDeclarationDistributions` 는 `declaration_inbox.py` 가 쓰므로 살아 있습니다(a2 영역).
- 남은 문제: `0105_declaration_distribution.sql:8` 의 주석이 삭제된 `test_declaration_distribution.py` 를 인용합니다. 마이그레이션은 고치지 않았습니다.

## 묶음 C12
- 커밋: `3d4821d6` (18개 파일, 32 추가 158 삭제)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py` 의 `_PORTS_WITHOUT_AN_ADAPTER` 에서 `InquiryPort` 항목을 먼저 지우고 실행해 `test_no_new_port_is_declared_without_an_adapter` 가 실패(1 failed, 10 passed)하는 것을 확인한 뒤 포트를 지웠습니다.
- 재확인: 10개 이름을 `git grep -nw` 로 다시 찾았고 정의, `ports/__init__.py` 재수출, `test_runtime_contracts.py`, 센서 문자열, 문서 외의 `src/` 참조는 없었습니다. `Clock` 은 `api/*.py` 8곳이 `Callable[[], datetime]` 별칭을 따로 정의한 별개 심볼이라 영향이 없습니다. 명세가 적은 대로 `OKFConcept` 는 `ports/knowledge.py` 가 쓰므로 남겼습니다.
- 지운 타입 10개: `PaymentChargeOutcome`, `PaymentChargeGatewayPort`(`billing.py` 별칭과 설명 주석), `OKFRef`(`common.py` 별칭), `KnowledgeContext`, `RunTransition`, `Clock`, `ToolDecisionKind`, `InquiryPort`, `InquiryThread`, `InquiryResult`. `ports/__init__.py` 의 import 블록 10줄과 `__all__` 10줄을 함께 지웠고, 미사용이 된 import(`knowledge.py` 의 `ActionRiskTier`, `tool_execution.py` 의 `StrEnum`)와 `adapters.py` 모듈 docstring 의 '문의하기' 언급, `domain/value_objects/knowledge.py` docstring 의 `KnowledgeContext` 언급을 정리했습니다.
- 고친 시험: `test_runtime_contracts.py` 의 이름 목록 4줄과 함수 2개(`test_inquiry_port_has_open_and_reply`, `test_run_transition_matches_plan_27_task_0`) 삭제, `test_runtime_value_objects_are_real_types` 의 `KnowledgeContext` 단언 2곳 삭제. `test_tool_decision_kind_matches_spec_exactly` 는 함수를 지우지 않고 `ToolDecisionKind` 단언 1줄만 지웠습니다(같은 함수 안에 `ToolDecision.kind` 의 `Literal` 5값을 SPEC 과 비교하는 단언이 이미 있어 명세가 말한 재작성이 필요하지 않았습니다). 지운 함수는 모두 보안 마커가 없습니다.
- 고친 센서: `_PORTS_WITHOUT_AN_ADAPTER` 에서 `InquiryPort` 삭제, 독스트링의 현재값(2개에서 1개)과 머리말 표 설명. 어댑터 없는 포트는 `LaborerOutsourcingPort` 하나입니다.
- 문서: SPEC 개정 문단 3개(§3.0.2 의 `RunTransition`, `ToolDecision` 설명 옆의 `ToolDecisionKind`, §6.4.1 의 `KnowledgeContext`)와 27행 `InquiryPort` 인라인 개정 표기(원문 유지), PLAN_27 개정 문단(RunTransition, KnowledgeContext 표 옆), PLAN_28 개정 문단(acceptance 의 `rg` 명령), PLAN_37(2곳), PLAN_23, PLAN_25, `REMAINING_WORK_20260906` 줄 끝 제거 표기. `TECH_SPEC.md` 는 바뀐 모듈 행의 클래스 수를 실제값으로 고쳤고(tool_execution 17에서 16, state_runtime 16에서 11, adapters 5에서 3, knowledge 4에서 3, 합계 79에서 70), 이 표의 다른 행은 실제 클래스 수와 이미 어긋나 있어 그대로 두었습니다.
- 확인된 사실: PLAN_28 이 적은 `VersionSnapshot` 은 `src/` 어디에도 없습니다(C12 와 무관한 기존 불일치). 그래서 PLAN_28 개정 문단은 `RunTransition` 만 말합니다.
- 실행한 명령과 결과
  - `uv run ruff check`, `ruff format --check`(변경한 .py 10개): 통과
  - `uv run mypy` 전체: 725 files 이슈 없음
  - `pytest test/harness test/unit/domain`: 2238 passed, 3 failed(기준선 실패 3건), 2 skipped(`test_domain_import_order`, `test_runtime_contracts`, REG 센서 포함)
- 명세가 적은 `pnpm run verify:full` 은 공통 지침에 따라 실행하지 않았습니다(Phase 끝에 따로 실행). 종합 확인에서 Python 전체 묶음 한 번만 실행합니다.
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 C13 + B7b + B7c
- 커밋: `d0463bfc` (파일 삭제 12개, 수정 2개 코드 파일과 문서 4개)
- RED: 센서 `test_donor_reachability.py` 의 `_SOURCE_HEALTH_AXIS` 7개 항목과 `_SEARCH_AXIS` 1개 항목(S3, 합계 8개)을 먼저 비우고 실행해 `test_unreachable_donor_modules_match_the_intended_list` 가 실패(1 failed, 5 passed)하는 것을 확인한 뒤 파일을 지웠습니다. 이 시험은 양방향이라 파일 삭제와 사전 편집이 한 커밋이어야 합니다.
- 재확인: 이름 약 20개를 `git grep -nw` 로 다시 찾았고 정의, 서로의 import, 해당 시험 4개 파일, 센서 문자열 외의 참조는 없었습니다. `read_entries`(`ledger_repo.py`)는 `audit_repo.py` 가 쓰던 함수이나 `ledger_repo.py` 안과 시험 3곳이 쓰므로 고아가 되지 않았습니다.
- 지운 파일(a1 6개): `use_cases/refresh_criteria.py`, `use_cases/review_metrics.py`, `domain/agents/interfaces/audit.py`, `interfaces/criteria.py`, `value_objects/criteria_feedback.py`, `value_objects/metrics.py`. 같은 커밋의 a2 몫: B7b `infrastructure/agents/persistence/audit_repo.py`(`StoreLedgerAudit`), B7c `infrastructure/agents/external/search_cache.py`(`CachedSearcher`, `StoreSearchCache`). `domain/agents/interfaces/search.py` 에서는 `SearchCache` 포트만 지우고 `SearchPort` 는 남겼습니다.
- 지운 시험: 파일째 4개(함수 21개, 보안 표시 0개). `test_refresh_criteria.py` 5, `test_review_metrics.py` 8, `test_audit_repo.py` 2(B7b), `test_search_cache.py` 6(B7c).
- 고친 센서: `_SOURCE_HEALTH_AXIS`, `_SEARCH_AXIS` 를 지우지 않고 타입을 붙인 빈 dict 로 두었고(`_AWAITING_ENGINE_CUTOVER` 의 선례) 분류 주석을 '비었다'로 고쳤습니다. 새 주석에는 `[[슬러그]]` 인용을 넣지 않았습니다(memory-index 의 인용 수가 변하지 않게 하기 위해).
- 하지 않은 것: `RegionData`, `WeatherData`(`domain/value_objects/driver_data.py`)는 지우지 않았습니다. 소비자 `infrastructure/drivers/region.py`, `weather.py` 와 그 시험(`test_region_mapper.py`, `test_weather_mapper.py`)이 a2 B7h 몫이라 그 처분과 같은 커밋에서 지워야 합니다. 지금 지우면 두 드라이버가 ImportError 입니다. 다음 작업으로 넘깁니다.
- 문서: 등급 3 줄 끝 제거 표기. PLAN_46 6곳(`search_cache`, `refresh_criteria`·`review_metrics`, `criteria`·`audit`, `criteria_feedback`·`metrics`, `audit_repo`, 6.2d), PLAN_45 표 행 3개(`LedgerAuditPort`, `CriteriaProposalPort.propose`, `SearchCache`), PLAN_58 한 줄, `REMAINING_WORK_20260906` 의 impl-donor-1, impl-donor-2 남은 것 줄. PLAN_61:2075('`CriteriaProposal` + `RefreshCriteria` 가 이미 있다')는 착수 전 조사 기록이라 그대로 두었습니다. `PLAN_00_index.md:114` 에는 이 이름들의 인용이 없어 고치지 않았습니다.
- 실행한 명령과 결과
  - `uv run ruff check`, `ruff format --check`(변경한 .py 2개): 통과
  - `uv run mypy` 전체: 717 files 이슈 없음
  - `pytest test/harness test/unit/agents test/integration/agents test/e2e/agents`: 1733 passed, 3 failed(기준선 실패 3건), 29 skipped
  - PG 환경 변수를 붙인 `pytest test/integration/agents test/unit/agents`: 1023 passed, 2 skipped
- 결정 기록: `SearchCache` 는 `REMAINING_WORK_20260906.md` 가 '0.5일 배선으로 끝난다'고 적은 항목이지만, 지시에 따라 삭제했습니다. 같은 질의가 반복 호출되는 비용이 문제가 되면 git 이력에서 복원합니다.
- 유지로 바뀐 항목: `RegionData`, `WeatherData`(위). 남은 문제: 없음.

## 종합 확인
- 실행한 명령: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/harness test/unit test/security`(PG 환경 변수 없음, 7개 묶음 커밋 뒤 한 번).
- 결과: 7691 passed, 3 failed(기준선 실패 3건), 125 skipped, 소요 8분 24초. 실패 3건은 `test_env_key_parity::test_src_env_reads_are_documented_in_env_example`, `test_security_gate_scope::test_the_baseline_has_not_drifted_far_behind_reality`, `test_tracked_binary_assets_stay_bounded::test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling` 이고 모두 기준선 실패입니다. 이 실행에는 PG 환경 변수를 붙이지 않았습니다(skipped 125건의 사유는 집계하지 않았습니다).
- 정적 확인: `uv run ruff check src test` 통과, `uv run ruff format --check src test` 1870 files already formatted, `uv run mypy` 717 files 이슈 없음(7개 묶음 뒤 최종 트리).
- 기준선 실패는 이 묶음의 실패로 세지 않는 3건(`test_env_key_parity`, `test_security_gate_scope` 기준선 표류, `test_tracked_binary_assets_stay_bounded`)입니다. 이 3건 외에 새 실패는 없는지 위 결과의 실패 목록으로 확인했습니다.
- 보안 표시 시험 삭제 기록(P2-Q1): C8b 2개(`test_review_intake_rejects_authenticated_scope_mismatch`, `test_customer_case_safe_projection_does_not_retain_raw_review_text`), C11 4함수(수집 5건, `test_non_admin_cannot_distribute`, `test_nothing_is_written_when_the_role_is_refused`, `test_cannot_distribute_into_another_tenant`, `test_a_store_manager_passes_commit_but_still_cannot_distribute`). C8a, C9, C10, C12, C13 은 보안 표시 시험 삭제가 없습니다. `test_security_gate_scope.py` 의 기준선 상수는 고치지 않았으므로 C14(S8) 재동결에서 다시 측정해야 합니다.
- 센서 현재값: use case 모듈 38개(REG 하한 `>= 30`), 미배선 use case 3개(`confirm_schedule`, `notify_deadline`, `run_labor_eligibility`), 어댑터 없는 포트 1개(`LaborerOutsourcingPort`), 도너 의도 목록의 `_SEARCH_AXIS`, `_SOURCE_HEALTH_AXIS` 는 빈 dict.

## 다음 작업으로 넘기는 항목
1. `RegionData`, `WeatherData`(`domain/value_objects/driver_data.py`): C13 에서 지우지 않았습니다. a2 B7h(`drivers/region.py`, `weather.py`와 시험 `test_region_mapper.py`, `test_weather_mapper.py`)와 같은 커밋에서 지워야 합니다. 모듈 docstring 3행의 이름 나열, `PLAN_02_drivers.md:35,111,112`, SPEC 606-607행(위계상 SPEC 먼저)도 함께 고칩니다.
2. B7n `PostgresInFlightSessions`(`persistence/operation_session_versions.py`): C11 로 `distribute_declaration` 이 사라져 `src/`, `test/` 어디에도 생성하는 곳이 없습니다. 어댑터를 지울 때 `InFlightSessionPort`(`ports/work_plan.py`), `ports/__init__.py` 2곳, `test_runtime_contracts.py` 의 이름 확인(91행)과 `cancel_open_sessions` 메서드 확인(280행)을 같은 커밋에서 지우면 ARCH-4 등재가 필요 없습니다. 어댑터 docstring 이 포트 이름을 인용하는 동안만 센서가 조용하므로, 어댑터만 지우고 포트를 남기면 `_PORTS_WITHOUT_AN_ADAPTER` 위반이 새로 생깁니다.
3. `DeclarationDistributionPort`(`ports/work_plan.py`)의 `record`, `known_targets`: 소비자 `distribute_declaration` 이 사라졌습니다. 어댑터 `PostgresDeclarationDistributions` 는 `declaration_inbox.py` 가 쓰므로 살아 있고, 메서드 단위 처분은 a2 영역입니다. `test_runtime_contracts.py` 의 메서드 확인(274-278행)과 같이 판단합니다.
4. 고아 후보: `ReviewJob`(ports, C10 의 `build_review_job` 삭제로 `src/` 생성자가 없어짐), `domain/errors.ExecutorRequired`(C8a 로 소비자가 0). 모두 계약 어휘라 지우지 않았습니다. 지울지 정해야 합니다.
5. 사라진 권한 시험의 대체: C11 의 보안 시험 4개가 재던 규칙(역할 거부, 거절 시 쓰기 없음, 타 테넌트 거부, 점장 거부)을 `work_plan_authoring.py` 의 `_require_hq` 경로에서 재는 시험을 찾지 못했습니다. 필요하면 새로 만들어야 합니다(PLAN_66 개정 문단에도 적었습니다).
6. 변경할 수 없는 기록: `src/infrastructure/persistence/migrations/0105_declaration_distribution.sql:8` 의 주석이 삭제된 `test_declaration_distribution.py` 를 인용합니다. `docs/release/plan68/evidence` 의 freeze, qualification JSON 과 `docs/release/plan66/session-integration-evidence-20260911.json` 은 당시 실행의 기록이라 고치지 않았습니다.
7. 문서 불일치(이번 묶음과 무관하게 이미 있던 것): `TECH_SPEC.md` 의 포트 표는 바뀐 행만 실제 클래스 수로 고쳤고 나머지 행은 어긋나 있습니다. PLAN_27 이 인용하는 `test/unit/kernel/test_run_budgets.py` 는 레포에 없습니다. PLAN_28 이 적은 `VersionSnapshot` 은 `src/` 에 없습니다. `e2e/specs/mon-02-margin.md:4` 는 레포에 없는 `test/e2e/test_mon02.py` 를 인용합니다(이전 묶음의 삭제로 생김).
8. 도구 차이: 전역 `ruff`(0.15.0)와 프로젝트 `uv run ruff`(0.15.20)의 결과가 다릅니다(`test_hq_publication_integrity_pg.py` 의 F811 이 전역에서만 나옴). 프로젝트 기준은 `uv run` 입니다. C10 은 전역 ruff 로 확인했고 종합 확인의 `uv run ruff check src test` 로 다시 확인했습니다.
9. C14(보안 게이트 기준선 재동결, S8): C1a 부터 C13 까지 반영 후 센서 함수로 `test_security_gate_scope.py:105-106` 두 상수를 다시 측정해야 합니다.
