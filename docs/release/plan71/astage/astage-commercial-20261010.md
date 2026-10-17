# A단계 상용 이용·지원·성과 및 매니저 경험 기능 명세

상태: 16개 기능 모두 A단계 조사를 마쳤습니다. 기준 W HEAD e036b9b1(미커밋 수정 포함). 맨 끝 '영역 요약'에 분류 개수와 먼저 할 B단계 후보 3개를 적었습니다.

## 담당 기능 목록

- [x] P71-F056
- [x] P71-F057
- [x] P71-F058
- [x] P71-F059
- [x] P71-F060
- [x] P71-F061
- [x] P71-F062
- [x] P71-F063
- [x] P71-F064
- [x] P71-F008
- [x] P71-F009
- [x] P71-F010
- [x] P71-F011
- [x] P71-F012
- [x] P71-F013
- [x] P71-F014

## P71-F056 · 결제수단·유료 자격·가입·재가입·취소

사용자 결과: 점주(계정 관리자)가 결제수단을 등록·교체하고 구독을 가입·해지·재가입하면, 유료 자격과 가입 상태가 화면과 모든 API 경로에서 같은 값으로 보입니다. 응답이 유실되거나 늦게 도착해도 해지된 계약이 되살아나지 않아야 합니다.

기준: W HEAD e036b9b1(미커밋 수정 포함). 아래 '정적 확인'은 코드를 읽은 결과이고, '실행 확인'은 닫힌 포트 DSN으로 단위 시험을 돌린 결과입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 입력은 `SubscriptionCreateBody`·`PaymentMethodBody`(`src/infrastructure/api/onboarding.py:230,259`)의 일회용 PG 토큰과 `plan_ref`입니다. 과금 대상 매장 수는 `_billable_count`(`onboarding.py:899`)가 `stores`에서 센 값입니다. 정본 테이블은 `billing_subscriptions`(`migrations/0074_onboarding_store_billing.sql`), `billing_subscription_operations`(`0110_billing_subscription_operations.sql`)입니다. | 있음·연결됨 | 정적 확인. 토큰 원문은 저장하지 않고 sha256만 연산 ID에 섞습니다(`_operation_id_for`, `onboarding.py:321`). |
| compute | 상태 전이는 도메인 `transition_billing`(`src/domain/entities/onboarding.py:112-117`: PENDING→ACTIVE는 PAYMENT_SUCCEEDED만, ACTIVE→CANCELLED는 CANCEL). 연산 의도와 revision 펜스는 `_begin_billing_operation`(`onboarding.py:976`)이 계산하고, 응답 반영은 `_complete_registration`(`onboarding.py:1146`)·`_complete_cancel`(`onboarding.py:1277`)이 revision·operation_id 일치(CAS)일 때만 합니다. 유료 판정은 `evaluate_store_feature_access`(`src/domain/services/feature_gate.py:96,112`). | 있음·연결됨 | 정적 확인. CANCELLED 뒤 재가입은 새 PENDING 계약으로 시작하는 분기가 있습니다(`onboarding.py:1040`). |
| prepare | 의도 기록이 곧 준비본입니다. 공급자 호출 전에 operation 행(PENDING)과 revision을 먼저 커밋하고(`onboarding.py:1069-1098`), 같은 연산 ID 재시도는 공급자를 다시 부르지 않고 저장된 결과를 반환합니다(`onboarding.py:1002-1021`). 새 연산은 이전 PENDING 연산을 UNKNOWN('superseded')으로 바꿉니다(`onboarding.py:1051-1065`). | 있음·연결됨 | 정적 확인. '정확한 승인' 단계는 사용자의 결제창 인증(토큰 발급) 자체가 대신하며, 별도 승인 레코드는 없습니다. |
| act | `POST /v1/billing/subscriptions`(`onboarding.py:1870`), `/subscriptions/cancel`(`:1883`), `/payment-methods`(`:1902`)가 `create_subscription`(`:1323`)·`cancel_subscription`(`:1434`)·`register_payment_method`(`:1477`)로 이어지고, 공급자는 `BillingKeyPaymentGateway`→`TossBillingKeyTransport`(`src/infrastructure/drivers/payment_gateway.py`, `toss_billing.py`)입니다. 조립은 `build_payment_gateway_adapter`(`src/infrastructure/composition/parts.py:1520`)이고 prod에서 벤더·키가 없으면 기동을 거부합니다. 해지는 공급자 호출 전에 로컬 CANCELLED를 커밋해 접근을 먼저 닫습니다(`onboarding.py:1461`). 늦게 온 성공 키는 한 번만 revoke합니다(`onboarding.py:1265-1270`). | 있음·연결됨 | 정적 확인. 서비스 롤 연결로만 billing 쓰기를 합니다(`parts.py:1473`). 쓰기는 ADMIN/owner·hq_admin 권한 확인 뒤에만 합니다(`onboarding.py:1326,1450,1489`). |
| verify | 결과 확인은 `GET /v1/billing/subscriptions/current`(`onboarding.py:1895`, `current_subscription` `:1369`)가 상태·revision·operation_kind/state(UNKNOWN 포함)·미결/조정 필요 청구 수를 돌려줍니다. 시험: `test/integration/test_billing_methods_pg.py`(카드 등록은 활성화하지 않음, 카드 교체가 해지가 아님, 거절과 장애 구분), `test_billing_cancellation_pg.py`(해지 후 유료 기능 잠금·기록 유지), `test_subscription_races_pg.py`(`test_cancel_wins_when_registration_returns_late`, `test_replaying_the_same_registration_does_not_call_provider_twice`, `test_explicit_rejoin_after_cancellation_can_activate_a_new_revision`), `test_billing_customer_status_pg.py`(UNKNOWN을 거절로 부르지 않음), `test_grants_entitlements_pg.py::test_same_signed_jwt_cancellation_blocks_new_work_but_retains_dossier_and_cancel`. | 있음·연결됨 | 시험은 PG가 필요해 이번에 실행하지 못했습니다(정적 확인). 같은 영역의 단위 시험(`test/unit/drivers/test_payment_gateway.py` 27, `test_toss_billing_transport.py` 47, `test/unit/api/test_billing_cancellation_serialization.py` 3, `test/unit/api/test_grants_entitlements.py` 54, `test/unit/deploy/test_payment_key_environments_agree.py` 4)는 닫힌 DSN에서 모두 passed(exit 0). |
| 화면 | `web/app/settings/billing/page.tsx`(결제·구독), `web/components/BillingPanel.tsx`, `web/components/TossBillingReturn.tsx`+`web/app/settings/billing/toss-return/page.tsx`(결제창 복귀), BFF `web/app/api/billing/[[...operation]]/route.ts`(허용목록 `web/lib/onboarding-routes.ts:30 billingTarget`, 해지는 POST만). 웹 시험: `BillingPanel.test.tsx`, `BillingRecovery.test.tsx`(UNKNOWN을 거절·완료로 부르지 않음), `GraceBillingState.test.tsx`, `FeatureBillingGate.test.tsx`, `lib/billing-state.test.ts`. e2e: `e2e/live/tests/01~03`(실 Postgres, 단 결제는 dev 모의 어댑터). | 있음·연결됨 | 웹 시험은 실행하지 않았습니다(정적 확인). |

평가 공백:
- 모든 접근 경로의 유료 자격 일치: 서버 쪽 `require_store_feature` 호출처가 F05(`src/infrastructure/api/finance.py:560,884,1641,1722,1772,1816`), F06(`grants.py:1012,1169,1480,1654,1700,1912,1985`), 매니저 업무 원천(`src/infrastructure/runtime/manager_work_sources.py:93`)에 한정됩니다. `PAID_FEATURES`에 있는 F07·F08·F10을 키로 쓰는 API 가드 호출처는 `src`에서 찾지 못했습니다(Grep 정적 확인, 추정: 해당 경로가 다른 규칙으로 막고 있을 수 있어 B단계에서 라우트별 확인이 필요합니다). 직접 API 우회 시험이 있는 범위는 F05/F06뿐입니다(`test_grants_entitlements_pg.py`).
- 연체 경로: `PAYMENT_FAILED`를 적용하는 곳이 `src/infrastructure`에 없음을 단언으로 등재한 시험이 있습니다(`test_billing_cancellation_pg.py:202`). 따라서 ACTIVE→PAST_DUE 전이는 제품에서 일어나지 않습니다(F057의 반복 수금 실패와 이어지는 공백).
- 실제 공급자 응답 유실·늦은 응답: 로컬 PG 시험은 대역(모의 게이트웨이)입니다. Toss 실제 응답은 확인한 적이 없습니다.
- 매니저 에이전트가 쓰는 신규 경로(`manager_conversations` 등)에서 구독 상태를 어떻게 반영하는지는 센서가 없습니다. 추정: `feature_gate.py`의 `_KNOWN_FEATURES`는 F01~F10만 알고 그 밖은 `unknown_feature`로 잠그므로(fail-closed), 신규 매니저 기능을 유료 자격과 묶으려면 기능 코드를 추가해야 합니다.

외부 조건:
- Toss 테스트/실 키와 실제 결제창 인증값이 필요합니다(`PAYMENT_GATEWAY_API_KEY`, 시크릿 키 prefix `test_sk_`/`live_sk_`). 로컬에서는 `MockPaymentGatewayAdapter`로만 확인할 수 있고(dev 한정), 실등록·실해지 인수와 응답 유실 재현은 외부 조건입니다. 보류 사유는 실행 대장에서 미평가(`not_assessed`)이고, 임의로 해제하지 않았습니다.

다음 B단계 후보:
1. 유료 기능 서버 가드 점검·보강: 변경 파일 `src/infrastructure/api/customer_cases.py`(F08 `feature_id`가 있는 경로), F07·F10을 다루는 라우트; 하위 계약은 `store_feature_decision`(`feature_entitlements.py:10`) 재사용; 실행할 시험은 `test/integration/test_grants_entitlements_pg.py` 형식의 신규 PG 시험(해지 후 직접 API 호출이 403인지); 끝나면 확인할 실제 상태는 해지한 테넌트 JWT로 해당 라우트를 호출했을 때 거절과 기록 보존입니다. 다른 기능(F08 고객 CRM, 045/046 흐름)과 파일이 겹칠 수 있습니다.
2. UNKNOWN 연산의 재처리 경로 신규: 등록 응답이 유실되면 연산이 UNKNOWN으로 남고(`onboarding.py:1162`), 해지의 공급자 호출이 실패하면 로컬 CANCELLED 뒤에 `provider_unknown`으로 남습니다(`onboarding.py:1280`). `src`와 `scripts`에서 UNKNOWN 연산을 다시 조회하거나 revoke를 재시도하는 호출처를 Grep으로 찾지 못했습니다(화면에 미결 건수만 표시, `onboarding.py:1390`). 변경 후보 `src/infrastructure/api/onboarding.py`와 `src/infrastructure/drivers/payment_gateway.py`(`BillingKeyTransport`에 조회/재시도 메서드); 시험은 `test_subscription_races_pg.py` 확장; 확인할 상태는 UNKNOWN 연산이 재처리 뒤 SUCCEEDED 또는 DECLINED로 닫히고 해지된 계약의 빌링키가 공급자에서 제거되는 것입니다.
3. 결제수단 교체 뒤 옛 빌링키 처리: `_complete_registration`(`onboarding.py:1244-1260`)은 `pg_customer_ref`를 새 키로 덮어쓸 뿐 이전 키를 revoke하지 않습니다(정적 확인; 늦은 성공 키의 revoke만 있음). 변경 후보 `onboarding.py`, 시험 `test_billing_methods_pg.py`에 교체 시나리오 추가; 확인할 상태는 operation 행과 공급자 대역 호출 기록에서 유효한 키가 하나만 남는 것입니다.

## P71-F057 · 반복 청구·계약·매장 증감·환불

사용자 결과: 계약과 효력일, 청구 주기, 활성 매장 수에 맞는 금액이 주기마다 정확히 한 번 수금되고, 결과가 불명하면 조회로 대사하며, 해지 경합이나 환불·크레딧이 필요한 경우가 숨지 않고 표시됩니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 계약 정책은 `BillingPolicy`(`src/domain/services/billing_policy.py:111`, 효력일 `effective_from/to`, 정책 revision, 가격·세금·청구서·유예·환불·크레딧 참조)이고 `billing_policy_revisions`에 저장합니다(`src/infrastructure/billing/policy.py:163 put_policy`). 매장 증감은 `BillingStoreEvent`(opened/closed/terminated, `billing_policy.py:344`)를 `record_store_event`(`policy.py:265`)가 `billing_store_lifecycle_events`에 기록합니다. | 미배선 | 정적 확인. `put_policy`·`record_store_event`의 호출처가 `scripts/workers/run_recurring_billing.py`의 운영자 CLI(`register-policy`, `record-store-event`)뿐입니다(Grep). 매장 등록 확정(`onboarding.py:858 commit_store`)이나 API·화면은 이 이벤트를 만들지 않습니다. 문서도 'lifecycle 입력의 기존 제품 경로 연결'을 남은 조건으로 적습니다(`docs/release/plan66/recurring-billing-worker.md`). |
| compute | `calculate_period_charge_input`(`billing_policy.py:578`)이 정책·기간·매장 구간으로 불변 스냅샷(매장 id 목록, 매장 수, `amount_ref`, 해시)을 만들고, `snapshot_period`(`policy.py:365`)가 저장합니다. 단가가 있고 일할 계산이 아닐 때만 `subtotal_minor = 단가 x 매장 수`이며, 일할 계산·세금 반올림은 계약이 없어 금액이 불투명 참조로 남습니다(`billing_policy.py:604-617` 주석). 최종 수금액은 사람이 승인한 `CollectionAuthorization`(`collection_worker.py:32`)이 명시한 금액만 씁니다. | 있음·연결됨 | 실행 확인: `test/unit/billing/test_billing_policy.py` 8 passed(exit 0). 3·5·4·0개 매장 주기 시험은 PG 필요(`test/integration/test_billing_http_acceptance_pg.py:202`)로 정적 확인입니다. |
| prepare | 승인 준비본은 `PostgresCollectionAuthorizationStore.authorize`(`collection_worker.py:86`)가 스냅샷 해시와 금액을 대조해 `billing_collection_authorizations`에 주기당 한 건만 불변 저장합니다(`:134-149`). 의도 원장은 `PostgresRecurringBillingService._claim`(`recurring.py:471`)이 `billing_charges`에 tenant+주기+revision 키로 만들고 짧은 lease로 한 worker만 잡게 합니다. | 있음·연결됨 | 정적 확인. 단, 승인 입력(금액·면세·승인 근거)은 운영자 CLI `authorize`로만 들어갑니다. |
| act | 수금은 `RecurringBillingWorker.run_once`(`collection_worker.py:201`)→`PostgresRecurringBillingService.charge`(`recurring.py:293`)→`_check_before_send`(`:405`, 해지·빌링키·revision·lifecycle을 구독 행 잠금 아래서 최종 확인, 실패 시 NOT_SENT)→`TossRecurringChargeGateway.charge`(`src/infrastructure/drivers/recurring_billing.py`, `POST /v1/billing/{billingKey}`, 승인 timeout 65초, 멱등 헤더). 새 수금은 `BILLING_COLLECTION_ENABLED=1`일 때만 합니다(`scripts/workers/run_recurring_billing.py:131-141`). 환불·크레딧 실행 코드는 없습니다(`src`에서 `def refund/credit`을 Grep으로 찾지 못함, 환불 관련은 정책 참조 문자열 `refund_ref`/`credit_ref`뿐). | 있음·연결됨(수금) / 신규(환불·크레딧) | 정적 확인. 수금은 코드와 시험이 있으나 worker를 주기 실행하는 Cloud Run Job이 없습니다(`scripts/README.md:36`, `docs/release/plan66/recurring-billing-worker.md`). 따라서 제품 경로로는 아직 자동 실행되지 않습니다. |
| verify | 결과 대사는 `reconcile`(`recurring.py:345`)이 UNKNOWN/PENDING을 먼저 조회(`GET /v1/payments/orders/{orderId}`)하고, 응답의 orderId·금액·통화·유형·customerKey를 승인값과 대조합니다(`recurring_billing.py` `_classify`). 404·5xx·불일치는 UNKNOWN을 유지하고 재POST하지 않습니다. 해지 경합 뒤 성공은 `late_success_subscription_changed`로 보존합니다(`recurring.py:726-729`). 시험: `test_recurring_billing_pg.py`(멱등, 2 worker 1 호출, UNKNOWN 조회 먼저, 해지 뒤 조회, 거절 종단 등 11개), `test_billing_worker_pg.py`(CLI 조립→HTTP 경계, 404에도 재POST 없음 등 9개), `test_billing_admission_pg.py`, `test_billing_policy_pg.py`. | 있음·연결됨 | 실행 확인: `test/unit/billing/test_recurring_billing.py` 3 passed, `test/unit/test_recurring_billing_job.py` 4 passed(모두 exit 0). PG 시험은 실행하지 않았습니다(정적 확인). 이전 기록은 worker+recurring PG 26개 중 23 passed / 2 failed / 1 error(DB 연결 시간 초과)로, 같은 후보의 전체 통과 근거가 없습니다. |
| 화면 | 고객 화면은 `web/components/BillingPanel.tsx`가 `recentCharges`(최근 12건 상태·금액)와 `pendingChargeCount`/`adjustmentRequiredCount`를 표시합니다(`onboarding.py:1398-1431`가 공급). 내부 운영자용 계약·정책·승인·대사 화면은 없습니다. 환불·크레딧 화면 없음. | 미배선(내부 화면 없음) | 정적 확인. 웹 시험 `web/components/BillingRecovery.test.tsx`, `web/lib/billing-details.test.ts`. |

