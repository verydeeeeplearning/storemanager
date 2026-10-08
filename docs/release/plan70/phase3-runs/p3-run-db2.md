# PLAN_70 Phase 3 실행 결과 - DB·PG 묶음 2 (D-22, D-23, D-20, D-03, D-44)

## 요약

| 항목 | 커밋 | 한 줄 |
|---|---|---|
| D-22 | `fd2c787d` | 결제 웹훅 서명 함수와 공급자 없는 설정값 삭제 |
| D-23 | `184c2db4` | 점검 사진 AI 판독 사슬과 `rendered_results` 표 삭제(migration 0178) |
| D-20 | `20428c2a` | 골든 평가 실행기가 없는 운영 `/tick`이 500 대신 건너뛰기와 사유를 보고, 요청은 409로 거절 |
| D-03 | `f4acbda9` | `/tick` 하루 1회 마감 점검, 7일과 3일 전 앱 안 알림(migration 0179) |
| D-44 | `03cc69fe` | 운영자 긴급 정지 도구, 절차 문서, 표 쓰기 불변식 센서 |

- 사용자에게 남는 결정(코드로 정할 수 없는 것): D-03 알림을 점주가 어디서 보는가(`run_id` 없는 행을 읽는 화면이 없음), D-44 전용 DB 역할과 승인자 규칙과 도구의 이미지 탑재.
- 이 묶음에서 PG 시험을 실행한 사람은 저뿐이며, 각 항목의 PG 재실행은 항목 안에서 마쳤습니다. 별도 재실행 필요 목록은 없습니다.
- hosted DB에는 아무것도 적용하지 않았고, `deploy/*/Dockerfile`과 PLAN_70 문서는 수정하지 않았습니다.

작성 시작: 2026-10-08. 항목을 마칠 때마다 갱신한다.

## D-22 결제 웹훅 서명 함수·공급자 없는 설정값 제거

- 커밋: `fd2c787d` (fix(plan70): D-22 ...)
- 공통 참고: 커밋 꼬리말은 하네스 지시에 따라 `Co-Authored-By: Claude Sonnet 5.5`를 썼습니다(공통 지침은 Opus 5.5로 적혀 있었으나 이 작업을 실제로 한 모델 이름을 적는 것이 맞다고 판단했습니다).
- RED: `test/unit/drivers/test_toss_billing_transport.py::test_composition_hands_the_transport_the_api_key_and_nothing_else`. 수정 전 실패 출력: `At index 0 diff: {'api_key': '...', 'webhook_secret': 'whsec_left_over_in_the_environment'} != {'api_key': '...'}`.
- 수정: `payment_gateway.py`의 `verify_webhook_signature`와 `import hmac` 삭제, `parts.py`의 `PAYMENT_WEBHOOK_SECRET_ENV`와 `webhook_secret` 자격증명 삭제('셋이 함께' 주석은 실제 분기(둘)에 맞게 '둘이 함께'로 정정), `.env.example`의 `PAYMENT_GATEWAY_WEBHOOK_SECRET` 키와 설명 삭제(이유 한 줄만 남김), `toss_billing.py` `from_credentials` 주석 정정, `test_toss_billing_transport.py` 입력에서 `webhook_secret` 제거, `test_payment_gateway.py`의 웹훅 서명 절(시험 함수 4개, 매개변수 5건 포함)과 `hashlib`·`hmac` import 삭제.
- 문서: `docs/operations/REMAINING_WORK_20260906.md` secret-14를 `[x]`로 바꾸고 처리 줄을 더했으며, billing-3 문장에 삭제 사실을 덧붙이고 처리 줄을 더했습니다(수신 기능 자체는 billing-3에 그대로 남음).
- 실행: `ruff check`·`ruff format --check` 바꾼 5개 파일 통과, `mypy` 이상 없음(698개 파일). `pytest test_env_key_parity test_payment_gateway test_toss_billing_transport test_security_gate_scope test_clean_arch_boundaries test_prod_assembly` 111 passed.
- 삭제한 시험에 보안 표시는 없었습니다(보안 기준선 영향 없음).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Phase 3 표의 D-22를 '완료(fd2c787d)'로 표시하면 됩니다.
- 남은 문제: 결제 웹훅 수신 기능(billing-3)은 사용자 결정대로 후속입니다.

