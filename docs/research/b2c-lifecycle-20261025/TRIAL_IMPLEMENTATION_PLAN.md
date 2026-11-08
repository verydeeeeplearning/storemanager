# Implementation Plan: B2C 14일 체험(조합 B)

**Status**: 승인됨(2026-10-26), 착수 전
**Started**: 2026-10-26
**Last Updated**: 2026-10-26

**문서 위치**: 이 계획은 지금 기본 폴더의 연구 자료 폴더에 있습니다. 2026-10-26 사용자가 승인했으므로, 착수 전에 코드가 있는 W 작업 트리의 `docs/plans/PLAN_73_b2c_trial_lifecycle.md`로 옮기고, `docs/plans/PLAN_00_index.md` §1.1에 행을 추가합니다. W의 `test/harness/test_plans_are_registered.py`가 레지스트리에 없는 계획서를 실패로 처리하므로, 파일을 옮길 때 행도 함께 추가해야 합니다. 번호는 옮기는 시점에 비어 있는 번호로 정합니다.

**CRITICAL INSTRUCTIONS**: 각 단계를 마친 뒤 다음을 수행합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 게이트 항목이 모두 통과했는지 확인합니다.
4. "Last Updated" 날짜를 갱신합니다.
5. Notes 절에 배운 점과 계획과 달라진 점을 기록합니다.
6. 그다음 단계로 넘어갑니다.

게이트를 건너뛰거나 실패한 검사를 둔 채 다음 단계로 넘어가지 않습니다.

## Overview

### Feature Description

이 계획은 1인 점주 대상 B2C 체험을 실제로 운영할 수 있게 만드는 구현 계획입니다. 근거는 같은 폴더의 진단과 결정 기록입니다.

| 문서 | 내용 |
|---|---|
| [REPORT.md](REPORT.md) | 가입부터 해지·복귀까지의 lifecycle 진단 |
| [DECISION_D1-D3.md](DECISION_D1-D3.md) | 조합 B 채택 기록(2026-10-25) |
| [TRIAL_POLICY_B.md](TRIAL_POLICY_B.md) | T1~T6 확정 기록(2026-10-25) |
| [FOLLOWUP_CHECKS.md](FOLLOWUP_CHECKS.md) | 비용 추정, 새로 찾은 막힘 2가지, 법무 질문, 남은 측정 |

사용자가 확정한 내용은 다음과 같습니다.

| 항목 | 확정 내용 |
|---|---|
| 조합 B | 14일 기간 체험입니다. 영구 무료 등급은 아직 두지 않습니다. 체험 중에는 전체 기능을 비용 상한과 함께 열고, 첫 업무를 안내합니다. 결제하지 않아도 체험 중에 매장을 확정할 수 있습니다. |
| T1 체험 비용 상한 | 체험 기간 누적 모델 비용 상한을 둡니다. 잠정값은 1,000원이고, 비싼 업무는 횟수를 따로 제한합니다. 상한에 닿으면 모델을 쓰는 업무만 멈춥니다. 점주에게 원 단위 금액은 보여 주지 않고, 80%에서 미리 안내합니다. |
| T2 체험 매장 수 | 체험 중 확정할 수 있는 매장은 1곳입니다. 두 번째 매장은 등록과 위치 확인까지 할 수 있고, 확정은 결제 뒤에 합니다. |
| T3 외부 효과 | 체험 중에는 점주가 건마다 승인한 외부 효과만 실행합니다. 승인 없이 실행하는 지속 위임은 결제 뒤에 엽니다. 발주는 기존 승인 규칙을 그대로 따릅니다. |
| T4 체험 종료 처리 | 결제하지 않고 체험이 끝나면 읽기 전용으로 바꿉니다. 모든 예약은 일시정지하고, 결제한 뒤 점주가 확인한 항목만 재개합니다. 자료는 90일 보존한 뒤 예고하고 삭제합니다. 보존 기간은 법무 확인 대상입니다. |
| T5 종료 안내 | 가입 직후, 종료 3일 전, 1일 전, 종료 당일, 삭제 14일 전과 3일 전에 안내합니다. 채널은 이메일과 앱 안 알림입니다. 카카오에서 이메일을 받지 못하면 매장 등록 때 연락 이메일을 받습니다. |
| T6 첫 업무 | 첫 업무는 하루 매출과 재료비 2개 숫자로 마진을 확인하는 업무입니다. 결과를 보여 준 뒤 매일 마감 후 확인하는 예약 업무로 저장하도록 제안합니다. |

2026-10-25 확인에서 이 결정을 그대로 구현할 수 없게 막는 문제 2가지를 찾았습니다.

1. **테넌트 정책이 없습니다.** 카카오로 가입하면 `tenants`와 `users` 행만 생기고 `tenant_policies` 행은 생기지 않습니다(`src/infrastructure/api/onboarding.py:1750-1775`). 매니저 실행 정책은 이 행이 없으면 실행을 거부하고(`src/infrastructure/policy/postgres_policy_provider.py:243-251`), 하루 실행 횟수 검사는 상한을 0으로 읽습니다(`src/infrastructure/runtime/tenant_quota.py:54-59`). 따라서 혼자 가입한 점주는 운영자가 정책을 넣기 전까지 매니저를 실행할 수 없을 가능성이 큽니다. 실제 가입 경로로 실행해 보지는 않았습니다.
2. **하루 합계 입력 경로가 없습니다.** 마진 업무는 메뉴별 판매 수량과 메뉴 원가로 계산하고(`src/infrastructure/api/finance.py:565-595`), 업무 흐름은 항상 전날 자료를 읽습니다(`src/infrastructure/runtime/store_workflow_engine.py:379`, `src/domain/services/store_workflow_schedule.py:74`). 숫자 2개 입력은 모의 실행 화면에만 있고 저장되지 않습니다(`web/components/StoreWorkflowSimulation.tsx:22-24`).

### 이 계획에서 하지 않는 일

- 가격(D4)을 정하지 않습니다. 안내 문구의 요금과 유료 기본 정책 값은 가격이 정해진 뒤에 넣습니다.
- 유료 해지(`CANCELLED`)와 연체(`PAST_DUE`)의 처리는 바꾸지 않습니다. 해지 뒤 보존 규칙은 진단 문서 D8·D9에서 따로 정합니다.
- 엑셀·CSV 내려받기를 만들지 않습니다. 읽기 전용 기간에는 기존 자료 반환을 씁니다. 형식 개편은 D9에서 정합니다.
- 상시 worker의 클라우드 배포와 경보를 만들지 않습니다. 이 계획은 로컬 worker로 예약 실행을 검증합니다.
- 실제 이메일 발송 공급자를 연결하지 않습니다. 발송 포트와 대역까지만 만듭니다.
- 카카오 비즈 앱 전환과 동의항목 설정은 사람이 개발자 콘솔에서 합니다.
- 대화로 말한 숫자를 저장하는 매니저 도구는 만들지 않습니다. 후속 후보로 남깁니다.
- 실제 모델을 호출하지 않습니다. 모델 호출이 필요한 측정(M1~M4)은 사용자가 범위와 예산을 따로 승인해야 합니다.

