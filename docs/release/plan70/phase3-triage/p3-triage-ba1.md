> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# Phase 3 3.1 분류 확정: 바(제품 판단 뒤 코드 수정) 1조

기준: HEAD `fbb25dc7`, 읽기 전용 조사(시험 실행 없음, 보안 기준선 수치는 AST 읽기 전용 실측). 항목은 D-02, D-03, D-09, D-14, D-20, D-22입니다. 모든 항목의 확정 분류는 '바'이고, 결함은 HEAD에도 남아 있습니다. 항목마다 현재 상태, 분류, 사용자에게 물을 질문, 선택지(가 코드 범위, 나 점주·운영 영향, 다 작업 크기, 라 다른 계획과 충돌), 권고, 먼저 할 수 있는 일, 확인과 추정 순서로 적었습니다.

## 요약 표

| 번호 | 초기 분류 | 확정 분류 | 현재 상태(한 줄) | 처리안(한 줄) |
|---|---|---|---|---|
| D-02 | 바 | 바 | `enforce_quota`(`phase2_foundations.py:68`)는 호출 0건이고, 5개 자원 한도는 DB 칸이 없는 계약입니다. 제품은 다른 4가지 한도(하루 실행, 월 모델 비용, 도구 호출, 지식 업로드)를 이미 차단합니다 | 권고 A: 5개 자원 한도 모델을 지움(작음) |
| D-03 | 바 | 바 | `notify_deadlines`(`notify_deadline.py:46`) 호출 0건. 화면은 남은 날수만 보여 주고, SPEC은 D-7/D-3 알림을 약속합니다 | 권고 A: `/tick`에 하루 1회 점검 단계를 두어 앱 안 알림 발송(중간) |
| D-09 | 나에서 재분류 | 바 | `unattended_guardrails_enforced`(`run_rule_policy.py:104`)는 선언 표만 검사해 연결해도 차단이 생기지 않습니다. 중지와 한도는 실제 코드·시험이 이미 있고 금액·야간은 대상 행동이 없습니다 | 권고 B: 함수·선언 시험을 지우고 실제 경로 시험을 출시 게이트로 교체(중간) |
| D-14 | 바 | 바 | `release_gates.py` 사본 함수 15개(목록은 12개)가 외부 호출 0건. 출시 게이트 5행이 사본 위에 있고 임계값이 실제와 다릅니다(표본 30 대 50) | 권고 B: 사본·사본 시험을 지우고 이미 있는 실제 시험을 게이트로 옮김(중간), 개인정보 목적 제한은 별도 판단 |
| D-20 | 바 | 바 | 운영 worker가 factory를 넘기지 않아 매 `/tick`이 골든 오류로 500, `golden_eval_configured`는 거짓으로 참을 보고합니다 | 권고 A: 건너뛰고 정직하게 보고, 운영 기동 조건 완화와 공백 센서(작음에서 중간) |
| D-22 | 바 | 바 | 결제사는 토스로 확정이고 토스 일반 결제 웹훅에는 서명이 없어 `verify_webhook_signature`는 쓸 일이 없습니다 | 권고 A: 함수와 공급자 없는 설정값을 지우고 웹훅 수신은 billing-3으로 분리(작음) |

## 사용자 질문 요약

| 번호 | 사용자에게 물을 질문(한 문장) | 권고 | 작업 크기 |
|---|---|---|---|
| D-02 | 지금 막히는 4가지 한도 말고 외부 연동 호출·대기열·저장 용량 한도까지 점주별로 따로 두고 막아야 합니까? | A 지움 | 작음 |
| D-03 | 지원사업 마감 7일·3일 전에 앱 안 알림을 자동으로 보낼 것이며, 매일 도는 정해진 점검이 보낼까요 매니저가 말할까요? | A `/tick` 점검 | 중간 |
| D-09 | 무인 실행의 안전장치로 '끄면 멈춘다'와 '횟수 한도'만 검사하는 것으로 출시 조건을 바꿔도 됩니까? | B 실제 경로 시험으로 교체 | 중간 |
| D-14 | 시험 전용 사본 함수만 보던 출시 보안·품질 시험 5개를 지우고 이미 있는 실제 코드 시험을 출시 조건으로 삼아도 됩니까? | B 사본 삭제와 게이트 이전 | 중간 |
| D-20 | 운영에서 돌 수 없는 골든 평가를 연결할까요, 돌지 않는다고 정직하게 보고하고 500을 멈출까요? | A 건너뜀 | 작음에서 중간 |
| D-22 | 토스가 서명을 싣지 않는 웹훅용 서명 함수를 지워도 되고, 카드 등록 삭제를 알아채는 웹훅 수신은 언제 만들까요? | A 삭제, 수신은 billing-3 | 작음 |

## D-02 쿼터 차단

### 현재 상태 (HEAD `fbb25dc7`)

- 결함 설명의 '쿼터 차단이 비어 있다'는 부분적으로만 맞습니다. 이 함수가 다루는 5개 자원(LLM 토큰, 외부 연동 호출, 대기열 길이, 저장 용량, 추적 보존 일수)의 한도는 제품 DB에 저장되는 곳이 없습니다. 반면 제품은 다른 4가지 한도를 이미 차단합니다. 따라서 '진짜 공백'은 이 5개 중 무엇을 제품에 새로 둘 것인가의 문제입니다.
- `enforce_quota`는 HEAD에서 `src/application/use_cases/phase2_foundations.py:68-90`에 있고 `_DEGRADABLE_QUOTAS`는 `:65`에 있습니다. 목록의 옛 줄 207과 다르며, 앞쪽 함수들이 Phase 2에서 지워져 줄이 당겨졌습니다. `src/` 호출은 정의뿐이고(`git grep -n -w enforce_quota`), 시험은 `test/unit/phase2/test_foundations.py:125`의 `test_quota_fail_closed_and_degraded_resources` 하나입니다. 모듈 머리 주석(`phase2_foundations.py:4`)은 '일부러 남겼다'고 적습니다.
- 5개 자원 한도 모델(`TenantQuota` `src/domain/entities/phase2_foundations.py:83`, `TenantUsage` `:105`, `QuotaResource` `:128`, `QuotaDecision` `:134`, `TenantPolicy.quota` `:147`)은 이 함수와 시험 말고는 쓰는 곳이 없습니다(확인: `git grep -n -E "max_llm_tokens|TenantQuota|TenantUsage|QuotaDecision" -- src test web scripts`). 실제 DB 표 `tenant_policies`(`0015_phase2_platform.sql:75-83`)에는 `monthly_model_budget_krw`와 `max_runs_per_day` 두 칸뿐이고 5개 자원용 칸은 없습니다.
- 제품이 이미 차단하는 한도 4가지는 다음과 같습니다.
  1. 하루 실행 횟수: `src/infrastructure/runtime/tenant_quota.py:68`(`reserve_run_quota_from_cursor`), `/tick`이 `src/infrastructure/runtime/tick.py:241-242`에서 호출하고, 초과하면 `:286`에서 run을 대기열로 돌려놓고 `quota_denied`로 보고합니다. 운영 부트스트랩은 이 값이 0 이하이면 설정 오류로 봅니다(`scripts/db/bootstrap_storeos_runtime.py:309`).
  2. 월 모델 비용: `src/infrastructure/model/monthly_budget.py:39`(`reserve_monthly_budget_from_cursor`), 호출처 `budget_ledger.py:537`, `spend_ledger.py:116`. 한도가 0이면 전부 차단(`monthly_budget.py` 머리 설명).
  3. 도구 호출 횟수(run당, 테넌트 하루당): `src/infrastructure/kernel/tool_quota.py:20`, 판정 위치 `src/infrastructure/kernel/policy_hook.py:695-708`.
  4. 지식 문서 업로드량: `src/domain/services/knowledge_quota.py:61`, 호출 `src/infrastructure/api/knowledge.py:252`.
- `api/control_plane.py`의 `quota_status`(`:261-292`, route `:860-866`)는 하루 실행 횟수만 읽기 전용으로 보여 주고 월 비용은 '조회 불가'로 표시합니다(`:156-175`). 웹은 이 route를 부르지 않습니다(`web/`에서는 `web/lib/api/generated.ts:43`에만 나옴). 월 비용 칸이 '조회 불가'인 것은 실제로는 월 원장이 있는데도 이 화면이 읽지 않는 것으로 보입니다(추정).
- 낡은 주석 하나: `src/infrastructure/composition/runtime.py:176-179`는 '월 누적으로 막는 자리는 아직 없다'고 적지만, 같은 경로(`spend_ledger.py:116`)가 BUD-01로 월 원장을 이미 예약합니다. 마 분류 후보로 넘깁니다.
- 계획 문서의 약속: `docs/plans/PLAN_08_multitenant_ops.md:13`과 `:65-68`(Phase 5)은 'LLM token, driver call, queue, storage, trace retention 한도 초과 시 fail-closed 또는 저하 모드'를 약속하고, `:78`은 '쿼터 런타임은 보류'라고 적습니다. `docs/operations/REMAINING_WORK_20260906.md:607-608`([impl-fn-orphan-1])은 이 함수를 '배선 또는 삭제' 판정 대기로 둡니다.

### 분류

- 초기 바를 유지합니다. 코드를 읽어 보니 '배선 누락'이라기보다 '계약만 있고 DB와 화면이 없는 설계'에 가깝습니다. 그래서 고치는 방향을 정하려면 제품 판단이 먼저입니다.

### 사용자에게 물을 질문

"지금도 하루 실행 횟수, 월 모델 비용, 도구 호출 횟수, 지식 문서 업로드량은 한도를 넘으면 막힙니다. 이 4가지 말고 외부 연동 호출 횟수, 대기열 길이, 저장 용량 한도까지 점주(테넌트)별로 따로 두고 막아야 합니까?"