## D-23 점검 사진 AI 판독 사슬과 rendered_results 표 제거

- 커밋: `184c2db4`
- 소비자 재계산(`git grep -w`): `build_vision_gateway`(composition/parts/__init__과 시험만), `VisionDriver`(생성은 시험만), `evaluate_manual_check`(`work_engine_judges`의 `finalize_projection` import와 시험만), `PostgresRenderedResultStore`(시험만), `rendered_results`(0009, 0015 정책 루프, 저장소 파일, conftest 목록, 0177 시험), `make_deepseek_vision_provider`(parts 안 `build_vision_gateway`와 시험만). 보고서 가정과 같았습니다.
- RED: `test/integration/test_plan70_phase3_drop_rendered_results_pg.py`(PG). migration 0178이 없고 표가 남아 5 failed, 2 passed(이웃 표 존재 대조). 실패 줄: `public.rendered_results 이 마이그레이션 뒤에도 남아 있다`, `FileNotFoundError ... 0178_plan70_drop_rendered_results.sql`.
- 로컬 DB 읽기 전용 확인: `storeos_dev`의 `rendered_results` 행 수 0(표 존재), `storeos_k05`도 0.
- 지운 것: `drivers/vision.py`, `use_cases/evaluate_manual_check.py`(`finalize_projection`, `state_query` 포함), `persistence/rendered_result_store.py`, `build_vision_gateway`(parts, `composition/__init__.py`), `deepseek_provider.py`의 `make_deepseek_vision_provider`·`_sanitized_image_payload`·`DEFAULT_VISION_MODEL`, `work_engine_judges.py`의 `manual_check_judge`·`ManualEvaluate`, 포트 `RenderedResultStore`·`VisionEvaluator`, 값 객체 `VisionJudgment`·`VisionStatus`, `.env.example`의 `DEEPSEEK_VISION_MODEL`과 `DEEPSEEK_ALLOWED_MODELS`의 vision-exp 항목, migration `0178_plan70_drop_rendered_results.sql`(행 수 가드 55000, `row_security=off`, CASCADE와 IF EXISTS 없음).
- 남긴 것과 이유(소비자 재계산 결과):
  - `ManualCheckEvalResult`, `manual_eval.py`(`ItemResult`, `judge`), `Manual` 엔티티, `CheckStatus`: 지운 뒤에는 운영 소비자가 없고 자체 단위 시험만 있습니다(`test_manual_eval_result.py`, `test_judge_empty_manual.py`, `test_manual_domain.py`). 보고서의 삭제 범위에 없어서 남겼고, `test_work_plan_supersedes_manual.py`의 등재에서 `evaluate_manual_check.py`만 빼고 `manual_eval.py`는 남겼습니다. 후속 정리 후보입니다.
  - `ImageSanitizerPort`, `vision_capable` 가드, OKF 인입 vision(`okf/vision_gateway.py`, `build_okf_ingest_vision`): 다른 용도입니다.
  - `model_pricing.py`의 `deepseek-v4-flash-vision-exp` 가격 항목: 과거 지출 계산을 위해 남겼습니다(후속 정리 후보).
  - `docs/specs`의 `VisionJudgment와 ManualCheckEvalResult`, `StoragePort·VisionEvaluator·NotifyPort` 나열(Agentic 기능 상세기획 1797, 1812행): 제품 SPEC 본문이라 고치지 않았습니다.