### Success Criteria

- [ ] 카카오로 가입한 점주가 운영자 개입 없이 매니저를 실행할 수 있습니다. 가입 트랜잭션 안에서 체험용 테넌트 정책이 생깁니다.
- [ ] 결제하지 않은 점주가 매장 1곳을 확정하고, 체험 기간 동안 유료 기능(F05~F08, F10)을 포함한 전체 기능을 쓸 수 있습니다. 두 번째 매장의 확정은 거부되고 결제 안내를 받습니다.
- [ ] 체험 누적 모델 비용이 상한을 넘지 않습니다. 달력 월이 바뀌는 체험, 동시 요청, 매장이 정해지기 전 호출에서도 같습니다. 점주 화면에는 원 단위 금액이 나오지 않습니다.
- [ ] 체험 중 직원이나 외부에 영향을 주는 행동은 건별 승인 기록 없이 실행되지 않습니다.
- [ ] 결제하지 않고 체험이 끝나면 기록 열람과 자료 반환만 할 수 있습니다. 기본 자동화, 업무 흐름 예약, 아침 점검이 모두 멈추고, 결제 뒤 점주가 고른 항목만 재개됩니다.
- [ ] 점주가 매장 확정 직후 매출과 재료비 2칸을 입력하면 마진, 마진율, 계산 근거를 봅니다. 이어서 '매일 마감 후 확인' 예약을 저장할 수 있고, 예약 실행은 같은 날 자료를 읽습니다. 자료가 없으면 결과를 보류하는 대신 점주에게 입력을 요청합니다.
- [ ] 정해진 6개 시점의 안내가 앱 안 알림으로 한 번씩 발송되고, 이메일 발송 요청이 대역에 한 번씩 기록됩니다.
- [ ] `pnpm run verify:full`이 통과하고, 가입부터 결제 후 재개까지의 핵심 흐름을 Playwright 대역 브라우저 검사로 확인합니다.

## Architecture Decisions (Clean Architecture)

### Layer Mapping for This Feature

| Layer | Components | Responsibility |
|---|---|---|
| Domain | 새 `services/trial_access.py`(접근 수준 계산), 새 `services/trial_policy.py`(체험 정책 기본값, 사용량 안내 수준), 새 `services/trial_end.py`(일시정지·재개 대상, 보존 기한), 새 `services/trial_notices.py`(안내 시점), 새 `entities/daily_margin_total.py`(하루 합계와 마진 계산), `services/feature_gate.py`(읽기·쓰기 구분), `entities/store_workflow.py`·`services/store_workflow_schedule.py`(합계 자료원, 영업일 규칙) | 외부 의존 없는 체험 규칙과 계산 |
| Application | 하루 합계 기록·수정·조회 use case, 체험 종료 처리·재개 use case, 안내 발송 use case | 포트만 사용해 저장과 발송을 조율 |
| Ports | 새 하루 합계 저장소 포트, 새 체험 종료 기록 포트, 새 안내 원장 포트, 새 이메일 발송 포트(`src/domain/interfaces/ports/` 패키지와 `__init__.py` 재수출) | 계약 우선. `test/unit/domain/test_runtime_contracts.py`와 같은 변경에서 갱신 |
| Infrastructure | 마이그레이션(0380부터, 시작 시 번호 확인), PG 어댑터, `onboarding.py`(가입 정책·매장 확정), `feature_entitlements.py`, `model/monthly_budget.py`(체험 누적 상한), `automation_provisioning.py`, 업무 흐름 엔진·worker, FastAPI 라우트, 이메일 발송 대역 | 저장, RLS, 잠금, 실행 시점 재확인 |
| Presentation | `web/` BFF 라우트, 첫 업무 화면, 체험 사용량·종료 배너(`GraceBanner.tsx`), 재개 확인 화면, 연락 이메일 입력, 로그인 콜백 오류 구분 | 점주 화면과 안내 문구 |

### Key Decisions

| Decision | Rationale | Trade-offs |
|---|---|---|
| 체험 상태는 저장하지 않고, 요청마다 가입 시각(`tenants.created_at`)·결제 상태·서버 시계로 계산합니다. | 기존 체험 화면의 지연 평가(`onboarding.py:553-575`)와 같은 방식입니다. 클라이언트 시계를 믿지 않고, 종료 시각에 별도 작업이 실행되지 않아도 판정이 맞습니다. | 예약 일시정지처럼 종료 시점에 한 번 해야 하는 처리는 따로 기록해야 합니다(3단계). |
| 접근 수준을 체험(`TRIAL`), 유료(`PAID`), 읽기 전용(`READ_ONLY`) 3가지로 정의하고, 기능 판정에 읽기·쓰기 구분을 추가합니다. | 지금 판정은 기능 단위로 열림·잠김만 답합니다(`feature_gate.py:96-114`). T4의 읽기 전용은 같은 기능 안에서 조회와 입력·실행을 나눠야 합니다. | 기능 판정을 부르는 쓰기 경로마다 '쓰기'임을 명시해야 합니다. 빠뜨린 경로를 찾는 대조 테스트가 필요합니다. |
| 체험 비용 상한은 테넌트 단위의 체험 기간 누적으로 셉니다(확인 필요 1). | 체험 중 확정 매장은 1곳이고(T2), 매장 확정 전 대화처럼 매장 ID가 없는 호출에도 비용이 나갑니다. 매장 단위로 세면 그 호출이 빠집니다. | T1의 '매장별'과 세는 단위가 다릅니다. 결제 뒤 다매장 운영에는 영향이 없습니다. |
| 체험 상한 검사는 기존 월 예산 예약 함수(`monthly_budget.py:39`) 안에서 같은 트랜잭션으로 합니다. | 코드 주석은 이 함수의 월 잠금을 실행 안의 호출과 실행 밖의 호출이 함께 지나는 유일한 직렬화 지점으로 설명합니다(`monthly_budget.py:96-99`). 같은 자리에서 검사해야 우회 경로가 생기지 않습니다. 모든 모델 호출이 실제로 이 함수를 지나는지는 2단계 시작 때 호출처를 전수 확인합니다. | 체험 기간이 두 달에 걸칠 수 있으므로 월 잠금과 별도로 테넌트 체험 잠금이 필요합니다. 두 잠금의 획득 순서를 고정해 교착을 막습니다. |
| 예약 일시정지는 기존 상태값을 씁니다. 기본 자동화는 `automation_registry.enabled`, 업무 흐름은 `store_workflows.state='paused'`, 아침 점검은 설정 상태 `ON`입니다. 체험 종료로 멈춘 항목만 새 기록 표에 이전 상태와 함께 남깁니다. | 새 상태를 만들지 않아 기존 화면과 실행기가 그대로 이해합니다. 기록 표가 있어야 결제 뒤 '체험 종료로 멈춘 것'만 재개 후보로 보여 줄 수 있습니다. | 점주가 직접 멈춘 항목과 구분하는 규칙을 테스트로 고정해야 합니다. |
| 실행기는 일시정지 기록과 관계없이 실행 직전에 접근 수준을 다시 확인합니다. | 일시정지 처리가 늦거나 실패해도 결제하지 않은 매장에 모델 비용이 나가지 않게 합니다. | 같은 확인이 실행기 3곳(자동화, 업무 흐름 worker, 아침 점검)에 들어갑니다. |
| 하루 합계는 메뉴 단위 자료와 다른 표에 저장하고, 업무 흐름이 읽을 자료원을 정의에서 명시적으로 고릅니다. | 메뉴 단위 계산과 합계 계산을 자동으로 바꿔 쓰면, 같은 날 두 값이 다를 때 어느 값이 쓰였는지 설명할 수 없습니다. | 첫 업무용 템플릿을 하나 더 둡니다. 메뉴 단위로 옮겨 가려면 점주가 업무 흐름을 바꿔야 합니다. |
| 영업일 규칙은 업무 흐름 예약 설정에 '당일·전날'을 추가합니다. 기존 업무 흐름의 기본값은 전날로 유지합니다. | 이미 저장된 업무 흐름의 동작이 바뀌지 않습니다. 첫 업무 템플릿만 당일을 씁니다. | 수동 실행과 예약 실행이 같은 규칙을 쓰도록 두 곳을 함께 바꿔야 합니다. |
| 이메일 발송은 포트와 대역으로 먼저 만듭니다. 실제 공급자 연결은 공급자를 정한 뒤에 합니다. | 공급자 선정은 제품 결정이고 아직 정하지 않았습니다. 안내 시점과 원장은 공급자와 관계없이 검증할 수 있습니다. | 출시 전에 실제 어댑터와 도달 검증이 추가로 필요합니다. |
| 보존 기한과 삭제 예고는 구현하되, 실제 삭제 실행은 법무 확인 전까지 기본 꺼짐으로 둡니다. | 90일 보존은 법무 확인 대상입니다. 삭제는 되돌릴 수 없습니다. | 법무 확인 전에는 기한이 지나도 자료가 남습니다. |
| 설계 결정 [D1] '매장 확정 = 결제'는 B2C에서 대체됐다고 설계 문서에 기록합니다. | `commit_store`의 주석과 설계 문서 `31` §2가 [D1]을 근거로 듭니다(`onboarding.py:882-887`). 근거 문서를 고치지 않으면 다음 작업자가 이전 규칙으로 되돌릴 수 있습니다. | 없음 |

