# PLAN_70 Phase 2 실행 보고 (도메인·애플리케이션 묶음 C1a, C1b, C2, C4, C5)

작성 시작: 2026-10-07. 묶음을 마칠 때마다 갱신합니다.

공통 사항
- 커밋 꼬리말은 시스템 지침에 따라 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` 를 썼습니다(공통 지침 문서의 Opus 5.5 와 다릅니다. 실행한 모델이 Sonnet 5.5 이기 때문입니다).
- 문서(`TESTING.md`, `docs/plans/*.md`, `docs/specs/*.md`)는 작업 트리가 CRLF 이므로 CRLF 를 보존하는 치환 스크립트로 고쳤습니다.
- 기준선(삭제 전): C1a 시험 13개 파일 190 passed, SENS 95 passed.

## 묶음 C1a
- 커밋: `f58f1308` (36개 파일, 42 추가 784 삭제)
- 센서 변경 없음 (RED 단계 생략). `TESTING.md:186` 행 1줄 삭제만 있었고, 이 행은 `test_every_referenced_test_file_exists` 가 지켜 줍니다.
- 지운 파일: `src/application/mon03_dossier.py` 전체(`Mon03DossierDispatcher`, `DossierDispatcherPort`, `AsyncDossierQueue`, `DossierJobStatus`), `test/unit/application/test_mon03_dossier.py` 전체(2개).
- 지운 심볼: `RedactedSummary`, `summary_id_from_ref`, `_REF`, `_HASH_PATTERN`, `STOREOS_ATTR_PREFIX`, `derive_observed_groundings`, `GrantApplication`, `calculate_period_charge`(별칭과 `__all__`), `CAPABILITY_IDS`, `capability_definition_field_names`, `grace_expired`, `resolve_status`, `SamePersonCandidate`, `same_person_candidates`, `is_stale`, `judge_reason`, `JudgeReason`, `Tenant`, `Store`, `User`(core.py와 `entities/__init__` 재수출), `event_for_transition`, `list_inbox`.
- D-12 확인 결과(`RedactedSummary`): 지워도 됩니다. `src/infrastructure/persistence/migrations/0078_redacted_summaries.sql:28-29` 에 `CONSTRAINT redacted_summaries_retention_after_creation CHECK (retention_until > created_at)` 가 있습니다. 저장 경로 `src/infrastructure/api/redacted_summaries.py` 의 `record` 는 `summary_rejection` 으로 본문 규칙을 먼저 검사하고 `retention_until` 을 `created_at + _RETENTION` 으로 계산해서 넣습니다. 따라서 '유지로 바뀜(D-12 확인 실패)' 이 아닙니다.
- `coerce_role` 단독 시험 확인 결과: 단독 시험은 없었습니다. `authorize_tool_for_role("superuser")` 가 `InvalidValue` 를 내는지는 `test_rbac_matrix.py`(보안)가 간접으로 재고, `test_knowledge_upload_authz.py` 는 `coerce_role` 이 특정 역할 문자열을 거부하는지 잽니다. 그러나 `Actor` 에서 미지의 role 을 거부하는 시험은 없었으므로 `test_entities.py` 에 `test_actor_role_must_be_in_enum` 1개를 추가했습니다(그래서 삭제 26개, 추가 1개, 순감 25개).
- 시험 수정: `test_ref_round_trips` 는 `summary_id_from_ref` 단언을 빼고 `test_ref_has_the_redacted_prefix` 로 이름을 바꿨습니다(형식 단언 유지). `grace_expired` 사용 2곳은 `days_remaining(...) <= 0` 으로 바꿨습니다. `CAPABILITY_IDS` 사용은 `CAPABILITY_CATALOG` 로, `capability_definition_field_names` 사용은 `dataclasses.fields(CapabilityDefinition)` 으로 바꿨습니다. `list_inbox` 단언 4줄과 `event_for_transition` 단언 1줄은 뺐습니다. PG 시험 `test_observation_to_grounding.py::_derive` 는 `derive_with_report(...).groundings_written` 호출로 바꿨습니다.
- 삭제한 시험 함수: `test_foreign_refs_do_not_resolve`(파라미터 5), `TestExpiry` 2개, `resolve_status` 4개, `TestCandidates` 6개, `test_is_stale_ttl`, `judge_reason` 3개, `Tenant`·`Store`·`User` 5개, 합계 26개와 `test_mon03_dossier.py` 2개. 커밋 메시지에는 순감 값 25개로 적혀 있습니다.
- 문서: `TESTING.md` 186행 삭제, `TECH_SPEC.md` 99행에서 `mon03_dossier` 삭제, `PLAN_50:68`, `PLAN_04:35,149`, `PLAN_40:77` 문구 수정, `PLAN_61:2294` 줄 끝에 제거 표기(`judge_reason()`). `PLAN_04:78,156` 과 `WORKLIST_api_domain_extraction.md:37` 은 `match_grants`(C1c) 줄이라 건드리지 않았습니다. `PLAN_51:166` 의 `mon03_dossier.py:162` 는 과거 사건 기록이므로 그대로 둡니다.
- 모듈 docstring 정리: `grant.py`, `grant_source.py`, `staff_identity.py`, `manual_eval.py`, `core.py`, 시험 docstring 몇 곳.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바꾼 py 28개): 통과
  - `mypy` 전체: 762 files 이슈 없음
  - `pytest` 12개 시험 파일: 163 passed (기준선 190 중 `test_mon03_dossier.py` 2개는 파일째 삭제되어 188 이 남고, 파라미터 전개를 포함해 26개를 지우고 `test_actor_role_must_be_in_enum` 1개를 더하므로 188 - 26 + 1 = 163)
  - `pytest` SENS 9개 파일: 95 passed
  - `pytest test/unit/domain test/unit/application test/unit/mon test/unit/okf test/unit/billing test/unit/phase2 test/unit/api/test_redacted_summary_api.py test/unit/test_onboarding_composition.py`: 1986 passed
  - PG `test/integration/test_observation_to_grounding.py`: 8 passed
- 유지로 바뀐 항목: 없음
- 남은 문제: 없음. REG 센서의 use case 하한(`>= 40`)은 이 묶음에서 건드리지 않았습니다(use case 모듈 수는 `mon03_dossier` 가 `use_cases/` 밖이라 54개 그대로입니다).

## 묶음 C1b
- 커밋: `9de19741` (3개 파일, 7 추가 159 삭제)
- 센서 변경 없음 (RED 단계 생략).
- 지운 심볼(`src/domain/entities/onboarding.py`): `WorkspaceState`, `WorkspaceEvent`, `_WORKSPACE`, `transition_workspace`, 도메인 `ProvisionalWorkspace`, `BillingSubscription`, 온보딩 `Store`. `TRANSITION_TABLES` 는 3개 표만 남깁니다. `application/use_cases/workspace_provisioning.py` 의 같은 이름 `ProvisionalWorkspace` 는 `api/onboarding.py` 가 쓰므로 그대로 둡니다.
- 삭제한 시험 8개(`test_onboarding_entities.py`): `TestWorkspace` 2개, `test_unpaid_workspace_data_is_retained`, `BillingSubscription` 3개, `Store` 2개(파라미터 시험 하나가 2건으로 수집되어 수집 기준으로는 9건).
- 수정한 시험 2곳: `test_the_tables_are_not_empty`(4 에서 3), `test_every_other_state_is_actually_reachable`(`WorkspaceState` 항목 제거). 파일 머리말에서 [P3] 항목 1줄 삭제.
- 문서: `PLAN_47:371-383` 에 제거 표기와 시험 건수(24건에서 15건)를 반영했습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 762 files 이슈 없음
  - `pytest test_onboarding_entities.py test_contract_enum_label_parity.py`: 49 passed (`TRANSITION_TABLES` 필터 확인)
  - `pytest` 인접 8개 파일(`test_feature_gate`, billing·grants·paid_feature api, `test_qa_grant_seed_access`, `test_onboarding_composition` 포함): 215 passed
  - `pytest` SENS: 95 passed
- 유지로 바뀐 항목: 없음. 남은 문제: 없음.

## 묶음 C2
- 커밋: `b714b35a` (30개 파일, 39 추가 974 삭제; `recipe.py` 는 `test/support/recipe_inputs.py` 로 rename 감지)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py` 의 `_UNWIRED_USE_CASES` 에서 6개 항목을 먼저 지우고 실행해 `test_no_new_use_case_is_left_without_a_caller` 가 실패(1 failed, 11 passed)하는 것을 확인한 뒤 코드를 지웠습니다.
- 지운 파일: `src/application/use_cases/` 의 `compute_margin.py`, `register_recipe.py`, `alert_loss.py`, `emit_margin_signal.py`, `ingest_sales.py`(`ingest_sales_from_source`, `SaleLine`, `SalesReport`, `assess_input_quality` 포함), `suggest_parking_reserve.py`, `src/domain/events/margin_signal.py`.
- 지운 심볼: `margin_calc.suggest_parking_reserve`, `DEFAULT_RESERVE_RATE`(`ParkingReserve` import 와 모듈 docstring 정리), 포트 `SalesSourcePort`(`ports/adapters.py` 정의, `ports/__init__.py` import 와 `__all__` 각 1줄, `adapters.py` 의 미사용 import 2개), `test/fakes.py` 의 `FakeSalesSource`.
- 옮긴 것: `src/domain/entities/recipe.py`(`Ingredient`, `Recipe`, `MenuCost`)를 `test/support/recipe_inputs.py` 로 옮겼습니다. `test_margin_calc.py`(`MenuCost`)와 `test_plan40_local_feature_loops.py`(`Ingredient`, `Recipe`)의 import 를 바꿨습니다.
- 지우지 않은 것: `ParkingReserve`(`entities/margin.py`). `phase2_operations` 의 `TaxEstimateInput`, `TaxReviewPackage` 가 필드 타입으로 계속 쓰므로 C8a 까지 소비자가 남습니다. POS 드라이버(`pos_sales.py`, `build_pos_sales_driver`)도 지우지 않았고 `SalesSourcePort` 를 가리키던 주석 4곳(`drivers/notify.py`, `drivers/pos_sales.py` 2곳, `composition/parts.py`)과 `test_pos_sales_driver.py` 머리말만 고쳤습니다.
- 삭제한 시험 17개: `test_mon02.py`(2), `test_margin_input.py`(5), `test_margin_report.py`(5), `test_mon02_real_repo.py`(1), `test_ingest_sales_from_source.py`(3) 파일째, `test_margin_calc.py::test_recipe_material_cost_from_bom`(1).
- 고친 센서: REG `_UNWIRED_USE_CASES` 6개 항목과 설명 문장, 분류 건수(①8 에서 3, ②4 에서 3). `test_runtime_contracts.py` 에서 이름 목록의 `SalesSourcePort` 1줄과 `hasattr(ports.SalesSourcePort, "fetch")` 단언 1줄(나머지 `SalesLine`, `SalesSnapshot` 단언은 유지).
- use case 모듈 수: 54개에서 48개(`ls` 로 센 값). 하한 `>= 40` 은 낮추지 않았습니다.
- 문서: `TESTING.md` MON-02 행, `PLAN_05B` 10줄(제거 표기), `PLAN_64:293`, `PLAN_68A:114`, `REMAINING_WORK_20260906.md:629` 에 제거 표기 또는 문구 수정을 했습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`(바꾼 py 13개): 통과
  - `mypy` 전체: 754 files 이슈 없음
  - `pytest test_margin_calc.py test_plan40_local_feature_loops.py test_pos_sales_driver.py`: 21 passed, 1 skipped
  - `pytest` SENS: 95 passed
  - PG `test_margin_api_pg.py test_margin_manual_entry_pg.py`: 14 passed
  - `pytest test/harness test/unit/mon test/unit/domain test/unit/application test/unit/drivers`: 2811 passed, 4 failed. 4건 중 3건(`test_env_key_parity`, `test_security_gate_scope` 표류, `test_tracked_binary_assets`)은 기준선 실패입니다. 나머지 `test_deep_screens_are_reachable::test_every_deep_screen_has_a_way_in`(`/work/inspections/[sessionId]` 링크 없음)은 web 화면 링크를 읽는 센서이고 이 묶음이 바꾼 파일과 관련이 없습니다(웹 담당 작업 중 상태로 보입니다).
- 유지로 바뀐 항목: 없음
- 남은 문제: `e2e/specs/mon-02-margin.md:4` 가 삭제한 `test/e2e/test_mon02.py` 를 인용합니다. 웹 담당 영역(`e2e/`)이라 고치지 않았으니 웹 담당 또는 마무리 단계에서 정리해야 합니다. 이 문서는 센서가 읽지 않습니다.

## 묶음 C4
- 커밋: `a862d48d` (15개 파일, 22 추가 554 삭제)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py` 의 `_UNWIRED_USE_CASES` 에서 3개 항목을 먼저 지우고 실행해 `test_no_new_use_case_is_left_without_a_caller` 가 실패(1 failed, 11 passed)하는 것을 확인한 뒤 코드를 지웠습니다.
- 지운 파일: `use_cases/grade_manual_check.py`, `use_cases/detect_repeat_miss.py`, `use_cases/notify_missing.py`, `domain/services/grader.py`, `domain/events/manual_check_evaluated.py`.
- 지운 시험 8개(파일째): `test_grader_loop.py`(3), `test_exe01_loop.py`(1), `test_exe01_telemetry.py`(2), `test_manual_notify.py`(2).
- 명세에 없던 연쇄 수정(발견): `test/unit/application/test_notify_boundary.py::test_notify_missing_uses_same_boundary_for_each_target` 이 `notify_missing` 을 import 해서 부릅니다. 지우지 않으면 파일 전체가 수집 오류가 되므로 이 함수 1개와 import 만 지웠습니다. 파일 나머지 3개는 C6(`notify_boundary` 묶음)가 지울 때까지 남고, C6 의 기대 감소는 4개에서 3개로 바뀝니다. 명세 §4.2 의 `notify_boundary` 시험 4개 목록에는 이 의존이 적혀 있지 않았습니다.
- 고친 센서: REG `_UNWIRED_USE_CASES` 3개 항목(`grade_manual_check`, `detect_repeat_miss`, `notify_missing`), 설명 문장, 분류 건수(①3 에서 2, ④7 에서 4).
- use case 모듈 수: 48개에서 45개. 하한 `>= 40` 은 낮추지 않았습니다. 다음 묶음(C5)에서 44개가 됩니다.
- `domain/events/__init__.py`: `grant_outcome.py` 가 남아 있으므로 지우지 않았습니다(C5 가 마지막 이벤트 모듈을 지웁니다).
- 문서: `TESTING.md` EXE-01 행(`notify` 와 e2e 칸 제거, `distribute` 는 C11 몫이라 유지), `PLAN_03` 9줄, `PLAN_64` 5줄, `REMAINING_WORK` 2줄(제거 표기).
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 749 files 이슈 없음
  - `pytest test_judge_against_standard.py test/unit/exe test_notify_boundary.py`: 75 passed
  - `pytest` SENS: 95 passed
  - PG `test_exe01_real_repo.py` 와 `test_manual_eval`, `test_manual_capture`, `test_manual_distribute`, `test/unit/exe`, `test/unit/application`, `test_manual_eval_result`: 289 passed
- 유지로 바뀐 항목: 없음

## 묶음 C5
- 커밋: `296412ff` (11개 파일, 20 추가 225 삭제)
- RED: 센서 `test_declared_surface_has_a_runtime_path.py` 에서 `improve_matching` 항목을 먼저 지우고 `test_no_auto_submit.py` 의 `_SCANNED_MODULES` 에서도 뺀 뒤 실행해 `test_no_new_use_case_is_left_without_a_caller` 가 실패(1 failed, 15 passed)하는 것을 확인했습니다.
- 이벤트 모듈 확인: `git ls-files src/domain/events` 결과가 `__init__.py` 와 `grant_outcome.py` 둘뿐이었습니다(`margin_signal` 은 C2, `manual_check_evaluated` 는 C4 에서 이미 삭제). 다른 이벤트 모듈이 없으므로 C5 에서 패키지 전체를 지웠습니다. 디스크에는 무시 대상인 `__pycache__` 만 든 빈 디렉터리가 남아 있습니다(`rm -rf` 가 권한 정책으로 거부되어 지우지 않았고 git 추적 대상이 아닙니다).
- 지운 파일: `use_cases/improve_matching.py`(`BizTypeAccuracy`, `summarize_accuracy`, `improve_matching`), `domain/events/grant_outcome.py`, `domain/events/__init__.py`, `test/unit/mon/test_grant_telemetry.py`(3개).
- 고친 시험·센서: `test_mon03_loop.py` 에서 `improve_matching`, `GrantOutcomeEvent` import 와 Learn 구간 제거(수집, 매칭, 초안, 알림 구간 유지). `test_no_auto_submit.py` 의 `_SCANNED_MODULES` 에서 `improve_matching` 제거(보안 시험을 지우지 않았고 스캔 대상이 4개에서 3개). REG 항목, 설명 문장, 분류 건수(④4 에서 3).
- use case 모듈 수: 45개에서 44개. 하한 `>= 40` 은 낮추지 않았습니다.
- 문서: `PLAN_04` 5줄, `PLAN_64:324`, `REMAINING_WORK:645` 에 제거 표기, `TECH_SPEC.md` 구조 표에서 `events/` 행과 `entities/` 행의 `recipe`(C2 몫) 이름 삭제. 표의 파일 수(107, 53, 21 등)는 이미 실제(242, 91, 51 등)와 크게 달라서 손대지 않았습니다.
- 실행한 명령과 결과
  - `ruff check`, `ruff format --check`: 통과
  - `mypy` 전체: 746 files 이슈 없음
  - `pytest test_mon03_loop.py test_no_auto_submit.py test_grant_deadline.py test/unit/mon`: 36 passed
  - `pytest` SENS: 95 passed
- 유지로 바뀐 항목: 없음


## 종합 확인 (C5 커밋 뒤, 5개 커밋 전체)
- `pytest test/harness test/unit test/security test/e2e`(PG 환경 변수 없이): 4 failed, 7860 passed, 170 skipped (536초).
- 실패 4건: `test_env_key_parity::test_src_env_reads_are_documented_in_env_example`, `test_security_gate_scope::test_the_baseline_has_not_drifted_far_behind_reality`, `test_tracked_binary_assets_stay_bounded` 3건은 기준선에서 이미 실패하던 시험입니다. `test_deep_screens_are_reachable::test_every_deep_screen_has_a_way_in`(`/work/inspections/[sessionId]` 링크 없음)은 web 화면 링크를 읽는 센서로 이 작업이 바꾼 파일과 관련이 없고 웹 담당 작업 중 상태로 보입니다.
- `pnpm run verify:full` 은 실행하지 않았습니다(공통 지침상 Phase 끝에 따로 실행).
- 커밋 5개: C1a `f58f1308`, C1b `9de19741`, C2 `b714b35a`, C4 `a862d48d`, C5 `296412ff`. 모두 해당 경로만 `git commit -- <경로>` 로 만들었고 `web/`, `e2e/` 경로는 포함하지 않았습니다.
- use case 모듈 수 추이: 54(C1a, C1b) 에서 48(C2), 45(C4), 44(C5). REG 하한 `>= 40` 은 낮추지 않았습니다. 40 아래로 처음 내려가는 묶음은 C3, C9, C11 이후입니다(C3 가 2개, C9 가 1개를 지우면 41 이 되고 C11 에서 38 이 됩니다).

## 명세와 달랐던 점 요약
- C1a: `coerce_role` 단독 시험이 없어 `Actor` 용 시험 1개를 추가했습니다. `RedactedSummary` 는 D-12 확인을 통과해 지웠습니다.
- C2: `ParkingReserve` 는 `phase2_operations` 가 계속 써서 지우지 않았습니다. `test/support/recipe_inputs.py` 를 새로 만들었습니다.
- C4: `test_notify_boundary.py` 의 시험 1개(`test_notify_missing_uses_same_boundary_for_each_target`)가 `notify_missing` 을 부르므로 C4 에서 지웠습니다. C6 의 기대 감소는 4개에서 3개입니다.
- C5: `domain/events` 패키지 전체가 비어 폴더까지 정리했습니다.
- 남은 일(이 작업 밖): `e2e/specs/mon-02-margin.md:4` 가 삭제된 `test/e2e/test_mon02.py` 를 인용합니다(웹 담당 영역).