### 선택지

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. 5개 자원 한도 모델을 지웁니다 | `phase2_foundations.py:34-38,65,68-90`(use case), `src/domain/entities/phase2_foundations.py:83-140,147`(한도 엔티티와 `TenantPolicy.quota`), `test_foundations.py:61-70,125-170`. `TenantPolicy`는 이 함수 말고 쓰는 곳이 시험뿐이라 같이 지울지 구현 때 다시 확인합니다 | 점주에게 달라지는 것이 없습니다. 지금 막히는 4가지 한도는 그대로입니다 | 작음 | `PLAN_08:13,65-68,78`에 'PLAN_70에서 제거, 필요하면 git 이력에서 복원' 표시를 답니다. PLAN_70 Phase 2의 같은 방침(P2-Q2~Q4, 계약 문서 옆 개정 문단)과 일치합니다 |
| B. 그대로 두고 문서만 고칩니다 | 코드 변경 없음. `phase2_foundations.py:4` 주석과 `PLAN_08:78`에 '보류 중, 실제 한도는 4가지'라고 적습니다 | 달라지는 것이 없습니다 | 작음 | 쓰는 곳이 없는 코드가 센서 등재(`_UNWIRED_USE_CASES`)에 계속 남고, Phase 8 이후에도 같은 질문이 반복됩니다 |
| C. 3가지 한도를 실제로 새로 만듭니다 | 새 마이그레이션(`tenant_policies`에 칸 추가), `control_plane.py:72-90,223-262`(정책 입출력), 외부 연동 호출은 `outbox/worker.py:445` 근처, 대기열은 `runtime/tick.py` 선별 단계, 저장 용량은 `knowledge_quota.py`와 별개로 전체 합산, 웹 정책 화면 | 점주별 한도를 설정·표시할 수 있게 됩니다. 한도를 넘으면 일부 기능이 멈추므로 안내 문구와 해제 절차가 필요합니다 | 큼 | PLAN_70 Phase 4~7(예산 원장, 회차 깨우기)과 같은 tick·원장 코드를 건드려 겹칩니다. PLAN_08 Phase 5를 실제로 시작하는 일이라 PLAN_66 상업화 범위와 함께 정해야 합니다 |

### 권고

- **A(지웁니다).** 근거는 세 가지입니다. 첫째, 자율형 매니저로 비용이 늘 수 있는 경로(모델 비용, 실행 횟수, 도구 호출)는 이미 4가지 한도로 막힙니다. 둘째, 외부로 나가는 발송은 점주 승인을 거쳐 outbox로 나가므로(결정 3, 승인 기록 방식) 승인 횟수가 자연히 개수를 제한합니다. 따라서 외부 연동 호출 횟수에 따로 한도를 두는 이득이 작아 보입니다(추정, 외부 연동 호출 비용 구조는 확인하지 않았습니다). 셋째, 5개 자원 한도를 담을 DB 칸과 화면이 없으므로 B는 같은 질문을 미루기만 합니다. 나중에 필요해지면 git 이력에서 복원할 수 있고, 그때는 DB 칸부터 설계해야 합니다.

### 결정 없이 먼저 할 수 있는 일

- 이 결정과 무관하게 `composition/runtime.py:176-179`의 낡은 주석을 고치는 문서 정정(마 분류)을 할 수 있습니다.
- `control_plane.py:156-175`의 월 비용 칸이 '조회 불가'로 고정된 것이 월 원장 때문에 불필요해졌는지 확인하는 읽기 전용 점검을 할 수 있습니다(별도 결함 후보).
- Phase 7에서 반복 책임 회차가 하루 실행 횟수 한도에 걸리면, `tick.py:286`이 run을 대기열로 되돌리기만 하고 점주에게 보이는 안내가 없을 것으로 보입니다(추정). 회차 업무가 조용히 늦어지는 시험을 Phase 7 RED에 넣는 것이 안전합니다.

### 확인과 추정

- 확인: 위 `파일:줄`은 모두 HEAD에서 직접 읽었습니다. `enforce_quota`의 `src/` 호출 0건, 시험 1개, 5개 자원 한도 칸이 DB에 없음.
- 추정: 웹이 `quota-status`를 부르지 않는 것은 `web/` 검색으로만 확인했습니다. 월 비용 칸이 월 원장을 읽지 않아 '조회 불가'인지는 원장 쪽 조회 함수가 있는지 끝까지 보지 않았습니다.

## D-03 마감 통지

### 현재 상태 (HEAD `fbb25dc7`)

- 결함은 HEAD에도 그대로 있습니다. `notify_deadlines`(`src/application/use_cases/notify_deadline.py:46-74`)를 부르는 `src/` 코드는 0건이고(`git grep -n -w notify_deadlines`), 시험 2파일(`test/integration/test_grant_deadline.py:9-29`, `test/e2e/test_mon03_loop.py:12,91`)만 부릅니다. 옛 줄 46이 그대로입니다. 센서 등재 사전이 사유를 '마감 통지. 알림 주기 Job 소유 미정'으로 고정하고 있습니다(`test/harness/test_declared_surface_has_a_runtime_path.py:88`).
- 화면에는 이미 남은 날수가 나옵니다. `src/infrastructure/api/grants.py:1053-1056`이 마감이 지난 공고를 목록에서 빼고, `:1106-1107`이 `days_to_deadline`과 `urgent`(7일 이내)를 내려 주며, `web/lib/feature-views.ts:710-718`이 '마감 임박 N일 남음'으로 표시합니다. 따라서 점주가 앱을 열어야만 마감을 알 수 있고, 먼저 알려 주는 경로가 없습니다.
- 제품 계약은 알림을 약속합니다. `docs/specs/내가게매니저_제품SPEC_v1.0.md:1137`(MON-03 출력: '매칭 목록 + D-7/D-3 알림 + 신청서 초안'), `:1508`(정부 지원금: '마감 알림'). 상세 기획 문서는 두 단계로 나눕니다. '마감 알림 후보·내부 Inbox'는 정책 안에서 자동 실행하고 D-7·D-3 중복을 막으며, '직원·점주 마감 알림 발송'은 T1 승인 후 실행합니다(`docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md:4386-4387`, 합격 기준 `:4694`).
- 함수의 빈틈: `notifier.send`(`src/infrastructure/drivers/notify.py` `InAppNotifyDriver.send`)에는 중복 발송 방지가 없습니다. 따라서 호출하는 쪽이 '같은 공고에 같은 D-n을 두 번 보내지 않는' 기록을 가져야 합니다(SPEC 합격 기준 `:4694`). 또 함수가 돌려주는 `expired` 목록은 호출하는 쪽이 저장해야 하는데, 목록 화면이 이미 마감 경과 공고를 읽을 때 빼므로 EXPIRED 저장은 필요 없어 보입니다(추정).
- 지금 주기적으로 도는 것은 다음과 같습니다. `/tick`은 Cloud Scheduler가 1분마다 worker에 요청합니다(`infra/terraform/modules/runtime/main.tf:649-660`, `variables.tf:183-186`). 자동화 스케줄러 Cloud Run Job은 등록부의 cron을 1분마다 검사해 run을 만듭니다(`main.tf:193-205`). 기본 자동화는 `exe01`(매일 09:30)과 `mon03`(매주 월요일 10:00) 둘뿐입니다(`src/domain/services/default_automations.py:71-90`). `mon03`은 주 1회라서 D-7과 D-3이라는 정확한 날짜에 맞출 수 없습니다.

### 분류

- 바를 유지합니다. 고칠 대상은 맞고, 호출 주체와 발송 단계(앱 안 알림만 할지)가 제품 판단입니다.

### 사용자에게 물을 질문

"지원사업 마감 7일 전과 3일 전에 점주 앱 안에 알림을 자동으로 보내야 합니까? 보낸다면 매일 아침 한 번 도는 정해진 점검이 보내야 합니까, 아니면 매니저가 후보 공고를 맡아 두고 그날 깨어나 말하게 해야 합니까?"

### 선택지

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. `/tick`에 하루 1회 점검 단계를 둡니다 | `src/infrastructure/runtime/tick_maintenance.py:37`(`run_maintenance_sweeps`)와 호출 `composition/runtime.py:3154` 근처에 단계 추가, 매장별 후보 공고를 읽는 조회(`api/grants.py:1020-1135` 읽기 모델을 application 포트로 분리), 중복 방지 기록 표(새 migration), 하루 1회 날짜 확인, `notify_deadline.py`에서 `expire_status`와 만료 반환 정리 | 점주가 D-7과 D-3에 앱 안 알림을 받습니다. 외부 발송(카카오·문자)은 하지 않고 SPEC대로 T1 승인 경로를 유지합니다. 새 배포 단위가 없어 운영 부담이 작습니다 | 중간 | 충돌이 거의 없습니다. 다만 `tick_maintenance.py` 머리 설명은 이 단계를 '실행 권위가 아닌 관측성 스윕'이라 정의하므로, 알림 발송 단계를 같은 묶음에 넣을지 이름을 나눌지 정해야 합니다 |
| B. 별도 Cloud Run Job(하루 1회)으로 둡니다 | 새 `scripts/workers/run_deadline_notify.py`, `deploy/api/Dockerfile:21-23` COPY 추가, `infra/terraform/modules/runtime/main.tf:143-205`의 jobs 맵과 `job_schedules`, `.github/workflows/backend-deploy.yml`(Job 배포 구간 `:573`, `:1067`, `:1203` 같은 형태), 후보 공고 조회와 중복 방지 표는 A와 같음 | A와 같은 알림입니다. 대신 실패가 `/tick`과 분리되어 한 쪽이 다른 쪽을 막지 않습니다 | 큼 | 새 GCP 계정에 아직 첫 배포를 하지 않은 상태(D-40)에서 Job 하나와 Scheduler 하나를 더 올리게 되어 사람의 외부 조치가 늘어납니다. `run_recurring_billing.py`처럼 '이미지에는 있으나 Job이 없는 스크립트'(D-50)가 하나 더 생길 위험이 있습니다 |
| C. 매니저가 맡아서 깨어나 알립니다(Phase 6 '다음 확인 예약') | 코드는 PLAN_70 Phase 6 도구(다음 확인 예약, 6.1)와 지원사업 관찰 skill(설계 문서 `docs/design/autonomous-manager-agent-design-20261007.md:48`)에 포함됩니다. 이 항목에서 따로 고치는 코드는 `notify_deadline.py` 삭제와 센서 등재 정리뿐입니다 | 점주가 후보로 맡긴 공고에 한해 D-7과 D-3에 매니저가 말합니다. 맡기지 않은 공고는 알림이 없습니다. 깨어날 때마다 모델 호출 비용이 듭니다(PLAN_70 위험 표의 비용 항목) | 작음(이 항목) + Phase 6에 의존 | 설계 4.7의 반복 책임과는 대상이 다릅니다. 반복 책임은 점주가 접수한 규칙적인 일이고, 마감 알림은 공고마다 날짜가 다른 일회성 예약입니다. 따라서 Phase 7과 직접 겹치지 않고 Phase 6의 예약 확인과만 겹칩니다. 다만 D-7·D-3 정확한 날짜와 중복 방지를 에이전트 도구 규칙으로 보장해야 합니다 |