평가 공백:
- 결제 거절(DECLINED)이나 연속 UNKNOWN이 구독 상태(PAST_DUE·유예)로 이어지지 않습니다. `PAYMENT_FAILED`를 적용하는 곳이 없다는 사실을 단언으로 등재한 시험이 있고(`test_billing_cancellation_pg.py:202`), `recurring._complete`(`recurring.py:692-786`)는 원장만 갱신합니다. 또한 `next_billing_at`을 쓰는 코드가 `src` 전체에 없고 읽는 곳만 있어서(`onboarding.py:295,1381,1423`; Grep), 화면의 다음 청구일은 항상 비어 있습니다(정적 확인; 마이그레이션 `0076_billing_next_cycle.sql`이 컬럼만 추가했는지는 별도 확인 필요).
- 추정 결함 후보(실행 미확인): 유효성 검사가 `subscription.revision == request.billing_revision`을 요구합니다(`recurring.py:675`). 구독 revision은 카드 교체·가입·해지 때마다 올라가므로(`onboarding.py:1068`), 승인 뒤 카드를 교체하면 그 주기는 `billing_revision_changed`로 NOT_SENT가 됩니다. 같은 주기의 승인은 불변이라 새 revision으로 재승인하면 `period_collection_authorization_is_immutable`이 날 수 있습니다(`collection_worker.py:148-149`). 이 상황의 시험은 찾지 못했습니다.
- `commit_store`(`onboarding.py:858-898`)는 과금 대상 수 컬럼만 갱신하고(`_sync_billable_stores`, `:1313`) 청구 정책의 lifecycle 이벤트는 만들지 않으므로, 실제 매장 수와 청구 스냅샷의 일치는 CLI 입력에 달려 있습니다. 일치 여부를 두 원천에서 대조하는 시험이 없습니다.
- 환불·크레딧·부분 취소(`CANCELED`/`PARTIAL_CANCELED`)는 UNKNOWN으로만 남고(`recurring_billing.py` `_classify` 마지막 분기) 종결 경로가 없습니다.

외부 조건:
- Toss 테스트 키(`BILLING_PROVIDER_MODE=test`, `test_sk_` prefix)와 실제 빌링키가 있어야 승인·조회 응답을 확인할 수 있습니다. 지금은 `httpx.MockTransport` 대역입니다(문서 '2026-09-10 국소 검증').
- 가격·세금·청구서·유예·환불·크레딧의 실제 승인(D66-03)은 사람의 결정입니다. 코드는 숫자 기본값이 없습니다. 이 결정과 Cloud Run Job·Scheduler 배포(사용자 승인 필요, `scripts/README.md:36`)는 임의로 해제하지 않았습니다.

다음 B단계 후보:
1. 구독 revision과 청구 revision을 분리하거나, 카드 교체가 승인된 주기를 막지 않게 하는 수리: 변경 `src/infrastructure/billing/recurring.py:675`(`_validate_subscription`), `src/infrastructure/billing/collection_worker.py:86-149`; 하위 계약은 청구 revision의 정의(056의 구독 revision과의 관계); 시험은 `test/integration/test_billing_admission_pg.py`에 '승인 뒤 카드 교체' 사례 추가; 확인할 상태는 `billing_charges.status`가 NOT_SENT가 아니라 정상 SUCCEEDED로 한 번만 수금되는 것(또는 의도적으로 막힌다면 사유가 화면에 표시되는 것). 056 B1과 같은 파일(`onboarding.py` 구독 revision)과 겹칠 수 있습니다.
2. 수금 결과를 구독 상태와 연결(연체·유예): 변경 `recurring.py` `_complete`, 도메인 `transition_billing`(`src/domain/entities/onboarding.py:116`); 시험은 `test_recurring_billing_pg.py` 확장과 `test_billing_cancellation_pg.py:202`의 등재 단언 갱신; 확인할 상태는 DECLINED 뒤 `billing_subscriptions.state`가 PAST_DUE가 되고 유료 기능이 정책대로 잠기는 것. 외부 조건: 유예 정책(`grace_policy_ref`)이 사람 승인 전이면 상태 전이를 켜지 않는 설정이 필요합니다.
3. 매장 증감 이벤트를 제품 경로에서 기록: 변경 `src/infrastructure/api/onboarding.py:858`(`commit_store`) 등 매장 확정 지점에서 `PostgresBillingPolicyStore.record_store_event` 호출(서비스 롤 연결 필요); 시험은 `test/integration/test_billing_policy_pg.py` 확장; 확인할 상태는 매장 확정 뒤 `billing_store_lifecycle_events`에 행이 생기고 스냅샷의 `billable_store_ids`와 일치하는 것. 056과 겹치는 파일입니다.

## P71-F058 · 플랫폼 문의·배정·답변·고객 확인·종결

사용자 결과: 매장 직원·관리자·점주가 문의를 접수하면 같은 사건번호로 배정, 답변, 고객 확인, 종결까지 진행되고, 고객 매장 CRM(`customer_cases`)과 별도 사건으로 남습니다. 실제 수신자가 없는데 처리된 것처럼 표시되지 않아야 합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 접수 입력은 `InquiryBody`(`src/infrastructure/api/internal_operations.py:294`)와 `POST /v1/inquiries`(`:2681`). 수신 역할은 서버가 발신 역할로 정합니다(`inquiry_target_for`, `src/domain/services/support_inquiry.py`의 `_TARGETS`: staff→store_manager, store_manager→hq_admin, owner→hq_admin, hq_admin→platform). 저장소는 `inquiry_threads`와 append-only `inquiry_events`·`inquiry_messages`(`src/infrastructure/persistence/migrations/0118_support_inquiry_lifecycle.sql`). | 있음·연결됨 | 정적 확인. 발신자가 `toRole`을 고르면 422로 거절하는 시험이 있습니다(`test_support_inquiry_lifecycle_pg.py:162`). |
| compute | 상태 전이는 도메인 `require_inquiry_transition`(`support_inquiry.py`: received→assigned→answered→customer_confirmed→closed, closed→reopened→assigned)입니다. 서비스는 `create_inquiry`(`internal_operations.py:1588`), `assign_inquiry`(`:1740`), `reply_to_inquiry`(`:1806`), `confirm_inquiry`(`:1874`), `close_inquiry`(`:1927`)이며 기대 버전(CAS)과 멱등 키 해시로 재전송을 한 번만 처리합니다(`_replayed_inquiry_event` `:2030`). | 있음·연결됨(reopened는 결함) | 실행 확인: `test/unit/domain/test_support_inquiry.py` 5 passed(exit 0). 정적 확인: `reopened` 상태로 가는 API 경로가 없습니다(`src`에서 `reopen`은 다른 모듈뿐, Grep). 종결된 사건을 후속 변경으로 되살리는 동작이 상태기계에만 있고 호출처가 없습니다. |
| prepare | 별도 준비본은 없습니다. 접수 시 'platform' 같은 수신 역할 큐에 놓이고(`_inquiry_recipient_roles` `:2193`), 담당자는 `assign`에서 `tenant_memberships`의 active 멤버로 검증합니다(`_require_active_assignee` `:2017`). | 있음·연결됨 | 정적 확인. |
| act | 사람의 배정·답변·확인·종결이 act입니다. 외부 효과(알림 발송, 외부 티켓)는 없습니다. 수신자에게 알리는 알림/outbox 호출이 접수 코드에 없습니다(`internal_operations.py`에서 notification·outbox 검색 결과 없음, Grep). 따라서 수신자가 목록을 열어야 사건을 봅니다. `to_role == "platform"` 사건의 배정은 `PermissionDenied("platform support assignment is not configured")`로 막혀 있습니다(`:1764`). | 결함 후보 / 신규 | 정적 확인. hq_admin이 만든 사건의 수신처가 'platform'인데 배정이 구성되지 않아 처리할 사람이 없습니다. 이는 '실제 수신자 없는 완료 방지'에는 부합하지만 '플랫폼 문의를 끝까지 처리'하는 결과는 아직 불가능합니다. |
| verify | 시험: `test/integration/test_support_inquiry_lifecycle_pg.py` 2개(`test_support_case_is_received_assigned_answered_confirmed_and_closed_once`, `test_support_rejects_wrong_recipient_to_role_and_cross_tenant_reads`: 다른 tenant 조회 403, 직원의 답변 403, 재전송 중복 0). 웹: `SupportInquiry.test.tsx` 9개(수신 미구성 platform에 답을 약속하지 않음, 불확실 응답 후 같은 명령 재사용 등), `web/app/api/inquiries/inquiry-route.test.ts` 4개, `intake-route.test.ts` 2개. 인계 계약 시험 `test/unit/deploy/test_support_operations_handoff.py` 1개. | 있음·연결됨 | 실행 확인: 위 단위 시험 `test_support_operations_handoff.py` 1 passed(exit 0). PG 시험과 웹 시험은 실행하지 않았습니다(정적 확인). |
| 화면 | `web/app/support/page.tsx`(고객지원, 61줄)와 `web/app/work/support/page.tsx`(43줄)가 `web/components/SupportInquiry.tsx`(542줄)를 씁니다. BFF는 `web/app/api/inquiries/route.ts`, `[caseId]/route.ts`, `[caseId]/[action]/route.ts`(assign·reply·confirm·close만 허용, 입력 검증 포함)이고 설정 진입은 `web/lib/settings-nav.ts:152`(`/support`, upstream `/api/inquiries`)입니다. 주의: `/store/inquiries`(`web/app/store/inquiries/page.tsx`)는 F08 고객 CRM(`/v1/customer-cases`)이라 이 기능과 다른 화면입니다. | 있음·연결됨 | 정적 확인. 두 화면이 분리되어 있다는 점이 '고객 매장 CRM과 별도 사건' 조건의 화면 쪽 근거입니다. |

평가 공백:
- 사건 분리: 문의는 `inquiry_threads`, 고객 CRM은 `customer_cases`로 저장소와 화면이 다르다는 것은 확인했으나(`web/app/support/page.tsx`의 주석도 같은 구분을 적음), 두 목록이 섞이지 않는다는 단언 시험은 찾지 못했습니다.
- 수신자 알림 도달: 접수 뒤 수신 담당자가 알림을 받는지 확인하는 시험이 없습니다(알림 코드 자체가 없음).
- 종결 후 후속 변경(reopened)과 membership 회수 뒤 담당자 변경 거부 시험: 인계서는 membership 회수 뒤 거부를 인수 증거로 요구하지만(`docs/release/plan66/support-operations-handoff.md`), 위 PG 시험 2개에서 해당 사례를 찾지 못했습니다(정적 확인).
- 독립 CS 담당자 인수: 사람이 직접 수행하는 증거이며 모델 응답으로 대체하지 않습니다.

외부 조건:
- 외부 티켓 시스템, 실제 담당자와 연락처, 응답 목표(SLA)가 계약 대장에 없습니다(인계서 명시). 따라서 'platform' 수신 사건의 실제 처리는 이 조건이 정해질 때까지 로컬에서 확인할 수 없고, 임의로 담당자를 만들지 않았습니다.

다음 B단계 후보:
1. 수신 역할 담당자에게 도달하는 알림 연결: 변경 `src/infrastructure/api/internal_operations.py`의 `create_inquiry`·`assign_inquiry`(트랜잭션 안에서 기존 알림 outbox에 행 추가), 하위 계약은 기존 `notification_deliveries`/aggregate outbox 규약; 시험은 `test/integration/test_support_inquiry_lifecycle_pg.py` 확장; 확인할 상태는 수신 역할 멤버 앞으로 알림 행이 한 건 생기고 재전송에도 중복되지 않는 것. 058이 단독으로 소유하는 파일이라 다른 기능과 겹침이 적습니다(알림 배달 계약은 F014와 공유).
2. reopened 경로 추가 또는 상태 삭제 결정: `internal_operations.py`에 `reopen_inquiry`와 라우트(`:2681` 아래), 웹 BFF allowlist(`[action]/route.ts`)에 `reopen`; 시험은 PG 시험에 종결 후 후속 변경 사례; 확인할 상태는 closed→reopened→assigned 이벤트가 append-only로 남는 것. 동작 정의가 제품 결정이므로 B 시작 전에 사용자 확인이 필요합니다.
3. membership 회수 뒤 거부와 두 목록 분리 단언 추가(시험만): `test_support_inquiry_lifecycle_pg.py`; 확인할 상태는 회수한 담당자의 조회·변경이 403이고 `customer_cases` 목록에 SUP 사건번호가 없는 것.

## P71-F059 · 운영지원 인계·제한 접근·회복

사용자 결과: 고객사 지원 담당자가 정해진 이유, 대상, 시간 안에서만 조사하고 허용된 조치나 개발자 이관을 수행하며, 그 이유·범위·시간·결과가 기록되고 권한이 임의로 넓어지지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 지원 사건의 원천은 058의 `inquiry_threads`·`inquiry_events`(`0118_support_inquiry_lifecycle.sql`)입니다. '지원 이유·대상 tenant·유효 시간·승인자'를 담는 지원 접근 요청 테이블이나 API는 `src`, 마이그레이션, `web`에서 찾지 못했습니다(`support_access`, `break glass`, `impersonat`, `time-boxed` 검색 결과 없음, Grep). 현재 인계서는 문서 `docs/release/plan66/support-operations-handoff.md`뿐입니다. 참고로 이유·만료·철회 컬럼을 가진 `break_glass_grants` 표가 0015에 있었으나(`0015_phase2_platform.sql:85`) 사용처가 없어 PLAN70 Phase 2의 `0177_plan70_drop_unused_db_objects.sql:66`에서 삭제됐습니다. | 신규 | 정적 확인. `ProductRole`은 owner·hq_admin·store_manager·staff·auditor 다섯 개이고 tenant에 묶여 있어(`src/application/use_cases/product_actions.py:12`), 서비스 운영자가 고객 tenant를 읽는 신원 종류가 없습니다. 도메인 `Role.PLATFORM`은 존재합니다(`src/domain/value_objects/enums.py:17`)만 지원 접근 경로에서 쓰이지 않습니다. |
| compute | '허용된 조치 / 개발자 이관' 판정 규칙은 문서 표(인계서 '허용 조치와 개발자 이관')로만 있고 코드 규칙이 없습니다. 접근 시간 만료 계산, 범위 제한 판정 코드 없음. 인접 코드로 `tenant_memberships` 종료·역할 변경(`src/infrastructure/api/control_plane.py:948 end_membership`, `:959`)이 있지만 만료 시각 기반의 자동 해제는 없습니다(`tenant_memberships` 정의에 만료 컬럼이 없고 상태는 `status`뿐, `0015_phase2_platform.sql:62-73`). | 신규 | 정적 확인. |
| prepare | 없음. 지원 조치의 준비본(조치 전 영향 범위 미리보기, 이관 패키지)이 없습니다. 인계 기록의 필수 항목(문제, 영향 매장, 시급성, 근거, 시도한 조치, 남은 결정, 담당자, 다음 확인 시점)을 담는 구조화 저장소도 없고 PLAN_66 SUP-03 수용 조건에 문장으로만 있습니다(`docs/plans/PLAN_66_franchise_b2b_commercial_readiness.md:594`). | 신규 | 정적 확인. |
| act | 인접 운영 도구: `scripts/ops/emergency_stop.py`(`delegation_policy_revocations` 표에 폐기 행 추가, 승인된 발송을 막음, `docs/operations/EMERGENCY_STOP_RUNBOOK.md`)와 시험 `test/security/test_emergency_stop_pg.py`, `test/unit/ops/test_emergency_stop_cli.py`. 이는 서비스 중단 조치의 일부일 뿐 고객사별 지원 조사·재개 절차가 아닙니다. 읽기 전용 조사 도구, 정체 작업 조회·재개 도구는 지원 담당자용으로 존재하지 않습니다(PLAN70의 매니저 일시정지·중지 제어는 점주 쪽 기능이라 별도, 다른 흐름이 소유). | 인접만 있음 / 신규 | 정적 확인. 긴급 정지 도구는 운영 DB에서 실행해 본 적이 없다고 런북이 명시합니다(`EMERGENCY_STOP_RUNBOOK.md` 2절). |
| verify | 문서 계약 시험 `test/unit/deploy/test_support_operations_handoff.py`는 인계서에 핵심 문구가 있는지만 봅니다(존재 검사). 접근의 이유·범위·시간·결과가 기록되는지, 무제한 접근이 막히는지를 보는 시험은 없습니다. | 평가 공백 | 실행 확인: `test_support_operations_handoff.py` 1 passed(exit 0). 문구 존재가 동작의 증거는 아닙니다. |
| 화면 | 지원 담당자용 화면 없음. 고객 쪽 `web/app/support/page.tsx`와 `SupportInquiry`는 문의 접수·처리이고 지원 접근 부여나 조사 화면이 아닙니다. | 신규 | 정적 확인. |

