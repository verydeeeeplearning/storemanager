# LC-C 결제 (에이전트 보고 요약 + 직접 검증)  [V]=직접 확인

## 요금
- 플랜 값 plan_standard 하나('표준'), 개발 plan_dev (BillingPanel.tsx:41-44,203; toss-billing.ts:34). 플랜 카탈로그 없음.
- 가격 코드/설정에 없음. billing_policy.py:6-10 "production price… 담지 않는다". 가격은 운영자가 테넌트별 register-policy로 DB 입력 (run_recurring_billing.py:123-130, 0115). D66-03 미결 (PLAN_66:846).
- 과금: 매장당 단가 × 과금 매장 수(STORE_ACTIVE|MATCH_CONFIRMED), 계정 단위 청구 (billing_policy.py:608-610, onboarding.py:961-963). 화면 '과금 단위는 매장이고, 청구 주체는 계정입니다.' [V 화면]
- 체험 14일 (grace_period.py:42), env STOREOS_GRACE_DAYS. 가입일 KST 기산.

## 무료→유료
- [V] feature_gate.evaluate_store_feature_access: F09 항상 / 매장 ACTIVE 아니면 store_not_active / Lite F01~F04 허용 / 유료 F05~F08,F10은 billing ACTIVE 필요.
- [V] commit_store(onboarding.py:882-887) 결제 ACTIVE 전제, 유일한 확정 문. ⇒ 결제 전엔 매장이 ACTIVE 못 됨 ⇒ 게이트 기준 Lite도 잠김.
- [V] require_store_feature 호출처 F05/F06/F08/F10 (+F07 internal_operations, manager_work_sources). F01~F04 서버 가드 없음 → 실제 Lite 화면 동작은 미확인.
- 유료 기능은 체험 중에도 잠김 (feature_gate.py:112-113). 체험 = '카드 등록 전 잠금 + 14일 카운트다운'에 가까움.
- workspaceState PAYMENT_REQUIRED는 표시용(onboarding.py:559-566), 접근 제어에 안 씀.
- [V] notice_due(D-13/D-1) 호출처 없음. 인앱 배너만.

## 결제 도달
- 배너 GraceBanner(20여 화면): 체험 중 '매장 등록 시작'→/onboarding, 종료 '결제 등록하기'→/onboarding, 문제 '결제 상태 확인'→/settings/billing
- [V 화면] dday '결제 등록하기' href=/onboarding (매장 등록 폼이 맨 위, 결제 카드는 맨 아래)
- intro에는 결제 링크 없음
- 설정 → '결제 · 구독' (계약과 계정 묶음 4번째) [V 화면]
- 잠긴 기능 403 → '잠긴 이유 확인하기'→/store, 허브 잠금 문구는 링크 없음 (error-surface.ts:114,143-154; entitlements.ts:21-22)
- 등록 보드 '등록 확정' 비활성 + '결제를 등록하면 확정됩니다.'

## 결제 화면
- Toss 빌링키: payWithToss → requestBillingAuth(CARD) → /settings/billing/toss-return → POST subscriptions{authKey, plan_standard} → 서버 빌링키 발급. 이 시점 청구 없음. '카드 등록과 실제 수금은 별도로 확인합니다'(:368)
- 키 미설정: '⛔ 결제 연동 준비 중입니다 — 토스페이먼츠 키가 설정되면 열립니다.'(:285-287) [V 화면]
- 화면: 상태, 플랜, 결제수단, 다음 청구일('미정 (승인된 청구 일정이 아직 없습니다)'), 최근 청구, 내역 12건(금액은 운영자 승인 있을 때만, 없으면 '확정 청구 금액 미확인')
- 영수증·세금계산서·인보이스 없음.
- 행동: 카드 등록, 결제수단 변경, 구독 해지(2단계 확인), 새로고침. 플랜 선택/환불/영수증/가격 확인 없음.
- [V 화면] 체험 중 결제 카드에서 가장 강한 버튼이 '구독 해지'(검정), 결제 시작 버튼은 키 미설정으로 없음.
- 등록 후 '결제가 등록돼 있습니다'(billing-state.ts:106) → 이미 결제한 줄 오해 가능.

## 반복 청구
- 카드 등록 → 구독 ACTIVE, 청구 없음. 첫 청구 = 운영자 CLI register-policy → snapshot-period → authorize(금액·만기 수동) → worker run-once (BILLING_COLLECTION_ENABLED=1일 때만, 기본 0)
- worker 주기 실행 Job 없음 (scripts/README.md:36, recurring-billing-worker.md:24)
- 거절 DECLINED 종단, 재시도 없음. UNKNOWN은 조회 대사만. NOT_SENT 기간 재승인 경로 없음.
- [V] PAST_DUE 전이 미구현 = 등재된 공백 테스트 (test_billing_cancellation_pg.py:203-226). 거절돼도 구독 ACTIVE 유지, 기능 계속 열림.
- 통지 없음(이메일/푸시/문자 0). 배너는 구독 상태만 봄, 개별 청구 거절로는 안 뜸.

## 해지/플랜/환불
- 해지 있음: POST /v1/billing/subscriptions/cancel (onboarding.py:2036), owner/hq_admin, UI 2단계 확인. 재가입: CANCELLED→새 PENDING.
- 플랜 변경 없음. 환불 실행 없음(adjustment_required 플래그만, '환불·정산 검토 중').