### 권고

- **A(`/tick`에 하루 1회 점검 단계).** 근거는 세 가지입니다. 첫째, SPEC은 D-7과 D-3이라는 정해진 날짜의 알림을 약속하므로 날짜가 흔들릴 수 있는 에이전트 판단(C)보다 정해진 점검이 맞습니다. 둘째, `/tick`은 이미 1분마다 배포되어 돌고 있어 B처럼 새 Job을 올리는 외부 조치가 필요 없습니다. 셋째, 앱 안 알림만 보내므로 SPEC이 정한 T1 승인 경계를 건드리지 않습니다. 이 점검이 보내는 알림 문구는 기존 `notify_in_app` 경로로 합칠 수 있는지 구현 때 확인합니다. C는 Phase 6이 끝난 뒤 '점주가 후보로 맡긴 공고에 매니저가 먼저 말하기'를 따로 더하는 확장으로 남깁니다.
- 약속을 낮추는 안(SPEC의 '알림'을 '목록 표시'로 개정하고 `notify_deadline.py`를 삭제)도 가능합니다. 다만 SPEC이 계획 위계의 최상위라 SPEC을 먼저 개정해야 하고, 점주가 마감을 놓칠 위험이 커서 권고하지 않습니다.

### 결정 없이 먼저 할 수 있는 일

- 실패 시험을 먼저 쓸 수 있습니다. 예를 들어 '마감이 7일, 3일 남은 공고가 있는 매장에 `/tick` 한 번이 앱 안 알림을 1건씩 만들고, 같은 날 두 번째 `/tick`은 새 알림을 만들지 않는다'는 PG 시험을 RED로 둘 수 있습니다. 호출 주체(A 또는 B)가 정해지기 전에는 단위 시험(중복 방지 규칙 순수 함수)까지만 쓰는 것이 안전합니다.
- `notify_deadlines`의 EXPIRED 전이 부분(`expired` 목록, `expire_status`)이 필요한지 확인하는 읽기 전용 점검을 할 수 있습니다.

### 확인과 추정

- 확인: `notify_deadlines`의 `src/` 호출 0건, SPEC의 알림 약속과 T1 경계 문구, `/tick`이 1분 주기, `mon03`이 주 1회, 알림 발송기(`InAppNotifyDriver.send`)에 중복 방지가 없음.
- 추정: 목록의 후보 공고를 `/tick` 안에서 읽는 조회를 어디에 둘지(application 포트 신설이 필요한지)는 `api/grants.py`의 읽기 모델 구조만 보고 판단했습니다. EXPIRED 저장이 필요 없다는 판단은 `api/grants.py:1053-1056`이 읽을 때 걸러낸다는 사실에서 나온 것으로, 다른 화면이 EXPIRED 상태를 읽는지는 끝까지 확인하지 않았습니다. 앱 안 알림의 실제 표시 위치(알림함 또는 브리핑)도 확인하지 않았습니다.

## D-09 무인 실행 가드 4종

### 현재 상태 (HEAD `fbb25dc7`)

- Phase 2의 보류 판정이 HEAD에서도 그대로입니다. `unattended_guardrails_enforced`는 `src/application/automations/run_rule_policy.py:104-111`에, 가드 4종 이름은 `:41-46`에 있습니다. `src/` 호출은 0건이고 시험 1파일(`test/security/test_automation_unattended_guardrails.py`, 보안 표시 2개 중 1개는 `readiness` 표시도 가짐)만 부릅니다. 옛 줄 번호와 같습니다.
- 이 함수는 가드를 실제로 검사하지 않습니다. 인자 `guardrails`는 호출자가 `{"amount_cap": True, ...}`처럼 스스로 선언한 참·거짓 표이고, 함수는 4개 이름이 모두 True인지만 봅니다(`run_rule_policy.py:111`). 따라서 실행 경로에 이 함수를 그대로 연결해도, 선언을 누가 어떻게 채우는지가 비어 있어 실제 차단은 생기지 않습니다. 시험도 같은 선언 표를 직접 만들어 넣습니다(`test_automation_unattended_guardrails.py:9-24`).
- 가드 4종의 실제 구현 위치를 다시 찾았습니다.
  1. 중지(kill_switch): 자동화 하나를 끄면 run을 만들지 못합니다(`src/infrastructure/runtime/run_factory.py:283-284` '비활성 자동화는 run 생성 불가', API `src/infrastructure/api/automation.py:647-653`). 테넌트 전체는 서비스 주체 폐기로 막힙니다(`src/application/automations/create_automation_run.py`의 `_validate_principal`, `src/infrastructure/runtime/automation_worker.py`). 실제 PG 시험이 있습니다(`test/integration/test_automation_to_graph_run_pg.py:286`의 `test_disabled_unknown_and_quota_exhausted_automations_create_no_run`, `test/security/test_proactive_service_principal_pg.py:67`).
  2. 한도(rate_limit): 하루 실행 횟수(`src/infrastructure/runtime/tenant_quota.py:68`), 도구 호출 횟수(`src/infrastructure/kernel/tool_quota.py:20`), 같은 분의 중복 run 차단(`automation_scheduler.py`가 분에 묶은 event_id). 하루 실행 횟수는 같은 시험 `test_automation_to_graph_run_pg.py:286-`이 `max_runs_per_day=1`(`:298`)로 한도 초과 시 `BudgetExhausted`가 나는지 실제로 검사합니다. 즉 run 생성 단계에서도 한도가 걸립니다.
  3. 금액 상한(amount_cap): 금액이 걸린 자율 행동이 지금 없습니다. 발주 집행 함수는 Phase 2에서 지웠습니다(`execute_approved_order`, Notes §8.3 근거 `REMAINING_WORK_20260906.md:607`). 모델 비용은 월 예산 원장이 막습니다(D-02 참조).
  4. 야간 발송 금지(night_send_block): 캠페인 계획에서만 실제로 있습니다(`src/domain/services/campaign_send_window.py:23-39`의 8시~21시, 호출 `src/infrastructure/api/growth.py:1293`). 직원 연락은 점주가 검토한 시간창만 지킵니다(`src/domain/services/manager_contact_preview.py:89-125`). 즉 직원 연락에는 시간대 금지 규칙이 없습니다.
- 고위험 자동 실행 자체는 다른 규칙이 막습니다. 자동화 결과의 분류는 R3/R4이면 자동 실행하지 않고 승인 대기로 보내며(`src/domain/services/automation.py:41`의 `decide_triage_route`, 실제 호출 `src/application/use_cases/phase2_foundations.py:396`의 `route_automation_result`, 이를 `src/infrastructure/api/automation.py:25`가 씀), 도구 호출 단계에서도 R3/R4 알림·커밋은 승인 뒤에 outbox로 나갑니다(`src/infrastructure/kernel/policy_hook.py:643,774`).
- 같은 개념의 사본이 하나 더 있습니다. `src/domain/services/release_gates.py:140-156`의 `autonomy_guardrail`(D-14 대상)도 중지·금액·야간·고위험을 한 함수로 검사하는 호출처 없는 사본인데, 야간 경계가 8시~22시로 캠페인 창(8시~21시)과 1시간 다릅니다. 두 사본을 함께 정리해야 합니다.
- 출시 게이트: `test/readiness/readiness_manifest.json:318-331`(`automation_unattended_guardrails`)이 `blocking: true`, `release_claim_allowed: true`입니다. 백엔드 배포 워크플로가 이 게이트를 통과해야 배포합니다(`REMAINING_WORK_20260906.md:583` 검증자 정정). 계획 문서는 이 시험을 '무인 트리거 run은 가드 4종 100% 적용, 우회 0'의 증거로 체크해 두었습니다(`docs/plans/PLAN_06_crosscutting.md:216`).
- PLAN_70 설계의 대응: 설계 문서의 보장 P7(중지 뒤 미래 행동 없음)과 P9(예산과 한도)가 중지와 한도를 이미 새 경로의 보장으로 둡니다(`docs/design/autonomous-manager-agent-design-20261007.md:163,165`, PLAN_70 Phase 4.9·4.10·6.4·7.3). 금액 상한과 야간 발송 금지에 해당하는 보장은 설계에 없습니다. 또 매니저를 깨우는 입력(점주 메시지, 예약 확인, 원천 사건)은 자동화 등록부의 `TriggerKind.SCHEDULE`/`EVENT`가 아니므로, 이 함수의 `trigger_kind` 판정이 새 경로에는 닿지 않습니다.

### 분류

- 바를 유지합니다. 다만 성격이 바뀝니다. '함수를 실행 경로에 둘지'가 아니라 '선언 표를 검사하는 출시 게이트를 실제 동작 검사로 바꿀지'가 질문입니다.

### 사용자에게 물을 질문

"무인으로 도는 자동 실행에 대해 지금 제품이 실제로 지키는 안전장치는 '끄면 멈춘다'와 '하루 실행 횟수·도구 호출 횟수 한도'입니다. 금액 상한과 야간 발송 금지까지 갖춰야 출시할 수 있다고 봅니까, 아니면 실제로 있는 두 가지를 검사하는 것으로 출시 조건을 바꿔도 됩니까?"