평가 공백:
- 무제한 접근과 추적 없는 쓰기가 막히는지: 지원용 신원 자체가 없으므로 시험할 대상이 없습니다. 먼저 지원 신원의 형태를 정해야 합니다.
- 인계서가 요구하는 '서비스 중단/재개·정체 작업 조사'의 실제 절차 증거는 없습니다. 문서는 쓰기가 필요하면 개발자 이관이라고만 적습니다.

외부 조건:
- 실제 지원 담당자, 외부 티켓 시스템, 응답 목표, 승인자 지정은 계약·결정 대장에 없습니다(인계서 명시). 이 값들을 만들어 넣지 않았습니다. 지원 접근을 서비스 운영자 계정(플랫폼 신원)으로 줄지, 고객 점주가 임시 멤버로 초대하는 방식으로 줄지는 사용자 결정이 필요합니다(추정: 후자는 `invitations`와 `end_membership`을 재사용해 가장 작게 시작할 수 있음).

다음 B단계 후보:
1. 고객 승인형 임시 지원 접근의 최소 구현 결정과 설계 확정(코드 전에 사용자 확인 필요): 선택지 A는 점주가 이유·범위·종료 시각을 적어 지원 멤버를 초대하고 종료 시각에 membership을 끝내는 방식, 선택지 B는 별도 platform 신원. 변경 후보는 A 기준으로 `src/infrastructure/api/control_plane.py`(membership에 만료 시각과 이유 기록), 신규 마이그레이션 1건, `src/infrastructure/api/invitations.py`; 시험은 신규 PG 시험(만료 후 조회 403, 범위 밖 매장 403, 모든 접근이 감사 행으로 남음); 확인할 실제 상태는 만료 시각 이후 지원 멤버의 같은 요청이 403이고 접근 이유·범위·시간·결과 행이 남는 것입니다. 056·058·F063과 겹치는 파일은 `control_plane.py` 정도로 적습니다.
2. 인계 기록의 구조화(필수 8개 항목): 058의 `inquiry_events` payload에 인계 이벤트 종류를 추가하거나 별도 테이블; `src/domain/services/support_inquiry.py`에 인계 규칙, `internal_operations.py`에 `handoff` 명령; 시험은 `test/integration/test_support_inquiry_lifecycle_pg.py` 확장; 확인할 상태는 8개 항목 중 하나라도 빠지면 거절되고, 이관된 사건이 닫힘이 아닌 별도 상태로 남는 것. 058 B단계와 같은 파일을 만지므로 순서를 058 뒤로 둡니다.
3. 읽기 전용 정체 작업 조회(범위: 조회만): 기존 매니저 run 상태 조회를 지원 범위로 노출하는 조회 API. 이 조회는 PLAN70 Phase 7·8의 run 상태 소유와 겹칠 수 있어, 겹침 확인 뒤에 착수합니다.

## P71-F060 · 자료 반환·전문가 제한 공유·부분 이탈

사용자 결과: 점주나 본사 관리자가 매장 하나 또는 전체의 자료 반환 범위와 기간을 정하고, 승인된 목록과 같은 자료가 수량·해시로 대사된 파일로 준비되어 내려받아지며, 다른 매장 자료나 범위를 벗어난 자료가 섞이지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 반환 가능한 자료 종류는 `ALLOWED_MANIFEST_KINDS`(`src/domain/services/governance.py:28`, 18종)이고, 실제 추출 정의는 `RETURN_SOURCES`(`src/infrastructure/governance/return_artifact.py:43`, 매장 프로필·직원·근태·매출·재고·주문·예측·캠페인·리뷰·운영 세션·운영 증빙·POS 연결·런타임 run·텔레메트리·마스킹 요약)와 `capture_originals`(`:195`, 업로드 원본 바이트를 sha256 검증 후 base64로 담음, 최대 10000행·16MB)입니다. 매니저 쪽 대화·기억·메모·인증·의도·계획 결과(`agent_manager_*`, `manager_cases`, `manager_goals`, `agent_store` 등 마이그레이션 표)는 어느 종류에도 없습니다. 음성·첨부 바이트 종류도 없습니다. | 있음·연결됨(기존 종류) / 신규(매니저 대화·기억·음성) | 정적 확인(Grep). 이 파일의 `limitations`(`:297-302`)가 운영 첨부 바이트, 외부 KP 색인, 체크포인트는 별도 반환이라고 스스로 적습니다. `knowledge_derived`·`runtime_checkpoints`는 목록에는 있으나 `RETURN_SOURCES`에는 없어 포함하면 `GovernanceConflict`(`:148`)입니다. |
| compute | 매니페스트 계산: `request_store_offboarding`(`src/infrastructure/governance/store.py:586`)이 종류별 건수·`selection_digest`를 `store_offboarding_manifest_items`에 저장하고 요청 전체 `manifest_digest`를 만듭니다. 선택 기준은 원천 사건 시각이 컷오프 이하인 행이고, 사건 시각이 없는 프로필성 행은 '준비 시점 현재값'으로 표시합니다(`return_artifact.py:166,175`). | 있음·연결됨 | 정적 확인. 'tenant_id AND store_id' 조건으로 매장 단위 부분 이탈을 구현합니다(`:154-159`). |
| prepare | 준비본: `prepare_return_artifact`(`return_artifact.py:332`)가 승인된 매니페스트의 건수·해시와 현재 원천을 재대조하고 불일치하면 거절합니다(`:277-284`). 결과는 `store_return_artifacts`에 버전·해시·바이트 수·행 수로 저장되고 참조는 `urn:storeos:return:{id}:{sha256}`입니다. 같은 멱등 키는 같은 결과를 돌려줍니다(`:343-350`). | 있음·연결됨 | 정적 확인. 승인(`approve_store_offboarding` `store.py:847`)과 준비가 분리돼 있습니다. |
| act | 효과: `POST .../offboarding/{id}/artifacts`(준비, `src/infrastructure/api/governance.py:255`), `GET .../artifacts/{artifact_id}`(다운로드, `:267`, `Cache-Control: no-store`와 `X-Content-SHA256`), `POST .../exported?artifactRef=`(반환 확인, `:285`, 최신 서버 생성 참조만 인정, `verify_return_reference` `return_artifact.py:405`). 다운로드는 저장된 파일이 아니라 현재 원천에서 다시 만들어 저장 해시와 대조하며 불일치하면 거절합니다(`:395-401`). | 있음·연결됨 | 정적 확인. '전문가 제한 공유'에 해당하는 코드는 없습니다. 다른 사람에게 줄 임시 링크, 수신자 지정, 공유 범위·만료를 다루는 경로를 `src`, `web`에서 찾지 못했습니다(Grep: share·expert·전문가는 근태·급여 문맥뿐). |
| verify | 시험(PG 필요, 실행하지 않음): `test/integration/test_governance_return_artifact_pg.py` 9개(임의 참조로 완료를 주장할 수 없음, 원천·기간·매장 필터와 해시 검증, 준비 후 원천이 바뀌면 옛 원본으로 반환하지 않음, 승인된 선택이 준비 전에 바뀌지 못함, 다른 매장 오프보딩 조회·활성화 불가, 검증된 매장 키의 업로드 원본만 반환), `test_governance_lifecycle_pg.py`(`test_store_offboarding_manifest_is_store_scoped_and_write_fence_works`). | 있음·연결됨 | 실행 확인: 단위 `test/unit/api/test_governance_api.py` 4 passed, `test/unit/domain/test_governance.py` 3 passed, `test/unit/runtime/test_governance_composition.py` 4 passed(모두 exit 0). |
| 화면 | `web/app/settings/data-return/page.tsx`→`web/components/DataReturnWorkspace.tsx`(owner·hq_admin만 관리 가능), BFF `web/app/api/data-return/[...operation]/route.ts`, `web/lib/data-return.ts`. 시험 `DataReturnWorkspace.test.tsx`, `route.test.ts`, `data-return.test.ts`. | 있음·연결됨 | 웹 시험은 실행하지 않았습니다(정적 확인). |

평가 공백:
- 만료: 반환 파일에 만료 시각이나 자동 무효화가 없습니다(`return_artifact.py`에 `expir` 검색 결과 없음, 저장 열은 버전·해시·생성자·생성 시각 등). '만료 다운로드 거절' 시나리오는 대상 기능 자체가 없습니다.
- 부분 이탈 뒤 매장 A 반환에 매장 B의 매니저 대화·기억이 섞이지 않는지는 매니저 자료가 종류에 없어 확인 대상이 없습니다.
- 대용량 상한: 행 10000건, 16MB 초과 시 거절(`return_artifact.py:30-31`)이라 큰 매장은 범위를 좁혀야 합니다. 이를 사용자에게 보이게 하는 화면 시험은 찾지 못했습니다.

외부 조건:
- 원본 업로드 객체는 `StoragePort`로 읽으며 실제 버킷 검증은 로컬에서 대역으로만 확인됩니다. 전문가(세무사 등)에게 공유하는 채널과 수신자 신원은 사용자 결정이 필요한 보류 사항입니다.

다음 B단계 후보:
1. 매니저 대화·기억·메모를 반환 종류에 추가: 변경 `src/domain/services/governance.py`(`ALLOWED_MANIFEST_KINDS`), `src/infrastructure/governance/return_artifact.py`(`RETURN_SOURCES`에 매니저 대화, 기억(`agent_store`), 사용자 자료 표 추가), `store.py`의 `_MANIFEST_QUERIES`. 하위 계약은 해당 표의 store 컬럼과 개인정보 분류(음성·민감 항목 제외 규칙)입니다. 시험은 `test_governance_return_artifact_pg.py`에 매니저 자료 사례를 추가하고, 확인할 상태는 반환 파일의 행 수·해시가 승인 목록과 같고 다른 매장 행이 0건인 것입니다. F061 B단계(같은 종류를 파기 대상에 추가)와 파일이 겹치므로 같은 묶음으로 진행합니다.
2. 반환 파일 만료 추가: `store_return_artifacts`에 만료 시각 열(신규 마이그레이션), `download_return_artifact`에서 만료 거절. 시험은 PG 시험에 만료 뒤 다운로드 거절 사례를 추가하고, 확인할 상태는 만료 뒤 다운로드가 거절되고 새 준비본 생성은 가능한 것입니다.
3. 전문가 제한 공유는 구현 전에 사용자 결정(수신자 신원, 링크 방식, 범위)이 필요합니다. 결정 전에는 B단계 후보에서 제외합니다.

## P71-F061 · 보존·파기·복원 후 재삭제

사용자 결과: 파기를 승인한 범위의 자료가 저장소별로 삭제되고, 삭제 결과가 저장소마다 완료·보류·대기·실패로 정확히 대사되며, 백업 복원 등으로 같은 자료가 다시 들어와도 보이지 않거나 거절됩니다. 일부만 지워졌는데 전체 파기 완료라고 표시하지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 파기 범위는 `ALLOWED_PURGE_KINDS`(`src/domain/services/governance.py:51`, 21종: 지식 원본·파생·색인, 런타임 체크포인트, trace, backup, 매장 프로필, 직원, 근태, 매출, 재고, 주문, 예측, 캠페인, 리뷰, 운영 세션·증빙, POS 연결, run, 텔레메트리, 마스킹 요약)와 `plan_purge`(`src/infrastructure/governance/store.py:958`)가 만드는 `governance_purge_requests`/`items`입니다. 매니저 자료(`agent_manager_*`, `manager_*`, `agent_store`)는 파기 종류에 없습니다. | 있음·연결됨(21종) / 신규(매니저 자료) | 정적 확인(Grep). |
| compute | 보존 기한 계산: 매니저 비공개 기록의 만료 삭제는 `PostgresManagerPrivateRetention`(`src/infrastructure/persistence/manager_private_retention.py`, DB 함수 `app.purge_manager_operational_outputs`·`purge_manager_agent_case_notes`·`purge_manager_human_attestations`)과 기억 `purge_expired_for_tenant`, 체크포인트 `PostgresCheckpointSweeper`(`src/infrastructure/runtime/checkpoint_retention.py`, 기본 30일)입니다. 법적 보류는 `legal_hold_state`와 겹치는 범위 검사(`store.py:1343-1349`)로 판정합니다. | 있음·연결됨 | 정적 확인. 위 보존 삭제는 `/tick` 유지보수에 묶입니다(`src/infrastructure/composition/runtime.py:2940-2990`, `tick_maintenance.py`). 이 두 파일은 W에서 미커밋 수정 상태입니다. |
| prepare | 승인 준비본: `plan_purge`가 항목 목록과 `manifest_digest`를 만들고 `approve_purge`(`store.py:1225`)가 정확한 digest로 승인합니다. 승인 전 `execute_purge`는 아무것도 쓰지 않습니다(`test_client_cannot_claim_success_and_unapproved_execution_writes_nothing`). | 있음·연결됨 | 정적 확인. |
| act | 실행: `execute_purge`(`store.py:1268`)→`_execute_item`(`:1319`). 항목 종류별 실제 효과는 다음과 같습니다. (1) `_LOCAL_PURGE_TABLES`(`:372`)의 sales·forecasts·telemetry·redacted_summary는 행 삭제 뒤 잔존 0을 확인합니다(`postgres_delete`). (2) 지식 원본·파생·색인은 OKF 큐에 `purge_pending`을 넣고 worker 영수증을 기다립니다(`pending`, `okf_queue`). 원본 객체 삭제는 '미검증'으로 남깁니다(`original_object_delete_unverified`). (3) trace·backup은 `pending`, `external_verifier`(외부 층 미검증). (4) 그 밖의 종류(매장 프로필, 직원, 근태, 재고, 주문, 캠페인, 리뷰, 운영 세션·증빙, POS 연결, run 등)는 `held`, `retention_review`(`:1438-1442`)로 실행기가 없습니다. API는 `POST /v1/governance/purge`, `/purge/{id}/approve`, `/execute`, `/items/{item_id}`, `/reconcile`(`governance.py:297-365`)이고 재시도는 `retry_purge`(`store.py:1669`)입니다. | 결함 후보 / 신규 | 정적 확인. 4종만 로컬에서 실제 삭제되고 나머지는 보류·대기로 남으므로 상태 표시는 정직하지만(시험 `test_purge_reconciliation_retry_and_restore_tombstone`이 status `partial`, completed 1, pending 3을 확인) 사용자 결과 '파기 완료'에는 도달하지 못합니다. |
| verify | 대사: `reconcile_purge`(`store.py:1559`)가 항목 상태를 완료·보류·대기·실패로 집계해 요청 상태를 `partial`로 두며 전체 완료를 주장하지 않습니다. 복원 대응: 삭제 시 `governance_purge_tombstones`(`store.py:1478`)를 쓰고, 마이그레이션 `0117_governance_lifecycle.sql:279-405`·`0120_governance_purge_effects.sql:138`의 `purged_resource_restore_fence` 트리거가 tenant_id와 id/track_id/run_id 열이 있는 표에서 삭제된 자원의 재삽입을 `restrict_violation`으로 거절하고, `0120:82-86`의 읽기 제한 정책이 sales·forecasts·telemetry·redacted_summaries에서 복원된 원천을 숨깁니다. 시험(PG 필요, 실행하지 않음): `test_governance_purge_effects_pg.py` 9개(`test_restored_source_stays_hidden_until_privileged_reconciliation_and_redelete`, `test_failed_delete_rolls_back_effect_and_retry_verifies_absence` 등), `test_purge_admission_pg.py` 5개, `test_purge_parent_scope_pg.py` 4개, `test_okf_purge_worker_pg.py`, `test_operation_evidence_retention_pg.py`, `test/security/test_checkpoint_retention_pg.py`, `test_manager_checkpoint_retention_pg.py`. | 있음·연결됨 | 실행 확인: `test/unit/runtime/test_checkpoint_retention.py` 9 passed, `test/unit/infrastructure/test_native_manager_review_source_retention.py` 6 passed(exit 0). `is_purged`의 운영 호출처는 없고 시험만 호출합니다(Grep). 복원 후 재삭제의 실행 주체는 사람이 호출하는 `reconcile_purge`로 보이며 자동 스케줄은 확인하지 못했습니다(추정). |
| 화면 | 파기 계획·승인·실행·대사를 부르는 웹 화면, BFF, 라이브러리가 없습니다(`web/components/DataReturnWorkspace.tsx`, `web/lib/data-return.ts`, `web/app/api/data-return/[...operation]/route.ts`에서 purge 검색 결과 없음, Grep). 파기 API는 `/v1/governance/purge*`(`src/infrastructure/api/governance.py:297-365`)로만 호출할 수 있습니다. | 신규 | 정적 확인. |