- 시험 정리: 사슬 전용 파일 9개 삭제(`test_deepseek_vision_live`, `test_vision_eval`, `test_vision_gateway`, `test_manual_eval`, `test_exe01_real_repo`, `test_rendered_result_state`, `test_vision_driver_carries_the_image`, `test_deepseek_vision_provider`, `test_vision_gateway_build`). 엔진 성숙도 불변식(M1 비단정, `Verdict` 생성자 거절)은 `test_work_engine_manual_judge.py`를 `test_work_engine_maturity_contract.py`로 옮겨 남기고 M2 양성 대조를 더했습니다(변이: `may_assert_a_verdict`를 M1로 완화하면 2개가 빨개짐, 되돌림). `test_vision_cannot_reach_a_text_model.py`는 `VisionDriver`를 통하던 2개만 지우고 게이트웨이 양성 대조 1개를 더했으며 선언 센서를 정확히 1곳으로 조였습니다. `test_declared_surface_has_a_runtime_path.py`의 실물 선례를 `StandardRevisionReviewPort`로 바꿨습니다. `test/conftest.py`의 표 목록과 0177 시험의 '남긴 표'에서 `rendered_results`를 뺐습니다.
- 지운 보안 표시 시험 이름(커밋 본문에도 있음): `test_the_bytes_are_sanitized_before_they_leave`, `test_a_rejected_image_is_not_transmitted`, `test_assembling_without_a_storage_or_sanitizer_is_refused`(`test_vision_driver_carries_the_image.py`), `test_a_photo_judgment_is_refused_by_a_blind_gateway`, `test_the_same_photo_passes_when_the_slot_actually_sees_images`(`test_vision_cannot_reach_a_text_model.py`). 새로 더한 보안 시험 1개. 보안 게이트 실측 224파일/960함수, 하한 223/956이라 재고정은 하지 않았습니다.
- 문서: PLAN_61 9.4, 9.4a, 개정 문단, 사진 판정 절, PLAN_03, PLAN_02, PLAN_00, PLAN_64에 삭제 표기를 덧붙였고 `TESTING.md` 취소선, `docs/agents/memory-index.md` 인용 수(871 -> 859), `REMAINING_WORK` impl-fn-orphan-1에 처리 줄을 더했습니다.
- 실행: ruff check, ruff format --check, mypy 695개 파일 이상 없음. PG 포함 12개 파일 묶음 147 passed, 9 skipped(전부 `test_okf_kp_rls` knowledge-plane DB 미가용). PG 없는 `test/unit test/security test/e2e test/readiness` 6987 passed, 160 skipped, 1 xfailed. 첫 묶음에서 인용 수 색인과 `TESTING.md` 경로 센서 4건이 빨개져 고친 뒤 통과.
- PG 재실행 필요: 없음(내가 이 묶음에서 실행함).
- 계획서에 반영할 내용: PLAN_70 Phase 3의 D-23(그리고 D-35 사진 부분)을 `184c2db4`로 완료 표시. 위 '남긴 것' 중 `ManualCheckEvalResult`/`manual_eval`/`Manual` 소비자 0건 묶음을 후속 정리 후보로 기록.
- 남은 문제: 없음.

## D-20 골든 평가 실행기 없는 tick

- 커밋: `20428c2a` (fix(plan70): D-20 ...)
- 결함 재현: 운영 worker는 driver와 골든 평가 실행기 팩토리를 모두 넘기지 않습니다. 종전 식은 그 모양에서 `golden_eval_configured`가 참이었고, 골든 분기가 tenant마다 예외를 내 `/tick`이 500이었습니다. `POST /v1/evals/runs`는 아무도 처리하지 않는 요청을 쌓았습니다.
- RED (수정 전 소스를 `git archive HEAD`로 스크래치 디렉터리에 풀어 새 시험만 실행, 작업 트리는 건드리지 않음):
  - `test_build_tick_runtime_in_the_production_shape_skips_golden_and_says_why`: `assert True is False`.
  - `test_build_tick_runtime_with_an_injected_factory_reports_no_skip_reason`: `KeyError: 'golden_eval_skipped_reason'`.
  - `test_build_tick_runtime_logs_where_a_golden_runtime_failure_came_from`: 로그에 `in failing_golden_factory`가 없고 `RuntimeError`만 있음.
  - `test_eval_run_api_says_when_no_golden_runner_exists`: `ImportError: cannot import name 'EvalRunnerUnavailable'`.
  - `test_tick_golden_eval_state.py`: `ImportError: cannot import name 'exception_origin'`.
  - `test_eval_promotion_api_pg.py`: 새 인자를 받지 못해 fixture 30건이 `TypeError: ... unexpected keyword argument 'golden_runner_available'`.
- 수정 위치:
  - `src/infrastructure/composition/runtime.py:2728` `golden_eval_state`(팩토리가 있어야 구성), `:2973` 호출, `:3428` 보고서 키 `golden_eval_skipped_reason`, `:2747` `exception_origin`, `:3321` 로그에 사용. 운영 기동 거부(`production /tick requires the golden evaluation runtime`)는 삭제했습니다.
  - `src/infrastructure/api/eval_promotion.py:94` `EvalRunnerUnavailable`, `:350` 인자 `golden_runner_available`(기본 거짓), `:849` 관리자 인가 다음 거절, `:2009` 409 `golden_eval_runner_unavailable`.
  - `src/infrastructure/composition/runtime.py:455` `build_eval_promotion_service`가 명시적으로 거짓을 넘깁니다.