### 승인 때 확인할 항목

아래 6가지는 T1~T6을 구현하면서 새로 정해야 하는 세부입니다. 2026-10-26 사용자가 6가지 모두 제안대로 승인했습니다.

| # | 항목 | 제안 | 이유 |
|---|---|---|---|
| 1 | 체험 비용 상한의 단위 | 테넌트 단위로 셉니다. 매장 ID가 없는 호출도 포함합니다. | 위 Key Decisions 3행 |
| 2 | 지원사업 조사의 체험 허용 횟수 | 측정(M2) 전까지 0회로 둡니다. 체험 계정의 지원사업 조사 기본 자동화는 등록하되 꺼 둡니다. | T6에서 '측정한 뒤에 연다'고 정했습니다. 켜 두면 매주 실행을 시도하다 거부됩니다. |
| 3 | 체험 중 지속 위임의 범위 | 직원이나 외부로 연락이 가는 위임만 결제 뒤에 엽니다. 현재 위임 4종 가운데 직원 업무 자동 배정은 직원 알림이 따라올 수 있어 이 대상으로 봅니다. 제안 접수(F03·F05·F06)와 재고 배분 기록(F07)은 체험 중에도 허용합니다. | T3은 외부 효과에 대한 결정입니다. 직원 알림이 실제로 발송되는지는 1단계 시작 때 코드로 확인합니다. |
| 4 | 읽기 전용 기간의 자료 내려받기 | 기존 자료 반환(JSON)을 씁니다. | 엑셀·CSV는 D9에서 정합니다. |
| 5 | 첫 업무 예약의 실행 시각 | 예약 제안 화면에서 마감 시각을 묻고, 기본값은 22:00으로 둡니다. | 현재 업무 흐름 화면 기본값 18:00은 저녁 영업 매장의 마감 전입니다. 22:00은 판단에 따른 제안값입니다. |
| 6 | 체험 기본 정책의 하루 실행 횟수 | 잠정값 30회로 둡니다. | 비용 상한과 별도로 반복 실행을 막는 값입니다. 측정 근거가 없는 제안값이며, M1 측정 뒤 다시 정합니다. |

## Dependencies

### Required Before Starting

- [x] 사용자가 이 계획과 '승인 때 확인할 항목' 6가지를 승인했습니다(2026-10-26).
- [ ] 계획서를 W 작업 트리 `docs/plans/`로 옮기고 `PLAN_00_index.md` §1.1에 행을 추가합니다. 2026-10-26 확인 때 W에서 다른 세션의 `pnpm run verify:full`(`uv run pytest test`)이 실행 중이었습니다. 이 검사는 `docs/plans/`를 읽으므로, 검사가 끝난 뒤에 옮깁니다. `PLAN_00_index.md`에도 아직 커밋하지 않은 다른 작업의 수정이 있으므로, 행을 추가하기 전에 그 내용을 확인합니다.
- [ ] 각 단계 시작 전에 W의 전체 검사 입력 고정·실행 상태를 확인합니다. 실행 중인 검사가 있으면 그 입력 소스를 바꾸지 않습니다.
- [ ] 각 단계 시작 전에 PLAN_72 작업과 겹치는 파일이 있는지 `git status`로 확인합니다. 특히 5단계는 업무 흐름 파일(`store_workflow*.py`, 업무 흐름 엔진, `StoreWorkflow*` 화면)을 바꾸므로 PLAN_72가 끝난 뒤 시작합니다.
- [ ] 마이그레이션 번호는 단계 시작 시점의 최신 번호 다음을 씁니다. 2026-10-26 기준 최신은 `0379_store_workflow_decision_steps.sql`입니다.

### 다른 결정·작업에 기대는 부분