### 선택지

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. 4종을 실제 상태로 계산해 무인 run 생성 지점에서 강제합니다 | `create_automation_run.py`와 `run_factory.py:283-` 근처에 금액·야간 검사 추가, 금액 상한과 야간 발송 규칙의 저장 위치(새 migration, 정책 화면), Phase 5~7 깨우기 use case 3종에도 같은 검사, `run_rule_policy.py:104-111`은 선언 표 대신 실제 상태를 받도록 변경 | 직원 연락 등 외부 발송이 야간에는 멈춥니다. 금액이 걸린 자율 행동이 없으므로 금액 상한은 설정할 대상이 없습니다 | 큼 | PLAN_70 Phase 5~7의 깨우기 use case와 같은 파일을 건드립니다. 설계 보장 P1~P14에 없는 규칙을 새로 추가하는 일이라 설계 개정이 먼저입니다 |
| B. 실제로 있는 두 가지(중지, 한도)를 실제 경로 시험으로 고정하고 선언 표 함수와 시험을 지웁니다 | 삭제: `run_rule_policy.py:40-46,104-111`, `test_automation_unattended_guardrails.py` 전체. 보강: `test_automation_to_graph_run_pg.py:286`의 중지·한도 시험에 `security`·`readiness` 표시를 붙이거나 같은 내용의 보안 시험을 새로 둠. `readiness_manifest.json:318-331`의 `test_id`를 새 시험으로 교체. PLAN_06:216 체크 문구 정정 | 점주에게 달라지는 것이 없습니다. 출시 게이트가 '선언 표 검사'에서 '끄면 실제로 run이 안 만들어지는지, 한도가 실제로 막는지 검사'로 바뀝니다 | 중간 | 설계 P7·P9와 일치합니다. 금액 상한·야간 발송 금지가 필요해지는 시점(발주 자동화, 직원 연락 정책)에 그 기능과 함께 새로 만들어야 합니다. 출시 게이트 행 변경은 소유자 승인이 필요합니다 |
| C. 지금 그대로 두고 문서만 고칩니다 | 코드 변경 없음. PLAN_06:216과 `run_rule_policy.py` 머리 설명에 '선언 표만 검사함'이라고 적음 | 달라지는 것이 없습니다. 출시 게이트는 계속 실제 동작과 무관하게 초록입니다 | 작음 | Phase 8 이후에도 같은 질문이 남습니다. `test_declared_surface_has_a_runtime_path.py` 같은 센서가 이 함수를 계속 '도달 불가'로 등재해야 합니다 |

### 권고

- **B.** 근거는 세 가지입니다. 첫째, 이 함수는 선언 표만 검사하므로 실행 경로에 연결해도 안전해지지 않습니다. 둘째, 4종 중 중지와 한도는 이미 실제 코드와 실제 DB 시험이 있고 PLAN_70 설계의 P7·P9가 새 경로에서 같은 보장을 이어받습니다. 셋째, 금액 상한은 대상 행동이 없고 야간 발송 금지는 직원 연락이 점주 승인 후에만 나가므로 무인 발송이 없습니다. 따라서 출시 게이트가 실제로 존재하는 안전장치를 검사하게 바꾸는 편이 '출시 가능'이라는 주장에 정직합니다.
- 별도로 물을 질문이 하나 있습니다. 직원 연락(PLAN_70 Phase 7)에 '야간에는 보내지 않는다'는 규칙을 둘지입니다. 이 질문은 D-09의 결정과 분리해서 Phase 7 RED 전에 묻는 것이 맞습니다. 현재 설계(점주가 시간창을 검토해 승인)는 이 규칙 없이도 성립합니다.

### 결정 없이 먼저 할 수 있는 일

- 실패 시험을 먼저 쓸 수 있습니다. 예를 들어 '자동화를 끈 뒤 같은 분의 `/tick`이 run을 만들지 않는다'와 '하루 실행 한도를 넘으면 `quota_denied`로 대기열에 남는다'를 `security`·`readiness` 표시를 붙여 PG 시험으로 쓰는 일입니다. 이 시험은 A, B 어느 쪽에서도 필요하고, 이미 같은 내용의 비표시 시험이 있으므로 표시를 붙이는 수준입니다(보안 기준선은 오히려 늘어납니다).
- PLAN_06:216의 체크 문구가 실제 검사 범위(선언 표)와 다르다는 문서 정정(마 분류)은 결정 없이도 할 수 있습니다.

### 보안 기준선과 게이트 영향

- 이 항목만 지우는 경우(B에서 대체 시험을 보안 표시로 새로 두지 않을 때): `test/harness/test_security_gate_scope.py:109-110`의 하한 228파일·956함수에서 1파일·2함수가 줄어 실측 227·954가 됩니다. 하한이 실측보다 높아져 `test_no_file_silently_stops_contributing...`가 빨개지므로 상수를 함께 낮추고 지운 시험 이름을 커밋에 적어야 합니다(P2-Q1 선례와 같은 절차). 대체 시험을 보안 표시로 새로 두면 기준선은 유지되거나 늘어납니다.
- 출시 게이트 행(`readiness_manifest.json:318-331`)을 바꾸려면 `scripts/checks/check_readiness_manifest.py`의 최신 결과 목록에 새 `test_id`가 있어야 하고, 이 파일의 값 변경은 코딩 에이전트에게 금지된 영역이므로(`docs/plans/PLAN_00_index.md:49`는 LAB-01 두 행에 대한 문구이나 같은 원칙으로 봅니다, 추정) 사용자의 명시 승인 또는 직접 수정이 필요합니다.

### 확인과 추정

- 확인: 함수와 시험의 내용, `src/` 호출 0건, 중지 경로(`run_factory.py:283-284`)와 한도 경로(`tenant_quota.py:68`)가 실제로 있고 PG 시험이 있음, 캠페인 야간 창이 8시~21시이고 `autonomy_guardrail`은 8시~22시, 출시 게이트 행의 `blocking`·`release_claim_allowed` 값, 설계 문서의 P7·P9.
- 추정: 직원 연락에 시간대 금지 규칙이 없다는 것은 `manager_contact_*` 파일에서 시간 관련 검사를 찾지 못한 결과입니다(outbox 쪽 별도 규칙은 끝까지 보지 않았습니다). '전체 자동 실행 중지'를 점주가 한 번에 거는 화면이 있는지는 확인하지 못했습니다. 상세 기획 문서가 '전체 자동 실행 kill switch'를 요구하는데(`docs/specs/내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md:914-915`), 지금은 자동화별 끄기와 테넌트 서비스 주체 폐기만 확인했습니다.

## D-14 release_gates.py 12개 함수

### 현재 상태 (HEAD `fbb25dc7`)

- 결함은 HEAD에도 그대로 있고, 범위가 목록의 '12개'보다 큽니다. `src/domain/services/release_gates.py`에는 함수 17개가 있고, 그중 `src/`·`scripts/`·`web/`·`e2e/` 밖에서 부르는 함수는 `prompt_injection_decision`(`src/domain/services/okf_injection.py:14`)과 `readiness_gate`(`scripts/checks/check_readiness_manifest.py:16`) 둘뿐입니다. 나머지 15개는 외부 호출 0건입니다(확인: 함수별 `git grep -w`, 모두 0). 목록의 '12개'는 이 사본을 부르는 시험 파일 수(12)와 같은 숫자라서, 파일 수를 함수 수로 적은 것으로 보입니다(추정). 이 문서는 함수 15개를 기준으로 합니다.
- 줄 번호는 옛 목록과 같습니다(`can_use_staff_data_for_schedule` `:49` 부터 `jwt_and_guc_select_same_tenant` `:212` 까지, `readiness_gate` `:222`).
- 이 15개를 부르는 시험은 파일 12개입니다(확인: `import` 문을 AST로 읽음). 보안 표시가 붙은 시험은 6파일 9개입니다(`test_connector_credentials.py` 1, `test_consent_and_purpose.py` 2, `test_isolation_surfaces.py` 1, `test_jwt_rls.py` 3개 중 1개가 사본 함수 사용, `test_pii_policy.py` 1, `test_trust_boundary.py` 1). 표시가 없는 시험은 `test_degraded_mode.py`, `test_eval_sampling_retention.py`, `test_promotion.py`, `test_quality_readiness.py`, `test_cost_model.py`, `test_guardrails.py`입니다.
- 출시 게이트 5행이 사본 함수 위에 서 있습니다. `test/readiness/readiness_manifest.json`의 `quality_readiness`(`:96`), `eval_sampling_retention`(`:201`), `connector_credentials_no_trace`(`:246`), `tenant_trace_isolation`(`:261`)과, D-09의 `automation_unattended_guardrails`(`:321`)입니다. 모두 `blocking: true`, `release_claim_allowed: true`이고 백엔드 배포 워크플로가 통과 조건으로 봅니다. 같은 모양이 배포 계약 게이트 2개에도 있고 `test/unit/deploy/test_deploy_contract_reach.py:126`이 그 사실을 '고정'만 하고 있습니다.
- 실제로 어긋난 값을 하나 확인했습니다. `quality_gate`는 표본 30건 이상, Wilson 하한 0.80 이상이면 통과시킵니다(`release_gates.py:108-125`). 반면 제품이 실제로 부르는 승급 판정 `propose_promotion`(`src/application/use_cases/phase2_foundations.py:211-`, 호출 `src/infrastructure/api/eval_promotion.py:1127`)은 1단계에서 2단계로 올릴 때 채택 표본 50건 이상, Wilson 하한 0.90 이상을 요구합니다(`:237-242`). 실험 요청도 최소 표본 50건을 요구합니다(`eval_promotion.py:1839`). 즉 출시 게이트 `quality_readiness`는 초록이어도 실제 승급 기준을 보증하지 않습니다.
- 사본 함수마다 실제 구현과 실제 시험이 있는지 다시 찾았습니다.