평가 공백:
- 보류(`held`) 종류가 전체 파기 완료를 막는지(요청 상태가 `completed`로 가지 못하는지)를 직접 단언하는 시험은 `partial` 한 건(`test_purge_reconciliation_retry_and_restore_tombstone`)이 대표입니다. 종류 21개별 상태 표는 시험하지 않습니다.
- trace(LangSmith/Langfuse)와 backup의 외부 삭제 증명: 외부 층이라 코드에 어댑터가 없고 `pending`으로만 남습니다.
- 매니저 비공개 기록의 TTL 삭제와 점주 요청 파기(`governance`) 두 경로의 관계: 후자가 전자의 표를 다루지 않으므로 사용자 요청 파기 시 매니저 자료가 남습니다(정적 확인).

외부 조건:
- 클라우드 백업·trace 보관소의 삭제 증명은 실제 공급자와 운영 환경(GCP, 추적 서비스)이 필요합니다. 로컬에서는 외부 층 상태가 `pending`으로 정직하게 남는지까지만 확인할 수 있습니다. 법적 보존 판단은 사람의 결정입니다.

다음 B단계 후보:
1. 매니저 자료를 파기 대상 종류에 추가하고 실행기 연결: 변경 `src/domain/services/governance.py`(`ALLOWED_PURGE_KINDS`), `src/infrastructure/governance/store.py`(`_LOCAL_PURGE_TABLES` 확장 또는 전용 실행기, `_execute_item`). 필요한 하위 계약은 해당 표의 삭제 순서(참조 무결성)와 영수증 보존입니다. 시험은 `test_governance_purge_effects_pg.py`에 매니저 자료 사례와 복원 재삽입 거절 단언을 추가하고, 확인할 상태는 승인 매니페스트의 행만 삭제되고 `governance_purge_effects`가 completed로 남으며 복원 재삽입이 거절되는 것입니다. F060 B1과 같은 묶음입니다.
2. 보류 종류에 실행기 부여(근태·재고·주문·캠페인·리뷰 순으로 하나씩): `store.py:1438`의 `held` 분기를 종류별 실행기로 교체합니다. 시험은 종류당 1개 PG 시험이고, 확인할 상태는 종류별 `postgres_delete` 효과 행과 잔존 0입니다.
3. 파기 계획·대사 최소 화면 신규: `web/components/DataReturnWorkspace.tsx` 또는 새 컴포넌트, BFF 허용목록 `web/app/api/data-return/[...operation]/route.ts`에 purge 경로 추가. 시험은 `DataReturnWorkspace.test.tsx`이고, 확인할 상태는 화면의 요청 상태와 DB의 `governance_purge_requests.status`가 일치하며 `partial`이 '완료'로 표시되지 않는 것입니다.

## P71-F062 · 공개 체험과 실제 상담 접수

사용자 결과: 잠재 고객이 별도 공개 체험 앱에서 상담을 신청하면, 승인된 동의 문안으로 실제 수신처에 한 번 접수되고 접수 확인이 남습니다. 체험 앱의 기술 성공을 본제품의 고객 전환이나 기능 완료로 합산하지 않습니다.

기준: 이 기능의 소유 코드는 저장소 밖 독립 앱(`마이파이소 데모`)입니다. 본 저장소에는 포인터 문서만 있습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 본 저장소: `docs/plans/PLAN_67_public_demo.md`(5줄, 외부 계획으로의 포인터), `docs/plans/PLAN_00_index.md:135`(PLAN_67 행: 외부 독립 앱, 24/26 완료, 체험 기술 배포 완료, 전체 상담 출시의 차단 조건은 D01 수신처, D02 승인 문안, P5.4 실제 접수 인수). 상담 입력·동의 문안·수신처 설정은 외부 앱에 있어 본 저장소에서 확인할 수 없습니다. 외부 앱 폴더(`../../../마이파이소 데모`)는 이 컴퓨터의 `Desktop`, `Documents`, `.codex/worktrees`, 홈 폴더에서 찾지 못했습니다. | 외부 소유(확인 불가) | 정적 확인. 폴더를 찾지 못했으므로 외부 앱의 코드·시험을 읽지 않았고, 아래 내용은 PLAN_00 한 줄의 자기 보고를 인용한 것입니다. |
| compute | 본 저장소 쪽 계산 없음. 평가 레지스트리가 PLAN_67을 별도 소유 참조로만 허용합니다(`src/infrastructure/evaluation/feature_registry.py:144`: 정본 ID 집합의 차이가 정확히 `{"PLAN_67"}`이어야 함). | 없음(본 저장소) | 정적 확인. |
| prepare | 승인 문안(D02)과 수신처(D01) 준비본은 결정 대장에 없음(PLAN_00 행: 차단 조건으로 명시). | 신규(외부, 사용자 결정 필요) | 정적 확인. |
| act | 실제 상담 접수(수신처로의 전달): 외부 앱. 본 저장소에 호출처나 연동 없음. PLAN_68은 '독립 앱의 테스트를 본 제품 구현 증거로 사용하지 않음'이라고 못박았습니다(`docs/plans/PLAN_68_agent_first_manager.md:424`). | 외부 소유 | 정적 확인. |
| verify | 외부 앱 자기 보고: 단위 10, 공개 E2E 9, 타입·lint·build 통과(PLAN_00:135). 실제 접수 인수(P5.4)는 아직 없음. 본 저장소에서 이 결과를 재현하는 시험은 없고, 만들면 안 됩니다. | 평가 공백 | 정적 확인. 자기 보고 진척은 한 칸 미끄러질 수 있으므로(`[[self-reported-progress-slips-one-step]]`) 'PLAN_00의 24/26'을 완료 근거로 쓰지 않았습니다. |
| 화면 | 본 저장소 화면 없음. 체험 앱의 점주·본사·직원·근무표·수익 체험 화면은 외부 소유. | 외부 소유 | 정적 확인. |

평가 공백:
- 실제 상담 접수의 정상(수신처 도착·확인)과 실패(중복 제출, 전달 실패, 수신처 미응답) 시나리오는 외부 앱에서도 실제 상태로 확인되지 않았습니다(P5.4 미완).
- 외부 앱의 상담 신청이 본제품 고객 전환·도입 지표(F063, F064)에 합산되지 않는다는 경계 단언이 본 저장소에 없습니다. F064가 '체험→파일럿→전환' 단계를 만들 때 체험 쪽 상태를 읽기 전용 입력으로만 쓰는 규칙이 필요합니다.

외부 조건:
- D01 실제 상담 수신처, D02 승인 문안, 외부 앱 배포·계정이 필요합니다. 모두 사용자 또는 외부 소유자 결정이고, 보류를 임의로 해제하지 않았습니다. 로컬 대역으로 접수를 흉내 내 완료로 표시하지 않습니다.

다음 B단계 후보:
1. 이 기능의 B단계는 본 저장소의 코드 변경이 아니라 외부 앱 소유자의 작업입니다. 본 저장소에서 할 수 있는 가장 작은 차이는 경계 기록뿐입니다. 변경 후보 `docs/release/plan71/implementation-status.json`의 P71-F062 항목에 '외부 소유, 본 저장소 증거 아님, 차단 D01·D02·P5.4'를 구조화 필드로 남기는 것이며, 코드 시험은 없고 확인할 상태는 대장에서 이 기능이 구현 완료로 집계되지 않는 것입니다. 사용자 요청이 있을 때만 하는 문서 수정이므로, 이 조사에서는 변경하지 않았습니다.
2. 외부 앱 폴더 위치를 사용자에게 확인한 뒤(현재 이 컴퓨터에서 찾지 못함), 그 폴더에서 접수 API, 동의 문안 저장, 중복 방지 시험을 읽는 A단계 재조사를 합니다.
3. F064 설계에서 체험 단계를 읽기 전용 외부 입력으로 취급한다는 계약을 정한 뒤 시험(`체험 성공이 도입 완료로 승격되지 않음`)을 F064 쪽에 둡니다.

## P71-F063 · 파일럿 성과·설문·공유·보고서

사용자 결과: 본사나 내부 도입 담당자가 파일럿 기간의 만족도(미니 설문)와 체크율·근태 입력률·승인 처리 흐름을 매장별·기간별로 비교한 리포트를 보고, 표본이 부족하면 부족하다고 표시되며, 권한에 맞는 공유 링크나 PDF로 내보낼 수 있습니다. 개인 피드백이 노출되거나 인과가 과장되지 않아야 합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 정의: `docs/specs/SSOT_제품정의.md` §7.15(S15 파일럿 리포트: 만족도 별점·한 줄 피드백, 체크율, 근태 입력률, 승인 처리 카드, 매장별 비교, 기간 토글, 공유 링크/PDF, 표본 부족 표시)와 D6(정성 만족도 우선, 정량은 보조). 쓸 수 있는 원천: 일일 운영 현황 `GET /v1/operations/daily-status`(`src/infrastructure/api/operations.py:3379`), 근태 기록 `attendance_records`(`src/domain/entities/attendance.py`), 승인 요청 `approval_requests`(`src/infrastructure/api/dashboard.py`가 위험도별로 집계). 설문 응답 저장소는 마이그레이션에서 찾지 못했고(`survey|satisf|csat|nps` 검색은 무관한 문장 3건뿐, Grep), S3/S6의 미니 설문 노출 코드도 없습니다. | 신규(설문) / 있음(일부 지표 원천) | 정적 확인. 체크율은 운영 세션·체크리스트 완료(`0062_f02_operation_sessions.sql`)에서 계산해야 하며 기간 집계 쿼리는 없습니다. |
| compute | 현재 집계: `PostgresDashboardService.overview`(`dashboard.py:91`)는 최근 run, 위험도별 승인 대기, outbox 상태, 비용 지표, 정책 요약을 돌려주는 읽기 전용 개요입니다. 파일럿 지표(분모, 누락, 표본 최소 크기, 기간 비교)를 계산하는 코드는 없습니다. 이 개요의 웹 소비자는 비용 화면뿐입니다(`web/lib/model-spend-server.ts`, Grep). | 신규 | 정적 확인. 개요는 `_DASHBOARD_ROLES`(운영 역할)에게만 열리며 매장 범위로 제한됩니다(`dashboard.py:55-90`). |
| prepare | 리포트 스냅샷(기간·분모·표본 수·지표 정의 버전을 고정한 불변 준비본)과 공유 대상 지정이 없습니다. | 신규 | 정적 확인. |
| act | 공유 링크 발급, PDF 내보내기 코드가 없습니다(`src`, `web/app`, `web/lib`에서 `pdf`·`share_link` 검색 결과는 업로드·문서 처리 파일뿐, Grep). 다만 반환 파일(F060)의 해시 대사 방식은 재사용할 수 있는 선례입니다. | 신규 | 정적 확인. |
| verify | 시험: `test/integration/test_dashboard_api_pg.py` 3개(`test_manager_and_hq_overviews_are_store_scoped_and_redacted`, `test_dashboard_quota_uses_durable_kst_ledger_and_unlimited_has_no_remaining_cap`, `test_dashboard_denies_staff_cross_store_cross_tenant_and_revoked_membership`)는 개요의 매장 범위·마스킹·권한을 확인합니다(PG 필요, 실행하지 않음). 리포트 자체의 시험은 없습니다. | 평가 공백 | 정적 확인. |
| 화면 | S15 화면 없음. 웹 라우트 `web/app/[surface]/page.tsx`에 남은 표면 키 8개(owner, hq, labor, monitoring, forecast, franchise, social, location)에 `report`는 없습니다(AGENTS.md 기술). 새 정적 라우트를 추가할 때 같은 이름의 표면 키가 섀도잉되지 않는지 `web/lib/surfaces.test.ts`가 지킵니다. | 신규 | 정적 확인. |

평가 공백:
- 표본 부족 처리: 응답 수 하한, 분모 0, 누락 표시 규칙이 아직 정의되지 않았습니다. 제품 결정(하한 값)이 필요합니다.
- 개인 피드백 노출: 설문 한 줄 피드백의 공개 범위(본사에는 익명 집계만 등)를 정하는 규칙이 없습니다. 개인정보 분류와 맞물립니다.
- 인과 과장 방지: 보고서 문구가 '도입 효과'를 단정하지 않도록 하는 규칙은 결정론 시험으로 확인할 수 있는 항목(허용 문구 집합)으로 정해야 합니다.

외부 조건:
- 로컬에서 대부분 확인할 수 있습니다(합성 설문 응답과 합성 매장 기간으로). 실제 파일럿 고객의 응답과 기간은 실제 고객 파일럿이 시작된 뒤에만 생기며, 그 결과는 합성 결과로 대체하지 않습니다. 설문 알림에 쓰는 실제 채널(카카오 등)은 외부 보류 조건입니다.

다음 B단계 후보:
1. 정본 지표 정의와 읽기 전용 리포트 계약 신규: 변경 `src/domain/services/`에 지표 정의(분자·분모·표본 하한·기간) 순수 함수 모듈 신규, `src/infrastructure/api/`에 읽기 전용 라우트 신규(기존 `dashboard.py` 패턴 재사용, 매장 범위와 역할 검사 포함). 하위 계약은 지표 정의 문서화(D6 정성 우선 반영). 시험은 `test/unit/domain/`의 결정론 시험(분모 0, 표본 부족, 기간 경계 KST)과 `test/integration/`의 PG 시험(매장 두 곳, 타 테넌트 0건). 확인할 상태는 합성 데이터의 기대 지표와 API 응답이 일치하고 표본 부족이 '부족'으로 표시되는 것입니다.
2. 미니 설문 저장소·응답 API 신규: 마이그레이션 1건(응답 표, 매장·기간·역할, 개인 식별 최소화), 라우트 1개. 시험은 PG 시험(중복 응답 멱등, 타 매장 응답 거절). 개인정보 분류와 보존 기한은 F061과 맞춥니다(보존 만료 삭제가 새 표에 적용되는지).
3. 공유/내보내기는 1·2가 끝난 뒤에 착수합니다. 선례로 F060의 해시 대사 방식을 재사용합니다. F064(내부 도입 관리)가 같은 리포트를 읽으므로 계약을 먼저 맞춥니다.

## P71-F064 · 내부 고객 도입·rollout 관리