- 실행: PG 환경 변수를 준 `test_tick_runtime.py`, `test_eval_promotion_api_pg.py`, `test_tick_golden_eval_state.py`, `test_golden_eval_api.py` 62 passed, skip 0. 팩토리를 주입한 기존 `golden_eval_configured is True` 단언은 그대로 통과했습니다. PG 없이 `test/unit/api test/unit/runtime test/unit/test_composition.py test_clean_arch_boundaries test_security_gate_scope test_declared_surface_has_a_runtime_path test_env_key_parity test/readiness/test_prod_assembly` 1043 passed, 1 skipped(symlink 생성 불가 환경 skip). ruff 바꾼 파일 통과, mypy 639개 파일 이상 없음.
- 알아둘 점:
  - `APP_ENV=prod` 실제 기동 경로는 직접 실행하지 않았습니다. 운영 모양 조립에는 운영 환경 변수 전체가 필요해서, 순수 함수 시험과 소스 확인으로 대신했습니다.
  - `scripts/seed/seed_franchise_demo.py:2313`의 `_non_golden_tick_errors`는 지우지 않았습니다. 이제 필요하지 않은 우회입니다(후속 정리 후보).
  - `ruff check src test` 전체에서 `test/unit/test_demo_seed_failure_is_loud.py:426` E501 1건이 남아 있습니다. 이 항목이 바꾸지 않은 커밋된 파일의 기존 문제입니다.
  - `docs/plans/PLAN_58_demo_llm_activation.md` 1268행과 `docs/qa/report-20260824.md`의 BUG-QA-001/002는 옛 증상 기록이라 고치지 않았습니다.
- PG 재실행 필요: 없음(내가 이 묶음에서 실행함).
- 계획서에 반영할 내용: Phase 3의 D-20을 `20428c2a`로 완료 표시. BUG-QA-001(골든 구성 거짓 보고)과 BUG-QA-002(로그에 타입만)가 함께 닫혔다고 적을 수 있습니다.
- 남은 문제: 골든 평가 실행기를 worker에 꽂는 일은 이 항목의 범위 밖입니다. 꽂는 날 `build_eval_promotion_service`의 `golden_runner_available`도 함께 켜야 합니다.

## D-03 지원사업 마감 점검 단계

- 커밋: `f4acbda9` (fix(plan70): D-03 ...). 옵션 A 그대로입니다. Phase 6.9는 하지 않았습니다.
- 결함 재현: `notify_deadlines` 호출처가 `src/`에 0건이었고, 발송기에 중복 방지가 없었습니다. 화면은 남은 날수만 보여 줬습니다.
- RED (구현 전에 먼저 작성, 실행 기록 `db2-d03-red.log`): 도메인 시험 `ModuleNotFoundError: src.domain.services.grant_deadline_alert`, 응용 시험 `ImportError: cannot import name 'AlertOutcome'`, PG 시험 2파일 `ModuleNotFoundError: src.infrastructure.runtime.grant_deadline_sweep`, 조립 시험 4건 `TypeError: build_tick_runtime() got an unexpected keyword argument 'grant_deadline_worker'`, 운영 모양 `test_tick_runtime` 시험 `KeyError: 'grant_deadline_configured'`.
- 수정 위치:
  - 도메인 규칙 `src/domain/services/grant_deadline_alert.py`: `alert_days_left`(정확히 7일, 3일), `is_sweep_due`(한국 시각 9시 이후), `sweep_date`(한국 달력).
  - 응용 `src/application/use_cases/notify_deadline.py`: `sweep_grant_deadlines`와 포트 `DeadlineCandidates`, `DeadlineAlertLog`. 옛 `notify_deadlines`, `DeadlineItem`, `expire_status`(만료 반환)는 삭제했습니다.
  - 어댑터 `src/infrastructure/runtime/grant_deadline_sweep.py`: `PostgresDeadlineCandidates`(목록 화면과 같은 `explain_eligibility`, F06 접근 판정, fail 제외), `PostgresDeadlineAlertLog.deliver_once`(기록 행과 알림 행이 한 트랜잭션), `PostgresGrantDeadlineSweeper`.
  - 조립 `src/infrastructure/composition/runtime.py`: `build_tick_runtime(grant_deadline_worker=...)`, 운영 모양(주입 driver 없음)에서 점검기를 스스로 만듭니다. 테넌트 반복 안의 `run_maintenance_sweeps` 바로 뒤에서 부르며 run 구동 실패와 독립입니다. 보고서 키 5개를 더했고 실패는 `errors`에 `grant-deadline:<tenant>`로 남습니다.
  - migration `0179_plan70_grant_deadline_sweep.sql`: `grant_deadline_alerts`(PK: tenant, store, grant, 기준일), `grant_deadline_sweeps`(PK: tenant, 날짜). FORCE RLS, app 역할은 SELECT와 INSERT만.
  - 센서 등재 `test/harness/test_declared_surface_has_a_runtime_path.py`: `_UNWIRED_USE_CASES`에서 `notify_deadline`을 지웠고 ④ 묶음은 0건이 됐습니다.
