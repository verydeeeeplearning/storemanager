# billing 흐름 보고서 (P71-F056 B1, P71-F057 B1·B3)

상태: 과제 1·2 완료(검증 끝). 미완료 항목은 각 과제의 '미완료·위험'과 '통합 시 주의'에 있습니다.
작업 트리: `C:/Users/aquap/.codex/worktrees/p71-billing`, DB: `storeos_p71_billing`.

## 과제 1 (P71-F056 B1) 유료 기능 서버 가드

### 목표
`PAID_FEATURES`(F05~F08, F10) 중 서버 가드 `require_store_feature` 호출처가 F05(finance.py)·F06(grants.py)뿐이라는 A단계 관찰을 코드에서 다시 확인하고, F07·F08·F10 직접 API가 해지(또는 자격 없음) 테넌트에서 거부되게 한다.

### 설계 결정
- 재확인 결과: `require_store_feature`/`store_feature_decision`의 호출처는 `finance.py`(F05), `grants.py`(F06), `manager_work_sources.py`(매니저 업무 원천)뿐이었습니다. F07·F08·F10 라우트에는 플래그 게이트(`feature_flags.py`의 `F07_ORDER_PROPOSALS` 등)만 있고, 이것은 출시 플래그이지 결제 자격이 아닙니다. 따라서 다른 자격 가드는 없었고 가드를 추가했습니다.
- 라우트 범위는 `feature_flags.required_plan40_flag`가 F-번호로 묶는 경로와 같게 잡았습니다. F07은 `/v1/inventory*`, `/v1/ops/order-recommendations`, `/v1/order-proposals*`입니다. F08은 `/v1/customer-cases*`입니다. F10은 `/v1/growth/campaign-opportunities*`와 `/v1/growth/campaigns/{id}/(manual-result-attestations|observations)`입니다.
- 가드는 기존 `require_store_feature(cur, identity, store_id, feature=...)`를 그대로 호출합니다. 모든 유료 기능은 같은 판정(매장 STORE_ACTIVE 그리고 구독 PAYMENT_ACTIVE)을 쓰므로 새 규칙이 없습니다.
- 읽기 정책(F06 선례): 새 작업(쓰기)과 계산을 새로 만드는 읽기(`GET /v1/inventory/status`)는 막고, 이미 저장된 기록의 목록·상세 읽기(`GET order-recommendations`, `GET order-proposals/{id}`, `GET customer-cases`, `GET customer-cases/{id}`, `GET campaigns/{id}/observations`)는 해지 뒤에도 읽히게 뒀습니다. F05는 읽기까지 막고 F06은 보관 기록 읽기를 허용하므로 선례가 둘로 갈립니다. 읽기까지 막을지는 결정 질문으로 아래 '미완료·위험'에 적었습니다.
- 멱등 재생 경로는 가드를 먼저 지나게 했습니다(해지 뒤에 같은 멱등 키로 다시 호출해도 저장된 응답이 아니라 403). 근거는 `test_paid_feature_enforcement.py::test_cancellation_blocks_cached_observation_replay_with_the_same_token`(F05 선례)입니다.
- 가드 위치는 각 서비스가 이미 하던 매장 접근 확인(`_store_access`, `_scope`) 바로 뒤입니다. 따라서 남의 매장은 구독 상태가 드러나기 전에 거부됩니다.

### 변경 파일
- `src/infrastructure/api/internal_operations.py`: import 1줄. `create_inventory_policy`, `create_inventory_snapshot`, `inventory_status`, `create_order_recommendation`에 각 1줄. `_proposal_store`에 `require_paid` 키워드(기본 True)를 추가해 versions·export·manual-order-attestations·arrival-events가 가드를 지나게 했고, `get_order_proposal`은 `require_paid=False`로 호출합니다.
- `src/infrastructure/api/customer_cases.py`: import 1줄. `_scope`의 `write=True`일 때 F08 확인. `_fact_response_scope`의 직원 경로(`_scope`를 거치지 않음)에도 F08 확인.
- `src/infrastructure/api/growth.py`: import 1줄. `create_campaign_plan`(멱등 재생 경로 1곳과 본 경로 1곳), `attest_manual_campaign_result`(재생 1곳과 본 경로 1곳)에 F10 확인 4줄.
- 신규 시험 `test/integration/test_paid_feature_gate_f07_f08_pg.py`(14개), 기존 `test/integration/test_campaign_opportunity_api_pg.py` 끝에 시험 5개(파라미터화 1개 함수)와 헬퍼 1개를 추가했습니다.