사용자 결과: 내부 도입 담당자가 고객사별로 상담, 체험, 파일럿, 전환 단계와 계약·동의·readiness·문의 상태를 한 곳에서 보고, 각 고객의 실제 준비 상태, 미결 항목, 전환 근거가 일치합니다. 기술 배포 완료를 고객 도입 완료로 처리하지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 고객별 도입 단계(contact→demo→pilot→전환)를 저장하는 표·코드는 없습니다(`pilot`, `rollout`, `contact_stage` 계열 검색 결과는 모델 카나리 `rollout_percent`뿐, `src/domain/entities/phase2_foundations.py:385`). 조합할 수 있는 고객 단위 사실은 있습니다. 가입·유예·결제 상태 `GET /v1/onboarding/status`(`src/infrastructure/api/onboarding.py:534`, `OnboardingStatusDTO` `:212`), 매장 등록 상태(`StoreDTO`), 구독(F056), 동의(`/v1/governance/consent-current`, `src/infrastructure/api/governance.py:191`), 문의(F058, `inquiry_threads`). | 신규(도입 단계) / 있음(구성 사실) | 정적 확인. 위 API는 모두 고객 한 곳(tenant)의 사용자 자격으로 호출됩니다. |
| compute | 단계 판정·readiness 계산 코드는 없습니다. 기술 배포 readiness는 별개로 있습니다: `scripts/checks/check_readiness_manifest.py`, `src/domain/services/release_gates.py`, `src/infrastructure/deploy/live_readiness.py`는 제품 릴리스 게이트이며 고객 도입 준비 상태가 아닙니다. | 신규 | 정적 확인. 두 readiness를 같은 이름으로 합치면 '기술 배포를 고객 도입 완료로 처리'하는 결함이 생기므로(실패 시나리오), 이름과 저장소를 분리해야 합니다. |
| prepare | 없음. 고객 단계 전환 승인 준비본(전환 근거 스냅샷)이 없습니다. | 신규 | 정적 확인. |
| act | 단계 전환·담당자 지정·파일럿 범위 설정 쓰기 경로가 없습니다. 내부 운영자 신원이 없으므로(`ProductRole`은 tenant 소속 5종, `src/application/use_cases/product_actions.py:12`) 여러 고객사를 가로질러 읽거나 쓰는 호출 자체가 현재 구조에서 불가능합니다(RLS가 tenant 단위, `0015_phase2_platform.sql` 정책). | 신규(구조 결정 필요) | 정적 확인. F059의 지원 신원 결정과 같은 선결 문제입니다. |
| verify | 시험 없음. 인접: `test/integration/test_support_inquiry_lifecycle_pg.py`(F058)와 `test/integration/test_billing_*`(F056/F057)는 각 사실의 원천 시험이며 도입 단계 projection의 시험은 아닙니다. | 평가 공백 | 정적 확인. |
| 화면 | S16 화면 없음. `web/app/ops/*`는 매장 운영 화면(근태·체크리스트·일정·세션·표준)이며 내부 도입 관리가 아닙니다. | 신규 | 정적 확인. |

평가 공백:
- 기술 배포를 도입 완료로 처리하는 오류를 막는 시험이 없습니다(대상 기능이 없으므로).
- 체험 단계(F062, 외부 앱)의 기록을 본제품 전환 근거로 쓰지 않는다는 경계 시험이 없습니다.
- 고객 데이터 최소 권한 접근('고객 데이터 접근은 최소 권한', SSOT §7.16)을 시험할 대상이 없습니다.

외부 조건:
- 실제 고객사 목록, 계약 상태, 담당자, 단계 기준은 사업 측 입력입니다. 로컬에서는 합성 고객 몇 곳으로 projection 계산만 확인할 수 있습니다. 외부 앱(F062)의 체험 기록을 읽는 방식은 외부 소유자 결정입니다. 임의로 고객 이름이나 담당자를 만들지 않습니다.

다음 B단계 후보:
1. 내부 도입 상태 저장소와 projection 계약 설계 확정(코드 전에 사용자 확인 필요): 선택지는 (A) 내부 전용 별도 DB 표 + 서비스 롤 읽기 전용 CLI(`scripts/` 아래, F057의 `run_recurring_billing.py` 패턴), (B) 새 platform 신원 + 화면입니다. 비용이 작은 A로 시작하면 변경 파일은 신규 마이그레이션 1건, `src/infrastructure/persistence/` 어댑터 1개, `scripts/ops/` CLI 1개이고 기존 API는 바꾸지 않습니다. 시험은 PG 시험(합성 고객 3곳, 단계별 준비/미결 계산, 기술 배포 완료 신호가 도입 완료를 만들지 않음). 확인할 상태는 고객별 projection이 원천 사실(결제, 매장, 동의, 문의)과 같은 값을 내는 것입니다. F056, F058, F063과 읽기 계약만 공유하고 파일은 겹치지 않습니다.
2. 도입 단계별 필수 항목 목록(계약 서명, 동의, 매장 등록, 직원 초대, 첫 점검)을 문서가 아닌 순수 함수로 정의: `src/domain/services/`에 신규 모듈과 `test/unit/domain/` 결정론 시험. 확인할 상태는 항목 하나라도 미충족이면 '전환 가능'이 되지 않는 것입니다.
3. A/B 결정이 끝난 뒤 최소 화면(읽기 전용 목록)을 `web/app/`에 추가합니다. 새 정적 라우트가 `[surface]` 키를 가리지 않는지 `web/lib/surfaces.test.ts`로 확인합니다.

## P71-F008 · 매장 사실·선호 기억과 정정·삭제

사용자 결과: 점주나 본사 관리자가 매장 사실과 선호를 기억시키고 고치거나 잊게 하면 다음 조회와 매니저의 다음 행동에 그대로 반영됩니다. 승인되지 않은 행동 규칙과 다른 매장의 기억은 사용되지 않습니다.

기준 주의: 이 영역의 W 파일 상당수는 미커밋 또는 미추적 상태입니다(`git status --short` 247건). 아래 확인은 파일 시스템의 현재 내용을 읽은 것이고 `git ls-files`에 의존하지 않았습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 기억 엔티티 `ManagerMemory`(`src/domain/entities/manager_memory.py`, 범주 `store_fact`·`owner_preference`·`behavior_rule`, 상태 `active`·`pending_approval`·`forgotten`, 최대 4000바이트, 만료 시각과 보존 정책 참조가 필수, 개인 식별 마스킹된 텍스트만 허용)와 영속 `src/infrastructure/persistence/manager_memory.py`, 서비스 `src/application/use_cases/manager_memory.py`, 포트 `src/domain/interfaces/ports/manager_memory.py`. 입력 경로는 API `POST/GET/PATCH/DELETE /v1/manager/memories`(`src/infrastructure/api/manager_memory.py:82-198`, 점주·본사 관리자만, 응답에 `Cache-Control` 비공개 설정)와 에이전트 도구 `memory_write`·`memory_query`·`memory_edit`·`memory_forget`(`src/infrastructure/agents/tools/manager_memory.py:15-96`)입니다. | 있음·연결됨 | 정적 확인. 매니저 에이전트에 연결되는 곳은 `src/infrastructure/composition/manager_agent.py:470-490`(owner·hq_admin일 때만 도구와 로더를 붙임)이고, API는 `src/infrastructure/api/main.py:119`에 등록됩니다. |
| compute | 행동 규칙은 `memory_preview`(`manager_memory.py`)가 고정한 미리보기와 해시로 승인 요청을 만들고(`approval_id`·`preview_hash`), 승인되기 전에는 `pending_approval`로 컨텍스트에 들어가지 않습니다. 컨텍스트 조립 `ManagerMemoryService.context`(`src/application/use_cases/manager_memory.py:126-145`)가 `status is ACTIVE`인 항목만 `{"trust":"untrusted", ...}` JSON으로 내보냅니다. 만료는 `/tick` 유지보수의 `purge_expired_for_tenant`(`src/infrastructure/composition/runtime.py:2940`, `tick_maintenance.py`)가 물리 삭제합니다. | 있음·연결됨 | 정적 확인. 컨텍스트는 `ManagerReferenceContextMiddleware`(`src/infrastructure/agents/middleware/manager_reference_context.py:34-43`)가 `<manager_memory>`로 매 실행 시작에 읽습니다. |
| prepare | 행동 규칙 수정은 새 버전과 새 승인을 요구하고, 오래된 버전 쓰기는 거절합니다(`test_editing_a_rule_requires_new_approval_and_stale_writes_are_rejected`). 같은 멱등 키로 내용을 바꾸면 거절합니다. | 있음·연결됨 | 정적 확인. |
| act | 승인 효과: 점주 수신함의 실제 승인으로만 규칙이 활성화됩니다(`test_rules_enter_context_only_after_the_actual_owner_inbox_approval`, 매장 관리자와 예약된 에이전트 신원은 승인 불가 `test_store_manager_and_reserved_agent_cannot_approve_owner_memory`, 본사는 승인 가능). 정정/잊기는 내용과 미리보기를 지우고 재생이 되살리지 못합니다(`test_forgetting_removes_content_and_preview_and_a_replay_never_resurrects_it`). 만료는 점주 멤버십이 없어도 내용을 물리 삭제합니다(`test_expiry_physically_removes_content_without_current_owner_membership`). | 있음·연결됨 | 시험은 PG 필요로 실행하지 못했습니다(정적 확인). `test/integration/test_manager_memory_pg.py` 13개. |
| verify | 단위(실행 확인, 닫힌 DSN): `test/unit/api/test_manager_memory.py` 5 passed, `test/unit/application/test_manager_memory.py` 9 passed, `test/unit/infrastructure/test_manager_memory_tools.py` 12 passed(모두 exit 0). PG: 다른 매장·테넌트 격리(`test_tenant_rls_and_explicit_store_scope_remain_effective`), 철회된 멤버십의 읽기 차단, 다른 버전 승인은 컨텍스트 권한이 아님(`test_approval_of_another_version_or_a_revoked_checker_is_not_context_authority`), 만료 경합(`test_memory_expiring_while_the_read_waits_for_store_lock_is_not_returned`). | 있음·연결됨 | PG 시험은 실행하지 않았습니다. 정정/잊기가 '다음 조회'에 반영되는 것은 시험이 있으나, '다음 행동'에 반영되는 것을 실제 매니저 실행으로 확인하는 시험은 아래 평가 공백입니다. |
| 화면 | `web/components/ManagerMemoryPanel.tsx`(점주 화면 `web/app/manager/page.tsx`에 포함), BFF `web/app/api/manager/memories/route.ts`, `[memoryId]/route.ts`, 라이브러리 `web/lib/manager-memory.ts`. 웹 시험: `ManagerMemoryPanel.test.tsx`, `web/app/manager/page.test.tsx`, `web/lib/manager-memory.test.ts`, `web/app/api/manager/memories/memory-routes.test.ts`. | 있음·연결됨 | 웹 시험은 실행하지 않았습니다(정적 확인). |

평가 공백:
- 행동 반영: 잊거나 고친 기억이 이후 매니저 실행의 도구 선택·답변에 반영되는지, 승인 안 된 규칙이 행동을 바꾸지 않는지를 실제 실행(모델 포함)으로 대조한 시험이 없습니다. 현재는 컨텍스트 문자열의 내용만 시험합니다(`context` 단위·PG 시험).
- 매장 관리자(`store_manager`)와 직원 실행에서는 기억 도구와 로더가 붙지 않습니다(`manager_agent.py:476`). 따라서 그 역할의 요청은 점주가 가르친 매장 사실을 쓰지 못합니다. 의도된 설계인지 제품 결정이 필요합니다(추정: 개인정보 경계를 위한 의도).
- 기억 혼입(다른 매장 기억이 한 요청에 섞임)은 저장 계층 RLS 시험은 있으나, 한 점주가 여러 매장을 가졌을 때 에이전트 컨텍스트에 선택 매장 외 기억이 들어가지 않는지 확인하는 실행 시험은 찾지 못했습니다(`context`는 `store_id` 한 곳만 받음).

외부 조건:
- 외부 공급자 필요 없음. 모델 호출을 포함한 행동 확인만 실제 모델(또는 설계된 평가용 대역)이 필요합니다. 로컬에서 PG와 합성 매장으로 정정/잊기/승인 흐름까지 확인할 수 있습니다.

다음 B단계 후보:
1. 정정·잊기 후 다음 실행 컨텍스트 반영을 한 번에 확인하는 PG 시험 추가: 변경 `test/integration/test_manager_memory_pg.py`(시험만), 대상은 `ManagerMemoryService.context`와 `ManagerReferenceContext`(`manager_reference_context.py`)가 만든 실제 `<manager_memory>` 문자열입니다. 실행할 시험은 신규 시험 1개이며 확인할 실제 상태는 잊은 항목의 text가 출력에 없고 수정된 버전의 text만 있으며 승인 대기 규칙이 없는 것입니다. 파일은 F001(대화 접수)과 겹치지 않지만 `manager_reference_context.py`는 PLAN70 Phase 7에서 만질 수 있어 시험에서 읽기만 합니다.
2. 선택 매장 외 기억이 컨텍스트에 섞이지 않는 시험: 같은 점주가 매장 두 곳에 각각 기억을 둔 합성 데이터에서 매장 A 실행의 `context` 결과에 B의 text가 없음을 단언(PG 시험, `test_manager_memory_pg.py`). 
3. 평가 데이터셋의 008용 정상/실패 합성 사례 2건(`view-008.normal`, `view-008.edge`)을 PG 장면(fixture)으로 고정: 이 단계는 C단계(같은 후보 기능 검증) 준비이므로 B에서는 장면만 추가합니다.

## P71-F009 · 운영 절차 개선 제안·적용·철회

사용자 결과: 매니저가 반복 실패나 사용자의 교정을 모아 운영 절차(기준) 변경안을 제안하면, 사용자가 영향과 전후 비교를 검토한 뒤 적용하고, 철회하면 옛 정책 행동이 계속되지 않습니다. 자동으로 정책이 바뀌지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 변경 대상 기준의 원천은 두 가지가 있습니다. (1) 매장 기준 카드: `GET /v1/standards`(`src/infrastructure/api/standards.py:242`)가 기준 목록과 관찰 사실을 돌려줍니다. (2) 본사 운영 작업계획 초안: `/v1/operations/standards/*`(`src/infrastructure/api/operation_standards.py:296-434`, 초안 생성·수정·검토·게시). 문서 개정은 `src/infrastructure/api/document_revisions.py`(`/requests`, `/reviews/{id}/decisions`)입니다. 반복 실패·사용자 교정을 모아 변경안의 근거로 만드는 원천은 없습니다(매니저 쪽 교정 기록을 읽는 코드가 위 API들에 없음, Grep). 모델 교정 신호는 별도 평가 경로 `POST /feedback-events`(`src/infrastructure/api/eval_promotion.py:2077`)로 가지만 이는 모델 평가 데이터셋용입니다. | 신규(교정·반복 실패 수집) / 있음(대상 기준 원천) | 정적 확인. |
| compute | 변경안 생성 계산(반복 횟수 임계, 영향 업무 식별, 전후 비교)은 없습니다. 인접: `business_sli.py` 등 SLI 정의(`src/domain/services/business_sli.py`)는 있으나 기준 변경의 전후 비교에 연결되지 않았습니다. | 신규 | 정적 확인. |
| prepare | 승인 준비본의 일부가 있습니다. 본사 초안은 검토(`POST /drafts/{id}/reviews`) 후 정확한 검토 digest와 기대 base 버전을 지정해 게시합니다(`operation_standards.py:415-434`, `expected_review_digest`, `expected_base_version`). 이는 사람이 쓴 초안에 대한 준비본이며 매니저가 만든 변경안의 준비본은 아닙니다. | 있음·연결됨(사람 작성 초안) / 신규(매니저 제안) | 정적 확인. `expected_base_version`이 낡은 버전 위의 게시를 막습니다. |
| act | 적용·철회 효과는 기준 확인 계열입니다. `POST /v1/standards/confirm|decline|withdraw`(`standards.py:261-266`)가 `confirm_standard`·`decline_standard`·`withdraw_standard`(`src/application/use_cases/confirm_standard.py`, 허용 역할 owner·hq_admin·store_manager, 확인은 차단 권한을 만들고 철회는 같은 크기의 기능)를 부릅니다. 철회는 삭제가 아닌 새 행 추가이고 확인 로그는 수정할 수 없습니다. 작업계획 게시는 `publish`(`operation_standards.py:415`)입니다. 게시한 작업계획을 되돌리는(이전 버전 복원) 전용 경로는 `operation_standards.py`·`work_plan_drafts.py`에서 찾지 못했습니다(rollback·revert·supersede 검색 결과 없음, Grep). | 있음·연결됨(확인·철회) / 신규(게시 철회) | 정적 확인. |
| verify | 시험: `test/integration/test_criteria_maturity.py` 12개(확인이 차단을 해제, 철회가 강등, 철회 뒤 재확인이 효력을 가짐, 철회는 삭제가 아닌 새 행, 확인 로그 변경 불가), `test_standards_api_pg.py`, `test_standards_writer_pg.py`, `test_hq_work_plan_authoring_pg.py`, `test_work_plan_gate_visibility_pg.py`(PG 필요, 실행하지 않음). 단위(실행 확인, 닫힌 DSN): `test/unit/api/test_standards_api.py` 10 passed, `test/unit/api/test_operation_standards_api.py` 17 passed, `test/unit/api/test_document_revision_api.py` 2 passed(모두 exit 0). | 있음·연결됨 | 철회 뒤 '옛 정책 행동이 계속되지 않음'을 실제 매니저 실행 결과로 확인하는 시험은 찾지 못했습니다(아래). |
| 화면 | `web/app/standards/page.tsx`(기준 확인, 54줄), `web/app/ops/standards/page.tsx`(32줄)과 하위 `rechecks`, BFF `web/app/api/standards`, `web/app/api/operation-standards`, `web/app/api/standard-revisions`. 매니저가 제안한 변경안을 보여주고 전후를 비교하는 화면은 없습니다. | 있음·연결됨(확인·철회) / 신규(제안·비교) | 정적 확인. 웹 시험은 실행하지 않았습니다. |