| 사본 함수 | 사본 시험(표시) | 제품의 실제 구현과 시험 | 판정 |
|---|---|---|---|
| `pii_policy_decision` `:59` | `test_pii_policy.py` (보안) | 모델 게이트웨이의 데이터 분류와 제공자 전송 규칙 `src/infrastructure/model/gateway.py:77-78,211-216`, 시험 `test/security/test_model_gateway_privacy.py` | 실제 시험 있음 |
| `protect_trusted_context` `:69` | `test_trust_boundary.py` (보안) | `RunContextResolver` 경로 시험(PLAN_70 Notes §8.3 C7a, 일부러 넣은 결함 9종에서 모두 실패 확인) | 실제 시험 있음 |
| `quality_gate` `:108`, `propose_autonomy_upgrade` `:127` | `test_quality_readiness.py`, `test_promotion.py` | `propose_promotion`, 시험 `test/unit/phase2/test_foundations.py:362`, `test/integration/test_eval_promotion_api_pg.py`, `test/security/test_promotion_gate_single_owner.py` | 실제 시험 있음(임계값이 사본과 다름) |
| `trace_has_no_secret` `:197` | `test_connector_credentials.py` (보안, 게이트) | `prepare_trace_export`, 시험 `test/security/test_trace_redaction.py`, `test_notify_secret_redaction.py` | 실제 시험 있음 |
| `credential_access_allowed` `:191` | 같은 파일 | `cred://` 형식과 원문 비밀 거부 `src/domain/entities/phase2_foundations.py:31-55`, 시험 `test/security/test_credential_ref.py`. 테넌트 간 교차 사용은 연결 정보가 테넌트 RLS 표에 있어 DB가 막는 것으로 보임(추정) | 실제 시험 일부 |
| `tenant_scoped_key` `:201`, `all_isolation_surfaces_scoped` `:205` | `test_isolation_surfaces.py` (보안, 게이트) | 문자열 접두어 검사일 뿐입니다. 실제 격리는 RLS 시험(`test/integration/test_rls_isolation.py`, `test_db_isolation_covers_every_table.py`, `test/security/test_checkpoint_tenant_isolation.py`, `test_okf_kp_rls.py`)이 잽니다. 7개 표면(저장소, 지식 검색, 캐시, 대기열, 추적, 평가, 예산) 중 캐시·대기열·예산을 직접 재는 시험은 확인하지 못했습니다 | 실제 시험 일부 |
| `jwt_and_guc_select_same_tenant` `:212` | `test_jwt_rls.py` 3개 중 1개 | 같은 파일의 실제 PG 시험 2개와 위 RLS 시험. JWT 직접 경로는 PLAN_08의 미래 기능이라 제품에 없음 | 실제 시험 있음 |
| `can_use_staff_data_for_schedule` `:49` | `test_consent_and_purpose.py` (보안) | 직원 등록 때 본인 동의 필수(`StaffRegistration`, 시험 `test/security/test_staff_consent.py`). '근무표 생성이 동의 없는 직원 자료를 쓰지 않는다'를 직접 재는 시험은 찾지 못함(추정) | 실제 시험 일부 |
| `can_reuse_for_purpose` `:53` | 같은 파일 (보안) | 일반 목적 제한 규칙(민감 자료를 수집 목적 밖으로 쓰지 않음)은 제품에서 못 찾음. 모델 호출의 목적 결속은 매니저 분류 한 곳뿐(`gateway.py:1318-1326`) | 제품에 규칙 없음 |
| `retain_eval_sample` `:100` | `test_eval_sampling_retention.py` (게이트) | 구현 없음. 표본 비율은 호출처 없는 `run_rule_policy.py`에만 있음 | 제품에 규칙 없음 |
| `runtime_failure_path` `:86` | `test_degraded_mode.py` | 모델 게이트웨이에 저하 모드 분기를 찾지 못함 | 제품에 규칙 없음(추정) |
| `monthly_cost_model` `:159` | `test_cost_model.py` | 요금 수치를 사람이 정하지 않아 소비자가 없음(`REMAINING_WORK_20260906.md` gate-8) | 제품에 규칙 없음 |
| `autonomy_guardrail` `:140` | `test_guardrails.py` | D-09 참조 | D-09와 함께 결정 |

- 분류: 실제 시험이 있는 항목 8개(PII, 신뢰 경계, 품질·승급 2개, 추적 비밀, 격리 2개, JWT), 일부만 있는 항목 2개(자격 증명, 직원 자료 동의), 제품에 규칙이 없는 항목 5개(목적 제한, 표본 보존, 저하 모드, 월 비용 모델, 자율 가드).

### 분류

- 바를 유지합니다. 목록의 판정('보안 게이트가 줄어든다가 아니라 실제 경로를 검증하지 않는 시험')이 맞음을 확인했고, 여기에 '출시 게이트 5행이 이 시험 위에 서 있고 임계값이 실제와 다르다'는 근거를 더합니다.

### 사용자에게 물을 질문

"출시 조건으로 쓰는 보안·품질 시험 중 5개가 실제 코드가 아니라 시험 전용 사본 함수만 검사합니다. 이 사본들을 지우고 이미 있는 실제 코드 시험을 출시 조건으로 삼아도 됩니까? 그리고 제품에 규칙이 없는 5가지(목적 밖 이용 금지, 평가 표본 보존, 저하 모드, 월 비용 계산, 자율 가드)는 이번에 제품 규칙으로 새로 만들 것입니까, 규칙이 없다는 사실만 기록하고 시험은 지울 것입니까?"

### 선택지

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. 사본을 실제 경로 시험으로 바꾸고, 규칙이 없는 5개는 제품 규칙을 새로 만듭니다 | `release_gates.py:49-219` 사본 15개 삭제 또는 실제 구현으로 대체, 시험 12파일의 사본 단언을 실제 구현 호출로 교체(`gateway.py`, `phase2_foundations.py:211`, `prepare_trace_export` 등), 규칙이 없는 5개는 목적 제한·표본 보존·저하 모드를 `model/gateway.py`나 `observability`에 새 구현, 출시 게이트 5행 교체(`readiness_manifest.json:96,201,246,261,321`) | 개인정보 목적 제한 같은 규칙이 실제로 생겨 점주에게 보호가 늘어납니다. 새 규칙이 기존 기능(예: 모델 호출 차단)을 막을 수 있어 점검이 필요합니다 | 큼 | PLAN_70 Phase 3.4의 문구('D-14 보안 시험이 실제 경로를 검증하도록 변경')와 가장 가깝습니다. 모델 게이트웨이를 만지므로 Phase 4(예산 원장, 일반 subagent 차단)와 같은 파일에서 겹칩니다. 출시 게이트 행 변경은 소유자 승인이 필요합니다 |
| B. 사본과 사본 시험을 지우고, 이미 있는 실제 시험을 출시 게이트로 옮깁니다. 제품에 규칙이 없는 5개는 지우되 '제품에 없는 규칙'으로 기록합니다 | 삭제: `release_gates.py`의 사본 15개와 `QualityMetrics`(`:35-46`), 보안 시험 5파일 전체와 `test_jwt_rls.py`의 사본 시험 1개, 표시 없는 시험 6파일. 교체: 출시 게이트 5행의 `test_id`를 `test_model_gateway_privacy.py`, `test_trace_redaction.py`, `test_eval_promotion_api_pg.py`, RLS 시험 등으로. 기록: PLAN_06:143 체크 문구, `REMAINING_WORK_20260906.md`에 '제품에 없는 규칙 5건' 항목 | 점주에게 달라지는 것이 없습니다. 출시 게이트가 실제 구현을 검사합니다. 규칙이 없다는 사실은 문서에 남지만 코드로는 보이지 않습니다 | 중간 | P2-Q1 선례(대상 코드와 같은 커밋에서 보안 표시 시험을 지움)와 같은 절차입니다. 보안 기준선이 5파일·7함수 줄어 `test_security_gate_scope.py:109-110`을 낮춰야 합니다(228/956 → 223/949, D-09까지 지우면 222/947). 설계 보장 P3의 '기존 privacy 시험 이동'이 실제 시험을 쓰므로 충돌하지 않습니다. 출시 게이트 행 변경은 소유자 승인이 필요합니다 |
| C. 그대로 두고 사실만 센서로 고정합니다 | 코드 변경 없음. `test/unit/deploy/test_deploy_contract_reach.py:126`과 같은 모양의 센서를 새로 두어 '출시 게이트 5행이 사본 함수를 본다'는 사실을 고정 | 달라지는 것이 없습니다. 출시 게이트는 계속 초록이고 실제 기준(표본 30 대 50 등)과 어긋납니다 | 작음 | 목록의 판정과 PLAN_70 Phase 3.4 문구를 이행하지 않습니다. 같은 센서가 deploy 계약 2개와 합쳐져 '사본 위의 게이트'가 7개로 굳습니다 |

### 권고

- **B.** 근거는 네 가지입니다. 첫째, 8개는 이미 실제 구현을 직접 재는 시험이 있어 사본을 지워도 보증이 줄지 않습니다. 둘째, 사본 임계값이 실제와 다르므로(표본 30 대 50) 남겨 두면 출시 게이트가 거짓 안심을 줍니다. 셋째, 규칙이 없는 5개를 이번에 만들면 모델 게이트웨이를 다시 건드려 Phase 4와 충돌하고 범위가 커집니다. 넷째, P2-Q1에서 이미 같은 방침을 정했습니다.
- 조건 하나를 붙입니다. `can_reuse_for_purpose`(개인정보 목적 외 이용 금지)는 법적 성격이 있어, 지우기 전에 사용자가 '이 규칙을 제품 어디에서 강제할지'를 따로 정해야 합니다. 이 항목만 A로 처리하거나 `docs/plans`에 공백으로 등재하는 것이 안전합니다.

### 결정 없이 먼저 할 수 있는 일

- 센서를 먼저 둘 수 있습니다. 예를 들어 '`blocking: true`인 출시 게이트 행의 시험 파일이 `release_gates` 모듈만 import하고 실제 구현을 import하지 않으면 실패한다'는 센서입니다. 지금은 5행에서 실패하므로 등재 사전으로 현재 값을 고정하고 줄이는 방향으로만 바뀌게 할 수 있습니다.
- 실제 시험이 이미 있는 8개에 대해, 사본 시험과 실제 시험이 같은 규칙을 재는지 대조하는 읽기 전용 점검을 할 수 있습니다. 특히 `quality_gate` 임계값과 `propose_promotion` 임계값이 어긋난 이유를 PLAN_11과 대조해 두면 B에서 게이트 문구를 정하기 쉽습니다.
- 직원 자료 동의(`can_use_staff_data_for_schedule`)는 '근무표 생성이 동의 없는 직원 자료를 쓰지 않는다'를 실제 PG로 재는 시험을 먼저 RED로 쓸 수 있습니다(실패하면 실제 결함, 통과하면 B로 안전하게 지울 수 있음).

### 보안 기준선에 미치는 영향