### RED 증거
(아래 명령은 모두 `/tmp/env_billing.sh`로 환경을 설정한 뒤 트리 루트에서 실행)
- `uv run --frozen --no-sync pytest test/integration/test_paid_feature_gate_f07_f08_pg.py --tb=short -p no:cacheprovider -p no:logging` 구현 전: `14 failed`, exit 1. F07은 해지 상태에서 `policy_new` 200, `snapshot_new` 201, `recommendation_new` 201, `version_new` 201, `arrival_replay` 201이 나왔고(403이어야 함), F08은 `intake` 201 등이 나왔습니다. 같은 시험 안의 자격 있는 대조 호출은 모두 성공했으므로 실패는 환경 문제가 아니라 가드 부재입니다.
- `pytest test/integration/test_campaign_opportunity_api_pg.py -k f10_unpaid` 구현 전: F10 시험 실패. `opportunity_read`는 이미 403(F05 마진 계산이 막음)이고 `plan_new`·`plan_replay`·`result_new`·`result_replay`는 201이었습니다.

### GREEN 증거
- `pytest test/integration/test_campaign_opportunity_api_pg.py test/integration/test_paid_feature_gate_f07_f08_pg.py` 구현 후: `26 passed`, exit 0.
공통 환경은 `/tmp/env_billing.sh`(UV_PROJECT_ENVIRONMENT와 STOREOS_* DSN을 `storeos_p71_billing`으로 지정)입니다. 모든 명령은 트리 루트에서 `uv run --frozen --no-sync pytest ... -p no:cacheprovider -p no:logging`로 실행했습니다.
- 가드로 영향받는 기존 PG 시험의 픽스처에 정당한 자격을 준 뒤 `test_customer_case_api_pg.py`, `test_f07_inventory_proposal_api_pg.py`, `test_f07_order_record_integrity_pg.py`, `test_internal_operations_api_pg.py` 34 passed(수정 전 회귀 실행에서는 12개 파일 묶음 중 31 failed, 55 passed였고 실패는 모두 이 4개 파일의 구독 없는 픽스처 때문). 이어서 `test_f07_order_record_integrity_pg`, `test_support_inquiry_lifecycle_pg`, `test_growth_api_pg`, `test_consent_upgrade_consumers_pg`, `test_f044_branch_comparison_pg` 37 passed. `test_review_webhook_pg.py`, `test/security`의 `test_f07_inventory_proposal_security.py`, `test_campaign_consent_recheck.py`, `test_campaign_direct_dispatch_forbidden.py`, `test_review_webhook_authority.py`는 첫 회귀 실행에서 통과했습니다.
- 단위: `test/unit/api/test_campaign_opportunity_api.py`, `test_customer_cases_api.py`, `test_paid_feature_enforcement.py`, `test_feature_gate_families.py`, `test_plan40_route_gate_coverage.py`, `test_plan40_feature_flags.py`, `test/security/test_campaign_consent_recheck.py` 81 passed, exit 0.
- 린트: 변경 파일 14개 `ruff check` 통과, `ruff format --check` 통과, 변경 소스 6개 `mypy` `Success: no issues found`.