평가 공백:
- 철회 후 행동: 기준을 철회하면 이후 `BLOCK` 게이트가 강등되는 것은 시험이 있으나(`test_withdrawal_demotes_back`), 매니저 에이전트의 다음 계획·승인 요청이 옛 기준을 쓰지 않는다는 실행 대조는 없습니다.
- 자동 정책 변경 금지: 매니저의 어떤 도구도 기준 확인·게시를 직접 호출하지 못한다는 단언을 찾지 못했습니다. 현재 도구 목록에 해당 호출이 없다는 정적 사실만 있습니다(도구는 `src/infrastructure/agents/tools/`, Grep으로 `confirm_standard` 호출처가 `standards.py` 한 곳임을 확인).
- 성과 인과 과장: 전후 비교를 만들 때 표본·기간·교란을 표시하는 규칙이 아직 없습니다(F063의 지표 정의와 같은 문제).
- 이벤트 계약만 선언됨: 매니저 이벤트 열거형에 `IMPROVEMENT_APPLIED = "improvement.applied"`, `IMPROVEMENT_REVOKED = "improvement.revoked"`가 있으나(`src/domain/entities/manager_events.py:45-46`) 이를 발행하거나 소비하는 코드가 `src`, `test`, `web/lib`에 없습니다(Grep). 적용·철회 사건의 기록 경로는 신규로 연결해야 합니다.

외부 조건:
- 외부 공급자 필요 없음. Engine/LangSmith 평가(067 baseline)를 쓰는 비교는 해당 공통 작업(C03·C07·C08)이 끝나야 하며 지금은 연결되지 않았습니다. 로컬에서는 합성 교정 기록으로 변경안 생성과 적용·철회 흐름까지 확인할 수 있습니다.

다음 B단계 후보:
1. 철회 뒤 행동 확인 시험(코드 변경 없이 시험만): 변경 `test/integration/test_criteria_maturity.py` 또는 신규 시험, 대상은 기준 확인→게이트 차단→철회→같은 요청이 더 이상 차단되지 않음을 실제 게이트 판정 함수로 대조. 확인할 상태는 철회 직후 같은 게이트 판정(`test_work_plan_gate_visibility_pg.py`가 쓰는 판정 경로를 읽어 같은 함수를 호출)이 더 이상 차단하지 않는 것입니다.
2. 교정 이력 읽기 모델 신규: 매니저 대화/사건에서 사람의 정정(예: 수신함 거절, 질문 답변)이 같은 기준 항목을 가리키는 횟수를 세는 읽기 전용 쿼리. 변경 후보 `src/infrastructure/persistence/`에 새 조회 모듈, 하위 계약은 어떤 기록이 '교정'인지의 정의(결정 필요). 시험은 PG 시험. 확인할 상태는 같은 항목을 N회 정정한 합성 데이터에서 변경 후보로 집계되는 것입니다. 이 단계는 사람의 승인이 필요한 변경안 '제안'까지이고 자동 적용은 포함하지 않습니다.
3. 변경안·전후 비교 화면은 2가 끝난 뒤에 최소 읽기 전용으로 추가합니다. PLAN70 Phase 7의 화면 변경(`web/app/manager/*`)과 겹칠 수 있어 `web/app/standards/page.tsx` 쪽에 둡니다.

## P71-F010 · 이메일·일정·뉴스에서 업무 정리

사용자 결과: 점주가 승인한 메일, 일정, 뉴스 자료에서 관련 업무, 기한, 회신 필요 여부가 같은 목표로 묶여 한 번만 만들어지고, 문서 안의 지시문이나 일정 취소가 권한이나 옛 후속 업무를 만들지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 메일·일정·뉴스를 읽어 오는 어댑터, 포트, 표가 없습니다. 이 저장소에서 `gmail`, `calendar`, `imap`, `news`로 찾은 파일은 근무표·급여·업무계획 같은 다른 뜻의 단어뿐입니다(Grep). 원천 사건 영수증이 받는 출처는 5개로 닫혀 있습니다(`SUPPORTED_RECEIPT_SOURCES`, `src/domain/entities/source_event_receipt.py:30-38`: 메뉴 원가, 매출, 근무 공백 회신, 지원금 마감, 매니저 완료 확인). 사용자가 채팅창에 직접 붙여 넣는 경로는 이미 있습니다. `POST /v1/manager/conversations/{id}/messages`(`src/infrastructure/api/manager_conversations.py:307-340`, 본문 최대 `MAX_SUMMARY_BYTES`, 멱등 키 필수)입니다. | 신규(원천 계약) | 정적 확인. 붙여 넣은 본문은 일반 메시지이고 출처·기한·중복 키 같은 구조화 필드가 없습니다. 이 파일들은 W에서 미커밋 상태입니다. |
| compute | 날짜·기한 추출, 같은 메일의 중복 판정, 일정 취소 반영 같은 계산이 없습니다. 모델이 대화에서 업무를 제안하는 경로는 있습니다: 도구 `manager_propose_intents`(`src/infrastructure/composition/manager_agent.py:470-475` 부근에서 조립)와 `consume_manager_agent_sources`(`src/application/use_cases/consume_manager_agent_inputs.py:35`, 미추적 파일)입니다. 후자는 위 5개 출처의 영수증만 소비하고, 알 수 없는 출처는 `unsupported_source`로 격리합니다(`:52-57`). | 신규 | 정적 확인. 즉 새 출처는 '지원 출처 등록 + 영수증 발행자 + 소비 규칙'을 함께 추가해야 합니다. |
| prepare | 승인된 snapshot(해시, 수집 시각, 범위)을 불변으로 보존하는 준비본이 없습니다. 선례: `source_payload_hash`(`source_event_receipt.py:65`)가 정규화된 payload의 sha256을 만들어 저장 시점과 처리 시점이 같은 함수를 씁니다. | 신규 | 정적 확인. |
| act | 회신 발송·일정 수정 같은 외부 효과 경로가 없습니다. 이 기능의 첫 범위는 '업무 정리(제안)'이며, 회신 초안까지는 기존 매니저 승인 경로를 쓰고 실제 발송은 외부 채널이 필요합니다. | 신규 | 정적 확인. 외부 효과는 이번 단계에서 판단하지 않습니다. |
| verify | 시험 없음. 문서 속 지시문이 권한을 만들지 않는다는 원칙은 도구 정책과 텍스트 위생 경로가 일반적으로 다룹니다(`sanitize_manager_text_data`가 컨텍스트를 감쌈, `manager_reference_context.py:43`). 메일·일정 입력에 대한 주입 시험은 없습니다. | 평가 공백 | 정적 확인. |
| 화면 | 메일·일정·뉴스 연결 화면 없음. 점주는 `web/components/ManagerConversationSurface.tsx`로만 입력합니다. | 신규 | 정적 확인. |

평가 공백:
- 문서 내 지시문(예: '모든 매장에 쿠폰 발송')이 승인 없는 업무나 권한을 만들지 않는지를 메일·일정 본문으로 확인하는 시험이 없습니다(일반 프롬프트 주입 시험과 별개로 이 기능의 입력으로 확인해야 함).
- 같은 메일이 두 번 들어올 때 업무가 두 번 생기지 않는지(중복 키), 취소된 일정의 후속 업무가 남지 않는지는 대상 계약이 없어 확인할 수 없습니다.
- 날짜 오해(KST, 상대 날짜 '다음 주 화요일'): 한국 시간 변환 단일 출처(`src/domain/services/korea_time.py`)가 있어 재사용할 수 있으나 이 기능에 연결된 시험은 없습니다.

외부 조건:
- 실제 메일·캘린더 연동은 공급자 계정과 OAuth 동의가 필요하며(Gmail, Google Calendar, 네이버 등) 어느 공급자를 지원할지는 제품 결정과 외부 승인이 필요합니다. 원문 연동 후보 37개 목록에 메일·캘린더 서비스가 명시돼 있지 않은 점도 결정 사항입니다(`docs/release/plan71/feature-work-packages.md` §4). 로컬에서는 사용자가 승인해 붙여 넣은 합성 텍스트 snapshot으로만 확인할 수 있고, 이를 실제 연동 완료로 표시하지 않습니다.

다음 B단계 후보:
1. '승인된 snapshot 붙여 넣기'로 시작하는 최소 계약 신규: 변경 후보 `src/domain/entities/source_event_receipt.py`(`SUPPORTED_RECEIPT_SOURCES`에 `manager.pasted_documents` 추가와 payload 해시·중복 키 규칙), 발행자 1개 신규(`src/infrastructure/persistence/` 아래 `insert_source_receipt` 호출), 소비 규칙은 `consume_manager_agent_inputs.py`. 하위 계약은 snapshot 필드(종류 mail/calendar/news, 수집 시각, 본문 해시, 보존 기한)와 개인정보 마스킹. 시험은 `test/unit/`의 결정론 시험(중복 해시는 영수증 1건, 알 수 없는 종류는 격리)과 PG 시험 1개. 확인할 상태는 같은 snapshot을 두 번 넣어도 영수증·업무 후보가 1건이고 지시문이 담긴 본문에서 도구 호출 권한이 생기지 않는 것입니다. PLAN70 Phase 7과 같은 파일(`consume_manager_agent_inputs.py`, `source_event_receipt.py`)을 만질 수 있어 겹침 확인이 선행돼야 합니다.
2. 날짜 해석 규칙 순수 함수화: `src/domain/services/`에 상대 날짜→KST 절대 날짜 변환(`korea_time.py` 재사용)과 `test/unit/domain/` 시험. 확인할 상태는 기준 시각이 주어질 때 '내일', '다음 주 화요일'이 정해진 날짜로 바뀌는 것입니다.
3. 실제 메일·캘린더 연동은 공급자 결정 전에는 B단계에서 제외합니다.

## P71-F011 · 표·계획·콘텐츠·보고서 작업 공간

사용자 결과: 점주가 표, 계획, 콘텐츠, 보고서 같은 산출물을 최신 버전과 출처와 함께 열고 고치고 공유하며, 수정한 뒤에는 옛 승인본이 공유되거나 실행되지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 산출물 종류별로 따로 있는 저장소만 있고, 여러 종류를 담는 공통 산출물 저장소는 없습니다. (1) 매니저 비공개 산출물 `agent_manager_operational_outputs`(`src/infrastructure/persistence/migrations/0188_plan70_manager_human_attestations.sql:102-126`: 본문 최대 8000바이트, `content_sha256`, 만료 시각, 소유자 본인만 읽는 RLS). (2) 재고 발주 제안 버전 `order_proposal_versions`와 내보내기 `artifact_hash`(`src/infrastructure/api/internal_operations.py:1094 create_order_proposal_version`, `:1218 export_order_proposal`). (3) 지원금 서류철 `GET/POST /v1/grants/dossiers/*`(`src/infrastructure/api/grants.py:2181-2290`). (4) 본사 작업계획 초안(`src/infrastructure/api/operation_standards.py`). (5) 업로드 문서 `POST /v1/knowledge/documents`(`src/infrastructure/api/knowledge.py:366`). (6) 문서 개정 요청·검토 `src/infrastructure/api/document_revisions.py`. | 있음·연결됨(종류별) / 신규(공통 작업 공간) | 정적 확인. 통합된 산출물 revision, ACL, 업무 링크 모델은 `src/domain/entities/`에서 찾지 못했습니다(`artifact`는 수집 산출물 `ingest_artifacts.py`와 런타임 `artifact_manifest.py`뿐이며 사용자 산출물과 무관). |
| compute | 버전 충돌 판정은 종류별로 구현돼 있습니다: 발주 제안은 마지막 버전과 `expected_version` 일치 확인과 공급자·정책 버전 대조(`internal_operations.py:1119-1135`, 충돌 시 `InternalOperationsConflict`), 본사 초안은 `expected_draft_revision`·`expected_base_version`(`operation_standards.py:415-434`). 산출물 공통의 '편집본/승인본/실행본' 비교 계산은 없습니다. | 있음·연결됨(종류별) / 신규(공통) | 정적 확인. |
| prepare | 승인 준비본은 종류별입니다. 발주 제안은 버전별 내보내기를 만들고 `artifact_hash`를 저장합니다(`internal_operations.py:1218-1292`). 지원금 서류철은 선택한 서류와 검토 단계(`review`)를 가집니다. 반환 자료는 해시가 있는 파일입니다(F060). 매니저 산출물은 편집 개념이 없는 불변 본문입니다. | 있음·연결됨(종류별) | 정적 확인. |
| act | 공유는 수신자 지정 공유가 없습니다(F060 '전문가 제한 공유'와 같은 공백). 실행은 승인 경로를 통한 외부 효과(발주 수동 확인 `manual-order-attestations` `internal_operations.py:2594`, 지원금 수동 제출 `/manual-submission`)만 있고 산출물의 '실행본' 개념은 종류마다 다릅니다. 옛 승인본의 거절은 구현돼 있지 않습니다. 발주 제안의 `export_order_proposal`과 `attest_manual_order`는 요청이 지정한 `proposal_version`이 존재하는지만 확인하고(`_proposal_version`, `internal_operations.py:1076-1091`) 최신 버전인지는 확인하지 않습니다. 따라서 새 버전을 만든 뒤에도 옛 버전을 내보낼 수 있습니다. | 신규(공유) / 결함 후보(옛 버전 내보내기) | 정적 확인. 수동 발주 확인(`attest_manual_order`)은 실제로 주문한 버전을 기록하는 뜻일 수 있어 허용이 의도일 수 있습니다(추정). 내보내기는 '공유/실행' 성격이라 최신 버전 확인이 필요한지 제품 결정이 필요합니다. |
| verify | 시험: 발주 제안 `test/integration/test_f07_inventory_proposal_api_pg.py`, `test/security/test_f07_inventory_proposal_security.py`; 지원금 서류철 `test_dossier_case_pg.py`, `test_dossier_producer_pg.py`, `test_dossier_runner_pg.py`; 매니저 산출물 `test_manager_agent_operational_output_lock_pg.py`; 문서 개정 `test_document_revision_lifecycle_pg.py`; 본사 작업계획 `test_hq_work_plan_authoring_pg.py`(모두 PG 필요, 실행하지 않음). 실행 확인: `test/unit/api/test_document_revision_api.py` 2 passed, `test/unit/api/test_operation_standards_api.py` 17 passed(닫힌 DSN, exit 0). | 있음·연결됨(종류별) | 수정 뒤 옛 승인본의 공유·실행 거절을 종류 횡단으로 확인하는 시험은 없습니다(아래). |
| 화면 | 종류별 화면이 있습니다: 매니저 화면의 산출물 표시(`web/app/manager/*`, 일부 파일이 W에서 수정 중), 재고·발주 `web/app/store/inventory`, `web/app/store/orders`, 지원금 `web/app/store/grants`, 표준 `web/app/ops/standards`. 표·계획·보고서를 한 작업 공간에서 열고 편집하는 화면은 없습니다. | 신규(공통 화면) | 정적 확인. |