| 항목 | 영향 단계 | 결정 전 처리 |
|---|---|---|
| 가격(D4) | 2단계 유료 기본 정책, 6단계 안내 문구 | 안내에는 결제 방법만 넣고 요금은 넣지 않습니다. 결제 뒤 정책은 지금처럼 관리자 API 값을 씁니다. |
| 법무 확인(FOLLOWUP_CHECKS §6 L1~L6) | 3단계 보존 기간·삭제, 6단계 연락 이메일 수집·국외 이전·광고성 정보 경계 | 실제 삭제는 꺼 둡니다. 연락 이메일 수집 화면은 기능 플래그로 닫아 두고, 안내 내용은 거래 안내로 한정합니다. |
| 카카오 비즈 앱 전환(사람이 콘솔에서) | 6단계 카카오 이메일 미리 채우기 | 직접 입력만 받습니다. |
| 이메일 발송 공급자 선정 | 6단계 실제 발송 | 앱 안 알림만 실제로 보내고, 이메일은 대역에 기록합니다. |
| 상시 worker 클라우드 운영 | 5단계 예약 실행의 실제 운영 | 로컬 worker로 검증합니다. 출시 전 별도 작업이 필요합니다. |
| 인증 이전(PLAN_63) | 6단계 이메일 출처 | 현재 Supabase 기준으로 만들고, 이전할 때 어댑터를 바꿉니다. |
| 모델 호출 측정 M1~M4(예산 승인 필요) | 2단계 상한 확정값, 지원사업 조사 허용 횟수, 하루 실행 횟수 | 잠정값(1,000원, 0회, 30회)을 설정값으로 두고 측정 뒤 바꿉니다. |

### External Dependencies

- 새 패키지를 추가하지 않습니다. 설치본 LangGraph·LangChain·Deep Agents를 그대로 씁니다.

## Test Strategy

**TDD Principle**: 테스트를 먼저 쓰고, 통과시키는 최소 구현을 합니다.

| Test Type | Coverage Target | Purpose |
|---|---|---|
| Unit Tests | domain 90% 이상 | 접근 수준, 판정, 정책 기본값, 사용량 안내 수준, 일시정지·재개 대상, 보존 기한, 안내 시점, 하루 합계 계산, 영업일 규칙 |
| Integration Tests | 핵심 경로 | 실제 PG에서 가입 정책 생성, 체험 상한의 월 경계·동시성, 매장 확정 동시 요청, 일시정지 멱등성, RLS, 안내 원장 멱등성 |
| Harness Tests | 등록부 | 반환·파기 분류, 알림 주제 목록과 DB CHECK, 라우트 기능 플래그 매핑, 쓰기 경로의 판정 누락 |
| Web Tests | 화면 계약 | vitest와 Playwright 대역 브라우저 검사 |
| Real-model Check | 없음 | 이 계획은 실제 모델을 호출하지 않습니다. 측정 M1~M4는 별도 승인 뒤 진행합니다. |

시간이 걸리는 경계는 반드시 테스트합니다. 한국 시간 00:00 전후, 체험 종료일 당일, 달력 월이 바뀌는 날이 대상입니다. 시각은 DB 시계 또는 주입한 시계로만 정하고, 실행 기기의 시간대에 기대지 않습니다.

## Implementation Phases

### Phase 1: 체험 접근 수준과 매장 확정
**Goal**: 결제하지 않은 점주가 체험 중 매장 1곳을 확정하고 전체 기능을 씁니다. 체험이 끝나면 판정이 읽기 전용으로 바뀝니다. 직원이나 외부로 연락이 가는 지속 위임은 결제 뒤에 엽니다.
**Status**: Pending
**예상 시간**: 4시간

#### RED: Write Failing Tests First
- [ ] Test 1.1: 접근 수준 계산. 결제 활성이면 `PAID`, 종료일(`dday`) 한국 시간 00:00 전이면 `TRIAL`, 그 뒤이고 결제 전이면 `READ_ONLY`입니다. 시간대 정보가 없는 시각은 거부합니다.
  - File(s): 새 `test/unit/domain/test_trial_access.py`
- [ ] Test 1.2: 기능 판정. 체험 중 확정 매장은 유료 기능도 열립니다. 읽기 전용에서는 조회는 열리고 입력·실행은 `trial_ended_read_only` 사유로 잠깁니다. 유료와 F09(항상 열림), 미확정 매장의 판정은 지금과 같습니다.
  - File(s): `test/unit/domain/test_feature_gate.py`
- [ ] Test 1.3: 매장 확정 규칙. 체험 중이고 확정 매장이 없으면 허용합니다. 체험 중 이미 1곳이 있으면 `trial_store_limit`으로 거부합니다. 읽기 전용이면 `payment_required`로 거부합니다. 같은 계정에서 두 매장을 동시에 확정하면 1곳만 성공합니다.
  - File(s): `test/unit/domain/test_onboarding_entities.py`, `test/integration/test_store_commit_billing_lifecycle_pg.py`
- [ ] Test 1.4: 지속 위임 경계. 결제 전에는 직원 업무 자동 배정 위임의 허용 판을 만들 수 없습니다. 이미 있는 허용 판도 결제 전에는 적용하지 않습니다(체험 종료 뒤 포함). 제안 접수와 재고 배분 기록 위임은 그대로 허용합니다.
  - File(s): 위임 규칙 단위 테스트(`operating_instruction`, `standing_acceptance` 관련 파일, 시작 시 경로 확인)
- [ ] Test 1.5: 화면의 잠금 표시. 읽기 전용 사유가 새 잠금 종류로 표시되고, 결제 안내로 연결됩니다.
  - File(s): `web/lib/entitlements.test.ts`
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 1.6: `src/domain/services/trial_access.py`에 접근 수준 계산을 둡니다. 체험 기간은 기존 `GracePolicy`(`src/domain/services/grace_period.py:42-69`)를 그대로 씁니다.
- [ ] Task 1.7: `evaluate_store_feature_access`(`feature_gate.py:96-114`)가 접근 수준과 '읽기·쓰기'를 받도록 바꾸고, `_LOCK_KIND`에 읽기 전용을 추가합니다.
- [ ] Task 1.8: `store_feature_decision`(`src/infrastructure/api/feature_entitlements.py:10-41`)과 `entitlements`(`onboarding.py:581`)가 가입 시각을 함께 읽어 같은 계산을 쓰게 합니다.
- [ ] Task 1.9: `commit_store`(`onboarding.py:882-887`)를 새 확정 규칙으로 바꿉니다. 확정 매장 수는 `FOR UPDATE` 잠금 안에서 셉니다. 과금 매장 수 계산(`_billable_count`, `:950`)은 바꾸지 않습니다.
- [ ] Task 1.10: 위임 허용 판 생성과 적용 경로에 결제 상태 확인을 추가합니다(`src/infrastructure/persistence/standing_delegation.py` 등).
- [ ] Task 1.11: 설계 결정 [D1] 개정 기록과 설계 문서 `31` §2 흐름도를 고칩니다.

#### REFACTOR: Clean Up Code
- [ ] Task 1.12: 판정 사유 문자열을 상수로 모으고, 서버와 웹의 사유 목록을 대조하는 테스트를 둡니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, `pnpm run verify:static`, `test/harness/test_clean_arch_boundaries.py`
- [ ] 기존 유료 경로 회귀: 결제 활성 매장의 판정과 확정이 이전과 같습니다.
- [ ] 쓰기 경로 대조: 기능 판정을 부르는 쓰기 API가 모두 '쓰기'로 판정을 요청합니다.