- 설계 판단(제가 정한 것, 되돌릴 수 있음):
  - 후보 = 목록과 같은 적격 판정에서 fail이 아닌 공고(pass와 unknown). 신선도, 신뢰도 문턱은 보지 않습니다. 알림은 정보 전달이라 목록과 같은 후보 범위가 맞다고 판단했습니다.
  - 받는 사람 = 그 매장의 매장 관리자와 점주(테넌트 전체 또는 그 매장). 직원, 감사, 본사는 제외했습니다.
  - 점검 시각 = 한국 시각 오전 9시 이후 하루 1회(한밤 알림을 피하려는 선택). 기준일은 한국 달력 날짜입니다.
  - 새 환경 변수는 만들지 않았습니다(앱 안 알림만 만들기 때문). env 키 센서는 통과했습니다.
- 시험(새로 쓴 것): 도메인 단위 시험(7, 3, 그 밖의 날, 마감 경과, 미상, 월말, 윤년, UTC와 한국 날짜 경계, tz 없는 시각 거부), 응용 단위 시험 9건(가짜 포트), 조립 시험 4건, PG 시험 17건(같은 날 두 번 돌아도 1회, 표식을 지워도 중복 없음, 9시 전 무동작, 다음 날, 4일 뒤 D-3 재알림, 받는 사람, 알림 행 모양, unknown 적격, 권한 없는 매장, 목록 대조, 기록 행 유일성, app 역할 권한), 보안 표시 PG 시험 5건(`test/security/test_grant_deadline_isolation_pg.py`: 다른 테넌트 공고와 매장이 안 보임, 양방향, RLS 읽기와 쓰기 차단, 테넌트 미지정 0행).
- 변이 확인: 기록 표 읽기 정책을 `USING (true)`로 바꾸면 보안 시험 2건이 빨개졌고, `is_sweep_due`를 항상 True로 바꾸면 4건이 빨개졌습니다. 둘 다 되돌렸습니다(`cmp`로 확인).
- 실행: PG 환경 두 신규 PG 파일 22 passed. 인접 PG 묶음(test_tick_runtime, 스키마 열거 센서, 지원금 목록, 0178 시험 등 13개 파일) 148 passed, 9 skipped(전부 `test_okf_kp_rls`의 knowledge-plane DB 미가용). PG 없이 `test/harness` 전체, `test_no_auto_submit`, `test/unit/domain`, `application`, `runtime`, `api`, `test_composition`, `test_mon03_loop`, `test_grant_deadline`, `readiness/test_prod_assembly` 3557 passed, 3 skipped(`test_legacy_inventory` 2건, symlink 1건), 2 xfailed. ruff 바꾼 파일 통과, mypy 643개 파일 이상 없음.
- 삭제한 시험: 옛 `test_grant_deadline.py`의 시험 2개(`test_deadline_alerts_and_expiry`, `test_expire_status_is_expired_only`)를 새 use case 시험으로 대체했고(같은 파일 안), `test_mon03_loop.py`의 마지막 단계를 새 점검으로 바꿨습니다. 보안 표시가 있던 시험은 없었습니다.
- PG 재실행 필요: 없음(내가 이 묶음에서 실행함).
- 계획서에 반영할 내용: Phase 3의 D-03을 `f4acbda9`로 완료 표시. Phase 6.9(점검 결과를 원천 사건으로 연결)에서 이 점검기의 보고서를 입력으로 쓸 수 있습니다. `docs/operations/REMAINING_WORK_20260906.md`의 impl-unwired-4에 처리 줄을 더했습니다.
- 남은 문제(중요): 알림은 `notification_deliveries`(채널 app, `run_id` 없음)에 착지하지만, 이 행을 run 없이 읽는 점주 화면이 없습니다. 브리핑(`api/manager.py:1860`)은 run 카드에 붙는 행만, `api/schedules.py:4390`은 근무표 확정 알림만 읽고, 알림함 페이지(`web/app/notifications/page.tsx`)는 브리핑과 같은 원천을 씁니다. 따라서 이 커밋만으로 점주 눈에 알림이 보이는지는 확인되지 않았고 화면 연결이 후속 결정입니다(Phase 6.9와 묶거나 알림함에 run 없는 알림 읽기를 더하는 방안). 제목과 본문은 읽는 쪽이 바로 쓰도록 채워 뒀고 JWT 직접 읽기 정책(`notification_self_read`)은 이미 있습니다.