- 기준선 정의: `test/harness/test_security_gate_scope.py:109-110`의 하한이 228파일, 956함수이고, 실측이 하한보다 10%를 넘게 앞서면 다시 고정하라고 요구합니다(`_MAX_BASELINE_DRIFT = 0.10`). 실측은 HEAD에서 228파일, 956함수로 하한과 같습니다(확인: `_contributors()`를 읽기 전용으로 실행).
- B에서 지우는 보안 표시 시험: `test_connector_credentials.py` 1, `test_consent_and_purpose.py` 2, `test_isolation_surfaces.py` 1, `test_pii_policy.py` 1, `test_trust_boundary.py` 1(5파일 6함수 전체 삭제), `test_jwt_rls.py` 1함수(파일은 유지). 합계 5파일·7함수 감소, 실측 223파일·949함수. D-09까지 지우면 222파일·947함수입니다. 이 값으로 상수를 함께 낮추지 않으면 `test_no_file_silently_stops_contributing_to_the_security_gate`가 빨개집니다. 이는 P2-Q1이 정한 절차(지운 시험 이름을 커밋 본문에 기록)와 같습니다.
- A에서 실제 구현을 부르도록 바꿔 보안 표시를 유지하면 감소 없이 기준선이 유지되거나 늘어납니다.
- 출시 게이트 행(`readiness_manifest.json`) 교체에는 `-m readiness` 수집 개수가 줄어들므로 `TESTING.md`의 개수 주장과 `test_testing_md_counts_match_collection.py`도 같이 고쳐야 합니다(추정, S12 점검 결과 참고).

### 확인과 추정

- 확인: 함수 17개 중 외부 호출이 있는 것은 2개, 출시 게이트 5행의 `blocking`·`release_claim_allowed` 값, 사본과 실제의 임계값 차이(표본 30 대 50, Wilson 0.80 대 0.90), 보안 기준선 실측 228/956과 삭제 시 감소량 계산(AST 읽기 전용 실행), 실제 시험 파일의 존재.
- 추정: 실제 시험이 사본 시험과 같은 단언을 한다는 것은 파일 이름과 머리 설명, 시험 이름으로만 대조했습니다(단언을 한 줄씩 비교하지 않았습니다). 캐시·대기열·예산 표면의 격리를 직접 재는 시험이 없다는 것, 모델 게이트웨이에 저하 모드가 없다는 것은 검색에서 찾지 못한 결과입니다. 출시 게이트 행 변경에 별도 소유자 승인이 필요한지는 문서(`PLAN_00_index.md:49`는 LAB-01 두 행에 대한 문구)로만 판단했습니다.

## D-20 골든 평가 분기

### 현재 상태 (HEAD `fbb25dc7`)

- 결함이 HEAD에도 그대로 있고, 운영 호출 경로에서 확인했습니다. 옛 줄 3241-3250은 `src/infrastructure/composition/runtime.py:3241-3248`로 같은 자리입니다.
  1. 운영 worker가 `build_tick_runtime`을 부르는 곳은 `src/infrastructure/api/worker_main.py:117-122` 한 곳이고, `driver`와 `golden_eval_runtime_factory`를 넘기지 않습니다. `drive = driver`(`runtime.py:2780`)가 None이므로 `golden_configured = artifacts is not None and (drive is None or factory is not None)`(`:2928-2930`)이 운영에서 참(True)이 됩니다.
  2. 그러면 매 `/tick`의 테넌트 순회가 골든 분기(`:3219`)에 들어가고, factory가 없어 `RuntimeError("golden runtime requires an injected runtime factory")`를 내며(`:3241-3248`), `except`가 `errors.append(f"golden:{tid}")`로 기록합니다(`:3278-3282`).
  3. 오류가 하나라도 있으면 worker가 `/tick`에 HTTP 500 `tick_errors`로 응답합니다(`worker_main.py:159-165`). Cloud Scheduler는 1분마다 호출하며 실패 시 3회 재시도합니다(`infra/terraform/modules/runtime/main.tf:649-660`, `retry_config`).
  4. 응답의 `golden_eval_configured`는 참으로 나갑니다(`runtime.py:3386`). 실제로는 실행이 불가능한데 구성됐다고 보고하는 것입니다.
- 운영 환경은 아직 한 번도 기동하지 않았으므로(D-40, `GCP_ENVIRONMENT_STATUS.md:33`) 운영에서 이 500이 관찰된 적은 없습니다. 시드 스크립트는 이 500을 알려진 상태로 접어 두었습니다(`scripts/seed/seed_franchise_demo.py:2268-2296`의 `_non_golden_tick_errors`). 로컬 QA 보고서도 같은 증상을 BUG-QA-001로 기록했습니다(`docs/qa/report-20260824.md:165-216`).
- 팩토리를 배선하려 해도 지금은 재료가 모자랍니다. 팩토리 본체 `build_tenant_golden_eval_runtime`(`src/infrastructure/evaluation/tenant_runtime.py:44-`)은 `capability_service` 인자를 요구하고, 그 서비스의 `decide(ctx, observation)`을 `shadow_runtime.py:167`이 부릅니다. 이 서비스를 만드는 코드(`_TenantCapabilityRuntime`)는 PLAN_44에서 에이전트 층과 함께 빠졌고 PLAN_70 B2(`fc64bda7`)에서 `parts.py`의 잔여 정의도 지웠습니다. `src/`에는 현재 그런 구현이 없습니다(확인: `git grep -E "_TenantCapabilityRuntime|capability_service" -- src`).
- 골든 평가는 승급 증거를 만드는 경로입니다. 승급 제안은 `eval_runs`의 실행 기록과 통과한 실험 증거를 요구하고(`src/infrastructure/api/eval_promotion.py:1045-1183`), 골든 평가 요청은 `enqueue_eval_run`(`:827`)이 `golden_eval_jobs`에 쌓습니다. 워커가 돌지 않으면 요청이 쌓이기만 하고 평가 기록이 생기지 않으므로 승급 제안이 진행되지 않는 쪽(실패 닫힘)입니다(추정). 웹 화면은 이 API를 부르지 않습니다(`web/app`, `web/lib`에서 `golden` 검색 0건).
- 두 평가 경로는 의도적으로 갈려 있습니다. 승급 판정의 단일 소유자는 PLAN_11이고, 그 경로의 실행기가 `PostgresGoldenEvalRunner`입니다. Langfuse 어댑터(`LangfuseEvalRunner`, `LangfuseExperimentClient`)는 실험·백테스트용이며 `src/` 생성 지점이 0건입니다(`test/harness/test_langfuse_boundary.py:132-147`). 따라서 사용자 결정 P2-Q6('Langfuse 실험 어댑터 3모듈은 남기고 Phase 5에서 다시 판단')은 골든 평가의 승급 경로를 직접 정하지 않습니다.

### 분류

- 바를 유지합니다. 삭제 후보가 아니라 별도 결함이라는 판정(Phase 2 명세 보류)이 맞습니다. 다만 코드 수정의 크기는 선택지에 따라 작음에서 큼까지 갈립니다.

### 사용자에게 물을 질문

"골든 평가(새 버전을 올리기 전에 서버가 정해진 사례로 먼저 채점해 보는 점검)는 지금 운영에서 실제로 돌 수 없는 상태인데, 시스템은 돌고 있다고 보고하고 `/tick`은 1분마다 오류 500을 냅니다. 이 점검을 지금 운영에 연결할 것입니까, 아니면 돌지 않는다고 정직하게 보고하고 오류를 멈출 것입니까?"

### 선택지

PLAN_58 §9.4c(`docs/plans/PLAN_58_demo_llm_activation.md:1253-1286`)의 3안을 HEAD 사실에 맞춰 다시 적었습니다.

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. (PLAN_58 2안) 돌지 않는다고 보고하고 건너뜁니다 | `runtime.py:2928-2930`에서 `golden_configured`가 factory 유무를 반영하도록 수정(옛 QA 제안 첫 항목), `runtime.py:2931-2932`의 운영 기동 거부를 완화(그대로 두면 운영 기동 자체가 실패함), `:3386`에 `golden_eval_skipped_reason` 추가, `eval_promotion.py:827`의 요청이 워커 없이 쌓이지 않도록 응답 처리(거절 또는 표시), 시험 `test/integration/test_tick_runtime.py` 보강, 공백 등재 센서 1개 | 점주에게는 달라지는 것이 없습니다. 운영 `/tick`이 평상시 200이 되고 진짜 오류만 500이 되어 알림이 의미를 되찾습니다. 골든 평가는 지금처럼 돌지 않으며, 승급 제안은 평가 기록이 없어 진행되지 않습니다 | 작음에서 중간 | PLAN_58 §9.4c가 '평가를 건너뛰게 만드는 변경은 출시 게이트의 의미를 바꾼다'고 경고했으므로 이 결정이 곧 그 승인입니다. 운영 기동 조건 완화는 PLAN_60 P1.3의 전례(Deep Agent 요구를 걷고 센서로 지킴)와 같은 모양입니다. Phase 5에서 평가를 다시 정할 때까지의 임시 상태입니다 |
| B. (PLAN_58 1안) 팩토리를 배선해 운영에서 실제로 돌립니다 | `worker_main.py:117-122`에서 `golden_eval_runtime_factory`를 넘김, 팩토리가 `tenant_runtime.py:44`의 인자 8개(정책 제공자, 아티팩트 해석기, run 저장소, 센서 해석기, 추적기, 체크포인터, 궤적 저장소, 능력 서비스)를 모으는 조립 코드, 새 `capability_service`(`decide(ctx, observation)`)를 구현, 시험과 PG 시험 | 운영에서 골든 평가가 실제로 돌고 승급 증거가 서버에서 만들어집니다. 평가마다 모델 호출 비용이 들고 월 예산 원장에 걸립니다(최대 사례 수는 `GOLDEN_EVAL_MAX_CASES` 기본 5, `runtime.py:2927`) | 큼 | PLAN_70 Phase 4(`/tick` 에이전트 경로에 예산 원장 연결)와 Phase 5(매니저 에이전트와 평가)가 같은 조립 코드를 바꿉니다. 지금 옛 결정 서비스를 되살리면 Phase 5에서 다시 고쳐야 합니다 |
| C. (PLAN_58 3안) 그대로 둡니다 | 코드 변경 없음 | 운영 첫 기동부터 `/tick`이 매번 500을 내고 Cloud Scheduler가 재시도하며 알림이 계속 울립니다. 진짜 오류와 구별되지 않습니다. 응답은 계속 '구성됨'이라고 거짓 보고합니다 | 없음 | 운영 첫 기동(D-40 해소 시점)에 바로 문제가 됩니다. 시드 스크립트의 예외 처리가 영구히 필요합니다 |