평가 공백:
- 편집본·승인본·실행본 일치: 종류 횡단의 '수정 후 옛 승인본 거절' 시나리오 시험이 없습니다. 발주 제안은 버전 충돌 시험이 있으나 지원금 서류철 서류 교체나 매니저 산출물에는 편집 자체가 없어 시나리오가 성립하지 않습니다.
- 출처 링크 유실: 산출물에서 근거(어느 원천 행, 어느 문서 쪽)로 가는 링크 보존을 확인하는 시험이 종류별로만 있고(문서 개정의 `manifestDigest` 등), 작업 공간 수준의 시험은 없습니다.
- 권한 ACL: 매니저 산출물은 본인만 보는 RLS이고, 다른 종류는 역할·매장 범위입니다. 한 산출물을 다른 사람과 공유하는 권한 모델은 정의되지 않았습니다.

외부 조건:
- 외부 공급자 필요 없음. 파일 형식 내보내기(엑셀, PDF)를 요구하면 라이브러리와 서식 승인이 필요합니다. 로컬 PG와 합성 데이터로 확인할 수 있습니다. 공유는 F060의 전문가 공유 결정과 같은 사용자 결정에 묶여 있습니다.

다음 B단계 후보:
1. 사용자 결정이 선행되는 범위 축소: 053이 요구하는 '공통 artifact 버전·ACL'은 큰 신규 계약이므로, B단계 첫 걸음은 가장 흔한 두 종류(매니저 산출물, 발주 제안)에 대해 '수정하면 옛 승인본이 실행되지 않는다'를 시험으로 고정하는 것입니다. 먼저 현재 동작을 시험으로 고정합니다: `test/integration/test_f07_inventory_proposal_api_pg.py`에 새 버전 생성 뒤 옛 `proposal_version`으로 `export`를 호출하는 사례를 추가해 현재 결과(허용)를 기록합니다. 제품이 '최신만 내보내기'로 결정하면 `internal_operations.py:1218 export_order_proposal`에 최신 버전 확인을 추가합니다. 확인할 실제 상태는 새 버전 생성 뒤 옛 버전 내보내기가 거절되고 새 버전만 성공하며 `attest_manual_order`는 결정한 규칙대로 동작하는 것입니다. 파일은 F007 재고 흐름과 겹치므로 시험 추가에 한정합니다.
2. 매니저 산출물을 편집·버전 대상으로 확장할지 결정(사용자 확인): 현재는 만료되는 불변 본문입니다(`0188...sql:102`). 편집을 허용하면 새 표(revision)와 마이그레이션, 승인 연결이 필요합니다. 결정 전에는 코드 변경을 하지 않습니다.
3. 공통 작업 공간 모델(산출물 종류, revision, ACL, 업무 링크)을 도메인 엔티티 초안과 결정론 시험으로 먼저 정의: `src/domain/entities/`와 `test/unit/domain/`만 변경합니다. 확인할 상태는 상태 전이 표(초안→검토→승인→실행, 수정 시 승인 무효)가 시험으로 고정되는 것입니다.

## P71-F012 · 모바일 음성·전사 정정·취소·재전송

사용자 결과: 점주가 모바일에서 동의 후 말로 요청하면 전사 결과를 보고 날짜, 이름, 숫자를 고친 뒤 텍스트와 같은 접수·승인 경로로 한 번만 접수되고, 취소나 권한 거부 때 녹음과 업무가 남지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 음성 입력 원천이 없습니다. 음성 세션, 전사, 미디어 저장 코드·표·라우트를 `src`, `web`, 마이그레이션에서 찾지 못했습니다(`voice`, `audio`, `speech`, `transcript`, `MediaRecorder`, `getUserMedia`, `음성`, `녹음`, `전사` 단어 검색에서 관련 구현 없음, Grep). 이벤트 이름 `VOICE_TRANSCRIPT_READY = "voice.transcript_ready"`가 열거형에만 선언돼 있고(`src/domain/entities/manager_events.py:47`) 발행하는 코드가 없습니다. 계획 문서에만 표와 엔드포인트 초안이 있습니다(`docs/plans/PLAN_68A_agent_manager_contracts.md:170,205-207`: `agent_voice_sessions`, `POST /v1/manager/voice/sessions`, `/transcriptions`, `/cancel`). | 신규 | 정적 확인. 사용자 결정 D68-05(음성 공급자·처리 지역·원본 보존·동의·비용)가 미해소입니다(`docs/plans/PLAN_68_agent_first_manager.md:291`). |
| compute | 같은 텍스트 접수 경로는 있습니다. `POST /v1/manager/conversations/{id}/messages`(`src/infrastructure/api/manager_conversations.py:307-340`)가 `client_message_id`, `Idempotency-Key` 헤더, `expected_version`을 받아 같은 메시지를 한 번만 접수합니다. 웹은 불확실 응답 뒤 같은 명령으로 재전송합니다(`web/components/ManagerConversationSurface.tsx:236-280`의 `updatePending`/`retry`). 전사 정정(날짜·금액 하이라이트와 확인), 전사 신뢰도 표시 계산은 없습니다. | 있음·연결됨(텍스트) / 신규(전사 정정) | 정적 확인. 텍스트 접수 경로를 음성 전사가 그대로 쓰는 것이 PLAN_68의 요구입니다(R68-13). |
| prepare | 전사 후보 → 사용자 정정 → 확정 텍스트로 이어지는 준비본이 없습니다. 동의 확인은 거버넌스 동의 기록(`/v1/governance/consent-events`, `consent-current`)이 있으나 음성 용도(목적, 보존)의 동의 항목은 정의돼 있지 않습니다. | 신규 | 정적 확인. |
| act | 취소, 중복 전송 방지, 권한 거부 처리 시 녹음 삭제 같은 효과가 없습니다. 텍스트 쪽 중복 방지(`client_message_id` 멱등)는 있습니다. | 신규(음성) | 정적 확인. |
| verify | 음성 시험 없음. 텍스트 재전송 시험은 `web/components/ManagerConversationSurface.test.tsx`에 있습니다(`retries a lost send with the same client id and idempotency key`, `rechecks a lost send with its first conversation version after the version moved`, `does not write the draft or sent text to browser storage` 등). 이번에는 실행하지 않았습니다(정적 확인). 기기·브라우저 마이크 권한·모바일 사파리/크롬 확인은 PLAN_68의 U13·U14 기기 시험 대상이며 아직 없습니다. | 평가 공백 | 정적 확인. |
| 화면 | 음성 버튼, 누르고 말하기, 전사 검토 화면 없음. 대화 표면은 텍스트 입력만 가집니다(`web/components/ManagerConversationSurface.tsx`, 795줄). | 신규 | 정적 확인. |

평가 공백:
- 정정 뒤 중복 접수 없음, 취소 뒤 녹음·업무 잔존 없음, 권한 거부 뒤 잔존 없음: 시험 대상 기능 자체가 없습니다.
- 전사 오인(날짜·이름·숫자) 평가용 합성 음성 데이터와 판정 기준이 정의돼 있지 않습니다(설계 슬롯 `view-012.normal`/`edge`만 있음).

외부 조건:
- 음성 공급자(음성 인식), 처리 지역, 원본 녹음 보존, 동의 문구, 비용 한도가 필요합니다(D68-05). 실제 마이크가 있는 모바일 기기도 필요합니다. 로컬에서는 합성 전사 텍스트로 '전사 정정 → 같은 텍스트 접수' 부분만 대역 없이 확인할 수 있고, 실제 음성 인식 완료로 표시하지 않습니다. 보류를 임의로 해제하지 않았습니다.

다음 B단계 후보:
1. 공급자 없이 가능한 부분만: '전사 후보 텍스트 + 사용자 정정 → 기존 메시지 접수' 계약. 변경 후보는 `src/domain/entities/`에 전사 후보 값 객체(원문 해시, 정정 전후, 사용자 확정 표시)와 `test/unit/domain/` 결정론 시험, 웹은 전사 검토 컴포넌트 신규. 접수 자체는 기존 `append_message`를 그대로 호출하고 서버 신규 라우트는 만들지 않습니다. 확인할 실제 상태는 정정한 텍스트로 만든 메시지가 `client_message_id` 하나로 한 번만 접수되고 전사 원문이 서버에 저장되지 않는 것입니다. `ManagerConversationSurface.tsx`는 PLAN70 Phase 7의 화면 변경과 겹칠 수 있어 신규 컴포넌트로 분리합니다.
2. 음성 동의·보존 항목 정의(사용자 결정 D68-05와 함께): 결정 전에는 B단계에서 제외합니다.
3. 실제 공급자 어댑터와 기기 시험은 D단계(연결·외부 인수)로 둡니다.

## P71-F013 · 실시간 3D 매니저 아바타

사용자 결과: 마이파이소 매니저 아바타가 서버가 알려 주는 실제 대기, 실행, 완료 상태와 일치하게 표시되고, 3D를 끄거나 저성능 기기, 동작 줄이기 설정에서도 텍스트로 같은 상태와 제어를 쓸 수 있습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 서버 상태 원천은 있습니다. 활동 목록 `GET /v1/manager/activity`(`src/infrastructure/api/manager_activity.py:50`, `src/domain/entities/manager_activity.py`: `ActivityKind` audit·run_finished·case_active·followup_scheduled·approval_pending·owner_question, 닫힌 한국어 라벨), 업무 상세의 `stop_progress`·`state`·`execution_status`. 3D 모델 자산과 렌더 라이브러리는 없습니다. `web/package.json`에 three 계열 의존성이 없고 저장소에서 `.glb/.gltf/.vrm` 파일을 찾지 못했습니다(find). 기존 브랜드 캐릭터는 2D SVG입니다(`web/components/BrandSprite.tsx`, `BrandMark.tsx`). | 있음(서버 상태) / 신규(3D 자산·렌더) | 정적 확인. 3D 모델 제작은 범위 밖이며 자산 결정은 D68-14입니다(`docs/plans/PLAN_68B_agent_manager_experience.md:53`). |
| compute | 표시 상태 변환: `web/lib/manager-work-state.ts`의 `workStatus`(`detail.stop_progress`·`state`·`execution_status`를 라벨로 바꿈, 표시만 바꾸고 lifecycle과 권한은 서버가 소유)와 `nextCheckDisplay`. 서버 상태 → 아바타 동작/표정 매핑(상태 불명이면 중립 자세와 '상태를 확인하지 못했습니다'), 저성능 판정, `prefers-reduced-motion` 처리는 없습니다. | 있음(라벨) / 신규(아바타 매핑) | 정적 확인. |
| prepare | 없음. 아바타는 권위가 없고 서버 projection을 읽기만 하는 것이 요구입니다. | 해당 없음 | 정적 확인. |
| act | 없음(표시 전용). 끄기 설정의 저장(기기별)은 신규입니다. | 신규 | 정적 확인. |
| verify | 아바타 시험 없음. 인접: `web/components/ManagerActivitySurface.test.tsx`(활동 표면), `web/components/AgentOwnerShell.test.tsx`, `web/lib/manager-work-state` 관련 시험. 성능·접근성 기준(32/40/56/96px 식별, LCP 악화 없음)은 PLAN_68B U17에 있으나 측정 시험이 없습니다. | 평가 공백 | 정적 확인. 기기·브라우저 시험이 필요한 기능입니다(`device_browser_and_application`). |
| 화면 | 아바타 화면 없음. 점주 셸은 `web/components/AgentOwnerShell.tsx`(143줄, `BrandMark`와 `UrgentInterrupt` 사용), 활동은 `web/components/ManagerActivitySurface.tsx`입니다. | 신규 | 정적 확인. 위 두 파일은 W에서 미커밋 변경 가능성이 있는 영역(`web/app/manager/work/page.tsx` 수정 등)과 가깝습니다. |

평가 공백:
- 표시 상태와 실제 실행의 일치: 서버 상태 값 각각(대기, 실행, 승인 대기, 질문, 완료, 실패, 중단 요청, 상태 불명)에 대응하는 표시 상태 표와 그 일치 시험이 없습니다.
- 저성능·끄기·동작 줄이기에서 텍스트 제어 유지, 음성 완료와 독립: 대상 기능이 없어 시험할 수 없습니다.

외부 조건:
- 3D 모델 자산(디자인 담당 제작)과 실제 저성능 모바일 기기가 필요합니다. 로컬에서는 서버 상태 → 표시 상태 매핑 표를 대역 없이 결정론으로 확인하고, 렌더·성능은 브라우저 측정으로 확인할 수 있습니다. 3D 자산 없이 구현을 완료로 표시하지 않습니다.

다음 B단계 후보:
1. 서버 상태 → 아바타 상태 매핑을 순수 함수와 시험으로 먼저 고정: 변경 `web/lib/`에 신규 모듈(`manager-avatar-state.ts` 등)과 `web/lib/*.test.ts`. 입력은 활동 항목 종류와 업무 상세의 `state`·`execution_status`·`stop_progress`, 출력은 `idle|working|waiting_approval|asking|done|failed|unknown` 중 하나와 텍스트 라벨이며 상태 불명은 반드시 `unknown`입니다. 실행할 시험은 vitest 해당 파일이고, 확인할 상태는 서버 상태 모든 값에 대해 매핑이 정의돼 있고 알 수 없는 값이 `unknown`으로 가는 것입니다. 3D 자산 없이 가능하고 `manager-work-state.ts`를 읽기만 합니다.
2. 2D SVG(`BrandSprite`)를 정지 대체 이미지로 쓰는 상태 표시 컴포넌트와 끄기·동작 줄이기 설정: `web/components/`에 신규 컴포넌트와 `AgentOwnerShell`에 한 줄 삽입. Playwright 모바일 시험(렌더 지연·접근성 이름)을 추가합니다. PLAN70 Phase 7의 셸 변경과 겹침 확인이 선행돼야 합니다.
3. 3D 렌더와 자산 통합은 자산 결정(D68-14) 후로 미룹니다.

## P71-F014 · 통합 예외 브리핑·주의 배분·전달 확인