## D-44 운영자용 긴급 정지 도구

- 커밋: `03cc69fe` (fix(plan70): D-44 ...). 옵션 1 그대로입니다. 전용 DB 역할은 만들지 않았고 기존 소유자 역할 DSN(`STOREOS_SERVICE_DSN`, 없으면 `STOREOS_MIGRATION_DSN`)을 씁니다. 절차 문서에 '전용 역할 여부는 운영 담당이 결정'이라고 적었습니다.
- 순서: 불변식 센서를 먼저 두었습니다. 센서의 'src 쓰기 0건' 단언은 그 시점에 이미 통과였고, '도구 존재' 단언 하나만 빨강이었습니다. 그 다음 도구 시험을 RED로 쓰고 구현했습니다.
- RED (구현 전, `db2-d44-red.log`): 센서 `test_the_only_script_that_writes_the_table_is_the_operator_tool`이 `assert [] == ['scripts/ops/emergency_stop.py']`, 도구 단위 시험과 PG 시험 파일이 `ImportError: cannot import name 'emergency_stop' from 'scripts.ops'`.
- 새 파일:
  - `scripts/ops/emergency_stop.py`: 읽기 전용 점검이 기본이고 `--apply`로만 씁니다. 정지 방식은 `--forbid`(반복), `--all`, `--release` 중 하나입니다. 읽는 쪽이 가장 최근 행 하나만 보므로 금지 목록을 앞선 목록에 합칩니다(새 행이 앞선 금지를 지우면 정지가 약해지는 위험을 막기 위한 설계 판단입니다). 변화가 없으면 쓰지 않습니다. 점검 출력에 회사 이름, 현재와 계획 epoch, 아직 나가지 않은 승인 단계 수가 나옵니다. 쓰기 전에 표의 트리거와 같은 advisory lock을 잡습니다.
  - `docs/operations/EMERGENCY_STOP_RUNBOOK.md`: 절차, 출력 읽는 법, 오류 표, 해제, 하지 못하는 일. `docs/runbooks/security-incident.md`와 `scripts/README.md`에 연결을 더했습니다.
  - `test/harness/test_revocation_table_has_a_single_writer.py`: src의 `.py`, `.sql`에 이 표를 쓰는 문장 0건, scripts에서 쓰는 파일은 도구 하나, 스캐너 양성 대조와 오탐 대조.
  - `test/unit/ops/test_emergency_stop_cli.py`(17건), `test/security/test_emergency_stop_pg.py`(14건, 보안 표시).