### Phase 2: 체험 테넌트 정책과 비용 상한
**Goal**: 가입하면 체험 정책이 생겨 운영자 개입 없이 매니저를 실행합니다. 체험 누적 모델 비용이 상한을 넘지 않고, 점주는 사용량 안내를 받습니다.
**Status**: Pending
**예상 시간**: 4시간

#### RED: Write Failing Tests First
- [ ] Test 2.1: 체험 정책 기본값. 허용 모델은 운영 기본 모델 1종이고, 허용 도구는 체험에서 여는 업무의 도구 목록이며, 하루 실행 횟수는 0보다 크고, 승인 대기 시간은 허용 범위 안입니다.
  - File(s): 새 `test/unit/domain/test_trial_policy.py`
- [ ] Test 2.2: 사용량 안내 수준. 80% 미만은 안내 없음, 80% 이상은 '얼마 남지 않음', 100% 이상은 '모두 사용'입니다. 화면으로 나가는 값에 원 단위 금액이 없습니다.
  - File(s): 같은 파일
- [ ] Test 2.3: 가입 트랜잭션이 테넌트 정책 행을 함께 만듭니다. 동시 가입으로 되돌릴 때(`AlreadyProvisioned`) 정책 행도 남지 않습니다. 정책 행이 없는 기존 가입 테넌트는 보충됩니다.
  - File(s): `test/integration/test_onboarding_api_pg.py`
- [ ] Test 2.4: 새로 가입한 테넌트로 매니저 실행 정책을 만들 수 있고(`tenant policy is not configured` 없음), 하루 실행 횟수 검사가 0이 아닌 상한을 읽습니다.
  - File(s): `test/integration/test_agent_run_factory_pg.py` 또는 새 통합 테스트
- [ ] Test 2.5: 체험 누적 상한. 10월 25일 가입, 11월 2일 호출이면 10월 사용량도 합산합니다. 매장 ID가 없는 호출을 포함합니다. 상한 근처의 동시 예약은 하나만 통과합니다. 같은 요청의 재전송은 중복으로 처리합니다. 결제 활성 테넌트는 체험 상한을 적용받지 않고 월 예산은 그대로 적용받습니다. 읽기 전용 테넌트의 모델 호출은 모두 거부합니다.
  - File(s): 새 `test/integration/test_trial_model_budget_pg.py`
- [ ] Test 2.6: 지원사업 조사 제한. 체험 중 허용 횟수가 0이면 실행 예약을 거부합니다. 체험 계정의 지원사업 조사 기본 자동화는 꺼진 상태로 등록됩니다.
  - File(s): `test/unit/domain/test_default_automations.py`, 기본 자동화 등록 통합 테스트
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 2.7: `src/domain/services/trial_policy.py`에 체험 정책 기본값과 사용량 안내 수준 계산을 둡니다. 잠정값(1,000원, 지원사업 조사 0회, 하루 30회)은 설정값으로 둡니다.
- [ ] Task 2.8: 마이그레이션으로 `tenant_policies`에 체험 상한 열(체험 모델 비용 상한, 고비용 업무 허용 횟수)을 null 허용으로 추가합니다. null이면 체험 상한을 적용하지 않습니다. 정책 행이 없는 기존 가입 테넌트의 보충도 같은 변경에 넣습니다.
- [ ] Task 2.9: `_create`(`onboarding.py:1750-1775`)가 같은 트랜잭션에서 체험 정책 행을 넣습니다.
- [ ] Task 2.10: `reserve_monthly_budget_from_cursor`(`monthly_budget.py:39`)에 체험 기간 누적 검사를 추가합니다. 테넌트 체험 잠금을 월 잠금보다 먼저 얻습니다.
- [ ] Task 2.11: 체험 상태 응답(`OnboardingStatusDTO`)에 사용량 안내 수준을 추가하고 OpenAPI 타입을 다시 생성합니다(`uv run python scripts/generate_openapi_types.py`).
- [ ] Task 2.12: `GraceBanner.tsx`에 '체험 사용량이 얼마 남지 않았습니다', '결제하면 바로 이어서 쓸 수 있습니다' 안내를 추가합니다.
- [ ] Task 2.13: `automation_provisioning.py:194`가 체험 계정의 지원사업 조사 자동화를 꺼진 상태로 등록합니다.

#### REFACTOR: Clean Up Code
- [ ] Task 2.14: 체험 정책 값의 출처를 한 곳으로 모읍니다. 가입 경로와 보충 경로가 같은 함수를 씁니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, `pnpm run verify:static`, OpenAPI 드리프트 검사, `pytest -m security` 중 정책 관련 테스트
- [ ] 잠금 순서 검토: 체험 잠금과 월 잠금을 얻는 모든 경로가 같은 순서입니다.

### Phase 3: 체험 종료 처리
**Goal**: 결제하지 않고 체험이 끝나면 읽기 전용으로 바뀌고 모든 예약이 멈춥니다. 결제 뒤 점주가 확인한 항목만 재개합니다. 보존 기한을 기록하고 삭제 전에 예고합니다.
**Status**: Pending
**예상 시간**: 4시간

#### RED: Write Failing Tests First
- [ ] Test 3.1: 일시정지·재개 대상 계산. 켜진 기본 자동화, 운영 중인 업무 흐름, 켜진 아침 점검이 일시정지 대상입니다. 재개 후보는 체험 종료로 멈춘 항목뿐이고, 점주가 직접 멈춘 항목은 포함하지 않습니다.
  - File(s): 새 `test/unit/domain/test_trial_end.py`
- [ ] Test 3.2: 보존 기한. 종료일부터 90일(설정값)이고, 삭제 예고는 기한 14일 전과 3일 전입니다.
  - File(s): 같은 파일
- [ ] Test 3.3: 종료 처리를 두 번 실행해도 기록이 한 벌입니다. 동시에 실행해도 같습니다. 이전 상태를 기록합니다. 다른 테넌트의 기록은 보이지 않습니다.
  - File(s): 새 `test/integration/test_trial_end_pg.py`
- [ ] Test 3.4: 실행 직전 재확인. 종료 처리가 아직 실행되지 않아 자동화가 켜져 있어도, 읽기 전용 테넌트의 자동화 실행, 업무 흐름 예약 실행, 아침 점검은 시작하지 않습니다.
  - File(s): `test/integration/test_automation_to_graph_run_pg.py`, 업무 흐름 worker 테스트, `test/integration/test_manager_morning_check_pg.py`
- [ ] Test 3.5: 읽기 전용에서 입력·실행 API(마진 자료 기록, 업무 흐름 저장·운영 적용, 매니저 대화)는 거부하고, 조회와 자료 반환은 허용합니다.
  - File(s): 해당 API 단위·통합 테스트