### 미완료·위험
- 기존 시험 수정(요청에 따른 보고): 구독 행이 없어 가드에 막힌 시험의 픽스처에 `billing_subscriptions(state='PAYMENT_ACTIVE')` 1행을 추가했습니다. 기대값은 바꾸지 않았습니다. 파일은 `test/integration/test_customer_case_api_pg.py`, `test_f07_inventory_proposal_api_pg.py`, `test_internal_operations_api_pg.py`의 `_seed`와 `test_f07_order_record_integrity_pg.py`의 `_seed`(테넌트 B도 F07 쓰기를 하는 시험이 있어 A와 B 둘 다)입니다. 이유는 이 시험들이 구독 없는 테넌트로 유료 기능 쓰기를 호출하고 있었기 때문입니다.
- 결정 질문 1(읽기 정책): 해지 뒤 보관 기록의 목록·상세 읽기는 허용했습니다(F06 선례). F05처럼 읽기까지 막을지는 제품 의도를 알 수 없어 정하지 않았습니다. 막으려면 `customer_cases.py`의 `_scope`를 `write=False`에서도 확인하게 하고, `_proposal_store(require_paid=False)`와 `list_order_recommendations`, `campaign_observations`에 가드를 더하며, 새 시험의 '보관 기록이 읽힌다' 단언을 403으로 바꾸면 됩니다.
- 결정 질문 2(범위 밖 라우트): `feature_flags.required_plan40_flag`가 F-번호로 묶지 않는 `growth.py`의 `reviews`·`review-replies`(GRO-01 리뷰 답변이므로 F08일 가능성), `social-posts`, `customers`, `customer-segments`, `campaigns` 생성, `location-briefs`·`location-scenarios`에는 가드를 걸지 않았습니다. 기능 번호가 확정돼 있지 않아 임의로 붙이지 않았습니다. `/v1/ops/demand-forecasts`, `/v1/ops/monitor`, `/v1/ops/store-metrics`는 F03·F01과 공유하는 capability(int01, int02)라 건드리지 않았습니다. 웹훅 수신(`review_webhooks.py`)은 사용자 API가 아니라 제외했습니다.
- 위험: F08 가드는 요청 시작 시점 확인이며 쓰기 저장(`customer_case_repository`가 별도 연결)과 같은 트랜잭션이 아닙니다. 확인과 저장 사이에 해지가 끼는 짧은 경합이 남습니다. F07·F10은 같은 트랜잭션 안에서 확인합니다.
- `GET /v1/growth/campaign-opportunities`는 내부에서 F05 마진 계산을 지나므로 이미 막혀 있었습니다. F10 전용 가드는 판정식이 같아 추가하지 않았고, 새 시험이 `opportunity_read 403`으로 고정합니다.
- 실행하지 않은 것: Playwright live/qa 시험과 시드. '통합 시 주의'의 시드 영향을 참고하세요.

## 과제 2 (P71-F057 B1·B3) 청구 revision과 매장 증감 이벤트

### 목표
- B1: 승인된 청구 주기 뒤에 결제수단(카드)을 교체하면 그 주기가 NOT_SENT가 되는지 PG 시험으로 재현하고, 재현되면 고친다.
- B3: 매장 확정(`commit_store`)이 청구 정책의 매장 증감 이벤트를 남기지 않아 청구 매장 수가 운영자 CLI 입력에 의존하는 문제를 최소 연결로 해소한다. 가격·세금·환불·유예 정책(D66-03)은 만들지 않는다.

### 설계 결정
- B1 결함이 재현됐습니다. 구독 revision은 결제수단 등록, 구독 등록, 해지마다 1씩 오릅니다(`onboarding.py` `_begin_billing_operation`). 최종 발송 확인은 구독 revision과 승인된 청구 revision의 동일성을 요구했으므로(`recurring.py` `_validate_subscription`), 승인 뒤 카드만 바꿔도 `billing_revision_changed`로 NOT_SENT가 됐습니다. 주기당 승인은 불변이고(`collection_worker.py` `authorize`의 ON CONFLICT와 비교) NOT_SENT 행은 다시 예약되지 않으므로, 그 주기는 영구히 수금되지 않습니다.
- B1 수리 방식: migration 없이 원장(`billing_subscription_operations`)으로 판단합니다. 승인 revision 뒤의 모든 revision이 `METHOD_REGISTER`이고 상태가 SUCCEEDED 또는 DECLINED로 끝난 행이면 계약 변경이 아니라고 보고 통과시킵니다(구독 revision 개수와 원장 행 개수가 같아야 함). 다음은 이전과 같이 막습니다: 해지와 재가입 같은 계약 연산, 진행 중(PENDING)이거나 결과 불명(UNKNOWN)인 결제수단 교체, 원장이 설명하지 못하는 revision 증가(원장 행 누락). 막는 쪽이 안전한 방향이므로 완화는 원장이 증명할 때만 합니다.
- 청구 ID(`charge_id`), 멱등 키, 승인 스냅샷은 모두 승인 시점 revision으로 고정된 채 그대로이므로 이중 수금 방어는 달라지지 않습니다. 수금에 쓰는 빌링키는 이전과 같이 claim 시점의 현재 키입니다. 발송 뒤 카드가 바뀐 경우(`_complete`)에도 같은 판정을 쓰므로 `late_success_subscription_changed`(환불 검토 표시)가 카드 교체만으로는 붙지 않습니다.
- B3 연결: `commit_store`가 확정 직후 같은 흐름에서 `opened` 이벤트를 1건 남깁니다. 효력 시각은 확정 이력(`store_onboarding_events`)과 같은 트랜잭션 시각(`SELECT now()`)이고, 이벤트 참조는 `store-registration:{store_id}`로 매장마다 하나입니다(운영자 CLI로 같은 사실을 다시 넣어도 멱등). 서비스 롤 연결(`_billing_conn`)로 `PostgresBillingPolicyStore.ensure_store_opened`를 호출합니다. 기존 `record_store_event`의 INSERT 본문은 `_append_store_event`로 옮겼고 동작은 같습니다.
- 운영자 CLI가 이미 `opened`를 넣은 매장은 건너뜁니다(`ensure_store_opened`가 해당 매장의 마지막 이벤트가 `opened`이고 다른 참조이면 `None` 반환). 건너뛰지 않으면 같은 매장에 `opened`가 겹쳐 그 테넌트의 모든 주기 스냅샷이 'opened while already active'로 깨집니다.
- 하지 않은 것: 금액 산식, 일할 계산, 청구 시작일 정책, 매장 폐점·종료 이벤트의 제품 경로(현재 `closed`/`terminated`는 CLI뿐). 과거에 확정된 매장의 backfill. 아래 '미완료·위험'에 결정 질문으로 적었습니다.