### PLAN_70 Phase 5·P2-Q6과의 관계

- 직접 충돌은 없습니다. P2-Q6은 Langfuse 어댑터를 남긴다는 결정이고, 골든 평가의 실행기 `PostgresGoldenEvalRunner`는 별개 경로입니다. 다만 같은 '평가'를 다루므로 Phase 5에서 매니저 평가 세트를 설계할 때 세 가지를 함께 정해야 합니다. 첫째, 매니저의 품질을 Langfuse 평가 세트로 잴지(PLAN_70 위험 표의 대응). 둘째, 승급 증거를 지금처럼 골든 평가(PLAN_11 경로)로 만들지. 셋째, 골든 평가의 결정 서비스를 새 에이전트 경로 위에 다시 만들지 아니면 골든 평가 묶음(`tenant_runtime.py`, `golden_jobs.py`, `shadow_runtime.py`, `node_safety.py`)을 지울지.
- 따라서 A는 Phase 5 판단을 막지 않으면서 지금의 거짓 보고와 500만 정리합니다. B는 Phase 5 판단을 먼저 해 버리는 결과가 됩니다.

### 권고

- **A.** 근거는 세 가지입니다. 첫째, 운영 첫 기동 때부터 `/tick`이 매 분 500을 내는 상태는 알림을 무의미하게 만듭니다. 둘째, B는 지금 `src/`에 없는 결정 서비스를 새로 만들어야 하고, Phase 5가 같은 경로를 다시 바꿉니다. 셋째, 골든 평가는 현재도 운영에서 돌지 않으므로 A는 실제 동작을 바꾸지 않고 보고만 정직하게 합니다.
- 함께 정할 점이 하나 있습니다. 골든 평가를 요청하는 API(`enqueue_eval_run`)가 워커 없이 요청을 쌓는 것을 허용할지, 거절할지입니다. 쌓아 두면 나중에 워커를 켤 때 오래된 요청이 한꺼번에 실행됩니다. 거절(`평가 워커 없음`)이 안전합니다(추정).

### 결정 없이 먼저 할 수 있는 일

- 실패 시험을 먼저 쓸 수 있습니다. 예를 들어 '운영 모양(driver 없음, factory 없음)으로 만든 tick이 골든 오류를 내지 않고 `golden_eval_configured`가 거짓이며 skipped 사유를 보고한다'는 `test/integration/test_tick_runtime.py` 유형의 시험입니다. 현재 HEAD에서는 이 시험이 실패합니다(참으로 보고하고 오류를 냄). 이 시험은 '구성되지 않았는데 구성됐다고 보고하지 않는다'는 요구라서 A의 통과 기준이 되고, B를 택하면 factory를 넘기는 모양의 시험이 따로 필요합니다.
- 로그가 예외 타입만 남기는 문제(BUG-QA-002, `runtime.py:3278-3282`가 `type(exc).__name__`만 기록)는 결정과 무관하게 고칠 수 있습니다. 같은 `RuntimeError`가 어디서 났는지 로그만으로 알 수 없습니다.

### 확인과 추정

- 확인: `worker_main.py:117-122`가 factory를 넘기지 않음, 운영에서 `golden_configured`가 참이 되는 조건식, 골든 분기가 factory 없으면 매번 예외를 내고 `/tick`이 500을 냄, `capability_service` 구현이 `src/`에 없음, 웹이 골든 평가 API를 쓰지 않음, `test_tick_runtime.py:307`이 factory 주입 때 `golden_eval_configured is True`를 단언함(A에서도 유지됨).
- 추정: 승급 제안이 평가 기록 없이는 진행되지 않는다는 것은 `eval_promotion.py`의 질의를 읽은 결과이며 전 경로를 시험으로 확인하지 않았습니다. 운영에서 실제로 500이 나는 것은 코드상 추론입니다(운영 미기동). 시드·QA 보고서가 로컬에서 관찰한 증상과 같은 경로입니다.

## D-22 결제 웹훅

### 현재 상태 (HEAD `fbb25dc7`)

- 결제사는 토스페이먼츠로 확정되어 있습니다. 근거는 다음과 같습니다. B1 결정(2026-09-04)이 `src/infrastructure/drivers/payment_gateway.py:13-18`, `.env.example:299-300`, `src/infrastructure/composition/parts.py:1412-1417`, `docs/operations/REMAINING_WORK_20260903.md:237`에 적혀 있습니다. 코드의 벤더 표는 `VENDOR_TRANSPORTS = {"toss": ...}` 한 개뿐이고(`payment_gateway.py:236`), 다른 벤더명은 `UnknownPaymentVendor`로 조립 시점에 거부됩니다(`:239-250`). 구조는 벤더 중립이지만 다른 결제사를 연결하는 계획은 문서에서 찾지 못했습니다(`git grep`으로 PLAN_60, PLAN_62, PLAN_66, 운영 문서 확인).
- `verify_webhook_signature`는 HEAD에서 `src/infrastructure/drivers/payment_gateway.py:254-280`(옛 줄 254와 같음)에 있고, `src/` 호출은 0건이며 시험은 `test/unit/drivers/test_payment_gateway.py:255-~300`의 웹훅 서명 절(시험 4개 함수, 매개변수 5건 포함)뿐입니다. 이 시험 파일에는 `security`·`readiness` 표시가 없어 보안 기준선에 영향이 없습니다.
- 토스에는 쓸모가 없습니다. 토스 공식 문서(context7로 조회한 `docs.tosspayments.com` 요약)는 일반 결제 웹훅에 서명 헤더가 없어 결제 조회 API로 재확인하라고 하고, 지급대행·셀러 관련 웹훅만 `tosspayments-webhook-signature` 헤더의 HMAC SHA-256 서명을 쓴다고 설명합니다. 이 제품은 지급대행·셀러 기능이 없습니다. 레포 안의 같은 판단은 `src/infrastructure/drivers/toss_billing.py:22-23`, `.env.example:313-315`에 있고, 토스 전송은 웹훅 비밀을 읽지 않습니다(`toss_billing.py:172-176`). 지급대행 웹훅의 서명 형식(이 함수는 16진수 비교)이 같은지는 확인하지 못했습니다.
- 이 함수가 쓰는 설정 `PAYMENT_GATEWAY_WEBHOOK_SECRET`(`parts.py:1398`, 값 전달 `:1431-1434`)은 어느 배포 설정에도 공급자가 없습니다(`REMAINING_WORK_20260906.md:273` [secret-14]). 함수를 지우면 이 항목도 함께 해소됩니다.
- 결제 웹훅을 받는 route는 없습니다(`src/infrastructure/api/`에 결제 웹훅 파일 없음, 미완 항목 billing-3 `REMAINING_WORK_20260906.md:515-518`). 그 결과 점주가 토스 쪽에서 빌링키(자동결제용 카드 등록)를 지우거나(`BILLING_DELETED`) 결제 상태가 우리 밖에서 바뀌어도(`PAYMENT_STATUS_CHANGED`) 우리 `billing_subscriptions`는 낡은 값을 가집니다. 검증자는 이를 출시 차단이 아니라 청구 경로(billing-1) 뒤에 붙일 보강으로 판단했습니다(같은 항목의 '검증자 정정').
- 이미 있는 부분 보완 장치: 반복 청구 worker는 자신이 시작한 청구의 미확정 상태를 주문 조회 API로 대조합니다(`src/infrastructure/billing/collection_worker.py:232-265`, `docs/release/plan66/recurring-billing-worker.md`). 다만 이 worker를 주기 실행하는 Cloud Run Job은 아직 없습니다(D-50). 또 토스 전송에는 결제 조회 연산이 없어(`toss_billing.py`의 연산은 `issue`, `revoke`뿐) 웹훅 재조회 검증을 하려면 연산을 하나 더해야 합니다.

### 분류

- 바를 유지하되 질문을 둘로 가릅니다. ① 쓰지 않는 서명 함수를 지울지(작은 코드 정리), ② 결제 웹훅을 받는 기능을 언제 만들지(billing-3, 제품 일정). 목록은 둘을 한 항목으로 묶었습니다.

### 사용자에게 물을 질문

"결제사가 토스페이먼츠로 확정되어 있는데, 토스는 일반 결제 알림(웹훅)에 서명을 싣지 않아 지금 있는 서명 검사 함수는 쓸 일이 없습니다. 이 함수를 지워도 됩니까? 그리고 점주가 토스 쪽에서 카드 등록을 지우거나 결제 상태가 바뀌는 사건을 우리 쪽이 자동으로 알아채는 기능은 유료 청구를 시작하기 전에 만들 것입니까, 이후로 미룰 것입니까?"

### 선택지