- [ ] Test 3.6: 재개. 결제 활성 뒤에만 재개 후보 목록을 볼 수 있고, 점주가 고른 항목만 이전 상태로 돌아갑니다.
  - File(s): `test/integration/test_trial_end_pg.py`
- [ ] Test 3.7: 삭제 실행은 기본 꺼짐입니다. 설정을 켜면 기존 매장 파기 경로(`src/infrastructure/governance/store.py`)를 씁니다.
  - File(s): 같은 파일
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 3.8: `src/domain/services/trial_end.py`, 체험 종료 기록 포트, 마이그레이션(일시정지 기록 표, 보존 기한 표)과 PG 어댑터를 만듭니다. 새 표는 반환·파기 분류(`src/domain/services/governance.py`)에 등재합니다.
- [ ] Task 3.9: 종료 처리를 하나의 멱등 함수로 만들고, 두 곳에서 호출합니다. 첫째는 점주 요청 시 체험 상태 계산(`onboarding.py:553`)이고, 둘째는 worker의 주기 실행입니다.
- [ ] Task 3.10: 자동화 실행기, 업무 흐름 worker, 아침 점검 실행 경로에 접근 수준 확인을 추가합니다. 아침 점검은 켜는 요청에서만 매장 상태를 확인하고(`manager_morning_settings.py:285-288`), 실행 시점에는 접근 수준을 확인하지 않습니다(시작 시 실행 경로 확인).
- [ ] Task 3.11: 재개 후보 조회와 재개 확정 API, 웹 재개 확인 화면, 읽기 전용 배너를 만듭니다. 새 라우트는 등록부 4곳(라우트 기능 플래그 매핑, OpenAPI 타입, QA 화면 목록, 읽기 화면 검사)에 등재합니다.

#### REFACTOR: Clean Up Code
- [ ] Task 3.12: 실행기 3곳의 접근 수준 확인을 공통 함수 하나로 모읍니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, 반환·파기 분류 하네스, `pnpm run verify:static`
- [ ] 새 라우트를 추가했으므로 전체 `uv run pytest test`를 한 번 실행합니다. 라우트 등록부 4곳은 국소 실행으로 확인되지 않습니다.

### Phase 4: 하루 합계 저장소와 입력 API
**Goal**: 점주가 영업일별 매출 합계와 재료비 합계를 저장하고, 같은 날 값을 고칠 수 있습니다.
**Status**: Pending
**예상 시간**: 3시간

#### RED: Write Failing Tests First
- [ ] Test 4.1: 하루 합계 검증. 금액은 0 이상의 원 단위 정수이고 상한이 있습니다. 마진은 매출에서 재료비를 뺀 값이고 음수일 수 있습니다. 매출이 0이면 마진율을 계산하지 않습니다. 수정하면 판 번호가 올라가고 이전 판은 남습니다.
  - File(s): 새 `test/unit/domain/test_daily_margin_totals.py`
- [ ] Test 4.2: 기록·수정·조회 use case가 포트만 부릅니다.
  - File(s): 새 `test/unit/application/test_daily_margin_totals_service.py`
- [ ] Test 4.3: 실제 PG. 다른 테넌트·매장의 접근을 거부합니다. 같은 요청 키의 재전송은 한 번만 저장합니다. 같은 날 수정은 새 판으로 저장합니다. 체험 중에는 F05 판정을 통과하고, 읽기 전용에서는 쓰기를 거부합니다.
  - File(s): 새 `test/integration/test_daily_margin_totals_pg.py`
- [ ] Test 4.4: 새 표가 반환·파기 분류에 등재됐습니다.
  - File(s): 새 `test/harness/test_daily_margin_totals_governance.py`(`test_sales_import_governance_registration.py`와 같은 방식)
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 4.5: 도메인 엔티티, 저장소 포트(`ports` 패키지와 계약 sentinel 동시 갱신), 마이그레이션(RLS 포함), PG 어댑터를 만듭니다.
- [ ] Task 4.6: 기존 마진 기록 API(`finance.py`의 `record_*`, 쓰기 판정 `:1645` 등)와 같은 역할·매장 범위·요청 키 규칙으로 기록·조회 라우트를 만들고, 웹 BFF 라우트를 추가합니다. 새 라우트는 등록부 4곳에 등재합니다.

#### REFACTOR: Clean Up Code
- [ ] Task 4.7: 메뉴 단위 기록과 겹치는 검증(금액 범위, 영업일 형식)을 공통 함수로 정리합니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, `test/unit/domain/test_runtime_contracts.py`, 반환·파기 분류 하네스, OpenAPI 드리프트, `pnpm run verify:static`

### Phase 5: 마진 첫 업무 흐름
**Goal**: 매장을 확정한 직후 점주가 2칸을 입력하면 마진 결과를 보고, 매일 마감 후 확인하는 예약을 저장합니다. 예약 실행은 같은 날 자료를 읽고, 자료가 없으면 입력을 요청합니다.
**Status**: Pending
**예상 시간**: 4시간
**시작 조건**: PLAN_72가 끝나 업무 흐름 파일을 함께 바꾸는 작업이 없어야 합니다.

#### RED: Write Failing Tests First
- [ ] Test 5.1: 업무 흐름 정의가 자료원으로 하루 합계(`store_daily_totals`)를 고를 수 있고, '하루 합계 마진 확인' 템플릿이 검증을 통과합니다. 기존 자료원(`store_margin`, `store_inventory`)의 동작은 같습니다.
  - File(s): 업무 흐름 정의 단위 테스트(`test/unit/domain/` 의 `store_workflow` 테스트)
- [ ] Test 5.2: 영업일 규칙. 예약 설정의 '당일'은 예약 시각의 한국 날짜를, '전날'은 하루 전을 씁니다. 23:59와 00:00 전후를 확인합니다. 설정이 없는 기존 업무 흐름은 '전날'입니다.
  - File(s): `test/unit/domain/test_store_workflow_schedule.py`
- [ ] Test 5.3: 수동 실행도 같은 규칙을 씁니다. 하루 합계가 없으면 '입력 요청' 결과를 남기고 점주에게 앱 안 알림을 보냅니다.
  - File(s): 업무 흐름 엔진 단위 테스트, 업무 흐름 실행 통합 테스트
- [ ] Test 5.4: 새 점주 알림 주제가 `NOTIFICATION_TOPICS`(`src/domain/services/notification_channel_policy.py:55`)와 DB CHECK에 함께 있습니다.
  - File(s): 알림 주제 하네스