### 변경 파일
- `src/infrastructure/billing/recurring.py`: `_validate_subscription`을 `(cur, subscription, request)` 시그니처로 바꾸고(호출 4곳 갱신) `_only_finished_method_replacements` 추가.
- `src/infrastructure/billing/policy.py`: `record_store_event` 본문을 `_append_store_event`로 분리, `ensure_store_opened` 추가, `BillingLifecycleError` import.
- `src/infrastructure/api/onboarding.py`: import 2줄, `commit_store`에 확정 시각 조회 3줄과 호출 1줄, `_record_store_opened` 메서드 추가(약 25줄).
- 신규 시험 `test/integration/test_billing_method_replacement_admission_pg.py`(6개), `test/integration/test_store_commit_billing_lifecycle_pg.py`(4개).

### RED 증거
- `pytest test/integration/test_billing_method_replacement_admission_pg.py` 수정 전: 3 failed, 3 passed. 실패한 3개는 카드 교체 성공/거절 뒤 수금과 발송 중 카드 교체이고 모두 `('NOT_SENT', 'billing_revision_changed')`가 나왔습니다. 통과한 3개는 대조(해지 뒤 재가입, 진행 중 교체, 원장 없는 revision 증가가 막히는 것)입니다.
- `pytest test/integration/test_store_commit_billing_lifecycle_pg.py` 수정 전: 2 failed, 2 passed. 실패는 '매장 확정이 opened 이벤트를 남기지 않았다: []'입니다. 운영자 중복 방지 시험은 `ensure_store_opened` 대신 `record_store_event`를 임시로 쓰면 실패함을 확인했습니다(naive 구현 대조, 이후 원복).

### GREEN 증거
- `pytest test/integration/test_billing_method_replacement_admission_pg.py` 수정 후 6 passed. `test_store_commit_billing_lifecycle_pg.py` 4 passed.
- 과제 2와 인접 billing/onboarding 회귀 묶음(한 번의 실행): `test_onboarding_api_pg`, `test_onboarding_map_pg`, `test_store_registration_history_pg`, `test_store_registration_industry_pg`, `test_billing_methods_pg`, `test_billing_cancellation_pg`, `test_subscription_races_pg`, `test_billing_policy_pg`, `test_billing_http_acceptance_pg`, `test_billing_customer_status_pg`, `test_billing_worker_pg`, `test_recurring_billing_pg`, `test_billing_admission_pg`, 신규 2개 파일, `test_grants_entitlements_pg`, `test_paid_feature_enforcement_pg`, `test_onboarding_store_billing_schema`, `test/unit/test_qa_grant_seed_access.py`, `test/unit/billing`, `test/unit/test_recurring_billing_job.py`, `test/unit/api/test_billing_cancellation_serialization.py`: 188 passed in 429.73s, exit 0.
- `test/harness`(DB를 쓰는 `test_security_skip_guard.py`와 `test_shared_db_single_session.py` 2개 제외): 818 passed, 2 skipped, 1 failed in 402.45s. 실패는 `test_web_label_tables_are_registered.py::test_no_new_label_table_lands_outside_every_sensor`(웹 라벨 표 28 > 상한 27)입니다. 이번 변경은 `web/`를 건드리지 않았고(`diff -rq`로 확인) 후보 m6가 이미 갖고 있던 실패로 판단하지만 W에서 재실행해 확인하지는 않았습니다. 클린 아키텍처 경계 센서와 도메인 import 순서 센서는 통과했습니다.
- 린트: 변경 파일 14개 `ruff check`와 `ruff format --check` 통과, 변경 소스 6개 `mypy` 통과.