| 선택지 | (가) 바뀌는 코드 범위 | (나) 점주·운영 영향 | (다) 작업 크기 | (라) 다른 계획과 충돌 |
|---|---|---|---|---|
| A. 서명 함수와 설정을 지우고, 웹훅 수신은 billing-3으로 남깁니다 | 삭제: `payment_gateway.py:254-280`(및 쓰지 않게 되는 `hmac` import `:42`), `test_payment_gateway.py`의 웹훅 서명 절, `parts.py:1398`·`:1431-1434`, `.env.example:313-315`, `toss_billing.py:172-176`의 주석, `test_toss_billing_transport.py:111-113`의 `webhook_secret` 입력. 문서: `REMAINING_WORK_20260906.md` secret-14를 해소로 표시, billing-3의 '이 함수는 토스에는 쓰이지 않는다' 문장을 '삭제함'으로 정정 | 점주에게 달라지는 것이 없습니다. 운영자는 공급자 없는 설정값 하나가 사라집니다. 카드 등록 삭제 같은 사건은 지금처럼 자동으로 알 수 없습니다 | 작음 | PLAN_70 Phase 2의 방침(호출처 없는 계약 함수를 지우고 이력에서 복원)과 같습니다. PLAN_66 BIL-03/04(반복 청구, 해지·환불)와 겹치지 않습니다 |
| B. 서명 함수를 지우고, 토스 방식(결제 조회 API로 재확인)의 웹훅 수신 route를 지금 만듭니다 | 새 `src/infrastructure/api/` route(공개 엔드포인트), `toss_billing.py`에 결제 조회 연산 추가(현재 `issue`, `revoke`뿐), 재전송 방어, `billing_subscriptions` 상태 반영(`BILLING_DELETED`를 어떤 상태로 둘지 제품 판단), 배포 설정(공개 경로, 토스 쪽 웹훅 URL 등록은 사람이 콘솔에서 함), 시험과 보안 시험 | 점주가 토스에서 카드 등록을 지우면 구독 상태가 자동으로 맞춰지고 다음 청구 실패를 미리 막을 수 있습니다. 공개 엔드포인트가 하나 늘어 공격 면이 커지므로 보안 검토가 필요합니다 | 중간에서 큼(문서 추정 1~2일, 위 항목을 더하면 더 큼) | billing-1(청구 경로), billing-2(연체 전이), billing-4(환불)와 상태 전이를 함께 설계해야 합니다. 새 GCP 계정 첫 배포(D-40) 전에 공개 route를 더하면 사람의 외부 조치(웹훅 URL 등록)가 늘어납니다. PLAN_70 매니저 일정과는 무관합니다 |
| C. 그대로 둡니다(다른 결제사를 연결할 때를 대비) | 코드 변경 없음. 머리 설명에 '토스는 쓰지 않음'을 적는 정도 | 달라지는 것이 없습니다. 공급자 없는 설정값과 쓰지 않는 함수가 남습니다 | 없음 | 호출처 없는 계약 함수를 남기는 일이라 Phase 2 방침과 어긋납니다. 이 함수는 센서 등재 대상도 아니어서 같은 질문이 다음 정리 때 다시 나옵니다 |

### 권고

- **A.** 근거는 세 가지입니다. 첫째, 결제사가 토스로 확정이고 다른 결제사 계획이 문서에 없습니다. 둘째, 토스의 일반 결제 웹훅은 서명이 없으므로 이 함수가 맞는 구현이 아닙니다(웹훅 수신을 나중에 만들 때도 재조회 방식을 씁니다). 셋째, 함수와 함께 공급자 없는 설정값(secret-14)도 정리됩니다. 다른 결제사를 연결하게 되면 그때 해당 결제사의 서명 방식에 맞춰 새로 쓰는 편이 맞고, 필요하면 git 이력에서 복원할 수 있습니다.
- 웹훅 수신 기능(B)은 이 결정과 분리해 billing-1 일정에 맞춰 정합니다. 유료 청구를 시작하는 시점에는 최소한 해지(`BILLING_DELETED`)를 어떻게 알아챌지 정해져 있어야 하므로, 그 시점 전에 B를 하거나 주기 대사(조회)로 대신하는 안을 선택해야 합니다.

### 결정 없이 먼저 할 수 있는 일

- 문서 정정(마 분류 성격)은 결정 없이 할 수 있습니다. `.env.example:313-315`와 secret-14 항목이 '토스는 이 값을 읽지 않는다'를 이미 적고 있는지 확인하고 `REMAINING_WORK_20260906.md:519`의 '검증자 정정'을 갱신하는 일입니다.
- 웹훅 수신 기능을 만들게 될 때를 위해, 토스 웹훅 이벤트 종류와 재조회 방법의 공식 문서를 한 번 더 확인해 두는 읽기 작업은 결정과 무관하게 할 수 있습니다(이번에 확인한 범위는 '일반 결제 웹훅에는 서명이 없다'까지입니다).

### 확인과 추정

- 확인: 벤더 결정 문서와 코드의 벤더 표, `verify_webhook_signature` 호출 0건과 시험 위치, 설정값의 공급자 부재, 결제 웹훅 route 부재, 토스 웹훅 서명 유무(공식 문서 요약으로 확인).
- 추정: `BILLING_DELETED`가 토스에서 실제로 보내는 이벤트인지와 그 재조회 방법은 레포의 서술을 따랐고 공식 문서에서 이벤트 목록을 끝까지 대조하지 않았습니다. 지급대행 웹훅 서명이 이 함수의 16진수 형식과 같은지는 확인하지 못했습니다. A에서 지울 때 `hmac`, `hashlib` import를 다른 코드가 쓰는지는 `payment_gateway.py:123`(`hashlib` 사용)만 확인했습니다.

## 조 전체 메모

### 항목 사이의 연결

- D-09와 D-14는 같은 파일과 같은 출시 게이트를 다룹니다. `release_gates.py:140-156`의 `autonomy_guardrail`(D-14 대상)이 `run_rule_policy.py`의 `unattended_guardrails_enforced`(D-09 대상)와 같은 개념의 사본이고, 출시 게이트 5행(`readiness_manifest.json:96,201,246,261,321`)이 두 항목에 걸쳐 있습니다. 두 항목을 같은 묶음으로 묻고 같은 PR 계열에서 고치는 것이 안전합니다.
- 보안 기준선(`test/harness/test_security_gate_scope.py:109-110`, 하한 228파일·956함수, 실측도 같음)에 미치는 합계는 다음과 같습니다. D-14 B안 5파일·7함수 감소, D-09 B안 1파일·2함수 감소, 합계 6파일·9함수 감소로 실측 222파일·947함수입니다. 실제 경로 시험을 보안 표시로 새로 더하면 감소 폭이 줄거나 사라집니다. 이 감소는 사용자 결정 P2-Q1(대상 코드와 같은 커밋에서 보안 표시 시험 삭제, 기준선 재고정과 이름 기록)이 정한 절차를 따릅니다.
- 출시 게이트 행(`readiness_manifest.json`)의 변경은 D-09와 D-14에서 모두 필요하고, 코딩 에이전트가 readiness 값을 바꾸는 것은 금지되어 있습니다(`docs/plans/PLAN_00_index.md:49`는 LAB-01 두 행에 대한 문구이며, `REMAINING_WORK_20260906.md`의 gate 항목은 같은 원칙으로 적습니다, 추정). 이 두 항목은 사용자의 명시 승인 또는 직접 수정을 전제로 해야 합니다.
- D-02, D-03, D-20은 모두 `/tick`을 만집니다. D-03 A안은 `tick_maintenance.py`에 단계를 더하고, D-20 A안은 같은 파일 군의 골든 분기를 고치며, D-02는 `/tick`의 하루 실행 한도 동작을 기술합니다. PLAN_70 Phase 4(`/tick` 에이전트 경로의 예산 원장 연결)와도 같은 조립 코드(`composition/runtime.py`)를 건드리므로 Phase 4 착수 전에 D-20을 먼저 정리하는 편이 충돌이 적습니다.

### 묶어서 묻는 순서 제안

PLAN_70 3.2는 한 번에 최대 4건씩 묻도록 정했습니다. 제안하는 순서는 다음과 같습니다.

1. 첫 묶음(4건): D-14, D-09, D-20, D-03. D-14와 D-09는 Phase 3.4가 '보안 항목을 먼저'로 정한 항목이고, D-20은 Phase 4 전에 정리해야 하며, D-03은 제품 약속(SPEC)이 걸려 있습니다.
2. 둘째 묶음(2건): D-02, D-22. 둘 다 권고가 '지움'이고 점주에게 달라지는 것이 없습니다.

### 결정과 별도로 따로 물을 질문

- 직원 연락에 '야간에는 보내지 않는다'는 규칙을 둘지(D-09에서 나옴, PLAN_70 Phase 7 RED 전). 현재 설계는 점주가 검토한 시간창만 지킵니다.
- 개인정보의 목적 외 이용 금지 규칙(`can_reuse_for_purpose`, D-14에서 나옴)을 제품 어디에서 강제할지. 법적 성격이 있어 단순 삭제 대상으로 보지 않는 편이 안전합니다.
- 점주가 한 번에 거는 '전체 자동 실행 중지'가 필요한지. 상세 기획 문서는 요구하지만(`내가게매니저_Agentic_기능_사용자경험_상세기획_v1.0.md:914-915`) 지금 확인된 것은 자동화별 끄기와 테넌트 서비스 주체 폐기뿐입니다.

### 이 조사에서 발견해 다른 분류로 넘기는 것

- 마(문서·표시 정정) 후보: `src/infrastructure/composition/runtime.py:176-179`의 '월 누적으로 막는 자리는 아직 없다'는 낡은 주석(월 예산 원장이 `spend_ledger.py:116`에서 예약합니다). `docs/plans/PLAN_06_crosscutting.md:216`이 선언 표 시험을 '무인 run에 가드 4종 100% 적용'의 증거로 체크한 문구. `REMAINING_WORK_20260906.md:607`, `:517-519`, `:273`의 D-02, D-22, secret-14 상태 갱신.
- 가(코드 결함) 후보: `runtime.py:3278-3282`가 골든 평가 실패 때 예외 타입 이름만 로그에 남김(BUG-QA-002). `api/control_plane.py:156-175`의 월 비용 칸이 월 예산 원장을 읽지 않고 '조회 불가'로 고정(추정, 확인 필요).
- 같은 모양의 다른 항목: `test/unit/deploy/test_deploy_contract_reach.py:126`이 '출시 게이트 2개가 미배선 함수 위에 서 있음'을 고정만 하고 있어, D-14의 결정을 그쪽에도 같은 방식으로 적용할지 함께 정해야 합니다.

### 읽기 전용 조사에서 쓴 방법

- 코드는 `git grep -n -w`로, 보안 기준선은 `test_security_gate_scope.py`의 `_contributors()`를 AST만 읽는 방식으로 실행해 실측했습니다(시험 실행 없음). 토스 웹훅 서명 유무는 공식 문서 요약(context7)으로 확인했습니다.
- 시험 이름과 머리 설명으로만 대조한 '실제 시험이 사본과 같은 규칙을 잰다'는 판단(D-14)은 추정입니다. 단언 한 줄씩 비교는 하지 않았습니다.
