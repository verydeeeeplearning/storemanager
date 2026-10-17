# 흐름 l3bill 보고서: 자사 구독 결제(F056, F057) 로컬 시험 확장 (L3, PAY-01)

상태: 완료(검증 끝). 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-l3bill`, DB `storeos_p71_l3bill`. migration은 쓰지 않았습니다(배정 0265~0266 미사용). 외부 결제사 호출, 키 입력, git commit은 하지 않았습니다. Playwright 실행도 하지 않았습니다.

## 목표
- 연동 백로그 PAY-01: 키가 비어 있어도 서는 모의 경로와 `BILLING_PROVIDER_MODE=test`로 응답 유실, 취소 경합, UNKNOWN 대사, 환불 정정 시나리오를 시험으로 고정합니다.
- 반복 청구 워커의 로컬 수동 실행 절차를 문서로 정하고 같은 절차를 PG 시험으로 실행합니다.
- 점주 결제 화면이 구독 상태, 다음 청구일, 최근 청구 결과를 보여주고 결제수단 변경과 해지를 직접 요청할 수 있는지 확인하고 보완합니다.

## 설계 결정

### 1. 이미 고정된 시나리오는 새로 만들지 않았습니다
| 시나리오 | 기존 시험이 고정함 |
|---|---|
| 청구 POST 응답 유실 뒤 조회로 대사, 재POST 없음 | `test_billing_worker_pg.py::test_loss_then_cancel_queries_while_new_collection_disabled`, `test_404_reconciliation_never_reposts_even_after_provider_idempotency_expiry`, `test_recurring_billing_pg.py::test_unknown_result_is_queried_before_any_recharge`, `test_recovered_pending_row_queries_after_worker_loss`, `test_billing_http_acceptance_pg.py::test_receipt_survives_lost_response_or_process_death_then_query_only_restart` |
| 취소와 청구의 경합 | `test_billing_worker_pg.py::test_cancel_between_claim_and_dispatch_preflight_sends_nothing`, `test_two_worker_jobs_have_one_post_and_late_success_is_preserved`, `test_subscription_races_pg.py::test_cancel_wins_when_registration_returns_late`, `test_response_before_cancel_still_revokes_the_current_key` |
| 가입 응답 유실이 거절로 오인되지 않음 | `test_subscription_races_pg.py::test_provider_timeout_is_unknown_and_does_not_become_declined`, `test_billing_customer_status_pg.py::test_unknown_registration_is_visible_without_claiming_a_card_decline` |
| 두 worker가 동시에 실행해도 POST 한 번 | `test_billing_worker_pg.py::test_two_worker_jobs_have_one_post_and_late_success_is_preserved`, `test_billing_http_acceptance_pg.py::test_two_processes_collect_once_and_preserve_late_success` |
| 조회 응답 불일치와 CANCELED 상태가 UNKNOWN으로 남음 | `test_billing_worker_pg.py::test_provider_mismatch_and_cancelled_payment_remain_unresolved` |

### 2. 실제로 비어 있던 자리와 결정
- 환불 정정: 결제사가 이미 승인된 결제를 취소(CANCELED, PARTIAL_CANCELED)로 돌려준 청구는 UNKNOWN으로 남기만 하고 점주에게 '결제사 확인 중'으로만 보였습니다. 상태는 그대로 두고(성공도 거절도 아님, 원장 trigger가 UNKNOWN의 다른 전이를 막음) `adjustment_required=true`, `adjustment_reason='provider_payment_canceled'`, `adjustment_detected_at`(최초 발견 시각 유지)을 남기게 했습니다. 이 표시는 기존 점주 화면의 '환불·정산 검토가 필요한 청구' 건수에 그대로 잡힙니다. 환불이 집행되었다는 뜻이 아닙니다. migration이 필요 없습니다(컬럼이 0123에 이미 있음). 식별 불일치(주문 ID, 금액, 통화, 유형 불일치)는 환불로 읽지 않습니다(대조 시험 4개).
- 다음 청구일: API의 `nextBillingAt`은 컬럼 `billing_subscriptions.next_billing_at`을 읽는데 이 컬럼은 어디서도 쓰이지 않아 항상 null이었습니다. 값을 지어내지 않는 원칙(`test_the_next_billing_date_is_not_invented`)은 유지하면서, 결제 관리자(owner, hq_admin)에게 PM/FIN이 승인한 수금 승인(`billing_collection_authorizations.due_at`) 중 아직 끝나지 않은(청구 행 없음, PENDING, UNKNOWN) 가장 이른 만기를 보여줍니다. 승인 revision이 현재 구독 revision과 같거나, 사이의 변경이 모두 끝난 카드 교체일 때만 인정합니다(전송 직전 확인과 같은 `_only_finished_method_replacements`). 해지된 구독, 직원, 다른 테넌트에는 null입니다. 날짜를 주기 규칙으로 계산하지 않습니다.
- 로컬 수동 실행: worker는 `test_sk_` 키가 있으면 항상 토스 실제 주소로 나가므로 키 없이 로컬에서 돌릴 방법이 없었습니다. `BILLING_PROVIDER_BASE_URL`을 추가했습니다. `BILLING_PROVIDER_MODE=test`이고 주소가 루프백(`127.0.0.1`, `localhost`, `[::1]`)의 맨 origin(경로, 쿼리, 자격 정보 없음)일 때만 받고, 그 밖에는 `provider_base_url_not_allowed`로 시작 단계에서 멈춥니다(`live` 키는 로컬 모의 서버로 보내지 않음). 모의 서버 `scripts/dev/local_fake_toss.py`는 배포 이미지에 실리지 않고, `APP_ENV=prod`이면 만들지 않으며, 루프백에만 묶이고, `test_sk_` 모양이 아닌 키는 401로 거부합니다. 동작: approve, lose-response(결제 기록 후 응답 없이 연결 끊김), decline(403), server-error(500), 같은 Idempotency-Key 재생, 조회 404, 결제 상태 변경(환불 재현).
- 웹 결함 4건과 처리:
  1. 서버가 내려주는 `planRef`, `hasPaymentMethod`, `nextBillingAt`을 화면 경계(`parseBillingDetails`)가 버렸습니다. 읽고 '구독 요약'(플랜, 결제수단, 다음 청구 예정일, 최근 청구 결과)으로 보여줍니다. 모르는 값은 null로 읽고 지어내지 않습니다. 날짜는 `display-date.ts`의 `displayDate`(KST, 해 표기)를 씁니다.
  2. 결제가 활성인 점주에게 카드를 바꿀 방법이 없었습니다(`canRegister`가 활성에서 false). '결제수단 변경'을 추가했습니다(토스 결제창 경로 또는 `NEXT_PUBLIC_MOCK_BILLING=1`의 개발용 모의 경로, 연동이 없으면 막혀 있음을 문장으로 말함). 결제창에서 돌아온 뒤 `TossBillingReturn`은 현재 상태가 활성이면 `POST /payment-methods`로 보냅니다. 구독 등록(`POST /subscriptions`)으로 보내면 구독 revision이 계약 변경으로 올라가 이미 승인된 청구 주기가 `billing_revision_changed`로 NOT_SENT가 되기 때문입니다(앞선 billing 흐름 B1 수리와 같은 이유).
  3. 가입 응답이 유실되어 작업 결과가 UNKNOWN이면 화면이 '확인하고 있습니다'만 말하고 등록 버튼을 숨겨, 점주가 영영 다시 등록할 수 없었습니다(UNKNOWN은 스스로 풀리지 않음). PENDING(진행 중)만 중복 등록을 막고 UNKNOWN은 '다시 등록하면 이전 요청은 사용되지 않습니다'와 함께 다시 등록할 수 있게 했습니다. 백엔드는 이미 새 카드 인증값으로 UNKNOWN을 대체할 수 있습니다(대조 시험 `test_a_new_card_after_an_unknown_registration_supersedes_it`).
  4. 해지는 기존 화면이 이미 도달 가능하고 시험이 있어 바꾸지 않았습니다.
- 화면 판정 위치: `BillingPanel`은 상태 문자열을 직접 비교하지 못합니다(`test_billing_panel_does_not_judge_billing_state_by_itself`). 새 판정 `canChangeMethod`와 `schedule`은 `lib/billing-state.ts`의 `billingView`가 소유합니다.
- 플랜 변경은 만들지 않았습니다. 플랜 목록과 요금이 확정되지 않았고(D66-03, 화면 문구도 '요금은 확정되는 대로 안내') 코드의 플랜은 `plan_standard` 하나(개발용 `plan_dev`)입니다. 선택할 대상이 없는 화면을 만들지 않았습니다. 아래 '미완료·위험' 2번 참고.

## 변경 파일
수정 소스 7개
- `src/infrastructure/billing/recurring.py`: 상수 `PROVIDER_PAYMENT_CANCELED_REASON`, `_complete`의 UNKNOWN 갱신(함수 `PostgresRecurringBillingService._complete` 안 UPDATE 1개).
- `src/infrastructure/drivers/recurring_billing.py`: `TossRecurringChargeGateway.__init__`에 `base_url` 인자, `_classify`가 상수를 사유로 사용(문자열 값은 그대로).
- `src/infrastructure/api/onboarding.py`: import 1줄, `PostgresOnboardingService.current_subscription`의 `nextBillingAt` 채움, 새 메서드 `_scheduled_collection_due_at`. 다른 구간은 건드리지 않았습니다.
- `scripts/workers/run_recurring_billing.py`: `resolve_provider_base_url` 신규, `main`의 게이트웨이 생성부.
- `web/lib/billing-details.ts`, `web/lib/billing-state.ts`, `web/components/BillingPanel.tsx`, `web/components/TossBillingReturn.tsx`.

수정 문서 3개: `scripts/README.md`(dev 표 1행과 가드 문장 1줄), `docs/operations/BILLING_RECONCILIATION.md`(링크 1줄), 신규 `docs/operations/RECURRING_BILLING_LOCAL_RUN.md`.

신규 소스 1개: `scripts/dev/local_fake_toss.py`.

수정 시험 4개(기대값 변경 없음): `test/unit/test_recurring_billing_job.py`(끝에 시험 추가), `web/lib/billing-details.test.ts`(끝에 추가), `web/lib/billing-state.test.ts`(끝에 추가), `web/components/BillingRecovery.test.tsx`(고정 입력에 새 필수 필드 3개 `planRef`, `hasPaymentMethod`, `nextBillingAt` 추가만).

신규 시험 6개: `test/integration/test_billing_l3_scenarios_pg.py`(10개), `test/integration/test_recurring_billing_local_run_pg.py`(4개), `test/unit/test_local_fake_toss.py`(17개), `web/components/BillingOverview.test.tsx`(14개), `web/components/TossBillingReturnMethod.test.tsx`(5개), 신규 spec(미실행) `e2e/live/tests/15-billing-overview.spec.ts`(2개).

공용 파일: `composition/*.py`, `runtime.py`, `.env.example`, `web/lib/api/generated.ts`는 바꾸지 않았습니다. 새 라우트, 새 DTO, 새 migration이 없어 `pnpm run api:check`는 해당 없음(미실행)입니다. `BILLING_PROVIDER_BASE_URL`은 `.env.example`에 추가하지 않고 절차 문서에만 적었습니다.

## RED 증거
모든 명령은 트리 루트에서 `source /tmp/env_l3bill.sh` 환경(공통 규칙의 UV_PROJECT_ENVIRONMENT와 STOREOS_* DSN을 `storeos_p71_l3bill`로 지정)으로 실행했습니다.
- `uv run --frozen --no-sync pytest test/integration/test_billing_l3_scenarios_pg.py --tb=short -p no:cacheprovider -p no:logging` (구현 전) exit 1, `4 failed, 6 passed in 82.36s`.
  - 실패 4개: 결제사 취소 환불 표시 2개(CANCELED, PARTIAL_CANCELED에서 `adjustment_required`가 False), 다음 청구일 2개(`nextBillingAt`이 None). 통과 6개는 대조(식별 불일치는 환불 표시 없음 4개, 해지, UNKNOWN 가입 뒤 새 카드 재등록).
- `pytest test/unit/test_recurring_billing_job.py` (구현 전) exit 1, `15 failed, 4 passed`(기존 4개 통과, 새 base URL 시험 15개가 `resolve_provider_base_url` ImportError 등으로 실패).
- `pytest test/unit/test_local_fake_toss.py` (구현 전) exit 1, `8 failed, 1 passed, 8 errors`(모의 서버 모듈 부재. 통과 1개는 이미지 미탑재 확인).
- `pnpm exec vitest run components/BillingOverview.test.tsx components/TossBillingReturnMethod.test.tsx lib/billing-details.test.ts` (구현 전) exit 1, `18 failed | 12 passed (30)`. 실패는 요약 필드 부재, 결제수단 변경 부재, UNKNOWN 재등록 부재, 활성 구독의 카드 변경이 구독 등록 경로로 가는 것. 통과 12개는 대조(PENDING은 중복 등록 막음, 해지 UNKNOWN 문구, 활성이 아니면 구독 등록 경로 등).
- RED 없이 처음부터 통과한 시험(특성 고정, 새 결함 증명이 아님): `test_recurring_billing_local_run_pg.py` 4개 중 환불 재현 1개는 위 환불 수리에 의존하고 나머지 3개(응답 유실 뒤 정확히 한 번 수금, 거절 후 재실행 무요청, 서버 오류 후 재POST 없음)는 기존 동작을 절차로 고정합니다. `test_a_new_card_after_an_unknown_registration_supersedes_it`도 같습니다.
- 가드 센서가 구현 중 잡은 것: `test/harness/test_contract_enum_label_parity.py::test_billing_panel_does_not_judge_billing_state_by_itself`가 패널의 상태 문자열 비교를 막았고, `web/lib/display-date.test.ts`(날짜 포맷터 단일 출처)와 `web/lib/style-classes.test.ts`(미정의 클래스)가 각각 `Intl.DateTimeFormat` 직접 사용과 `billing-summary` 클래스를 막았습니다. 모두 구조를 바꿔(billingView 소유, displayDate 사용, KeyValue 사용) 통과시켰고 센서나 기대값은 고치지 않았습니다.

## GREEN 증거
- `pytest test/integration/test_billing_l3_scenarios_pg.py`: 구현 후 `10 passed in 41.92s`, exit 0.
- `pytest test/unit/test_recurring_billing_job.py`: `19 passed`, exit 0. `pytest test/unit/test_local_fake_toss.py`: `17 passed`, exit 0. `pytest test/integration/test_recurring_billing_local_run_pg.py`: `4 passed in 29.89s`, exit 0.
- 관련 PG 묶음(한 번의 실행, exit 0): `test_billing_admission_pg`, `test_billing_cancellation_pg`, `test_billing_customer_status_pg`, `test_billing_http_acceptance_pg`, `test_billing_method_replacement_admission_pg`, `test_billing_methods_pg`, `test_billing_policy_pg`, `test_billing_worker_pg`, `test_billing_l3_scenarios_pg`, `test_recurring_billing_pg`, `test_recurring_billing_local_run_pg`, `test_subscription_races_pg`, `test_store_commit_billing_lifecycle_pg`, `test_onboarding_api_pg`, `test_onboarding_map_pg`, `test_store_registration_history_pg`, `test_store_registration_industry_pg`, `test_grants_entitlements_pg`, `test_paid_feature_enforcement_pg`, `test_onboarding_store_billing_schema`: `175 passed in 1233.67s`, exit 0.
- 단위 묶음 `pytest test/unit/billing test/unit/test_recurring_billing_job.py test/unit/drivers test/unit/test_local_fake_toss.py test/unit/api/test_billing_cancellation_serialization.py test/unit/deploy test/unit/test_onboarding_composition.py -p no:cacheprovider -p no:logging`: `717 passed, 4 errors`. 4 errors는 내가 붙인 `-p no:logging`이 `caplog` 픽스처를 없앤 것이며, 해당 두 파일(`test_toss_billing_transport.py`, `test_live_dependency_readiness.py`)을 `-p no:logging` 없이 다시 실행해 `52 passed`, exit 0.
- 로컬 가드 단위 `pytest test/unit/test_live_e2e_harness_contract.py test/unit/test_local_dev_worker_guard.py test/unit/test_local_dev_api_guard.py test/unit/test_manager_demo_guard.py`: `118 passed`, exit 0.
- `test/harness`(DB를 쓰는 `test_security_skip_guard.py`, `test_shared_db_single_session.py` 2개 제외) `pytest test/harness --ignore=... -p no:cacheprovider`: `5 failed, 869 passed, 2 skipped in 481.99s`, exit 1. 실패 5개는 모두 `test_memory_citations_resolve.py`이며 `git ls-files`에 남아 있는 삭제된 파일 `src/application/use_cases/manager_instruction_conflicts.py` 등을 읽지 못해 `FileNotFoundError`가 납니다(이 트리는 후보에서 옛 매니저 단계 파일 여러 개가 `git status`상 삭제 상태입니다. p8c 흐름의 변경과 같은 계열이며 이번 변경과 무관). 클린 아키텍처 경계, 도메인 import 순서, 스크립트 실행 가능성, 라벨 대조 센서는 통과했습니다. 앞선 billing 흐름이 보고한 `test_web_label_tables_are_registered` 실패는 이번에는 발생하지 않았습니다.
- 웹: 전체 `pnpm exec vitest run`(web/): `Test Files 315 passed | 3 skipped (318), Tests 3962 passed | 6 skipped (3968)`, exit 0. `pnpm --dir web run typecheck` exit 0. `pnpm --dir web run typecheck:e2e` exit 0(신규 spec 포함). 변경 웹 파일 `eslint` 오류 0, 경고 1(`TossBillingReturn.tsx` 90행 `set-state-in-effect`, 이번 변경 이전부터 있던 코드).
- 린트: 변경 Python 소스와 시험 9개 `ruff check` 통과, `ruff format --check` 통과, 변경 소스 5개 `mypy`(`onboarding.py`, `recurring.py`, `recurring_billing.py`, `run_recurring_billing.py`, `local_fake_toss.py`) `Success: no issues found`.
- 실행하지 않은 것: Playwright(신규 spec 포함, 미실행), 라이브 스택 기동, 실제 토스 호출, 브라우저 시각 확인.

## 미완료·위험
1. 결정 질문(UNKNOWN 청구를 사람이 닫는 방법): 조회로도 결과를 확인하지 못하는 UNKNOWN(결제사 장애 뒤 기록 없음, 환불 확인된 건)을 운영자가 닫는 명령이 없습니다. 원장은 SQL로 고치지 않는 원칙이라 지금은 거래 내역과 대조 후 방법이 없습니다. 재현: 로컬 절차 문서의 `server-error` 항목(모의 서버가 500을 내고 이후 조회 404). 환불 확인된 건은 30초마다 계속 조회됩니다(상한 없는 재조회). 해소하려면 닫기 방식(예: 사유와 근거 참조를 남기는 서비스 롤 전용 명령)과 환불·크레딧 정책(D66-03)이 필요합니다.
2. 결정 질문(플랜 변경): 플랜 목록과 요금이 없어 플랜 변경 화면을 만들지 않았습니다. API는 활성 구독을 다른 `planRef`로 다시 등록하면 받습니다. 확인한 재현(임시 탐침, 확인 후 삭제): ACTIVE 구독에 수금 승인을 만든 뒤 `POST /v1/billing/subscriptions`로 `planRef=plan_other`를 보내면 200, 구독 revision 1에서 2, plan_ref 변경. 이어서 worker는 전송 없이 `NOT_SENT / billing_revision_changed`로 기록합니다. 승인이 불변이라 다시 승인할 경로가 없어 그 주기는 수금되지 않습니다(앞선 billing 흐름의 'NOT_SENT 재승인 경로 필요' 위험과 같은 뿌리). 플랜 변경을 열기 전에 재승인(또는 재스냅샷) 경로가 필요합니다.
3. 위험(PENDING 정체): 구독 등록이나 카드 변경 요청이 서버 프로세스 사망으로 PENDING에서 끝나지 않으면 화면은 중복 등록을 막은 채 '확인하고 있습니다'를 계속 말합니다. UNKNOWN과 달리 PENDING은 시간 기준이 없습니다. 풀려면 응답에 작업 시작 시각(`operationUpdatedAt`)을 추가해 일정 시간 뒤 재시도를 열어야 하며 그러면 `generated.ts`와 DTO가 바뀌어 이번에는 하지 않았습니다. 재현: `billing_subscriptions.operation_state='PENDING'`으로 직접 갱신하고 `/settings/billing`을 엽니다.
4. 한계: `SUCCEEDED` 뒤에 결제사에서 환불된 건은 다시 조회하지 않으므로 감지하지 못합니다. 환불 표시는 UNKNOWN 상태에서 조회 중 취소가 확인된 건에만 붙습니다. 환불 집행과 금액 정정은 D66-03 이후입니다.
5. 한계: 카드 교체로 사라진 날짜 처리. 승인 revision 뒤의 변경 중 끝나지 않은 카드 교체(PENDING, UNKNOWN)가 있으면 다음 청구 예정일을 보여주지 않습니다(전송 직전 확인과 같은 판정이라 보수적 방향).
6. 위험(결제수단 변경 UNKNOWN 재시도): 이전 요청이 결제사에서 실제로 처리되었다면 결제사에 쓰이지 않는 빌링키가 남을 수 있습니다(우리 원장에는 기록되지 않음, 청구에 쓰이지 않음). 토스 test 환경에서 확인하지 못했습니다.
7. 모의 서버는 토스의 실제 동작 증거가 아닙니다. 실제 test 키로 응답 유실을 재현하는 확인은 별도 외부 조건 단계입니다.
8. 웹 Playwright spec `e2e/live/tests/15-billing-overview.spec.ts`는 작성만 했고 미실행입니다(02 spec 뒤에 도는 것을 전제로 첫 단언이 확인).

## 통합 시 주의
- 공용 파일 구간: `onboarding.py`는 `current_subscription`(약 1424~1500행)과 새 메서드 `_scheduled_collection_due_at`, import 1줄뿐입니다. 매장 확정(`commit_store`), 구독·결제수단·해지 구간은 건드리지 않았으므로 앞선 billing 흐름의 `commit_store` 변경과 겹치지 않습니다. `recurring.py`는 `_complete`의 UNKNOWN UPDATE와 상수만, `recurring_billing.py`는 생성자와 `_classify` 마지막 반환만입니다. 앞선 billing 흐름이 바꾼 `_validate_subscription`, `_only_finished_method_replacements`를 그대로 호출하므로 그 흐름이 먼저 병합되어 있어야 합니다(이 트리의 후보에는 이미 포함).
- 웹: `BillingDetails` 타입에 필수 필드 3개가 늘었습니다(`planRef`, `hasPaymentMethod`, `nextBillingAt`). 이 타입을 쓰는 다른 흐름의 시험 입력은 같은 필드를 가져야 합니다(현재 사용처는 `BillingPanel`, `billing-server.ts`, `BillingRecovery.test.tsx`뿐). `BillingView`에도 필수 필드 `canChangeMethod`, `schedule`이 늘었습니다.
- 동작 변경: 점주 화면의 UNKNOWN 가입 결과에서 이제 등록 버튼이 열립니다. 이 정책(UNKNOWN은 다시 등록 가능, PENDING은 막음)을 다른 화면(`/onboarding`은 같은 `BillingPanel`을 씀)도 상속합니다.
- 시드와 라이브 하네스: 새 spec `15-billing-overview.spec.ts`가 `e2e/live/tests`에 추가되었습니다. 통합 담당이 W에서 02 다음 순서로 실행해 확인해야 합니다(미실행). `scripts/seed/*`는 바꾸지 않았습니다.
- 병합 뒤 `test_memory_citations_resolve.py` 5건 실패는 이 트리의 삭제된 파일 때문이며 병합 대상 구성에 따라 사라집니다(이번 변경과 무관).
- 새 환경값 `BILLING_PROVIDER_BASE_URL`(선택, `test` 모드와 루프백에서만 유효)은 `.env.example`과 Terraform에 넣지 않았습니다. 운영에서는 비어 있어야 하며 `live` 모드에서는 값이 있으면 시작이 거부됩니다.