### 미완료·위험
- 결정 질문 1(B3, 청구 시작 시점): 확정 시각(지금)을 `opened`의 효력 시각으로 썼습니다. 청구 주기 시작일에 맞출지, 일할 계산을 할지는 D66-03(사용자 결정)이라 구현하지 않았습니다. 정책의 `store_count_basis`가 효력 시각을 읽는 방식만 따릅니다.
- 결정 질문 2(B3, 기존 매장): 이번 변경 이전에 확정된 매장에는 `opened` 이벤트가 없어서 청구 스냅샷의 활성 매장에서 빠집니다. 확정 시각이 `store_onboarding_events`에 남은 매장(2026-08-23 이후)은 backfill이 가능하지만, 효력 시각을 무엇으로 볼지가 청구 시작일 결정이라 migration(배정 0213~0215)을 만들지 않았습니다. 운영자 CLI `record-store-event`로 입력한 기록은 그대로 존중됩니다(중복 방지).
- 결정 질문 3(B3, 폐점): `closed`와 `terminated`는 제품 경로가 없어 여전히 CLI뿐입니다. 매장 폐점·종료 기능이 생기면 같은 방식으로 연결해야 합니다.
- 위험(B3): `opened`는 매장 상태 변경과 다른 연결(서비스 롤)에서 기록하므로 한 트랜잭션이 아닙니다. 기록이 실패하면 매장은 확정된 채 이벤트가 없고 API는 오류를 냅니다(재시도하면 이미 확정이라 거부됨). 이벤트 참조 `store-registration:{store_id}`가 고정이라 CLI로 안전하게 다시 입력할 수 있습니다. 기존 `_sync_billable_stores`도 같은 방식이라 패턴을 따랐습니다.
- 위험(B3와 기존 구조): 주기 스냅샷을 얼린 뒤 같은 주기 안에서 매장을 확정하면 이벤트가 스냅샷과 어긋나 발송 직전 확인에서 `billing_lifecycle_changed`로 NOT_SENT가 됩니다(발송 뒤라면 `adjustment_required` 표시). NOT_SENT 주기는 승인이 불변이라 다시 승인할 경로가 없습니다. 이 구조는 CLI 입력에도 있었지만 확정 때마다 자동으로 일어날 수 있게 됐습니다. NOT_SENT 주기의 재승인(또는 재스냅샷) 경로가 필요한지가 결정 대상입니다.
- 위험(B1): 진행 중(PENDING)이거나 결과 불명(UNKNOWN)인 결제수단 교체가 승인과 발송 사이에 낀 주기는 여전히 `billing_revision_changed`로 NOT_SENT가 됩니다(안전한 쪽을 유지). 최종 확인 직전 빌링키가 바뀌는 짧은 경합도 `billing_key_changed`로 NOT_SENT입니다. 두 경우 모두 위의 재승인 경로 부재와 이어지며, UNKNOWN 결제수단 연산을 다시 조회하는 경로가 없다는 A단계 관찰도 그대로입니다.
- 범위 밖 관찰: 결함 5(`next_billing_at` 미기록)와 결함 6(결제 거절이 PAST_DUE로 이어지지 않음)은 건드리지 않았습니다. `_complete`는 판정 함수 시그니처만 바뀌었고 동작은 B1 외에는 같습니다.

## 통합 시 주의

### 변경·신규 파일 전체 (후보 m6 대비 `diff -rq`로 확인한 목록. 이 밖의 파일은 바뀌지 않음)
수정 소스 6개
- `src/infrastructure/api/internal_operations.py`
- `src/infrastructure/api/customer_cases.py`
- `src/infrastructure/api/growth.py`
- `src/infrastructure/api/onboarding.py`
- `src/infrastructure/billing/recurring.py`
- `src/infrastructure/billing/policy.py`

수정 시험 5개: `test/integration/test_campaign_opportunity_api_pg.py`(끝에 시험·헬퍼 추가), `test_customer_case_api_pg.py`, `test_f07_inventory_proposal_api_pg.py`, `test_f07_order_record_integrity_pg.py`, `test_internal_operations_api_pg.py`(마지막 4개는 `_seed`에 구독 행 추가만).