- [ ] Test 5.5: 첫 업무 화면. 매장 확정 직후 카드가 보이고, 2칸 입력 뒤 마진·마진율·계산 근거가 표시됩니다. 예약 제안에서 마감 시각을 고르고 저장합니다. 매니저 입력창의 예시는 실행할 수 있는 업무로 한정합니다.
  - File(s): 첫 업무 컴포넌트 vitest, Playwright 대역 흐름
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 5.6: `READ_SOURCES`(`src/domain/entities/store_workflow.py:36`)에 하루 합계 자료원을 추가하고, 엔진의 자료 읽기(`store_workflow_engine.py:820-829`)가 정의에 따라 4단계 저장소를 읽게 합니다.
- [ ] Task 5.7: 영업일 규칙을 예약 설정에 추가하고 `store_workflow_schedule.py:74`, `store_workflow_engine.py:379`가 같은 함수를 쓰게 합니다. 예약 설정을 저장하는 열이 필요하면 마이그레이션을 추가합니다.
- [ ] Task 5.8: 자료가 없을 때의 '입력 요청' 결과와 점주 알림 주제를 추가합니다(DB CHECK 마이그레이션 포함).
- [ ] Task 5.9: 첫 업무 화면과 예약 제안을 만듭니다. 기존 업무 흐름 저장·운영 적용 API를 재사용합니다.

#### REFACTOR: Clean Up Code
- [ ] Task 5.10: 화면의 마진 표시를 메뉴 단위 결과 화면(`MarginBreakdown.tsx`)과 같은 표기 규칙으로 맞춥니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, 업무 흐름 하네스(`test/harness/test_store_workflow_governance.py`), 웹 vitest·eslint, `pnpm run verify:static`
- [ ] 로컬 worker로 예약 실행 1회를 대역 모델로 확인합니다. 실제 모델은 호출하지 않습니다.

### Phase 6: 체험 안내와 연락 이메일
**Goal**: 정해진 6개 시점에 앱 안 알림을 보내고, 이메일 발송 요청을 대역에 기록합니다. 매장 등록 때 연락 이메일을 확인받고, 로그인 콜백이 이메일 문제를 '로그인 취소'와 구분해 안내합니다.
**Status**: Pending
**예상 시간**: 4시간

#### RED: Write Failing Tests First
- [ ] Test 6.1: 안내 시점. 가입 직후, 종료 3일 전, 1일 전, 종료 당일, 삭제 14일 전과 3일 전입니다. 결제한 테넌트에는 체험 안내를 보내지 않습니다. 한국 시간 날짜 경계를 확인합니다. 호출처가 없는 `notice_due`와 `DEFAULT_NOTICE_DAYS_REMAINING`(`grace_period.py:43`, `:78-88`)은 새 규칙으로 바꾸거나 지웁니다.
  - File(s): 새 `test/unit/domain/test_trial_notices.py`, `test/unit/domain/test_grace_period.py`
- [ ] Test 6.2: 연락 이메일 값. 형식을 검증하고, 출처(카카오·직접 입력)와 검증 여부를 함께 가집니다.
  - File(s): 같은 파일 또는 새 엔티티 테스트
- [ ] Test 6.3: 안내 원장. 같은 테넌트·같은 안내는 한 번만 기록하고 한 번만 보냅니다. 앱 안 알림과 이메일 대역이 각각 한 번씩 받습니다. 다른 테넌트의 원장은 보이지 않습니다. 연락 이메일 표가 반환·파기 분류에 등재됐습니다.
  - File(s): 새 `test/integration/test_trial_notices_pg.py`, 반환·파기 분류 하네스
- [ ] Test 6.4: 매장 등록 화면의 연락 이메일 칸. 서버 세션에서 확인한 카카오 이메일이 있으면 미리 채우고, 없으면 직접 입력을 받아 '미검증'으로 저장합니다. 기능 플래그가 꺼져 있으면 칸이 보이지 않습니다.
  - File(s): 매장 등록 컴포넌트 vitest
- [ ] Test 6.5: 로그인 콜백이 `provider_email_needs_verification`과 `invalid_scope`를 `oauth_denied`와 다른 오류로 바꾸고, 로그인 화면이 각각 다른 안내를 보여 줍니다.
  - File(s): `web/app/auth/callback/route.ts` 테스트
- [ ] Test 6.6: 안내 문구. 종료일, 종료 뒤 바뀌는 점(읽기 전용, 예약 일시정지, 보존 기한), 체험 중 매니저가 한 일의 요약(마진 확인 횟수), 결제 방법을 넣습니다. 요금과 할인 같은 혜택은 넣지 않습니다.
  - File(s): 안내 문구 단위 테스트
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 6.7: `src/domain/services/trial_notices.py`, 안내 원장 포트, 이메일 발송 포트와 대역, 마이그레이션(연락 이메일 표, 안내 원장 표, 점주 안내 알림 주제)을 만듭니다.
- [ ] Task 6.8: 3단계의 종료 처리 함수와 같은 주기에서 안내 발송을 실행합니다.
- [ ] Task 6.9: 매장 등록 화면의 연락 이메일 칸(기능 플래그), 로그인 콜백 오류 구분과 로그인 화면 안내를 만듭니다.

#### REFACTOR: Clean Up Code
- [ ] Task 6.10: 체험 날짜 계산(종료일, 보존 기한, 안내 시점)이 한 모듈의 함수만 쓰는지 정리합니다.

#### Quality Gate
- [ ] 바뀐 파일의 unit·integration 테스트, 반환·파기 분류 하네스, 알림 주제 하네스, 웹 vitest, `pnpm run verify:static`
- [ ] 개인정보 검토: 연락 이메일이 로그, trace, URL에 남지 않습니다.

### Phase 7: 화면 정리와 전체 검증
**Goal**: 진단 문서의 빠른 수정 항목을 반영하고, 가입부터 결제 후 재개까지의 핵심 흐름을 전체 검사로 확인합니다.
**Status**: Pending
**예상 시간**: 4시간

#### RED: Write Failing Tests First
- [ ] Test 7.1: Playwright 대역 흐름. 가입(대역) → 매장 등록·확정(결제 없음) → 첫 업무 2칸 입력 → 결과 → 예약 저장 → 시계를 종료일 뒤로 이동 → 읽기 전용 확인 → 결제(대역) → 재개 확인 순서로 진행합니다.
  - File(s): `e2e/tests/` 새 spec(`e2e/SSOT.md` 규칙 적용)
- [ ] Test 7.2: 빠른 수정 항목별 화면 테스트. 결제 전 상태 표시와 결제 전 해지 버튼 숨김, 토스 결제 뒤 매장 등록 흐름으로 복귀, 소개 화면의 주 버튼 '매장 등록', 잠긴 기능에서 결제로 바로 가는 링크, 역할 표시 '점주'(`web/lib/role-label.ts:23-36`), 해지 확인 문구, 내부 용어 제거입니다.
  - File(s): 해당 컴포넌트 vitest, `web/lib/role-label.test.ts`
- Expected: 위 테스트는 모두 실패합니다.