- 요구한 PG 시험: 도구로 행을 넣은 뒤 승인된 미발송 발송이 막힙니다(효과 0건, outbox `dead_letter`). 금지 목록에 그 도구를 적은 경우, `--all`, 다른 도구만 적은 경우(epoch 불일치로 막힘) 세 경우입니다. 양성 대조로 점검 실행 뒤에는 발송이 나갑니다(효과 1건).
- 변이 확인: 병합 함수가 앞선 목록을 버리게 바꾸면 4건이 빨개졌고, 점검 실행이 항상 쓰게 바꾸면 dry-run 시험이 빨개졌으며, src에 임시 쓰기 파일을 두면 센서가 파일 이름과 함께 발화했습니다. 모두 되돌렸습니다(`cmp` 확인, 임시 파일 삭제 확인).
- 실행: PG 환경 신규 37 passed. 인접 PG(`test_dispatch_revoked_membership`, `test_delegation_policy_pg`, `test_delegation_policy_migration`, `test/unit/ops`, `test_cost_evidence_cli` 포함) 173 passed. PG 없이 `test/harness` 전체, `test/unit/ops`, `test/unit/deploy`, `test_no_auto_submit` 1383 passed, 2 skipped(`test_legacy_inventory`), 1 xfailed. ruff 통과, mypy 698개 파일(src, scripts) 이상 없음.
- 보안 시험 기준선: 새 보안 표시 시험 14건이 늘었습니다. 삭제한 보안 시험은 없습니다. `test_security_gate_scope`는 통과했습니다(마지막 센서 3종 절에 실행 결과).
- PG 재실행 필요: 없음(내가 이 묶음에서 실행함).
- 계획서에 반영할 내용: Phase 3의 D-44를 `03cc69fe`로 완료 표시. 사용자에게 남은 결정 3건: ① 전용 DB 역할을 둘지, ② 정지 지시자와 실행자(승인자 규칙), ③ 도구를 배포 이미지에 싣고 운영 DB에 닿는 경로(Cloud SQL 프록시 등)를 미리 마련할지.
- 남은 문제:
  - 운영 DB에서 실행해 본 적이 없습니다(운영 환경이 한 번도 뜨지 않았습니다).
  - 도구는 배포 이미지에 실리지 않습니다. `deploy/*/Dockerfile`은 지시대로 건드리지 않았습니다.
  - 정지된 발송이 점주 화면에서 어떻게 보이는지는 확인하지 못했습니다.
  - 두 번째 정지 장치 `tenant_policies.effect_kill_switch`는 쓰는 도구가 아직 없습니다(절차 문서 6절에 시험이 쓰는 SQL만 적었고, 도구로는 확인하지 않았습니다). 도구에 넣을지는 후속 결정입니다.

## 마무리 센서 3종

- 실행(PG 환경 변수 포함, 기록 `db2-final-sensors.log`): `test/harness/test_security_gate_scope.py`, `test/harness/test_clean_arch_boundaries.py`, `test/harness/test_declared_surface_has_a_runtime_path.py` 합계 33 passed, skip 0.
- 이 묶음 항목별 실행(위 각 절)에서도 같은 센서가 모두 통과했습니다. 새 포트는 `notify_deadline.py` 안의 Protocol 둘(응용 계층)이라 `ports/` 센서의 '어댑터 없는 포트' 등재는 늘리지 않았습니다.

## 추가 작업: 다른 담당이 PG 없이 바꾼 출시 게이트 증거의 PG 재실행

- (1) `test/integration/test_automation_to_graph_run_pg.py`(D-09) 전체 6건 passed, skip 0.
- (2) `test/integration/test_runtime_trajectory_eval_canary_pg.py`(D-14) 전체 2건 passed, skip 0. 두 파일을 한 번에 실행해 8 passed, skip 0입니다(기록 `db2-extra-pg.log`).
- (3) readiness 판정 (PG 환경 변수 포함, junit은 스크래치패드에 만들었고 레포 안에는 만들지 않았습니다):
  - `uv run --frozen --no-sync pytest -m readiness --junitxml=<스크래치패드>/pytest-readiness.xml`: 75 passed, 11323 deselected, 종료 코드 0, skip 0(기록 `db2-readiness.log`).
  - `scripts/checks/check_readiness_manifest.py --junit <같은 경로> --defer-external-approvals-to-production`: 종료 코드 0, 마지막 판정 줄 `READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED`(기록 `db2-readiness-manifest.log`). 외부 승인(LAB-01 서명)만 운영 이관으로 미룬 기술 통과입니다.
  - 이 실행은 D-03 이후(HEAD `03cc69fe`) 작업 트리 기준입니다. 다른 담당의 미커밋 변경은 작업 트리에 없었습니다(`git status`에 추적 파일 변경 없음).