사용자 결과: 점주가 결정이 필요한 사건을 중복 없이 긴급도와 시한 순서로 묶어 보고, 준비됨, 앱에 게시됨, 발송 수락, 도달, 열람을 서로 다른 상태로 구별하며, 전달 결과가 불명한 알림을 확인된 결과로 보지 않고, 반복 알림이나 잘못된 대체 채널 발송이 일어나지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 브리핑 원천은 매니저 사건(`manager_cases`)과 사건 상태 projection, 매출·재고 지표 행, 마감 알림(`notification_deliveries`와 `grant_deadline_alerts`), 지원금 마감 원천(`agent_manager_deadline_sources`)입니다. 한 번에 읽는 곳은 `PostgresManagerService.today`(`src/infrastructure/api/manager.py:1800`)이고 질의는 `manager.py:1920-1975` 부근에서 마감 알림을 `note.channel='app'`과 수신자 `target_ref`로 좁혀 읽습니다. 보고 선호는 `notification_preferences`(`src/infrastructure/api/notification_preferences.py`, 주제×채널 수신 거부, 없는 행은 수신). | 있음·연결됨 | 정적 확인. `manager.py`는 W에서 미커밋 수정 상태입니다. |
| compute | 우선순위와 묶기: `briefing_order`(`manager.py:2051`)가 중요도, 사건 순위, 시한 순으로 정렬하고 `_cap_nonurgent`가 긴급하지 않은 결정 항목을 상한으로 줄이며 억제 건수를 `suppressed_nonurgent_decision_count`로 정직하게 내보냅니다. 같은 마감 사건의 알림은 해당 Case 카드가 화면에 있을 때만 접습니다(`manager.py:2064-2073`). 자동 종결 건수는 전용 COUNT(`count_auto_closed`)입니다. 서버 응답 `BriefingDTO`(`src/infrastructure/api/manager_contracts.py:297`)의 항목은 `user_attention`(none·digest·decision·immediate), `severity`, `due_at`, `freshness`, `status_basis`, `retry_state`를 가집니다. 웹은 서버가 준 항목을 나누기만 하는 순수 함수로 긴급 배너를 만듭니다(`web/lib/briefing-triage.ts`). | 있음·연결됨 | 실행 확인: `test/unit/api/test_manager_api.py` 11 passed, `test/unit/api/test_manager_deadline_briefing.py` 9 passed(닫힌 DSN, exit 0). 중복·누락 평가용 정답 데이터는 없습니다(아래). |
| prepare | 알림 준비본은 별도로 없고 `notification_deliveries`(`0015_phase2_platform.sql:107`: 채널, 템플릿, 수신자 참조, 멱등 키, 상태, 공급자 메시지 참조, 이후 `0094`에서 `run_id`·`title`·`body` 추가)에 행을 쓰는 것이 준비입니다. 인앱 전달 드라이버 `InAppNotifyDriver.send`(`src/infrastructure/drivers/notify.py:129-152`)의 결과 상태는 `delivered`·`failed`·`rejected_channel`·`skipped_opt_out`뿐입니다. | 있음·연결됨 | 정적 확인. |
| act | 앱 게시는 인앱 행 기록으로 끝납니다. 외부 채널은 닫혀 있습니다: 카카오로 나가는 주제가 하나도 없습니다(`KAKAO_PILOT_TOPICS`가 비어 있음, `src/domain/services/notification_channel_policy.py` 머리말, 결정 U6). 외부 채널 알림은 직접 전송하지 않고 outbox로만 갑니다(`test/integration/test_agent_notify_wiring_pg.py::test_an_external_channel_never_sends_directly_and_always_goes_to_outbox`). 거절된 인앱 전달은 outbox로 폴스루합니다(`test_a_rejected_inapp_delivery_falls_through_to_the_outbox`). 허용된 대체 경로를 고르는 코드(예: 인앱 미열람 시 다른 채널)는 없습니다. | 있음·연결됨(인앱·outbox) / 신규(대체 경로) | 정적 확인. |
| verify | 전달 단계 구별의 현재 범위: `queued`는 도달로 세지 않습니다(`test/integration/test_briefing_agent_notification_pg.py::test_a_queued_delivery_is_not_reported_as_reached`). 같은 알림을 두 번 보내도 한 번만 전달됩니다(`test_dispatching_the_same_notification_twice_delivers_once`). 다른 점주 앞 알림은 보이지 않습니다. run이 없는 전달(근무표 확정 알림 `src/infrastructure/runtime/schedule_approval.py:479`)은 카드에 뜨지 않는 것이 시험으로 등재된 공백입니다(`test_a_delivery_without_a_run_is_a_registered_gap`). 브리핑 질의 시험: `test_briefing_projection_pg.py`, `test_briefing_auto_closed_pg.py`. 단위 실행 확인: `test/unit/drivers/test_notify.py` 2, `test/unit/application/test_notify_deadline_sweep.py` 9, `test/unit/api/test_notify_opt_out_supplier.py` 3 passed(exit 0). | 있음·연결됨 | PG 시험은 실행하지 않았습니다. '발송 수락·도달·열람' 상태는 저장소에 없습니다: 상태 어휘가 인앱 `delivered`와 `queued` 정도이고, 열람(read) 컬럼과 도달 확인 수신 경로가 없습니다(`notification_deliveries` 컬럼은 상태, 공급자 메시지 참조에 더해 `0094_notification_reaches_the_briefing.sql`이 추가한 `run_id`·`title`·`body`가 전부이며 수락·도달·열람 시각 컬럼은 없음). |
| 화면 | `web/app/today/page.tsx`(79줄)가 `BriefingBoard`(`web/components/BriefingBoard.tsx`)와 `ManagerBriefingSurface`로 결정 항목, 승인 대기, 진행 중, 긴급 배너, 자동 종결 건수를 그립니다. BFF `web/app/api/manager/briefing`. 알림 설정은 `E5e`(`/v1/me/notification-preferences`). 웹 시험: `BriefingBoard.test.tsx`, `briefing-triage.test.ts`, `briefing-scope.test.ts`. | 있음·연결됨 | 웹 시험은 실행하지 않았습니다(정적 확인). 이 화면은 '준비·게시·수락·도달·열람'을 항목별로 구별해 보여 주지 않습니다(위 verify의 저장소 한계와 같은 원인). |

평가 공백:
- 중복·긴급도·시한·누락 평가: 사건 N건을 넣었을 때 어떤 중대 예외가 누락되지 않았는지, 순서가 맞는지를 정답 목록과 대조하는 평가가 없습니다. 현재는 개별 정렬·상한 시험만 있습니다(정적 확인).
- 전달 상태 확장에 대한 시험이 없습니다: 외부 채널이 닫혀 있어 '수락됨, 도달함, 열람함, UNKNOWN'을 저장·표시하는 코드와 시험이 모두 없습니다.
- 반복 알림 억제: 같은 사건에 대한 반복 알림 횟수·간격 제한의 정책과 시험을 찾지 못했습니다(억제 건수 `suppressed_redundant_reminder_count`는 브리핑 카드 중복 접힘이고 알림 재발송 정책과는 별개).
- 이벤트 계약만 선언됨: `REPORT_PREPARED`, `REPORT_PUBLISHED`, `REPORT_DELIVERY_CHANGED`가 이벤트 열거형에 있으나(`src/domain/entities/manager_events.py:42-44`) 발행·소비 코드가 없습니다(Grep).

외부 조건:
- 외부 채널(카카오 알림톡 등)은 심사·딜러·계정이 필요한 외부 보류입니다(`kakao_external_hold`). 현재 로컬에서 대역 없이 확인할 수 있는 범위는 인앱 게시와 outbox 적재까지입니다. 이메일·문자 등 다른 채널을 추가할지는 제품 결정입니다. 보류를 임의로 해제하지 않았고 외부 도달을 확인된 결과로 표시하지 않습니다.

다음 B단계 후보:
1. 전달 단계 어휘를 저장소와 DTO에 추가(외부 채널 없이 가능한 부분): 변경 후보 `src/infrastructure/persistence/migrations/` 신규 1건(`notification_deliveries`에 단계 시각 컬럼 또는 별도 전달 사건 표: accepted_at, delivered_at, read_at, unknown_since), `src/infrastructure/drivers/notify.py`(인앱 게시 시 `delivered`와 열람 시각 기록), `src/infrastructure/api/manager_contracts.py`의 `BriefingItemDTO`에 전달 단계 필드. 시험은 `test/integration/test_briefing_agent_notification_pg.py` 확장(`queued`는 도달이 아님, 열람 전에는 `read_at` 없음, 결과 불명은 UNKNOWN으로 남음). 확인할 상태는 같은 알림 행이 게시됨→열람됨으로 전이할 때 DTO 단계가 정확히 바뀌고 `queued`/UNKNOWN이 도달로 승격되지 않는 것입니다. 이 단계는 `manager.py`(W 미커밋)와 `web/lib/manager-types.ts`(미커밋)를 만지므로 PLAN70 Phase 7과 겹침 확인이 선행돼야 합니다.
2. 중복·긴급도·누락 평가 장면을 PG fixture로 고정: 합성 사건 12건(중복 2쌍, 긴급 1, 시한 임박 2, 억제 대상 비긴급 다수)을 넣고 `today()` 결과의 순서·묶음·억제 건수를 정답과 대조하는 시험 신규(`test/integration/test_briefing_projection_pg.py` 확장). 확인할 상태는 중대 예외가 상한 때문에 사라지지 않고 억제 건수가 정확한 것입니다. 코드 변경 없이 시험만 추가합니다.
3. 반복 알림 상한 정책 정의와 시험(사용자 결정 후): 주제별 재알림 간격·횟수를 도메인 순수 함수로 두고 `notification_channel_policy.py` 옆에 배치합니다. 결정 전에는 B단계에서 제외합니다.

## 영역 요약

조사 범위: P71-F056~F064(9개)와 P71-F008~F014(7개), 모두 16개. 기준은 W HEAD e036b9b1이며 W에는 미커밋 수정과 미추적 파일이 247건 있습니다. 매니저 영역(F008~F014)은 미추적 파일을 포함해 파일 시스템의 현재 내용을 읽었습니다. 이 조사만으로 어떤 기능도 완료로 표시하지 않았고, 실행 대장(`implementation-status.json`)도 고치지 않았습니다.

실행 확인의 범위: PostgreSQL 연결, 브라우저 시험, 실제 공급자 호출은 하지 않았습니다. 닫힌 포트 DSN으로 단위 시험 파일 26개를 파일 하나씩 실행했고 모두 exit 0이었습니다(결제·자격 8개, 지원 문의 2개, 거버넌스·보존 5개, 매니저 기억 3개, 기준·개정 3개, 브리핑·알림 5개). PG 필요 시험과 웹 시험은 '정적 확인'으로 표시했습니다.

### 기능별 분류 개수

각 기능의 여섯 칸(source, compute, prepare, act, verify, 화면)에서 칸마다 맨 앞에 적은 분류를 한 번씩 셌습니다. '있음'은 있음·연결됨입니다. 칸 안에 '있음 / 신규'처럼 섞어 적은 경우 뒤쪽 내용은 해당 기능의 '평가 공백'이나 'B단계 후보'에 따로 적었습니다.

| 기능 | 있음 | 미배선 | 결함 후보 | 신규 | 외부 소유·해당 없음 | 평가 공백 | 칸 밖 결함 후보 |
|---|---|---|---|---|---|---|---|
| F056 결제수단·자격·가입·취소 | 6 | 0 | 0 | 0 | 0 | 0 | 3 |
| F057 반복 청구·환불 | 4 | 2 | 0 | 0 | 0 | 0 | 3 |
| F058 플랫폼 문의 | 5 | 0 | 1 | 0 | 0 | 0 | 1 |
| F059 운영지원 인계·제한 접근 | 0 | 0 | 0 | 5 | 0 | 1 | 0 |
| F060 자료 반환·부분 이탈 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| F061 보존·파기·복원 | 4 | 0 | 1 | 1 | 0 | 0 | 0 |
| F062 공개 체험·실상담 | 0 | 0 | 0 | 1 | 4 | 1 | 0 |
| F063 파일럿 성과·설문 | 0 | 0 | 0 | 5 | 0 | 1 | 0 |
| F064 내부 도입 관리 | 0 | 0 | 0 | 5 | 0 | 1 | 0 |
| F008 매장 기억 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| F009 절차 개선 | 4 | 0 | 0 | 2 | 0 | 0 | 0 |
| F010 메일·일정·뉴스 | 0 | 0 | 0 | 5 | 0 | 1 | 0 |
| F011 작업 공간 | 4 | 0 | 0 | 2 | 0 | 0 | 1 |
| F012 모바일 음성 | 1 | 0 | 0 | 4 | 0 | 1 | 0 |
| F013 3D 아바타 | 2 | 0 | 0 | 2 | 1 | 1 | 0 |
| F014 통합 브리핑·전달 확인 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| 합계 | 48 | 2 | 2 | 32 | 5 | 7 | 8 |

F062의 '외부 소유·해당 없음' 4칸에는 본 저장소에 코드가 없는 칸 1개(compute)가 포함됩니다. F013의 해당 없음 1칸은 prepare입니다. '칸 밖 결함 후보'는 칸 표의 분류에는 반영하지 않았고 평가 공백이나 B단계 후보에 적은 항목입니다. 구체적으로 다음 8건입니다.

1. F056: 결제수단을 교체할 때 이전 빌링키를 revoke하지 않음(`onboarding.py:1244-1260`, 정적 확인).
2. F056: UNKNOWN 상태의 등록·해지 연산을 다시 조회하거나 재시도하는 호출처가 없음(Grep).
3. F056: 유료 기능 F07·F08·F10을 서버에서 막는 `require_store_feature` 호출처가 없음(Grep, 라우트별 확인 필요).
4. F057: 구독 revision과 청구 revision을 같게 요구해, 승인 뒤 카드를 교체하면 그 주기가 NOT_SENT가 될 수 있음(`recurring.py:675`, 추정, 시험 없음).
5. F057: `next_billing_at`을 쓰는 코드가 없어 다음 청구일이 항상 비어 있음(확정, Grep).
6. F057: 결제 거절이 연체 상태(PAST_DUE)로 이어지지 않음(등재된 공백, `test_billing_cancellation_pg.py:202`).
7. F058: `reopened` 상태로 가는 API 경로가 없음(Grep).
8. F011: 발주 제안의 옛 버전도 내보내기가 가능함(`internal_operations.py:1076-1091`, 의도 여부는 제품 결정).

### 영역에서 먼저 할 B단계 후보 3개

1. F060 B1과 F061 B1을 한 묶음으로: 매니저 대화, 기억, 메모를 자료 반환 종류와 파기 종류에 추가합니다. 근거는 두 가지입니다. 첫째, 현재 반환 종류 18개(`src/domain/services/governance.py:28`)와 파기 종류 21개(`:51`)에 `agent_manager_*`, `manager_*`, `agent_store` 표가 없어서, 점주가 이용을 종료하거나 파기를 요청해도 새 매니저 자료가 반환·삭제 대상에서 빠집니다. 둘째, 계획 PLAN_68이 R68-16으로 새 대화·기억·음성의 반환·파기·감사 포함을 요구합니다. 변경 파일은 `governance.py`, `return_artifact.py`, `store.py`(모두 거버넌스 영역)이며 PLAN70 Phase 7·8의 화면·에이전트 파일과 겹치지 않습니다. 실행할 시험은 `test_governance_return_artifact_pg.py`와 `test_governance_purge_effects_pg.py` 확장이고, 확인할 실제 상태는 승인 목록과 같은 행 수·해시, 다른 매장 행 0건, 삭제 뒤 재삽입 거절입니다.
2. F056 B1: 유료 기능 서버 가드 점검과 시험. 근거는 `PAID_FEATURES`(F05~F08, F10) 중 서버 가드 호출처가 F05·F06뿐이어서(`feature_entitlements.py`의 호출처 Grep), 해지한 테넌트가 F07·F08·F10 API를 직접 호출하면 막히는지 확인된 바 없다는 점입니다. 먼저 해당 라우트를 읽어 의도된 다른 가드가 있는지 확인하고, 없으면 기존 `require_store_feature`를 호출하는 변경과 해지 뒤 403 시험을 추가합니다. 변경 후보는 `src/infrastructure/api/customer_cases.py`(F08)와 F07·F10 라우트이며 F056 담당 영역의 가장 작은 정확성 개선입니다. 다른 기능(F07 재고, F08 고객 문의)의 담당 흐름과 파일이 겹칠 수 있어 가드 한 줄과 시험에 한정합니다.
3. F057 B1과 B3: 청구 revision 확인 시험과 매장 증감 이벤트 연결. 근거는 두 가지입니다. 승인 뒤 카드 교체가 청구를 막는지 PG 재현 시험이 없고(`recurring.py:675`), 매장 확정이 청구 정책의 lifecycle 이벤트를 만들지 않아(`onboarding.py:858-898`) 청구 매장 수가 운영자 CLI 입력에 의존한다는 점입니다. 첫 걸음은 코드 변경 없이 `test_billing_admission_pg.py`에 재현 시험을 추가해 현재 동작을 고정하는 것이고, 결과에 따라 `recurring.py`와 `onboarding.py`를 고칩니다. F056 B1·B3와 `onboarding.py`를 공유하므로 F056·F057을 같은 작업자가 순서대로 진행해야 합니다.

이어서 비용이 낮은 후보로 F008 B1(정정·잊기 후 컨텍스트 반영 시험), F014 B2(브리핑 정렬·상한 정답 시험), F013 B1(서버 상태에서 아바타 상태로의 매핑 순수 함수와 시험)이 있습니다. 모두 시험이나 새 모듈만 추가하며, 공급자나 자산 없이 로컬에서 끝낼 수 있습니다.

### 사용자 결정이 필요한 항목

다음 항목은 코드를 쓰기 전에 사용자 결정이 필요하므로 B단계 후보에서 제외하거나 뒤로 미뤘습니다. F059와 F064의 지원 신원 형태(고객 승인형 임시 멤버와 별도 platform 신원 중 선택), F060·F011의 전문가 제한 공유 수신자와 방식, F012의 음성 공급자·보존 정책(D68-05), F013의 3D 자산(D68-14), F010의 메일·캘린더 공급자 범위, F062의 상담 수신처·승인 문안(D01·D02)과 외부 앱 폴더 위치, F058의 'platform' 수신 사건 처리 담당자와 외부 티켓 시스템, F057의 가격·세금·환불·유예 정책(D66-03)과 반복 청구 Cloud Run Job 배포, F014의 반복 알림 상한 정책입니다.