#### GREEN: Implement to Make Tests Pass
- [ ] Task 7.3: [REPORT.md](REPORT.md) §8.1의 항목을 반영합니다. 결정이 필요한 §8.2 항목은 이 계획에서 제외합니다.
- [ ] Task 7.4: 새 화면을 QA 화면 목록(`e2e/qa/screens.manifest.ts`)과 읽기 화면 검사에 등재합니다.
- [ ] Task 7.5: 375px 화면 캡처를 남기고 사람이 눈으로 확인합니다.

#### REFACTOR: Clean Up Code
- [ ] Task 7.6: 체험 관련 문구를 한 파일(`web/lib/grace-copy` 계열)로 모읍니다.

#### Quality Gate
- [ ] `pnpm run verify:full` 통과
- [ ] Playwright 핵심 흐름 통과
- [ ] 이 계획의 Success Criteria 항목별로 근거(테스트 이름, 캡처)를 Notes에 남깁니다.

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| PLAN_72와 같은 파일을 동시에 바꿉니다. | Med | High | 5단계는 PLAN_72가 끝난 뒤 시작합니다. 단계마다 시작 전에 `git status`로 겹치는 파일을 확인합니다. |
| 실행 중인 전체 검사의 입력 소스를 바꿉니다. | Low | High | 단계 시작 전에 W의 검사 실행 상태를 확인합니다. |
| 체험 잠금과 월 예산 잠금이 교착합니다. | Low | High | 잠금 획득 순서를 고정하고, 동시 예약 통합 테스트로 확인합니다. |
| 한국 시간 경계에서 종료일·영업일이 하루 어긋납니다. | Med | Med | DB 시계와 주입한 시계만 쓰고, 00:00 전후 테스트를 둡니다. |
| 일시정지 처리가 늦어 결제하지 않은 매장에 모델 비용이 나갑니다. | Med | Med | 실행기 3곳이 실행 직전에 접근 수준을 다시 확인합니다. |
| 판정 변경으로 결제 활성 매장이나 B2B 경로의 동작이 바뀝니다. | Med | High | 기존 판정·확정 테스트를 그대로 두고, 유료 경로 회귀를 게이트에 넣습니다. |
| 기능 판정을 거치지 않는 쓰기 경로가 남아 읽기 전용이 새어 나갑니다. | Med | Med | 쓰기 API 목록과 판정 호출을 대조하는 하네스를 1단계에 둡니다. |
| 연락 이메일 수집이 법무 확인 전에 열립니다. | Low | High | 수집 화면을 기능 플래그로 닫아 두고, 법무 확인 뒤에 켭니다. |
| 잠정 상한(1,000원)이 실제 사용에 비해 너무 낮거나 높습니다. | Med | Low | 설정값으로 두고, 측정 M1~M4 뒤에 바꿉니다. |
| 여러 카카오 계정으로 체험을 반복합니다. | Low | Med | T2에서 지금은 막지 않기로 했습니다. 체험 상한이 피해를 제한하며, 반복 사례를 측정한 뒤 다시 검토합니다. |

## Rollback Strategy

### If Phase 1 Fails
- `feature_gate.py`, `feature_entitlements.py`, `onboarding.py`의 판정·확정 변경과 위임 확인을 되돌립니다. 마이그레이션이 없으므로 코드만 되돌리면 이전 동작으로 돌아갑니다.

### If Phase 2 Fails
- 새 열은 null 허용이고 null이면 체험 상한을 적용하지 않으므로, 코드를 되돌리면 이전 동작과 같습니다. 가입 시 만든 정책 행은 남겨 둡니다. 정책 행이 있어야 매니저가 실행되기 때문입니다.

### If Phase 3 Fails
- 실행 직전 확인과 종료 처리 호출을 되돌립니다. 이미 일시정지된 항목은 기록 표의 이전 상태로 복원하는 운영 스크립트를 함께 둡니다.

### If Phase 4 Fails
- 새 표와 라우트만 추가하므로, 라우트를 등록부에서 내리고 코드를 되돌립니다. 기존 메뉴 단위 기록은 영향을 받지 않습니다.

### If Phase 5 Fails
- 첫 업무 템플릿과 하루 합계 자료원을 비활성으로 돌립니다. 영업일 설정이 없는 기존 업무 흐름은 '전날'이므로 동작이 바뀌지 않습니다.

### If Phase 6 Fails
- 안내 발송 주기 실행을 끄고, 연락 이메일 기능 플래그를 끕니다. 로그인 콜백 변경은 독립적으로 되돌릴 수 있습니다.

### If Phase 7 Fails
- 화면 수정은 항목별로 되돌립니다. 백엔드 변경과 독립적입니다.

## Progress Tracking

- Phase 1: 0%
- Phase 2: 0%
- Phase 3: 0%
- Phase 4: 0%
- Phase 5: 0%
- Phase 6: 0%
- Phase 7: 0%

Overall: 0%(승인됨, 착수 전)

## Notes & Learnings

계획을 쓰면서 W 작업 트리 코드로 확인한 사실입니다(2026-10-26, 읽기 전용 확인).

- 가입 경로는 `tenants`에 `plan='TRIAL'`, `status='WORKSPACE_TRIAL'`을 넣고 `users`·멤버십을 만듭니다. 테넌트 정책은 만들지 않습니다(`onboarding.py:1750-1775`).
- 체험 상태(`WORKSPACE_TRIAL`, `PAYMENT_REQUIRED`)는 화면 응답에서만 계산하고, 기능 판정은 매장 상태와 결제 상태만 봅니다(`onboarding.py:553-575`, `feature_gate.py:96-114`).
- 도구 단위 외부 효과는 이미 승인 기록 없이 실행되지 않습니다. 효과가 없는 도구(`ExternalEffect.NONE`) 외에는 모두 승인이 필요합니다(`src/domain/interfaces/ports/tool_execution.py:16-36`). 따라서 T3에서 새로 막아야 하는 것은 도구 실행이 아니라 지속 위임입니다.
- 현재 지속 위임 대상은 직원 업무 자동 배정, 재고 배분 2종, 제안 접수(F03·F05·F06)입니다(`src/domain/entities/operating_instruction.py:81-99`). 직원 업무 자동 배정 뒤에 직원 알림이 실제로 발송되는지는 확인하지 못했습니다.
- 예약 일시정지에 쓸 상태값은 이미 있습니다. 기본 자동화는 `automation_registry.enabled`(`0024_automation_registry.sql`), 업무 흐름은 `store_workflows.state`의 `paused`(`0370_store_workflows.sql:10`), 아침 점검은 설정 상태 `MorningCheckState.ON`(`manager_morning_settings.py:209-236`, `:284`)입니다.
- 업무 흐름 자료원에는 PLAN_72에서 재고(`store_inventory`)가 추가됐습니다(`store_workflow.py:36`). 5단계는 이 변경 위에서 작업합니다.
- 월 예산 원장은 한국 시간 달력 월 단위이고, 월 단위 잠금(`pg_advisory_xact_lock`) 한 곳으로 예약을 직렬화합니다(`monthly_budget.py:98-99`).