신규 시험 3개: `test/integration/test_paid_feature_gate_f07_f08_pg.py`, `test_billing_method_replacement_admission_pg.py`, `test_store_commit_billing_lifecycle_pg.py`.

새 migration은 없습니다(배정 0213~0215 미사용). `web/`, `generated.ts`, composition, 라우트 등록부(`feature_flags.py`, BFF parity, screens manifest)는 바뀌지 않았고 새 라우트나 DTO도 없어서 `pnpm run api:check`는 해당 없음(미실행)입니다.

### 공용 파일의 변경 구간
- `internal_operations.py`: import 1줄(`feature_entitlements`). `create_inventory_policy`, `create_inventory_snapshot`, `inventory_status`, `create_order_recommendation`에서 `_store_access` 바로 뒤 각 1줄(`require_store_feature(..., feature="F07")`). `_proposal_store`에 키워드 `require_paid=True`와 docstring이 추가됐고, `get_order_proposal`의 호출 1곳만 `require_paid=False`입니다. 문의(`/v1/inquiries*`, F058) 구간은 건드리지 않았습니다.
- `customer_cases.py`: import 1줄. `PostgresCustomerCaseService._scope`의 `if write:` 블록 4줄, `_fact_response_scope` 직원 경로 끝 1줄.
- `growth.py`: import 1줄. `create_campaign_plan` 2곳과 `attest_manual_campaign_result` 2곳에 각 1줄(F10).
- `onboarding.py`: import 2줄. `commit_store` 안에 `SELECT now()` 3줄(트랜잭션 안)과 `_record_store_opened(...)` 호출 1줄, 바로 아래에 `_record_store_opened` 메서드 신규. 구독·결제수단·해지 구간은 건드리지 않았으므로 다른 흐름과 충돌한다면 `commit_store` 구간(약 880~945행)뿐입니다.
- `policy.py`: `record_store_event` 본문이 `_append_store_event`(정적 메서드)로 이동했고 `ensure_store_opened`가 추가됐습니다. 동작은 같고 `scripts/workers/run_recurring_billing.py`의 호출은 그대로입니다.
- `recurring.py`: `_validate_subscription` 시그니처가 `(cur, subscription, request)`로 바뀌었고 호출 4곳이 갱신됐습니다. 새 정적 메서드 `_only_finished_method_replacements`가 있습니다.

### 기존 시험 수정 내역
'과제 1 / 미완료·위험'의 4개 파일에서 `_seed`에 PAYMENT_ACTIVE 구독을 추가했습니다(기대값 변경 없음). 가드 추가 뒤 구독 없는 테넌트로 F07·F08 쓰기를 호출하던 시험이 403이 되었기 때문입니다.

### 통합 담당이 확인할 것
- 시드 영향(미실행, 라이브 스택 필요): `scripts/seed/seed_qa_screens.py`의 `main()`은 `seed_via_api()`에서 `POST /v1/customer-cases`를 먼저 호출하고 결제 활성화(`_prepare_qa_grant_access`)는 그 뒤 `seed_dossier()`에서 합니다. QA 테넌트가 아직 PAYMENT_ACTIVE가 아니면 고객 케이스 시드가 403이 되어 `customerCaseId`가 비고 manifest 판정이 실패합니다. 이 파일은 후보 m6에서 다른 흐름이 수정 중이라 건드리지 않았습니다. 해결안은 `main()`에서 `seed_via_api()` 앞에 `_prepare_qa_grant_access()`를 호출하는 것이며 실행해 검증하지는 못했습니다. 주문 제안(`orderProposalId`)은 SQL 시드라 가드와 무관합니다.
- `e2e/live/tests/14-cases-and-incidents.spec.ts`는 UI로 고객 문의를 등록합니다. 같은 라이브 테넌트가 앞선 spec 01~03에서 결제 활성이 되었다면 통과하겠지만 그 순서를 가정하므로 W에서 실행해 확인해야 합니다(미실행).
- `scripts/seed/live_e2e_seed_campaign_opportunity.py`가 결제 활성 구독을 만드는지는 확인하지 않았습니다(F10 기회 조회는 이미 F05 가드로 막혀 있었으므로 영향은 없을 것으로 봅니다).
- 병합 뒤 `test_web_label_tables_are_registered.py` 1건 실패는 이 흐름과 무관합니다(웹 변경 없음).
