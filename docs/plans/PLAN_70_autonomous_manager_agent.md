# Implementation Plan: 자율형 매니저 에이전트 전환과 쓸모없는 코드 제거

**Status**: In Progress (Phase 4)
**Started**: 2026-10-07
**Last Updated**: 2026-10-08

**CRITICAL INSTRUCTIONS**: 각 Phase를 마친 뒤 다음을 순서대로 합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 품질 게이트 항목이 모두 통과했는지 확인합니다.
4. Last Updated 날짜를 갱신합니다.
5. Notes 절에 배운 점을 기록합니다.
6. 그다음에만 다음 Phase로 넘어갑니다.

품질 게이트를 건너뛰거나 실패한 상태로 다음 Phase로 넘어가지 않습니다.

## 0. 입력 문서와 사용자 결정

### 0.1 입력 문서

| 문서 | 내용 |
|---|---|
| [자율형 매니저 에이전트 설계](../design/autonomous-manager-agent-design-20261007.md) | 목표 구조, 구성 요소, 보장 P1~P14의 새 위치, 결정 1~6 |
| [쓸모없는 코드 목록](../release/plan70/dead-code-inventory-20261007.md) | 등급 1~5, 결함 의심 D-01~D-50, 재사용 후보, 함께 고칠 센서와 문서 |
| [조사 보고서](../release/plan70/evidence/) | 진단 보고서 5건(r1~r5)과 쓸모없는 코드 조사 보고서 7건(dc-*) |

### 0.2 사용자 결정 (2026-10-07)

| 번호 | 질문 | 사용자 결정 | 이 계획에 미치는 영향 |
|---|---|---|---|
| U1 | 매니저 구조를 바꿀지 | 자율형 에이전트로 다시 설계합니다. 기준 모델은 Hermes Agent입니다 | Phase 4~8 |
| U2 | 쓸모없는 코드를 어디까지 제거할지 | 등급 1, 등급 2, 등급 3, 등급 4를 모두 제거합니다. 단, 등급 4는 묶음마다 제거 직전에 다시 확인합니다 | Phase 2 |
| U3 | 결함 의심 50건을 어떻게 다룰지 | 50건 모두 이 계획에 포함합니다 | Phase 3 |
| U4 | 설계 결정 1~6 | 설계 문서 §6의 권고안대로 정합니다 | 아래 0.3 |
| U5 | 계획 승인 | 승인하고 Phase 1을 시작합니다 | Phase 1 |

### 0.3 확정된 설계 결정

| 번호 | 항목 | 확정 내용 |
|---|---|---|
| 1 | 옛 migration 처리 | 0139 이후 migration 파일을 고치지 않고, 새 DROP migration을 추가합니다 |
| 2 | 커밋하지 않은 Phase 5.1 작업 | 보존 브랜치 `backup/plan68-round-repin-wip-20261007`(커밋 `7c083a16`)에 남겼습니다. 재설계 브랜치에는 가져오지 않습니다 |
| 3 | 직원 연락 승인 방식 | graph interrupt가 아니라 승인 기록 방식을 씁니다 |
| 4 | 재배정·지시 충돌 장치(P13) | 재배정 장치를 제거하고, 지시가 충돌하면 에이전트가 대화에서 점주에게 묻습니다 |
| 5 | run 소유 주체 | 서비스 주체가 run을 소유하고, run에 접수자(acting_for)를 기록합니다 |
| 6 | soft memory DB 객체 | 이 계획에서는 남깁니다. PLAN68 M4 착수 때 매니저 기억 저장소로 다시 쓸지 정합니다. 2026-10-08 결정 A1(매장 기억을 Phase 5에서 구현)에 따라 이 결정의 시점을 Phase 5 착수 전으로 앞당깁니다 |

### 0.4 Muse 정렬 결정 (2026-10-08)

사용자가 2026-10-08에 '최대한 Meta의 Muse, 즉 자율형 에이전트에 걸맞는 설계'를 요구했습니다. Muse의 공식 발표와 현재 설계를 대조한 결과는 [Muse 정렬 검토](../design/autonomous-manager-muse-alignment-20261008.md)에 있습니다. 사용자는 같은 날 아래 보강안을 모두 권고안대로 확정했습니다. 원칙 1(흐름은 에이전트가, 보장은 도구와 DB가)과 원칙 2(사람이 승인하던 것은 계속 사람이 승인)는 바뀌지 않습니다.

| 번호 | 확정 내용 | 넣을 Phase |
|---|---|---|
| A1 | 매장 기억: 매장 사실과 점주 선호는 매니저가 자동으로 저장하고, 점주가 화면에서 보고 고치고 지울 수 있습니다. 직원 연락 규칙처럼 행동을 바꾸는 기억은 점주 승인 뒤에만 적용합니다. SPEC §7.5를 개정합니다 | 5 |
| A2 | 기본 선제 관찰: 매장마다 하루 1회 아침 점검 책임을 기본으로 켭니다. 결과는 제안이나 앱 안 알림으로만 남기고, 점주가 끌 수 있습니다 | 7 |
| A3 | 목표: 점주가 말한 목표를 업무 초안, 반복 책임, 다음 확인을 묶은 계획으로 제안하고, 접수 뒤에는 진척을 목표 단위로 보여 줍니다 | 5, 7 |
| A4 | 활동 기록: 한 일, 진행 중인 일, 예정된 확인, 승인 대기를 한 화면에 시간순으로 보여 줍니다 | 6 |
| A5 | 조사 전용 하위 에이전트: general-purpose는 끄고, 읽기 도구만 받고 매장 범위·정책·한도 middleware를 상속하는 이름 있는 하위 에이전트를 둡니다 | 4(센서), 5(도입) |
| A6 | 외부 효과 등록부: 매니저 도구마다 외부 효과 종류(없음, 게시, 발송, 지출)를 적고, '없음'이 아닌 도구는 승인 기록 없이 실행되지 않게 하는 센서를 둡니다 | 4 |
| A7 | 매장 기본 문맥: 연결된 데이터로 만든 매장 프로필을 run 시작 문맥에 넣습니다 | 5 |
| A8 | 매니저는 자율도 레벨을 쓰지 않습니다. 매장 내부 일은 스스로 하고, 게시·발송·지출은 항상 승인을 거칩니다(D-42와 함께 결정) | 5~7 |
| M11 | 화면 우하단 질문 패널은 출시 때 켜고(D-37), Phase 8에서 매니저 대화로 흡수해 대화 입구를 하나로 합칩니다 | 8 |

## 1. 개요

### 1.1 무엇을 하는가

이 계획은 세 가지 일을 합니다. 첫째, 운영 경로에서 쓰이지 않는 코드를 제거합니다. 둘째, 조사 중에 발견한 결함 의심 50건을 하나씩 분류하고 처리합니다. 셋째, PLAN68 매니저(capability `mgr01`)를 단계 파이프라인에서 Hermes 구조의 자율형 에이전트로 바꿉니다.

매니저 전환은 새 경로를 먼저 만들고, 사용자 흐름을 새 경로로 옮긴 뒤, 옛 파이프라인을 마지막 Phase에서 지우는 순서로 진행합니다. 따라서 지금 동작하는 흐름(대화 → 초안 검토 → 업무 접수 → 업무 상세·중지)은 전환하는 동안에도 계속 동작합니다.

### 1.2 성공 기준

- [ ] 승인된 범위의 쓸모없는 코드가 제거되고, 관련 센서(등재 사전 `REG`, 도너 도달 센서, 레거시 정리 센서, 보안 기준선, 계약 센서)가 새 상태와 일치합니다.
- [ ] 결함 의심 51건(목록의 50건과 Phase 1에서 발견한 D-51)이 모두 처리 방식 하나로 분류되고, 코드 수정·문서 정정 대상은 고쳐지고, 사람의 외부 조치가 필요한 항목은 사용자에게 보고됩니다.
- [ ] mgr01 run이 5단계 consumer가 아니라 Deep Agents 에이전트 1개로 실행됩니다.
- [ ] 점주 메시지, 예약 확인, 원천 사건 3가지 입력이 같은 에이전트를 깨웁니다.
- [ ] 보장 P1~P14가 도구, middleware, DB 시험으로 고정됩니다. P13은 결정 4에 따라 '대화에서 점주에게 묻기'로 고정합니다.
- [ ] 반복 책임을 접수하고, 회차가 실행되고, 점주가 조회하고 중지하는 흐름이 웹에서 끝까지 동작합니다.
- [ ] 에이전트가 만든 직원 연락 준비본이 승인함에 보이고, 승인 뒤 기존 outbox로 발송됩니다.
- [ ] 단계 파이프라인의 중간 산출물(테이블 19개, 결정 원장, 단계 consumer)이 제거됩니다.
- [ ] 마지막에 `pnpm run verify:full` 1회와 매니저 Playwright critical flow가 통과합니다.

## 2. 아키텍처 결정 (Clean Architecture)

### 2.1 계층 배치

| 계층 | 구성 요소 | 책임 |
|---|---|---|
| Domain | 깨우는 입력(값 객체), 회차 키 계산, 완료 계약 판정, 다음 확인 범위 규칙, 반복 행동 판정 | 순수 규칙입니다. 외부 의존이 없습니다 |
| Application | 깨우기 use case(입력 claim → 권한 확인 → run 생성), 도구 use case(답변, 초안 제안, 다음 확인 예약, 결과·완료, 인계, 연락 준비), 책임 조회·중지 use case | port에만 의존합니다 |
| Infrastructure | Deep Agents 조립, middleware, 도구 adapter, Postgres 저장소, DROP migration, API route | 프레임워크와 DB를 다룹니다 |
| Presentation | 웹 대화 화면 계약 수정, 책임 상세 화면, 승인 카드 결속 파서 | 화면을 다룹니다 |

### 2.2 주요 결정

| 결정 | 이유 | 대가 |
|---|---|---|
| 깨어날 때마다 run 1개를 만들고 thread를 공유하지 않습니다 | 기존 driver의 완료 판정, 보존 정리, 승인 결속을 바꾸지 않아도 됩니다 | run마다 문맥을 다시 조립합니다 |
| 직원 연락은 승인 기록 방식으로 처리합니다 | 지금 경로는 run당 승인 1건만 받고, 승인 대기 중 새 입력이 들어오면 대기 중인 도구 호출이 취소됩니다 | 승인 뒤 에이전트를 다시 깨우는 경로가 필요합니다. 원천 사건 입력으로 해결합니다 |
| 회차 업무는 깨우는 단계가 결정론으로 엽니다 | 회차당 업무 1개(P6)를 모델 판단에 맡기지 않습니다 | 회차마다 업무가 1개 생깁니다 |
| 새 경로를 먼저 만들고 옛 경로를 나중에 지웁니다 | 동작하는 흐름을 전환 중에도 유지합니다 | 전환 기간에는 두 경로가 함께 있습니다 |
| 옛 테이블은 새 DROP migration으로 제거합니다(결정 1) | 다른 기계 DB의 migration 기록과 어긋나지 않습니다 | migration 파일 수는 줄지 않습니다 |
| 쓸모없는 코드 제거를 매니저 전환보다 먼저 합니다 | 전환 Phase에서 검색 결과와 센서 등재 사전이 작아져 영향 범위를 확인하기 쉽습니다 | 매니저 재설계 대상(등급 5)은 Phase 8까지 남습니다 |

## 3. 선행 조건

- [x] 사용자 결정 U1~U5와 설계 결정 1~6이 확정되었습니다(0.2, 0.3).
- [x] 커밋하지 않은 PLAN68 Phase 5.1 작업을 보존 브랜치에 남겼습니다.
- [ ] SPEC §5, PLAN_68A §1.1, PLAN_68 ADR68-01·ADR68-06·D68-11을 개정합니다(Phase 1.2).
- [ ] 로컬 PG 시험 환경을 확인합니다(Phase 1.3).

### 3.1 외부 의존

| 패키지 | 설치본 | 비고 |
|---|---|---|
| `langchain` | 1.3.15 | `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware`, `ToolStrategy` |
| `langgraph` | 1.2.11 | 체크포인트와 interrupt |
| `deepagents` | 0.7.5 | `create_deep_agent`, `HarnessProfile` |
| `langgraph-checkpoint-postgres` | 3.1.0 | `PostgresSaver` |

LangGraph Agent Server, cron API, apscheduler, celery, arq는 설치되어 있지 않고 이 계획에서도 쓰지 않습니다.

## 4. 시험 전략

| 시험 종류 | 범위 | 목적 |
|---|---|---|
| 단위 시험 | 도메인 규칙(회차 키, 완료 판정, 다음 확인 범위, 반복 판정), 도구 인자 검증, middleware | 비즈니스 규칙 커버리지 90% 이상 |
| 통합 시험(PG) | 깨우기 use case, 도구 저장소, DROP migration, RLS | 보장 P1~P14의 DB 수준 확인 |
| 에이전트 시험 | 고정 응답 모델로 에이전트를 1회 실행 | 도구 호출 순서와 middleware 차단 확인 |
| E2E(Playwright) | 대화 → 접수 → 업무 상세 → 중지, 반복 책임 접수 → 조회 → 중지, 직원 연락 승인 | 사용자 흐름 확인 |

시험 실행 규칙은 다음과 같습니다.

- Phase마다 바뀐 파일과 영향받는 디렉터리의 시험만 실행합니다. 전체 스위트(`verify:full`)는 계약을 바꾸는 Phase 끝과 마지막 Phase에서 1회씩 실행합니다.
- 실제 PG 시험은 같은 DB에서 한 번에 한 세션만 실행합니다. subagent나 xdist로 공유 DB를 병렬 실행하지 않습니다.
- 브라우저용 DB `storeos_dev_plan68_e2e`는 초기화하거나 시드를 다시 넣지 않습니다.
- 실행하지 않은 시험 수는 커밋 메시지에 적지 않습니다. 원래 실패하던 단언을 skip, xfail, 기대값 완화로 숨기지 않습니다.

## 5. 구현 Phase

### Phase 1: 기준선 고정과 계약 개정
**Goal**: 재설계를 막는 계약 문장을 개정하고, 입력 문서를 레포에 등록하고, 시작 시점의 시험 결과를 기록합니다.
**Status**: Complete (2026-10-07)

- [x] 1.1 커밋하지 않은 Phase 5.1 작업(소스 7개, migration 0177, 시험 1개)을 보존 브랜치에 커밋하고, 재설계 브랜치 `codex/plan70-agent-manager`를 `4aceec78`에서 만듭니다.
- [x] 1.2 문서
  - [x] 설계, 쓸모없는 코드 목록, 조사 보고서 12건을 레포로 옮기고 참조 경로를 고칩니다.
  - [x] PLAN_00 §1.1 등록부에 이 계획의 행을 추가합니다.
  - [x] SPEC §5, PLAN_68A §1.1, PLAN_68 ADR68-01·ADR68-06·D68-11을 개정합니다. D68-18도 함께 개정하고 D-47을 정정했습니다.
- [x] 1.3 기준선: `pnpm run verify:static`, 등록 센서, 매니저 관련 단위 시험과 하네스 센서를 실행하고 결과를 Notes에 기록합니다. PG 시험 환경을 확인하고, 사용할 수 있으면 매니저 PG 시험 묶음의 결과도 기록합니다.
- [x] 1.4 Phase 2 준비: 영역별 삭제 명세 6건을 작성했습니다([phase2-manifests](../release/plan70/phase2-manifests/)). 명세는 읽기 전용 조사로 만들었고, 각 항목을 HEAD `79001c46` 기준으로 다시 검색했습니다.

#### Quality Gate
- [x] 개정한 문서가 계약 위계(SPEC > ports > PLAN_27/28/29 > 개별 PLAN)와 충돌하지 않습니다. SPEC §5를 먼저 개정하고, 그 아래 PLAN_68A와 PLAN_68을 SPEC에 맞췄습니다.
- [x] `test/harness/test_plans_are_registered.py`가 통과합니다(11 passed).
- [x] 기준선 결과가 Notes에 기록되어 있습니다.

**Rollback**: 문서 커밋을 되돌립니다. 보존 브랜치는 그대로 둡니다.

### Phase 2: 쓸모없는 코드 제거 (등급 1~4)
**Goal**: 목록의 등급 1~4를 영역별 묶음으로 제거합니다. 등급 5(매니저 재설계 대상)는 Phase 8에서, soft memory 객체는 결정 6에 따라 남깁니다.
**Status**: Complete (2026-10-08)

이 Phase에서 제외하는 항목은 다음과 같습니다.

- 등급 5의 52행과 등급 4의 `/v1/manager/*` 10개 route: Phase 8에서 제거합니다.
- 재사용 후보(soft memory 테이블 3개, 함수 10개, 트리거 3개): 결정 6에 따라 남깁니다.
- Phase 3의 분류에서 '코드 수정'이나 '판단 후 수정'으로 정한 결함 항목: 지우지 않고 고칩니다.
- 목록 부록 A의 유지 항목 63행.

#### 2.0 삭제 명세와 선행 결정

Phase 2는 [phase2-manifests](../release/plan70/phase2-manifests/)의 삭제 명세 6건을 따릅니다. 명세는 목록의 각 행을 HEAD에서 다시 검색해 `삭제`, `이관`, `보류`, `유지로 바뀜`으로 판정하고, 서로 독립적으로 시험할 수 있는 커밋 묶음을 제안합니다.

| 명세 | 영역 | 판정 요약 | 커밋 묶음 |
|---|---|---|---|
| `p2-manifest-a1.md` | 도메인·애플리케이션 | 삭제 64(조건부 9 포함), 이관 1, 보류 19, 유지로 바뀜 7 | C1a~C14 |
| `p2-manifest-a2.md` | 인프라·스크립트 Python | 삭제 50, 이관 7, 보류 4, 유지로 바뀜 2 | B1~B9, 선행 수정 P-a·P-b |
| `p2-manifest-web.md` | 웹·e2e | 삭제 24, 이관 2, 보류 1, 조건부 10(구 `[surface]` 표면) | W1~W7, GS |
| `p2-manifest-dg.md` | 플래그·scripts·시험 지원 | 삭제 11, 확신 낮은 삭제 3, 조건부 4, 보류 10, 유지로 바뀜 5 | 묶음 1~10 |
| `p2-manifest-db.md` | DB 객체 | 삭제 18개 객체(표 8, 함수 9, 트리거 1), 유지로 바뀜 표 3, 보류 표 1 | DB-0~DB-3 |
| `p2-manifest-routes.md` | 화면 없는 API 13묶음(87 route) | 제거 권고 9, 조건부 9, 유지 권고 69 | 묶음 1~13 |

명세가 찾은 사용자 결정은 다음과 같습니다. 결정이 필요 없는 묶음을 먼저 처리하고, 아래 결정은 해당 묶음 직전에 묻습니다.

| 번호 | 결정 | 걸린 묶음 |
|---|---|---|
| P2-Q1 | 보안 표시 시험 삭제 승인: 도메인 쪽 14개(C1c, C3, C6, C7b, C8b, C11)와 인프라 쪽 45개(MCP 인바운드, Langfuse 데이터셋, 카카오 드라이버 등). 시험 대상 코드가 사라지는 경우입니다 | a1, a2 |
| P2-Q2 | 승인 도구 표면(`application/tools/`)을 접을지. 제품 승인은 `api/product_approvals.py`가 이미 수행합니다 | C6 |
| P2-Q3 | `context.py`를 지우기 전에 두 보안 불변식을 `RunContextResolver` 경로 시험으로 옮길지, 구조적으로 성립한다고 기록할지 | C7a, C7b |
| P2-Q4 | 제품 규칙을 어디에도 두지 않아도 되는지: 지원사업 마감 임박(D-7) 표시, 동의 이력 접기(GOV-01), R3/R4 dry-run 필수 | C1c, C6 |
| P2-Q5 | 계약 문서 선행 개정: SPEC §3.0.2·417행, PLAN_27·PLAN_28의 포트 계약 문구, PLAN_44의 `BudgetLedger` 존치 판정, PLAN_61의 배포 엔진 '남긴다' 결정 | C7b, C11, C12 |
| P2-Q6 | Langfuse 실험 어댑터 3모듈을 지울지. 이 계획의 위험 대응은 '품질은 Langfuse 평가 세트로 측정'이라고 적습니다 | B7d |
| P2-Q7 | 구 `[surface]` 표면 정리(GS): 모델 비용 표시 화면, 승인함 대상 라벨 표, e2e 필수 spec 집합, 새 셸의 e2e 대체 여부. 정리 시점은 D-31과 같이 정합니다 | GS |
| P2-Q8 | DB: inner model replay(비용 사고 방지 장치로 PLAN_45가 유지를 권했음)와 sandbox v1 함수(롤링 배포 호환 래퍼)를 지울지. hosted DB의 행 수 확인은 사람이 합니다 | DB-2 |
| P2-Q9 | 화면 없는 API 13묶음: 묶음마다 명세의 권고(제거·조건부·유지)를 보여 주고 확인합니다(U2) | routes |
| P2-Q10 | 보류로 둔 등급 3 항목: 법령·출처 감시 스크립트(D-21, ext-pub-1), 청구·비용 스크립트 3개(지우면 `src` 파일 8개가 도달 불가), Supabase → Cloud SQL 이전 도구(열린 작업 data-plane-6~8), `PEO02_INSTRUCTION` 제품 문구 | dg, a2 |

사용자가 2026-10-07에 위 결정을 다음과 같이 정했습니다.

| 번호 | 사용자 결정 | 실행에 미치는 영향 |
|---|---|---|
| P2-Q1 | 대상 코드가 사라지는 보안 표시 시험은 그 코드와 같은 커밋에서 지웁니다. 보안 시험 기준선은 Phase 2 끝에 다시 고정하면서 지운 사실을 기록합니다 | a1 C1c·C3·C6·C7b·C8b·C11, a2 B4·B6c·B7a·B7i 진행 |
| P2-Q2~Q4 | 두 보안 불변식(호출자 입력이 actor·tenant를 바꾸지 못함, 하위 에이전트가 부모 권한을 넘지 못함)을 `RunContextResolver` 경로 시험으로 먼저 옮기고, 승인 도구 표면과 `context.py`를 지웁니다. 실행 경로에 없는 D-7 표시, GOV-01, R3/R4 dry-run 규칙도 지우고 계획 문서에 기록합니다 | C7a 먼저, 그다음 C1c·C6·C7b |
| P2-Q5 | 지우는 코드를 설명하는 계약 문장 옆에 '2026-10-07 PLAN_70 개정' 문단을 두고, 코드 삭제와 같은 커밋에서 고칩니다 | C7b·C11·C12 진행 |
| P2-Q6 | Langfuse 실험 어댑터 3모듈은 남깁니다. Phase 5에서 매니저 평가 세트를 설계할 때 다시 판단합니다 | a2 B7d 보류 |
| P2-Q7 | 구 `[surface]` 표면을 이번 Phase에서 정리합니다. 먼저 '이번 달 모델 비용' 칸을 새 셸 화면으로 옮기고, 승인함 대상 라벨 표를 `ApprovalQueue`로 옮기고, e2e 필수 spec을 새 셸 spec으로 바꾸고, 재고 경계 문구를 새 재고 화면에 둡니다. 그다음 16개 키를 지우고 PLAN_49·PLAN_60 롤백 표에 기록합니다(D-31) | GS 진행 |
| P2-Q8 | sandbox v1 함수 5개만 지우고, inner model replay(표 1, 함수 3, 트리거 1)는 Phase 4에서 에이전트 경로의 예산·재생 방식을 정할 때까지 남깁니다 | DB-2에서 O10 제외 |
| P2-Q9 | 화면 없는 API는 제거 권고 9개 route만 지웁니다(incident `assign`·`close`, `control/stores`, POS `connections`·`events`, 캠페인 읽기 3개, 근무표 초안 상세). 조건부 9개와 유지 권고 69개는 남깁니다 | routes 묶음 5·6·7·10·12의 일부 |
| P2-Q10 | 4개 항목을 모두 보류합니다 | dg 묶음 10, a2 B7j·B7o 보류 |

#### RED
- [x] 2.1 제거 대상을 센서에서 먼저 바꿉니다. 등재 사전(`test_declared_surface_has_a_runtime_path.py`의 `_UNWIRED_USE_CASES`, `_PORTS_WITHOUT_AN_ADAPTER`), `test_donor_reachability.py`의 등재 항목, `test_legacy_inventory.py`의 대체 관계, 보안 기준선 상수를 묶음별 목표 값으로 바꿉니다. 코드가 아직 남아 있으므로 센서가 실패해야 합니다. 목록 §9.1이 함께 고칠 센서를 적어 두었습니다.
  - 센서를 바꾸는 묶음은 센서를 먼저 고치고 실패를 확인한 뒤 코드를 지웠습니다. 보안 기준선 상수는 사용자 결정 P2-Q1에 따라 마지막에 실측값으로 다시 고정했습니다(`fbb25dc7`, 228파일·956함수).

#### GREEN
- [x] 2.2 등급 1 바로 제거(95행): 영역별로 확실한 항목을 먼저, 추정 항목을 나중에 지웁니다. 목록 §2.2.3의 시험 대역 5행은 지우지 않고 `test/` 보조 모듈로 옮깁니다.
  - [x] 2.2a 도메인·애플리케이션(dc-a1)
  - [x] 2.2b 인프라·스크립트 Python(dc-a2)
  - [x] 2.2c 웹(dc-c). 호출처 없는 BFF route 6개를 포함합니다
  - [x] 2.2d 플래그·설정(dc-d), scripts·시험 지원(dc-g)
- [x] 2.3 등급 2 대체된 중복(44행): '남길 원본' 열의 구현으로 호출처를 옮긴 뒤 중복을 지웁니다. DB 객체(스캐폴딩 표, sandbox v1 함수 등)는 DROP migration으로 지웁니다.
  - DB 객체는 migration `0177_plan70_drop_unused_db_objects.sql`로 표 6개와 sandbox v1 함수 5개를 지웠습니다. 사용자 결정 P2-Q8에 따라 inner model replay는 남겼습니다.
- [x] 2.4 등급 3 계획에 묶인 미연결 코드(63행): 코드를 지우고, 그 코드를 '곧 쓴다'고 적은 계획 문서의 해당 줄에 'PLAN_70에서 제거, 필요하면 git 이력에서 복원'을 기록합니다. 도달 불가 `src` 모듈 76개도 이 단계에서 처리합니다.
  - 명세가 '보류'로 판정한 항목과 사용자 결정 P2-Q6·P2-Q10으로 보류한 항목은 남겼습니다. 남은 항목과 이유는 Notes §8.3에 있습니다.
- [x] 2.5 등급 4 화면 없는 API(매니저 묶음을 뺀 13묶음): 묶음마다 제거 직전에 사용자에게 다시 확인합니다(U2). 승인된 묶음은 route, 핸들러, 그 route만 쓰는 use case, 시험, e2e IDOR 시험 항목, BFF 허용목록을 함께 지우고 OpenAPI 산출물(`web/lib/api/generated.ts`)을 다시 생성합니다. 목록 §9.2의 공통 작업을 따릅니다.
  - 사용자 결정 P2-Q9에 따라 제거 권고 9개 route만 지웠습니다(R1~R4).
- [x] 2.6 Phase 3 분류에서 '확인 후 제거'로 정한 결함 항목(D-08, D-09, D-10, D-11, D-12, D-24, D-29)은 해당 묶음에서 확인 작업을 먼저 하고 지웁니다.
  - 6건은 확인한 뒤 지웠고, D-09는 확인 결과 지우지 않았습니다. 항목별 결과는 Notes §8.3에 있습니다.

#### REFACTOR
- [x] 2.7 남은 import, `__all__`, 문서 참조(TESTING.md, TECH_SPEC, PLAN_68C 검증 명령, `scripts/README.md`)를 정리합니다.
  - 각 묶음이 자기 삭제와 관련된 참조를 같은 커밋에서 정리했습니다. 이미 낡아 있던 문서 불일치(`TECH_SPEC.md`의 포트 표 일부와 웹 파일 수)는 Notes §8.4로 넘겼습니다.

#### Quality Gate
- [x] 묶음마다 `pnpm run verify:static`과 영향받는 시험이 통과합니다. 각 묶음은 바꾼 파일의 `ruff check`·`ruff format --check`, 전체 `mypy`, 영향받는 시험을 실행했습니다(묶음별 수치는 [phase2-runs](../release/plan70/phase2-runs/)).
- [x] DB 객체를 지우는 묶음은 로컬 PG에서 대상 행 수를 확인하고, migration 적용 시험이 통과합니다. hosted DB 적용은 이 계획의 범위가 아니며 별도 승인 대상입니다.
- [x] Phase 끝에 `pnpm run verify` 1회가 통과합니다. Phase 1부터 실패하던 기준선 2건(`test_env_key_parity`, `test_tracked_binary_assets_stay_bounded`) 외에는 통과했습니다. 두 건은 Phase 3에서 처리합니다. 결과는 Notes §8.3의 게이트 표에 있습니다.
- [x] Clean Architecture 센서와 레거시 정리 센서가 통과합니다.

**Rollback**: 묶음 단위 커밋을 되돌립니다. DROP migration을 포함한 묶음은 되돌리는 migration을 따로 추가합니다.

### Phase 3: 결함 의심 50건 처리
**Goal**: D-01~D-51을 하나씩 처리 방식 하나로 분류하고, 이 Phase에서 처리할 항목을 고칩니다.
**Status**: Complete (2026-10-08)

#### 3.0 초기 분류

아래 분류는 목록 §7의 보고서 기재를 기준으로 한 초기안입니다. 3.1에서 코드를 직접 확인한 뒤 확정합니다. D-51은 목록에 없던 항목으로, Phase 1 기준선 시험에서 새로 발견했습니다(8절 Notes).

| 분류 | 뜻 | 처리 위치 | 항목 | 수 |
|---|---|---|---|---|
| 가 | 판단 없이 고칠 수 있는 코드 결함 | Phase 3 | D-01, D-07, D-13, D-19, D-25, D-30, D-33, D-39, D-45, D-51(Phase 1 기준선에서 발견) | 10 |
| 나 | 확인한 뒤 제거 | Phase 2 해당 묶음 | D-08, D-09, D-10, D-11, D-12, D-24, D-29 | 7 |
| 다 | 매니저 재설계로 해결 | Phase 5~7 | D-04(Phase 6), D-05(Phase 6), D-06(Phase 5), D-27(Phase 5) | 4 |
| 라 | 결정 6에 따라 보류 | PLAN68 M4 착수 전 | D-43, D-46 | 2 |
| 마 | 문서·표시 정정 | Phase 3 | D-15, D-16, D-17, D-18, D-26, D-31, D-32, D-34, D-35, D-36, D-41, D-47(Phase 1에서 처리), D-48, D-50 | 14 |
| 바 | 제품 판단 뒤 코드 수정 | Phase 3 | D-02, D-03, D-14, D-20, D-22, D-23, D-28, D-37, D-42, D-44, D-49 | 11 |
| 사 | 사람의 외부 조치 필요 | 사용자에게 보고 | D-21, D-38, D-40 | 3 |

Phase 2에서 D-52, D-53, D-54를 새로 찾았습니다(8.4절). D-52와 D-54는 시험이 비어 있는 보안·경쟁 경로이므로 '가' 분류로 처리하고, D-53은 Phase 4에서 금지 센서로 처리합니다. 또한 D-09는 확인 결과 지우지 않았으므로(8.3절) 3.1에서 다시 분류합니다.

#### 3.1 확정 분류 (2026-10-08, HEAD `ad73ff61`)

3.0의 초기안을 HEAD에서 다시 확인해 아래와 같이 확정했습니다. 항목별 근거(`파일:줄`), 분류를 바꾼 이유, 처리안은 [phase3-triage](../release/plan70/phase3-triage/) 보고서 6건에 있습니다.

| 분류 | 처리 위치 | 항목 | 수 |
|---|---|---|---|
| 가 | Phase 3 | D-01(업무 엔진 `_observe`의 관측 영속으로 범위를 좁힘), D-04(다에서 변경: 쓰기와 읽기 경로가 이미 출처를 검증하고, 쓰기 거절 시험이 비어 있음), D-19(남은 `ADMIN_ROLES`, `_REF` 2건으로 축소), D-25, D-28(바에서 변경: 서버로 가는 본문이 같아 제품 판단이 필요 없음), D-30, D-33, D-39, D-49(바에서 변경: 개발 하네스 도구), D-51, D-52, D-54 | 12 |
| 바 | Phase 3, 사용자 결정 뒤 | D-02, D-03, D-09(나에서 변경), D-13(가에서 변경: 센서의 증거 기준과 `Checkpointer`·`Outbox` 처리를 정해야 함), D-14, D-20, D-22, D-23, D-37, D-42, D-44, D-45(가에서 변경: 노무 센서가 무엇을 검수할지 정해야 함), D-55(새 항목: `Outbox` 포트와 운영 구현의 시그니처 불일치), D-56(새 항목: 라이브 e2e가 api 앱의 `/tick`을 불러 404), D-57(새 항목: 업무 엔진의 판정 문장이 가공 없이 체크포인트에 영속됨) | 15 |
| 마 | Phase 3 | D-15, D-17, D-18, D-26, D-27(다에서 변경: 계획에 화면 이동 작업이 없음), D-32, D-35(문구는 D-23 결정 뒤), D-36(부속 결정 Q-MA-1 뒤), D-41, D-48, D-50(부속 결정 Q-MA-2와 별개로 문서 정정 가능), Phase 2 문서 불일치 P2-1~P2-5 | 16 |
| 다 | Phase 5~7 | D-05(계획서 6.6, 7.3, 8.1 문장 보강), D-06(계획서 5.6 보강), D-01의 남은 부분 중 deep agent 메시지 상태(Phase 5) | 3 |
| 라 | PLAN68 M4 착수 전 | D-43, D-46 | 2 |
| 사 | 레포 안 부분은 Phase 3, 나머지는 사용자에게 보고 | D-21, D-38, D-40 | 3 |
| 해소 | 없음(확인만) | D-07(필터 `partition_by_injection_policy`가 `okf_search` 경로에 이미 배선됨. 특성화 시험 1개 추가와 래퍼 정리만 함), D-16, D-31, D-34(Phase 2 삭제와 개정으로 해소) | 4 |
| 나 | Phase 2에서 처리 완료 | D-08, D-10, D-11, D-12, D-24, D-29 | 6 |
| 기타 | 다른 Phase | D-47(Phase 1에서 처리), D-53(Phase 4 금지 센서) | 2 |

이 표의 '바' 15건과 부속 결정 2건(Q-MA-1: '준비 중' 절이 비면 `PendingWiring` 컴포넌트와 센서를 어떻게 할지, Q-MA-2: 정기 청구 Scheduler Job 계획)은 3.2에서 사용자에게 묻습니다. Phase 1부터 실패하던 기준선 2건 중 `test_env_key_parity`는 D-05의 `.env.example` 1줄로 고치고, `test_tracked_binary_assets_stay_bounded`(추적 이진 자산 25.34MB, 상한 25.0MB)는 자산을 지울지 상한을 올릴지 사용자에게 함께 묻습니다.

'사' 분류는 레포 밖의 설정(GitHub 환경 변수, 배포 이미지, 외부 차단 항목 ext-pub-1)이 필요한 항목입니다. 레포 안에서 할 수 있는 부분(예: D-38의 배포 빌드 인자 추가)은 Phase 3에서 하고, 변수 등록과 배포는 사용자에게 보고만 합니다.

#### 3.2 사용자 결정 (2026-10-08)

사용자가 '바' 15건과 부속 결정 3건을 모두 권고안대로 확정했습니다. 선택지와 근거는 [phase3-triage](../release/plan70/phase3-triage/) 보고서의 해당 절에 있습니다.

| 항목 | 확정 내용 | 처리 위치 |
|---|---|---|
| D-02 | 호출처 없는 5개 자원 한도 모델(`enforce_quota`)을 지웁니다. 실제로 막는 4가지 한도는 그대로입니다 | Phase 3 |
| D-03 | `/tick`에 하루 1회 마감 점검 단계를 두어 D-7, D-3 앱 안 알림을 보냅니다. 중복 방지 기록 표를 새 migration으로 둡니다 | Phase 3, Phase 6에서 원천 사건으로 연결 |
| D-09 | 선언 표만 검사하던 무인 실행 가드 함수와 시험을 지우고, 실제 경로의 중지·한도 시험을 출시 게이트로 삼습니다 | Phase 3 |
| D-13 | `Outbox`, `Checkpointer` 포트에 mypy가 보는 적합 확인을 둡니다. 소비자 없는 `Checkpointer` 포트를 지웁니다 | Phase 3 |
| D-14 | `release_gates.py`의 사본 함수와 사본 시험을 지우고, 실제 코드 시험을 출시 게이트로 옮깁니다. 개인정보 목적 외 이용 금지는 공백으로 등재해 따로 정합니다 | Phase 3 |
| D-20 | 평가 실행기가 없으면 골든 평가를 건너뛰고 '구성 안 됨'과 사유를 보고합니다. 실행기 없는 평가 요청은 거절합니다 | Phase 3 |
| D-22 | 쓰지 않는 결제 웹훅 서명 함수와 공급자 없는 설정값을 지웁니다. 웹훅 수신은 billing-3에서 만듭니다 | Phase 3 |
| D-23 | 점검 사진은 사람이 판정하는 방식으로 확정하고 AI 사진 판독 사슬과 `rendered_results` 표를 지웁니다. D-35 문서 정정을 함께 합니다 | Phase 3 |
| D-37 | 운영 기능 플래그 목록에 `ASSISTANT_CONVERSATION`을 더해 질문 패널을 켭니다. 켜기 전 모델 비용 상한과 개인정보 처리를 확인하고, GitHub 변수 등록은 사람이 합니다 | Phase 3(레포 부분) |
| D-42 | 매니저는 자율도 레벨 대신 행동 규칙(A8)을 씁니다. 승급 화면 문구를 사실대로 고치고, 현재 사실을 고정하는 센서를 둡니다. 기존 판정 경로의 레벨 장치는 PLAN_61에서 따로 정합니다 | Phase 3(문구·센서), Phase 5~7(A8) |
| D-44 | 운영자 긴급 정지 도구와 runbook 절차를 만듭니다. 전용 DB 역할을 둘지는 운영 담당이 정합니다 | Phase 3 |
| D-45 | 노무 센서가 빈 표를 읽는다는 사실을 공백 센서로 등재합니다. lab01을 켜거나 접을 때 해결합니다 | Phase 3 |
| D-55 | `Outbox` 포트와 운영 구현의 불일치는 실패 사실을 시험으로 고정하고, 외부 효과 등록부(A6)와 함께 고칩니다 | Phase 3(시험), Phase 4~5(수정) |
| D-56 | 로컬 worker 진입점(`scripts/dev/run_local_dev_worker.py`)을 만들고 라이브 e2e가 그 포트의 `/tick`을 부르게 합니다 | Phase 3 |
| D-57 | 판정 문장을 저장하기 전에 식별번호를 감지해 가리고, 같은 가드를 Phase 5의 기억 쓰기에도 씁니다 | Phase 3, Phase 5 |
| Q-MA-1 | 직원 화면의 거짓 '준비 중' 표시(D-36)를 지우고, 쓰임이 없어지는 `PendingWiring` 컴포넌트와 관련 센서를 함께 지웁니다 | Phase 3 |
| Q-MA-2 | 정기 청구 스크립트는 유지하고 Job 설계는 PLAN_66 후속으로 둡니다. `scripts/README.md`에 표시만 합니다 | Phase 3(문서) |
| 기준선 | 추적 이진 자산 상한을 근거와 함께 25MB에서 30MB로 올립니다. 파일은 지우지 않습니다 | Phase 3 |

#### RED
- [x] 3.1 각 항목의 근거 `파일:줄`을 다시 읽어 분류를 확정하고 이 표를 갱신합니다. 결과는 3.1 확정 분류 표에 있습니다.
- [x] 3.2 '바' 분류를 권고안과 함께 사용자에게 확인합니다. 한 번에 최대 4건씩 묻습니다. 결과는 3.2 표에 있습니다.
- [x] 3.3 '가'와 '바' 항목마다 결함을 재현하는 시험을 먼저 씁니다. 예를 들어 D-01은 체크포인트에 전화번호가 저장되지 않는지, D-33은 설정 값이 1일 때 런타임이 깨지지 않는지, D-39는 배포 설정 이름과 읽는 이름이 같은지를 확인합니다. 항목별 재현 시험과 실패 출력은 [phase3-runs](../release/plan70/phase3-runs/)에 있습니다. 결함이 아니라 비어 있던 시험을 채운 항목(D-52, D-54)은 처음부터 통과하는 특성화 시험을 쓰고, 코드를 일부러 깨뜨려 그 시험이 실패하는지 확인했습니다.

#### GREEN
- [x] 3.4 보안 관련 항목을 먼저 고칩니다(D-01 체크포인트 살균 가드 배선, D-07 OKF 안전 필터, D-14 보안 시험이 실제 경로를 검증하도록 변경). D-01은 `143b967b`, D-07은 특성화 시험 `7d435234`, D-14는 `1ca9d7d5`입니다. D-14의 `eval_sampling_retention` 행은 표본 비율 검증만 재는 근사이며, 차단 조건 유지 여부는 사용자 결정으로 남겼습니다(8.6절).
- [x] 3.5 나머지 '가', '바' 항목을 고칩니다. 결과는 8.5절의 항목 표에 있습니다. D-55는 고치지 않고 `xfail(strict=True)`로 고정했으며 4.14에서 고칩니다.
- [x] 3.6 '마' 항목의 문서와 화면 표시를 정정합니다.

#### REFACTOR
- [x] 3.7 고친 코드의 중복을 정리하고, `docs/operations/REMAINING_WORK_20260906.md`의 해당 항목 상태를 갱신합니다. 실행 담당이 secret-14, billing-3, impl-fn-orphan-1, impl-unwired-4 등에 처리 줄을 더했고, 주 세션이 web-wire-4(D-38), ext-pub-1(D-21a)에 처리 줄을 더하고 web-wire-8(D-36)을 확인한 뒤 완료로 바꿨습니다.

#### Quality Gate
- [x] 50건 모두 분류가 확정되어 있고, 이 Phase에서 처리할 항목이 모두 처리되어 있습니다. 새로 찾은 D-51~D-57도 처리했습니다(8.5절).
- [x] 새로 쓴 재현 시험과 영향받는 시험이 통과합니다. 보안 항목은 `uv run pytest -m security`의 관련 시험도 통과합니다. PG 없는 보안 시험은 `pytest test`에서, PG 보안 시험 8개 파일은 PG 대상 시험에서 통과했습니다(8.5절 게이트 표).
- [x] '사' 분류 항목의 필요한 외부 조치를 사용자에게 보고했습니다. 내용은 8.6절의 '사람이 할 일'에 있습니다.

**Rollback**: 항목별 커밋을 되돌립니다.

### Phase 4: 에이전트 실행 경로의 틈 막기
**Goal**: 매니저를 올리기 전에 Deep Agents 경로의 틈 5가지(설계 §4.11)를 막습니다. 이 Phase의 변경은 patrol과 concierge에도 적용됩니다.
**Status**: Pending

#### RED
- [ ] 4.1 `/tick` 에이전트 경로가 durable 예산 원장을 쓰는지 확인하는 시험(두 tick에 걸친 누적 상한)
- [ ] 4.2 조립된 에이전트에 general-purpose subagent가 없는지 확인하는 시험
- [ ] 4.3 매장 ID 없는 run이 `StoreId("None")`으로 실행되지 않고 거부되는 시험
- [ ] 4.4 그래프 실행 중 중지 요청이 다음 모델 호출 전에 반영되는 시험
- [ ] 4.5 `recursion_limit`과 모델 호출 상한의 관계 시험
- [ ] 4.11 외부 효과 등록부(A6): 매니저 도구마다 외부 효과 종류(없음, 게시, 발송, 지출)가 등록되어 있고, '없음'이 아닌 도구는 승인 기록 없이 실행되지 않는다는 센서
- [ ] 4.12 하위 에이전트 상속(A5): 이름 있는 하위 에이전트가 매장 범위·정책·한도 middleware를 상속하고, 외부 효과 도구를 받지 못하며, 부모 권한을 넘지 못한다는 시험(설치본 `deepagents==0.7.5`의 `SubAgent`가 `tools`, `middleware`, `skills`, `permissions`를 따로 받음)
- [ ] 4.13 `src` 전체에서 게이트웨이를 거치지 않는 `init_chat_model` 직접 호출을 금지하는 센서(D-53)

#### GREEN
- [ ] 4.6 `build_runtime_model_gateway`를 `/tick` 에이전트 경로에 연결합니다.
- [ ] 4.7 `HarnessProfile`로 general-purpose subagent를 끕니다.
- [ ] 4.8 매장 범위 검사를 추가합니다.
- [ ] 4.9 실행 확인 middleware(중지 요청, run 버전)를 만듭니다. 접수자 권한 확인은 Phase 5에서 매니저용으로 확장합니다.
- [ ] 4.10 한도 값을 정리합니다. `max_no_progress_turns`처럼 설명만 있고 읽는 코드가 없는 제동은 실제로 만들거나 설명을 고칩니다(8.6절).
- [ ] 4.14 외부 효과 등록부를 만들고, 승인 뒤 실행 경로에서 `Outbox` 포트와 운영 `OutboxService`의 시그니처를 맞춥니다(D-55). `PolicyProviderPort`를 운영 시그니처로 고칠지 지울지 정합니다.

#### Quality Gate
- [ ] 에이전트 관련 단위·PG 시험과 MON-03 lifecycle 시험이 통과합니다.
- [ ] 기존 patrol·concierge 시험이 통과합니다.

**Rollback**: Phase 4 커밋을 되돌립니다. 매니저 경로는 아직 바뀌지 않았으므로 영향이 없습니다.

### Phase 5: 매니저 에이전트와 대화 경로
**Goal**: 점주 메시지가 에이전트 run 1개를 깨우고, 에이전트가 답변하고 업무 초안을 제안합니다. 접수 이후는 기존 흐름을 씁니다.
**Status**: Pending

#### RED
- [ ] 5.1 도메인: 깨우는 입력 값 객체, 멱등 키 규칙
- [ ] 5.2 깨우기 use case: 메시지 입력 → 권한 확인 → run 생성. 권한을 잃으면 run을 만들지 않습니다(P1). 같은 메시지로는 run 1개만 만듭니다(P6). 같은 대화에 진행 중인 run이 있으면 새 입력을 대기시킵니다
- [ ] 5.3 도구: 답변 작성(P3, P11), 업무 초안 제안(검토 hash 유지, 대상은 대화 매장만, P12)
- [ ] 5.4 middleware: 실행 확인에 접수자 권한과 입력 보존 기한을 추가합니다(P1, P8). 모델 호출 사이에 권한이 철회되면 다음 호출을 막습니다
- [ ] 5.5 에이전트 시험: 고정 응답 모델로 질문에는 답변만 하고, 업무 요청에는 초안 제안까지 수행합니다
- [ ] 5.6 mgr01 readiness 평가를 새 경로 기준으로 정합니다(D-06). (a) `manager_message_worker_configured()`를 새 경로의 단일 개방 관문으로 두고, 새 경로를 고르면 결정 서명 설정(`MANAGER_DECISIONS_ENABLED`, `MANAGER_DECISION_VALIDATION_KEYS_JSON`)을 요구하지 않습니다. (b) mgr01은 `outer_graph`에 올리지 않고 staged 승인을 유지합니다. 올리기로 바꾸면 `active_sensor` 요구, sensor 등록, 운영 manifest 항목을 같은 커밋에서 함께 추가합니다. (c) `missing_readiness_requirements`와 mgr01의 `manager_sources`·`manager_consumer` 요구는 호출처를 만들지 않으면 지우고, 시험(`test_capability_catalog.py:110`)은 남은 capability로 옮깁니다
- [ ] 5.7 웹 계약: 접수 결과 복원이 결정 ID 없이 동작합니다. 이 Phase는 `AppShell` 화면을 `AgentOwnerShell`로 옮기지 않습니다. `web/lib/assistant-surfaces.test.ts`와 `e2e/tests/assistant-panel.spec.ts`가 변경 없이 통과하면 D-27을 닫습니다
- [ ] 5.12 매장 기억(A1): 기억 쓰기·조회·고치기·잊기 도구와 API. 매장 사실과 점주 선호는 자동 저장하고 점주가 볼 수 있습니다. 행동을 바꾸는 기억은 승인 기록 뒤에만 문맥에 들어갑니다. 저장 전에 식별번호를 가리는 가드(D-57과 같은 가드)를 지납니다. 저장소(soft memory 표 재사용 또는 `agent_store`)는 결정 6에 따라 이 Phase 착수 전에 정합니다
- [ ] 5.13 목표(A3): 업무 초안 제안 도구가 목표 1개에 업무 초안, 반복 책임, 다음 확인을 묶어 제안합니다. 점주가 한 번 접수하면 묶인 항목이 목표를 참조합니다
- [ ] 5.14 하위 에이전트(A5): 마진 원인 조사, 지원사업 조사 하위 에이전트가 읽기 도구만으로 조사하고 주 에이전트에 보고합니다
- [ ] 5.15 매장 기본 문맥(A7): `before_agent`가 연결 데이터로 만든 매장 프로필(메뉴·가격, 영업시간, 직원 명단, 연결 원천)을 문맥에 넣습니다
- [ ] 5.16 행동 규칙(A8): 매니저의 승인 여부를 자율도 레벨이 아니라 외부 효과 등록부로 정한다는 시험
- [ ] 5.18 매니저 deep agent의 메시지 상태가 체크포인트에 저장될 때 식별번호가 남지 않는다는 시험(D-01의 남은 부분). 메시지에 가드를 거는 자리(middleware 또는 저장 전 처리)는 5.8 조립에서 정합니다

#### GREEN
- [ ] 5.8 매니저 에이전트를 조립(시스템 프롬프트 1개, skill 3개, 도구, middleware)하고 driver 분기를 교체합니다. 플래그로 새 경로를 선택합니다
- [ ] 5.9 메시지 pass가 에이전트 run을 만들도록 바꿉니다. 처리 지연 표시(`processing_delayed`)는 run 상태에서 가져옵니다
- [ ] 5.10 업무 접수가 결정 원장 없이 Case를 엽니다. 접수 snapshot에서 결정 참조를 뺍니다
- [ ] 5.11 웹 복원 검사와 OpenAPI 산출물을 갱신합니다
- [ ] 5.17 매장 기억, 목표, 하위 에이전트, 매장 기본 문맥을 구현합니다. SPEC §7.5를 A1에 맞게 개정합니다(원문 보존, 개정 문단 추가)

#### Quality Gate
- [ ] 대화·초안·접수 PG 시험, 보안 시험(RLS, privacy), 웹 vitest가 통과합니다.
- [ ] Playwright `agent-conversation`, `agent-intake`가 새 경로에서 통과합니다.
- [ ] 계약을 바꾸는 Phase이므로 `verify:full`을 1회 실행합니다.

**Rollback**: 플래그로 옛 경로를 선택합니다. 옛 경로 코드는 Phase 8까지 남아 있습니다.

### Phase 6: 후속 확인과 원천 사건
**Goal**: 예약 확인과 원천 사건이 같은 에이전트를 깨우고, 에이전트가 다음 확인 예약, 결과 기록, 완료, 인계를 도구로 수행합니다. 재확인·재판단 단계를 대체합니다.
**Status**: Pending

#### RED
- [ ] 6.1 도구: 다음 확인 예약(300초~366일, 미래 시각, 대상 업무가 monitoring일 때만), 결과·완료(완료 계약을 충족할 때만. 사람 확인이 필요한 계약은 확인 기록 필요), 점주에게 묻기, 사람에게 넘기기
- [ ] 6.2 깨우기 use case: due 약속 → run, 원천 영수증 → 대상 업무 run. 사람이 맡은 업무는 깨우지 않습니다(P7). 깨우기 use case는 원천 영수증을 대상 업무에 연결하기 전에 `is_supported_receipt_source`로 출처를 검사하고, 미지원 출처는 run을 만들지 않고 영수증을 `unsupported_source`로 격리합니다(D-04)
- [ ] 6.8 활동 기록(A4): 감사 사건, 끝난 run, 진행 중인 업무, 재개 약속 원장의 예정 확인, 승인 대기를 시간순으로 모은 읽기 API와 웹 화면. 매장 범위와 접수자 열람 규칙(P2, P3)을 지킵니다
- [ ] 6.9 마감 점검(D-03)의 결과를 원천 사건으로 기록해 매니저가 준비 상태를 덧붙여 알리게 합니다. 매니저가 꺼져 있으면 Phase 3의 단순 알림을 그대로 보냅니다
- [ ] 6.3 반복 행동을 감지하고 한도를 넘으면 사람에게 넘깁니다(P9)
- [ ] 6.4 업무를 중지하면 진행 중인 run의 다음 도구 호출이 거부되고, 그 업무의 재개 약속이 닫힙니다(P7, D-05)
- [ ] 6.5 지시가 충돌하면 에이전트가 점주에게 묻고 업무를 판단 대기로 둡니다(P13, 결정 4)

#### GREEN
- [ ] 6.6 재개 약속 원장에 에이전트 확인 목적을 추가합니다(migration). migration은 `purpose` CHECK와 `app.cancel_wakeups_when_case_leaves_monitoring()`의 목적 목록에 새 목적을 함께 넣고, 업무를 중지·인계하면 새 목적의 active 약속이 0개가 되는 PG 시험을 둡니다(D-05)
- [ ] 6.7 도구 adapter와 깨우기 경로를 구현하고, 플래그로 새 경로를 선택합니다

#### Quality Gate
- [ ] 재개, 원천 사건, 업무 제어 PG 시험과 Playwright `agent-work-controls`, `agent-margin-reobserve`가 통과합니다.

**Rollback**: 플래그로 옛 재확인·재판단 경로를 선택합니다.

### Phase 7: 반복 책임과 직원 연락
**Goal**: 반복 책임의 회차·조회·중지 흐름과, 에이전트가 시작하는 직원 연락 흐름을 끝까지 연결합니다.
**Status**: Pending

#### RED
- [ ] 7.1 도메인: 회차 키, 밀린 회차는 최신 1개로 합침(P6), 중지된 책임은 회차 없음(P7)
- [ ] 7.2 깨우기 use case: 회차 업무를 멱등하게 열고 run을 만듭니다. 업무 날짜는 회차의 한국 날짜입니다(D5)
- [ ] 7.3 책임 조회·중지 API: 중지 CAS(409), 매장 관리 역할 전원 중지 가능, 검토 내용은 접수자만 열람, 재개 요청 거절, 중지와 회차가 경합하면 한쪽만 성공. 책임 중지가 성공하면 같은 트랜잭션에서 그 책임의 반복 확인 약속을 `cancelled`로 닫고(reason `responsibility_stopped`), 닫은 뒤 tick이 회차를 열지 않는 PG 시험을 둡니다(D-05)
- [ ] 7.4 직원 연락 준비 도구: 준비본과 승인 요청 생성, run당 1회, 승인 전 발송 없음(P4)
- [ ] 7.5 직원 연락 결속 키 변경과 웹 파서 시험
- [ ] 7.6 웹: 책임 상세 화면과 중지 버튼. 새 화면이 쓰는 셸을 정하고, `AgentOwnerShell`을 쓰면 `assistant-surfaces.test.ts`의 화면 목록을 같은 커밋에서 고칩니다(D-27)
- [ ] 7.8 기본 아침 점검(A2): 매장마다 하루 1회 점검 책임이 기본으로 켜지고, 점주가 끌 수 있으며, 점검은 제안과 앱 안 알림만 만들고 외부 효과가 없다는 시험. 모델 비용은 매장별 한도 안에서 씁니다
- [ ] 7.9 목표 진척(A3): 목표에 묶인 업무와 회차의 결과로 진척을 보여 주는 API와 화면

#### GREEN
- [ ] 7.7 회차 깨우기, 책임 API, 연락 도구, 결속 변경, 웹 화면을 구현합니다
- [ ] 7.10 기본 아침 점검과 목표 진척을 구현합니다

#### Quality Gate
- [ ] 반복 책임·연락 PG 시험, 웹 vitest, 새 Playwright 흐름(반복 책임 접수 → 조회 → 중지, 연락 승인)이 통과합니다.
- [ ] 계약을 바꾸는 Phase이므로 `verify:full`을 1회 실행합니다.

**Rollback**: 플래그로 반복 책임 접수를 닫습니다(접수가 `accepted`로 응답하지 않음).

### Phase 8: 옛 파이프라인 제거와 최종 검증
**Goal**: 단계 파이프라인의 코드, 시험, 테이블과 목록의 등급 5를 제거하고 전체를 검증합니다.
**Status**: Pending

#### RED
- [ ] 8.1 DROP migration 시험: 공용 Case 트리거 4개와 `app.restrict_manager_case_update`를 정리한 뒤에도 근무·마진·지원사업 업무 갱신이 계속 성공합니다. 트리거 중 `manager_case_cancels_monitoring_wakeup`은 중지·인계가 약속을 닫는 유일한 DB 장치이므로, 지운 뒤에도 중지가 active 약속을 닫는다는 단언을 넣거나 8.3에서 이 트리거만 지우지 않습니다(D-05)
- [ ] 8.7 질문 패널 흡수(M11): 화면 우하단 질문 패널의 조회 기능을 매니저 도구로 옮기고, 버튼이 매니저 대화를 열게 바꿉니다. 그다음 `/v1/assistant/*`, `web/components/assistant/`, `ASSISTANT_CONVERSATION` 플래그를 지웁니다
- [ ] 8.2 run 큐 claim SQL이 제거된 테이블을 참조하지 않습니다

#### GREEN
- [ ] 8.3 DROP migration을 트리거 → 함수 → 테이블 순서로 작성합니다
- [ ] 8.4 단계 consumer, 결정 원장, claim, 회차, 재확인, 재판단 코드와 시험을 제거합니다. composition의 단계 조립과 단계 플래그도 제거합니다. 목록 §6의 등급 5와 등급 4의 `/v1/manager/*` 10개 route를 이 단계에서 처리합니다
- [ ] 8.5 OpenAPI 산출물을 다시 생성하고, 제거된 API의 BFF와 웹 코드를 정리합니다

#### REFACTOR
- [ ] 8.6 AGENTS.md, `docs/agents/execution-status.md`, TESTING.md, PLAN68 인계 문서를 새 구조에 맞게 고칩니다

#### Quality Gate
- [ ] `pnpm run verify:full` 1회와 매니저 Playwright 전체가 통과합니다.
- [ ] Clean Architecture 센서, LangChain 생태계 센서, 미러 센서가 통과합니다.

**Rollback**: DROP migration은 데이터를 되돌릴 수 없습니다. 따라서 8.3 전에 Phase 5~7의 새 경로가 기본 경로로 동작하고 관련 Playwright가 통과하는지 확인합니다. 문제가 있으면 8.3을 미룹니다.

## 6. 위험

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 공용 Case 트리거를 잘못된 순서로 지워 다른 업무 기능이 멈춤 | 중간 | 높음 | 8.1 시험을 먼저 작성합니다. 트리거 → 함수 → 테이블 순서를 지킵니다 |
| 쓸모없는 코드로 분류한 항목이 실제로는 동적 참조나 조립된 경로로 쓰임 | 중간 | 중간 | 묶음 단위로 커밋하고 묶음마다 시험을 실행합니다. 레거시 정리 센서처럼 대체재가 있는지 먼저 확인합니다 |
| 등급 3 제거로 다른 계획(PLAN61, PLAN66, PLAN68 M4 이후)이 쓰려던 코드가 사라짐 | 높음 | 중간 | 계획 문서의 해당 줄에 제거 사실과 복원 방법을 기록합니다 |
| 모델 판단이 바뀌어 고정 응답 시험만으로는 실제 품질을 알 수 없음 | 높음 | 중간 | 보장은 도구·middleware 시험으로 고정합니다. 품질은 Langfuse 평가 세트로 따로 측정합니다 |
| 회차마다 모델을 호출해 비용이 늘어남 | 높음 | 중간 | 실행당 한도와 durable 예산 원장(Phase 4)으로 상한을 둡니다 |
| 다른 세션이 같은 작업 트리를 수정함 | 중간 | 중간 | Phase를 시작할 때 `git status`를 확인하고, 이 계획의 변경만 커밋합니다 |

## 7. 진행 기록

- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100%
- Phase 4: 0%
- Phase 5: 0%
- Phase 6: 0%
- Phase 7: 0%
- Phase 8: 0%

## 8. Notes

### 8.1 Phase 1 기준선 (2026-10-07, HEAD `79001c46`, Windows PC)

| 대상 | 명령과 조건 | 결과 |
|---|---|---|
| 정적 검사 | `pnpm run verify:static` | 통과. `uv lock --check`, `ruff check`, `ruff format --check`(2,016개 파일), `mypy`(763개 소스 파일) |
| 하네스 센서와 매니저 단위 시험 | `pytest test/harness` + `test/unit`의 매니저 관련 101개 파일, PG 환경 변수 없음, `PYTHONUTF8` 미설정 | 2,324 passed, 68 failed, 2 skipped(289.56초) |
| 같은 실패 중 65건 재실행 | 실패한 5개 파일을 `PYTHONUTF8=1`로 실행 | 89 passed |
| 매니저 PG 시험 | `test/integration`, `test/security`의 매니저 관련 78개 파일, `127.0.0.1:55468/storeos_k05`, `PYTHONUTF8=1` | 929 passed, 1 failed(1시간 45분 54초) |
| PG 실패 1건 재실행 | `test_manager_message_recovery_pg.py` 단독 실행 | 4 passed(195초) |

실패의 원인은 다음과 같습니다.

- **기존 실패 3건(하네스).** `test_env_key_parity.py`는 `MANAGER_RESPONSIBILITIES_ENABLED`가 `.env.example`에 없어 실패합니다. `test_security_gate_scope.py`는 보안 시험 기준선이 실측보다 10% 넘게 뒤처져 실패합니다. `test_tracked_binary_assets_stay_bounded.py`는 추적 이진 자산이 상한 25.0MB를 넘어 실패합니다. 세 건 모두 `docs/release/plan68/p1-reassess-binding-restore-plan-20261007.md` §7이 HEAD `6b70a39f`에 이미 있던 실패로 기록했습니다. 보안 기준선은 Phase 2 마지막 묶음에서 다시 고정하고, 나머지 두 건은 Phase 3에서 처리합니다.
- **D-51(새 항목).** 시험 5곳이 fixture JSON이나 SQL을 `read_text()`로 인코딩 지정 없이 읽습니다(`test/unit/domain/test_manager_recurring_review.py:40` 외 4곳). Windows 기본 인코딩(cp949)에서는 UTF-8 파일을 읽지 못해 65건이 실패합니다. Linux CI와 `PYTHONUTF8=1`에서는 통과합니다. 따라서 제품 결함이 아니라 시험의 이식성 결함이며, Phase 3 '가' 분류에서 `encoding="utf-8"`을 지정해 고칩니다. 고치기 전까지 이 PC에서는 `PYTHONUTF8=1`로 시험을 실행합니다.
- **PG 실패 1건.** `test_worker_killed_right_after_the_review_commits_is_not_published_twice`에서 자식 worker가 `os._exit(137)` 지점에 닿기 전에 `IllegalTransition`으로 종료 코드 3을 냈습니다. 같은 파일을 단독으로 다시 실행하자 4건 모두 통과했습니다. 기준선 실행 중에는 읽기 전용 subagent 6개가 함께 실행되어 CPU 부하가 높았습니다. 원인은 확정하지 못했고 시점 경합으로 추정합니다. 이 경로(메시지 처리 복구)는 Phase 5에서 바뀌므로, Phase 5의 PG 시험에서 다시 관찰합니다.

### 8.2 시험 실행 환경 메모

- PG 시험 DB는 `127.0.0.1:55468/storeos_k05`를 씁니다. 환경 변수는 `STOREOS_TEST_ADMIN_DSN`, `STOREOS_TEST_APP_DSN`, `STOREOS_TEST_SANDBOX_CONTROL_DSN` 3개이며, 값은 `test/conftest.py` 기본값과 같은 로컬 시험용 역할을 쓰고 DB 이름과 포트만 바꿉니다. 같은 컨테이너의 `storeos_dev`는 시험에 쓰지 않습니다.
- 매니저 PG 시험 78개 파일은 이 PC에서 약 1시간 46분이 걸립니다. 따라서 Phase마다 바뀐 파일의 PG 시험만 실행하고, 전체는 계약을 바꾸는 Phase 끝에 실행합니다.
- `pnpm run verify:sensors`(`pytest test` 전체)에 PG 환경 변수를 주면 PG 시험까지 모두 실행됩니다. 2026-10-08에 Phase 2 게이트를 이 방식으로 시작했는데, 1시간 13분 동안 22%만 진행되어 중단했습니다. 따라서 Phase 게이트의 `pnpm run verify`는 PG 환경 변수 없이 실행하고, PG 시험은 그 Phase가 바꾼 영역의 파일만 따로 실행합니다. PG 시험 전체 실행은 계약을 바꾸는 Phase(5, 7, 8)의 끝에 합니다.

### 8.3 Phase 2 결과 (2026-10-08, HEAD `fbb25dc7`)

Phase 2는 삭제 명세 6건을 영역별 실행 담당이 나누어 처리했습니다. 사용자 결정을 기록한 커밋 `a14c9a8a` 다음부터 `fbb25dc7`까지 커밋은 81개입니다. 이 범위에서 파일 556개가 바뀌었고, 21,403줄을 지우고 3,460줄을 더했으며, 파일 146개를 지웠습니다. 더한 줄은 대부분 옮긴 시험, 계약 문서의 개정 문단, 새로 쓴 보안 시험과 migration 시험입니다. 묶음별 기록은 [phase2-runs](../release/plan70/phase2-runs/)에 있습니다.

| 디렉터리 | 바뀐 파일 | 지운 줄 | 더한 줄 |
|---|---|---|---|
| `src` | 167 | 8,591 | 321 |
| `test` | 200 | 9,271 | 1,937 |
| `web` | 96 | 2,843 | 989 |
| `e2e` | 19 | 279 | 60 |
| `scripts` | 7 | 328 | 3 |
| `docs` | 63 | 235 | 332 |

Phase 2 게이트는 HEAD `fbb25dc7`에서 다음과 같이 실행했습니다. Python 센서는 PG 환경 변수 없이 실행했고(8.2절), PG 시험은 Phase 2가 바꾼 영역의 15개 파일만 따로 실행했습니다.

| 대상 | 명령과 조건 | 결과 |
|---|---|---|
| 정적 검사 | `pnpm run verify:static` | 통과. `ruff check`, `ruff format --check`(1,905개 파일), `mypy`(697개 소스 파일) |
| 웹 검사 | `pnpm run verify:web` | 통과. vitest 264개 파일(3개 건너뜀)에서 3,340건 통과(6건 건너뜀), e2e mock 6건, `archive/mobile` 61건, `api:check` |
| Python 센서 | `pytest test`, PG 환경 변수 없음, `PYTHONUTF8=1` | 11,179건 중 8,033건 통과, 3,144건 건너뜀(PG 시험), 2건 실패(기준선 `test_env_key_parity`, `test_tracked_binary_assets_stay_bounded`). 11분 52초 |
| PG 대상 시험 | migration 0177, 표 스키마, sandbox 원장과 RLS, `RunContextResolver`, 에이전트 테넌트 격리, 지운 route가 있던 API 8개 파일 등 15개 파일, `127.0.0.1:55468/storeos_k05` | 183건 통과. 6분 18초 |
| 문서 반영 뒤 하네스 | `pytest test/harness`, 이 절과 `phase2-runs/`를 스테이징한 뒤 | 712건 통과, 4건 실패. 2건은 기준선 실패이고, 2건은 옮긴 보고서의 메모리 슬러그 표기 1건이 인용으로 세어진 것이라 표기를 고친 뒤 `test_memory_citations_resolve.py` 등 3개 파일 24건이 통과했습니다 |

주요 결과는 다음과 같습니다.

- **구 `[surface]` 표면.** 키 16개를 지우고 8개(owner, hq, labor, monitoring, forecast, franchise, social, location)를 남겼습니다. 지우기 전에 '이번 달 모델 비용' 칸, 승인함 대상 라벨 표, e2e 필수 spec 집합, 재고 경계 문구를 새 셸 화면으로 옮겼습니다(GS-P1~GS-P4).
- **승인 도구 표면과 `context.py`.** 먼저 두 보안 불변식(호출자 입력이 actor·tenant를 바꾸지 못함, 하위 에이전트가 부모 권한을 넘지 못함)을 `RunContextResolver` 경로 시험으로 옮겼습니다(C7a). 새 시험은 일부러 넣은 결함 9종(M1~M9)에서 모두 실패하는 것을 확인했습니다. 그다음 승인 도구 표면, 알림 경계, 특권 행위 게이트, `context.py`를 지웠습니다(C6, C7b).
- **화면 없는 API.** 제거 권고 route 9개를 지웠습니다(R1~R4).
- **DB 객체.** migration `0177_plan70_drop_unused_db_objects.sql`이 표 6개(`messages`, `sessions`, `break_glass_grants`, `tax_review_packages`, `sales_snapshots`, `payment_obligations`)와 sandbox v1 함수 5개를 지웁니다. 이 migration은 대상 표에 행이 하나라도 있으면 오류 55000으로 멈춥니다. 로컬 `storeos_dev`에서 6개 표의 행 수는 모두 0이었습니다.
- **보안 표시 시험.** 대상 코드가 사라진 보안 표시 시험은 그 코드와 같은 커밋에서 지우고, 지운 시험 이름을 커밋 본문에 적었습니다(P2-Q1). 보안 시험 기준선은 Phase 1 시작의 233파일·978함수에서 228파일·956함수로 다시 고정했습니다(`fbb25dc7`).

'확인한 뒤 제거' 결함 7건의 결과는 다음과 같습니다.

| 항목 | 결과 | 묶음 |
|---|---|---|
| D-08 | `PolicyBoundNotifyPort`를 만드는 `src` 코드가 0건임을 확인했습니다. 실제 알림은 `InAppNotifyDriver`와 outbox가 보냅니다. 확인 후 지웠습니다 | C6 |
| D-09 | **지우지 않았습니다.** 무인 실행(`TriggerKind.SCHEDULE`, `EVENT`)의 가드 4종(`amount_cap`, `night_send_block`, `rate_limit`, `kill_switch`)을 코드로 표현한 곳은 `run_rule_policy.py`의 `unattended_guardrails_enforced`뿐입니다. 그런데 `automation_scheduler.py`, `automation_worker.py`, `tick.py`는 이 함수를 부르지 않습니다. 또한 이 함수의 시험이 `readiness_manifest.json`의 차단 게이트로 등재되어 있습니다. 운영 경로가 무인 실행 가드를 강제하지 않는다는 점이 결함 후보이므로 Phase 3 3.1에서 다시 분류합니다 | a1 보류 |
| D-10 | `authorize_privileged_action`의 `has_dry_run` 항목이 실제 경로에 없고, R3/R4 실행은 `kernel/policy_hook.py`와 승인 saga가 맡는다는 것을 확인했습니다. 사용자 결정 P2-Q4에 따라 dry-run 필수 규칙을 코드 게이트로 두지 않고 지웠습니다 | C6 |
| D-11 | 운영 경로 `api/invitations.py`가 도메인 `StaffRegistration`을 거치고, 요청 모델의 `selfConsentRef`가 필수(`min_length=1`)임을 확인했습니다. 따라서 `register_staff` use case를 지웠습니다 | C3 |
| D-12 | 보존 기한 규칙(`retention_until > created_at`)이 migration 0078의 CHECK 제약에 같은 규칙으로 있음을 확인한 뒤 `RedactedSummary` 데이터클래스를 지웠습니다 | C1a |
| D-24 | '대상 테넌트와 global만 검색' 보증은 AGE 어댑터 시험에 이미 있었습니다. 빠져 있던 '잘못된 주입 정책 값은 격리' 보증은 AGE 쪽에 먼저 추가했습니다(P-a). 폭주 차단 시험은 지우지 않고 `build_patrol_agent`로 다시 썼습니다(B3) | B3, B6a |
| D-29 | 호출처가 0건이고, OAuth 콜백이 이 BFF를 거치지 않고 백엔드를 직접 호출함을 확인한 뒤 지웠습니다. 보안 감사 문서의 해당 지적에 해소 사실을 덧붙였습니다 | W3 |

지우지 않고 남긴 항목은 다음과 같습니다.

- **사용자 결정으로 보류한 항목.** Langfuse 실험 어댑터 3모듈(P2-Q6, Phase 5에서 다시 판단), 법령·출처 감시 스크립트, 청구·비용 스크립트 3개, Supabase → Cloud SQL 이전 도구, `PEO02_INSTRUCTION`(P2-Q10), inner model replay의 표·함수·트리거(P2-Q8, Phase 4에서 다시 판단), 화면 없는 API 중 조건부 9개와 유지 권고 69개(P2-Q9).
- **명세가 보류로 판정한 항목.** `run_rule_policy.py`(D-09와 readiness 게이트), `confirm_schedule`, `margin_explanation.py`, `business_sli.py`(PLAN_68C 검증 명령이 시험을 사용), 규칙 7의 '고칠 대상' 결함 코드, `rendered_result_store`와 `rendered_results` 표(사진·비전 결정 D-23·D-35와 연결).
- **실행 중에 유지로 바꾼 항목.** `okf/at_rest.py`의 `decrypt_at_rest`, `read_source_document`(감사 열람 경로로 쓰일 가능성이 있어 사용자 확인 대상), `pyproject.toml`의 `mcp` 직접 의존(reviewed MCP 실행 경로 `mcp/secure_runtime.py`가 간접으로 사용), DB의 `heartbeat_sandbox_execution_v2`, `pos_connections`, `review_connections`, `telemetry`, `labor_calcs`.

실행 중에 다음 일이 있었습니다.

- 웹 GS 담당이 Python 담당의 스테이징 파일까지 한 번 커밋했다가 되돌리고 다시 커밋했습니다. reflog로 확인한 결과 잃은 변경은 없습니다.
- 공용 문서(`SPEC_화면_배선.md`, `REMAINING_WORK_20260906.md`)에 다른 담당의 미커밋 수정이 있을 때, PB 담당은 임시 인덱스와 `git commit-tree`로 자기 줄만 커밋했습니다. `git fsck`와 작업 트리 상태로 확인했습니다.
- 일부 커밋의 `Co-Authored-By` 꼬리말에 실제 작성 모델 이름(`Claude Sonnet 5.5`)이 들어 있습니다. 커밋을 다시 쓰지 않고 그대로 두었습니다.
- W5가 `activeStaffTab`을 지우자, 우연히 깊은 화면 센서를 통과시키던 경로 문자열이 함께 사라져 센서가 실패했습니다. 계산된 링크로 들어오는 화면을 `_REACHED_OTHERWISE`에 이유와 함께 등재해 고쳤습니다(`d6030fd7`).

### 8.4 Phase 2에서 다음 Phase로 넘긴 항목

**Phase 3(결함 처리)에 추가하는 항목**

| 번호 | 내용 | 근거 |
|---|---|---|
| D-52 | 운영 dossier 취소 경로(`api/grants.py::cancel_dossier`)에 '취소 후 예약 거절'과 '취소와 완료의 경쟁' 시험이 없습니다. B4가 같은 보증을 재던 옛 경로를 지웠으므로, 운영 경로에 시험을 새로 씁니다 | `phase2-runs/p2-run-pd1.md` B4 |
| D-53 | `src`에서 게이트웨이를 거치지 않는 `init_chat_model` 직접 호출을 막던 센서가 B6c에서 대상과 함께 사라졌습니다. 현재 직접 호출은 0건입니다. `src` 전체를 대상으로 하는 금지 센서를 Phase 4에서 둡니다 | `p2-run-pd1.md` B6c |
| D-54 | 운영 구현 `spans_for_documents`의 테넌트 조건(다른 테넌트가 같은 문서·쪽을 인용해도 재승인 대기로 올라오지 않음)을 직접 재는 시험이 없습니다. PG 보안 시험을 씁니다 | `p2-run-pd2.md` B7m |

다음 항목도 Phase 3 3.1에서 함께 확인합니다.

- D-09의 재분류(8.3 표).
- C11이 지운 보안 시험 4개가 재던 규칙은 운영 경로 시험 `test/integration/test_hq_work_plan_authoring_pg.py`의 268행(staff·store_manager 403, 테넌트 경계)과 292행(중간 실패 시 전체 롤백)이 잽니다. 다만 이 시험들에는 `security` 표시가 없으므로, 표시를 붙일지 판단합니다.
- 대응 시험이 사라진 웹 보증 3가지: 구 동의 UI 흐름 4개, `/schedule`의 자동 실행 금지 문장, `/grants`의 외부 제출 금지 e2e 단언. 새 셸 화면에 같은 경계 문구가 필요한지 확인합니다.
- 문서 정정: `e2e/specs/mon-02-margin.md` 4행이 지운 `test/e2e/test_mon02.py`를 인용합니다. `p2-manifest-routes.md` 316행은 `fold_consent_events` 등을 '공유라서 지우지 않음'으로 적었지만 C1c가 지웠습니다. `TECH_SPEC.md`의 포트 표 일부와 'web/, 106 파일' 수치, PLAN_27이 인용하는 `test/unit/kernel/test_run_budgets.py`, PLAN_28의 `VersionSnapshot`은 Phase 2 전부터 실제와 맞지 않았습니다. `0105_declaration_distribution.sql` 8행 주석은 지운 시험 파일을 인용하지만, 적용된 migration이므로 고치지 않습니다.

**Phase 4(에이전트 실행 경로)에서 판단할 항목**

- `PolicyProviderPort`의 시그니처가 운영 구현 `PostgresPolicyProvider.snapshot_for(identity, *, capability)`와 다릅니다. 현재는 `_PORTS_WITHOUT_AN_ADAPTER`에 측정한 사유와 함께 등재되어 있습니다. 포트를 고칠지 지울지 정합니다.
- inner model replay 존치(P2-Q8)와 D-53 금지 센서.

**사용자 확인이 필요한 항목**

- 쓰임이 계획되어 있어 남긴 웹 코드: `traceLabel`(/support의 '오류 참조' 줄), 캠페인 계열 BFF(UI 부착 계획), `margin-trend` BFF(PLAN_68B U09 재사용 계획), `manager-bff.ts`의 `'campaign-manual-result'` 종류와 검증기(소비자 없음).
- `REMAINING_WORK_20260906.md`의 `[web-wire-7]` 체크박스 변경.
- `okf/at_rest.py`의 `decrypt_at_rest`, `read_source_document`를 감사 열람 경로로 남길지.

**선택 정리 후보(호출처 0건이지만 이번 범위에서 남김)**

- `web/app/api/incidents/route.ts`의 GET 핸들러(같은 파일의 POST는 사용 중), `globals.css`의 RunInspector 계열 규칙 11개와 `.dossier-room`.
- BFF가 사라져 화면에서 부르지 않게 된 백엔드 route 4개: `GET /v1/growth/campaigns/{id}/observations`, `POST /v1/growth/campaigns/{id}/manual-result-attestations`, `GET /v1/customer-cases/{id}`, `GET /v1/incidents/{id}`. 사용자 결정 P2-Q9에 따라 남겼습니다.
- `DeclarationDistributionPort.record`(`src` 호출자 0건, PG 시험 5곳만 사용), `DriverRequest.exact_json_numbers`, `require_channel_allowed`와 `KAKAO_CHANNEL`(명세가 남기라고 함), `BusinessRegistrationCheck`(PLAN_48 D5 존치).
- `okf/age_adapter.py`의 `_injection_policy`는 해시할 수 없는 값을 받으면 격리 대신 `TypeError`를 냅니다. 값이 AGE vertex의 스칼라 속성에서만 오므로 운영에서는 닿지 않습니다.

**사람이 할 일**

- hosted DB에 migration 0177을 적용하기 전에, superuser 또는 BYPASSRLS 역할로 6개 표의 행 수를 확인해야 합니다. 행 수 가드가 hosted migration 역할에서 동작하는지는 확인하지 못했습니다.
- 보존 브랜치의 `0177_manager_round_head_runtime_repin.sql`과 migration 번호가 겹칩니다. 그 브랜치를 합칠 때 번호를 다시 매겨야 합니다.

### 8.5 Phase 3 결과 (2026-10-08, HEAD `9fad3194`)

Phase 3는 3.1 확정 분류에 따라 실행 담당 9곳이 항목을 나누어 처리했습니다. 시작 HEAD `2b36bbd0` 다음부터 `9fad3194`까지 커밋은 54개입니다. 이 범위에서 파일 201개가 바뀌었고, 8,400줄을 더하고 3,847줄을 지웠습니다. 더한 줄의 대부분은 결함을 재현하는 시험, 새 센서, migration 시험입니다. 묶음별 기록은 [phase3-runs](../release/plan70/phase3-runs/)에 있습니다.

| 디렉터리 | 바뀐 파일 | 더한 줄 | 지운 줄 |
|---|---|---|---|
| `src` | 33 | 746 | 1,197 |
| `test` | 95 | 6,171 | 2,176 |
| `web` | 19 | 348 | 262 |
| `e2e` | 9 | 77 | 31 |
| `scripts` | 6 | 550 | 74 |
| `docs` | 31 | 414 | 81 |
| `deploy`, `.github` | 5 | 41 | 2 |

항목별 결과는 다음과 같습니다. 근거, 재현 시험의 실패 출력, 변이 확인은 묶음별 기록에 있습니다.

| 분류 | 항목 | 커밋 | 결과 |
|---|---|---|---|
| 가 | D-01 | `143b967b` | 업무 엔진 `_observe`가 체크포인트에 싣는 관측을 살균 가드(`checkpoint_ref`, `checkpoint_safe_signals`)로 거릅니다 |
| 가 | D-04 | `584c0026` | 원천 영수증 쓰기 쪽의 미지원 출처 거절을 PG 시험으로 고정하고, 시험만 쓰던 `new_source_receipt`를 지웠습니다 |
| 가 | D-19 | `91de2bcc` | `ADMIN_ROLES`를 도메인 `write.py` 한 곳에서 정의합니다 |
| 가 | D-25 | `92c82fdf`, `3c74f1bd` | 시연 시드가 api 앱의 `/tick`(404) 대신 프로세스 안에서 tick 런타임을 돌립니다. `3c74f1bd`는 이 커밋이 남긴 줄 길이 위반을 게이트에서 고친 것입니다 |
| 가 | D-28 | `f35d066b` | 발주서 만들기 버튼이 `exportBody`로 본문을 만듭니다. 서버로 가는 본문은 바뀌지 않았습니다 |
| 가 | D-30 | `5fa32eb7` | E2E 가독성 측정기가 대비 기준을 `web/lib/contrast.ts`에서 가져오고, 기준 복제를 막는 시험을 둡니다 |
| 가 | D-33 | `1b4abebc` | `STOREOS_RUN_CHECKPOINTER_SETUP`이 켜져 있으면 `/tick` 서빙 런타임이 기동을 거부합니다 |
| 가 | D-39 | `3a9832a6` | 읽는 코드가 없는 `GRAPH_RECURSION_LIMIT`을 배포 정의와 `.env.example`에서 지우고, 배포 환경 변수마다 읽는 코드가 있는지 보는 센서를 둡니다 |
| 가 | D-49 | `380aaf92` | 보고서 회수 도구의 레포 사본을 홈 사본과 맞췄습니다 |
| 가 | D-51 | `84b336f8` | 인코딩을 지정하지 않은 텍스트 읽기·쓰기 7곳에 `encoding="utf-8"`을 더하고 AST 센서로 막습니다. subprocess `text=True` 17건은 센서에 등재된 채 남았습니다 |
| 가 | D-52 | `22ed4d60` | 운영 dossier 취소 경로의 job 결속 분기를 PG 시험으로 고정했습니다. 제품 결함은 없었습니다 |
| 가 | D-54 | `09b2af74` | `spans_for_documents`의 테넌트 조건을 PG 시험 2개로 고정했습니다 |
| 바 | D-02 | `d70c3b39` | 호출처 없는 5개 자원 한도 모델(`enforce_quota`, `TenantPolicy`)을 지웠습니다 |
| 바 | D-03 | `f4acbda9` | `/tick`이 테넌트마다 하루 1회(한국 시각 9시 이후) 지원사업 마감 점검을 하고, 마감 7일 전과 3일 전에 앱 안 알림을 만듭니다. migration 0179가 중복 방지 기록 표 2개를 둡니다 |
| 바 | D-09 | `bd0baae6` | 선언 표만 검사하던 무인 실행 가드 함수를 지우고, 출시 게이트 `automation_unattended_guardrails`가 실제 경로 PG 시험을 가리키게 했습니다 |
| 바 | D-13 | `e12b4207`, `bbacc60b` | 포트 어댑터 센서가 이름 언급만으로 `Outbox`를 어댑터로 세지 않게 하고, 소비자 없는 `Checkpointer` 포트를 지웠습니다. `Outbox` 적합 확인 함수는 D-55를 고칠 때(4.14) 둡니다 |
| 바 | D-14 | `1ca9d7d5`, `a340b1e5` | `release_gates.py`의 사본 함수와 사본 시험을 지우고, 출시 게이트 4행을 제품 코드를 부르는 시험으로 옮겼습니다. 제품에 없는 규칙 4가지는 `test/harness/test_rules_absent_from_the_product.py`에 공백으로 등재했습니다 |
| 바 | D-20 | `20428c2a` | 골든 평가 실행기가 없는 운영 `/tick`이 500 대신 건너뛰기와 사유를 보고하고, 실행기 없는 평가 요청은 409로 거절합니다. QA 기록의 BUG-QA-001, BUG-QA-002도 함께 닫혔습니다 |
| 바 | D-22 | `fd2c787d` | 쓰지 않는 결제 웹훅 서명 함수와 공급자 없는 설정값을 지웠습니다 |
| 바 | D-23 | `184c2db4` | 점검 사진 AI 판독 사슬과 `rendered_results` 표(migration 0178)를 지웠습니다. D-35의 사진 부분도 함께 닫았습니다 |
| 바 | D-37 | `a9b4ca85` | 운영 기능 플래그 목록에 `ASSISTANT_CONVERSATION`을 더하고, 이름 사전에 있으나 운영 목록과 닫음 등재 어디에도 없는 기능을 잡는 센서를 둡니다(레포 부분) |
| 바 | D-42 | `45ededc8`, `22bb62af` | 승급 화면 문구를 사실대로 고치고, 승급 승인이 판정에 쓰이지 않는다는 현재 사실을 센서로 고정했습니다 |
| 바 | D-44 | `03cc69fe` | 운영자 긴급 정지 도구(`scripts/ops/emergency_stop.py`)와 절차 문서(`docs/operations/EMERGENCY_STOP_RUNBOOK.md`)를 만들고, 철회 표에 쓰는 코드가 `src`에 없다는 불변식을 센서로 둡니다 |
| 바 | D-45 | `b670c836` | lab01 센서와 도구가 쓰는 코드 없는 `labor_calcs`를 읽는다는 사실을 공백 센서로 등재했습니다 |
| 바 | D-55 | `a4c4926e` | 업무 엔진 act 경로에 운영 `OutboxService`를 꽂으면 `TypeError`가 난다는 사실을 `xfail(strict=True)`로 고정했습니다. 수정은 4.14에서 합니다 |
| 바 | D-56 | `1b75af12`, `680065db` | 로컬 worker 진입점 `scripts/dev/run_local_dev_worker.py`를 만들고, 라이브 e2e가 그 포트의 `/tick`을 부르게 했습니다 |
| 바 | D-57 | `ac5c807d` | 판정 모델이 쓴 문장의 식별번호를 체크포인트에 싣기 전에 가립니다. 계좌번호 모양은 기존 함수가 감지하지 못해 `xfail(strict=True)`로 등재했습니다 |
| 마 | D-15, P2-4 | `6f6c3b9e` | PLAN_33, PLAN_27, PLAN_01, PLAN_26에 개정 문단을 덧붙였습니다 |
| 마 | D-17 | `b339d922` | PLAN_03, PLAN_04, PLAN_05, PLAN_05B의 낡은 체크박스와 진척 줄에 개정 문단을 덧붙였습니다 |
| 마 | D-18, D-26, D-32, D-41 | `e3de9622`, `11d831b1`, `fbac4c71`, `f2d1b8c5` | 낡은 '미배선' 표시, `docs/qa` 측정 시점, 센서 설명의 건수를 정정했습니다 |
| 마 | D-27 | `747dbae3` | 계획서 5.7과 7.6에 화면 이동 조건을 적었습니다 |
| 마 | D-35 | `6c0c871f`, `184c2db4` | PLAN_32A와 PLAN_61의 vision 완료 표시에 개정 문단을 덧붙이고, D-23 삭제 커밋에서 PLAN_61 9.4, 9.4a를 고쳤습니다 |
| 마 | D-36, Q-MA-1 | `e740a712` | 직원 더보기의 거짓 '준비 중' 표시와 쓰임이 없어진 `PendingWiring` 컴포넌트를 지웠습니다 |
| 마 | D-48, D-50, Q-MA-2 | `027aff9c`, `961d261c` | `scripts/README.md`에 빠진 스크립트 23개와 Job 없는 스크립트 표시, 정기 청구 Job을 PLAN_66 후속으로 둔다는 결정을 적었습니다 |
| 마 | P2-1, P2-2, P2-3, P2-5 | `f1e48289`, `98216ee5`, `4e330e56`, `f1d5afa8` | e2e spec과 SSOT, Phase 2 라우트 명세, TECH_SPEC, PLAN_28의 불일치를 정정했습니다 |
| 다 | D-05a | `b78b36ea` | `.env.example`에 `MANAGER_RESPONSIBILITIES_ENABLED`를 적어 기준선 실패 `test_env_key_parity`를 고쳤습니다. D-05의 나머지, D-06, D-01의 남은 부분은 계획서 5.6, 6.6, 7.3, 8.1에 적었습니다(`747dbae3`) |
| 라 | D-43 | `af41fb2a` | PLAN_68A K14에 soft memory 결정 6을 M4 착수 전에 확정하라는 선행 조건을 더했습니다. D-46은 그대로 보류합니다 |
| 사 | D-21a, D-38 | `5aeb2f7e`, `3cc14ae6` | 소스 감시 배치를 api 이미지에 싣고, `NEXT_PUBLIC_OAUTH_PROVIDERS`를 web 이미지 빌드까지 싣습니다. 웹이 읽는 `NEXT_PUBLIC_*` 키의 배선 누락을 센서로 막습니다. D-40은 보고만 합니다 |
| 해소 | D-07 | `7d435234` | `okf_search` 도구 경로가 injection 필터를 끝까지 지나는지 특성화 시험을 더했습니다. D-16, D-31, D-34는 확인만 했습니다 |
| 기준선 | 이진 자산 상한 | `287abf8b` | 추적 이진 자산 합계 상한을 25MB에서 30MB로 올리고 근거를 센서 머리말에 적었습니다 |

Phase 3 게이트는 HEAD `9fad3194`에서 다음과 같이 실행했습니다. Python 센서는 PG 환경 변수 없이 실행했고(8.2절), PG 시험은 Phase 3가 바꾼 영역의 파일만 따로 실행했습니다.

| 대상 | 명령과 조건 | 결과 |
|---|---|---|
| 정적 검사 | `pnpm run verify:static`, HEAD `3c74f1bd` | 통과. `ruff check`, `ruff format --check`(1,904개 파일), `mypy`(698개 소스 파일). 게이트 직전 `ruff check .`에서 D-25 커밋의 줄 길이 위반 1건이 나와 `3c74f1bd`로 고쳤습니다 |
| Python 센서 | `pytest test`, PG 환경 변수 없음, `PYTHONUTF8=1`, HEAD `3c74f1bd` | 8,205건 통과, 3,191건 건너뜀(PG 시험), xfail 2건(D-55, D-57의 strict 등재), 실패 0건. 13분 0초. Phase 1부터 실패하던 기준선 2건은 더 이상 실패하지 않습니다 |
| 웹 검사 | `pnpm run verify:web` | HEAD `3c74f1bd`의 첫 실행에서 2건이 실패했습니다. 폰트 서브셋이 Phase 3의 문구 변경으로 낡아 `9fad3194`로 다시 만들었습니다. `StaffSchedule.acknowledgement.test.tsx` 1건은 PG 시험과 동시에 돌 때 요소 대기 시간을 넘겼고, 단독 실행에서 8건 모두 통과했습니다(Phase 3에서 바뀌지 않은 컴포넌트). HEAD `9fad3194`에서 다시 실행해 통과: vitest 265개 파일에서 3,351건 통과(6건 건너뜀), e2e mock 6건, `archive/mobile` 61건, `api:check`. lint는 오류 0건, 경고 33건 |
| PG 대상 시험 | Phase 3가 바꾼 영역 30개 파일(migration 0178, 0179, 마감 점검, 긴급 정지, 골든 평가, dossier 취소, 개정 테넌트 조건, 원천 영수증, 출시 게이트 증거, 체크포인트 안전, 표 격리 센서 등), `127.0.0.1:55468/storeos_k05`, HEAD `3c74f1bd` | 294건 통과, 5건 건너뜀(실제 모델 키가 필요한 `test_work_engine_live.py`), xfail 1건(D-55). 7분 52초 |
| 출시 게이트 | DB·PG 묶음이 HEAD `03cc69fe`에서 PG를 포함해 `pytest -m readiness` 다음 `check_readiness_manifest.py --defer-external-approvals-to-production` | 75건 통과, 건너뜀 0건. 판정 `READINESS_TECHNICAL_PASS_EXTERNAL_APPROVAL_DEFERRED`(외부 승인 LAB-01 서명만 운영 이관으로 미룸) |
| Playwright | mock 전체(`--project=setup --project=chromium`), HEAD `9fad3194` | 기본 작업자 수에서 239건 중 223건 통과, 16건 실패. 실패는 `page.goto` 30초 시간 초과, 시드 요청의 `ECONNRESET`처럼 dev 서버가 화면을 처음 컴파일하며 생긴 것이었습니다. 실패한 16건을 `--last-failed --workers=2`로 다시 실행해 설정 단계를 포함한 17건이 모두 통과했습니다. Phase 3가 바꾼 spec 2개(`promotions.spec.ts`, `staff-attendance.spec.ts`)는 첫 실행에서 통과했습니다 |

보안 시험 기준선은 다음과 같이 바뀌었습니다. D-14가 보안 표시 시험 7개를, D-23이 5개를 대상 코드와 함께 지웠고, 지운 시험 이름을 각 커밋 본문에 적었습니다(P2-Q1 절차). 반면 D-01, D-04, D-44, D-52, D-54, D-57, D-03 등이 보안 시험을 더했습니다. 따라서 `test/harness/test_security_gate_scope.py`의 파일 하한만 D-14에서 228에서 223으로 낮췄고, 함수 하한 956은 그대로입니다.

실행 중에 다음 일이 있었습니다.

- 여러 담당이 같은 작업 트리에서 일하면서, 한 담당이 더한 `[[슬러그]]` 인용 때문에 다른 담당의 `test_memory_citations_resolve.py`가 2번 빨개졌습니다. 인용을 더한 담당이 `docs/agents/memory-index.md`의 수를 고쳤거나 인용 표기를 지웠습니다(`bbacc60b`, D-23 커밋).
- D-51 센서가 D-56이 새로 쓴 subprocess 호출의 인코딩 누락을 잡았고, D-56 담당이 `680065db`로 고쳤습니다. 새 센서가 같은 Phase 안에서 바로 결함을 잡은 사례입니다.
- D-25 커밋의 문서 문자열 1줄이 줄 길이 상한을 넘었습니다. 담당은 바꾼 파일만 검사해 통과했지만, 게이트의 `ruff check .`에서 드러나 `3c74f1bd`로 고쳤습니다.
- 커밋 49개의 `Co-Authored-By` 꼬리말에 실제 작성 모델 이름(`Claude Sonnet 5.5`)이 들어 있습니다. Phase 2와 같이 커밋을 다시 쓰지 않았습니다.

### 8.6 Phase 3에서 다음 Phase로 넘긴 항목

**Phase 4(에이전트 실행 경로)에서 처리하는 항목**

- D-55 수정과 `Outbox` 적합 확인 함수(4.14). 고치는 날 `test/harness/test_work_engine_context_gaps.py`의 `xfail(strict=True)` 표시를 지우고, `test_declared_surface_has_a_runtime_path.py`의 `_PORTS_WITHOUT_AN_ADAPTER["Outbox"]` 등재를 지웁니다.
- D-53 금지 센서(4.13)와 `PolicyProviderPort` 처리(4.14).
- `src/infrastructure/agents/apps.py:44-45`의 설명은 `max_no_progress_turns`가 예산 다음으로 남은 폭주 제동이라고 적지만, 이 값을 읽어 정지를 판정하는 코드가 없습니다(D-15 담당 확인). 4.5, 4.10에서 한도 값을 정리할 때 이 제동을 실제로 만들지 설명을 고칠지 정합니다.

**Phase 5(매니저 에이전트) 이후에서 처리하는 항목**

- D-57 가드(`mask_identity_in_model_text`)를 매장 기억 쓰기(5.12)에 재사용합니다. D-01의 남은 부분(deep agent 메시지 상태의 체크포인트 영속)은 새 작업 5.18에서 다룹니다.
- D-42의 행동 규칙(A8, 5.16). PLAN_61 P8.4가 요구한 '되돌릴 수 있다고 먼저 말한다' 문구는 이번 결정으로 승급 화면에서 뺐으므로, PLAN_61 쪽 서술을 5.16에서 함께 정합니다.
- D-03 알림이 점주 눈에 보이는 경로(6.9). 마감 점검은 `notification_deliveries`(채널 app, `run_id` 없음)에 알림 행을 만들지만, 현재 run 없이 이 행을 읽는 점주 화면이 없습니다. 브리핑과 알림함은 run 카드에 붙는 알림만 읽습니다. 6.9에서 원천 사건으로 연결하거나 알림함에 run 없는 알림 읽기를 더합니다.
- D-04의 읽기 쪽 격리(`consume_manager_source_events`)는 6.2의 깨우기 use case가 대체한 뒤에도 유지합니다.
- 직원 연락에 '야간에는 보내지 않는다' 규칙을 둘지(D-09 담당이 넘긴 질문)는 Phase 7 RED 전에 사용자에게 묻습니다.

**선택 정리 후보(호출처 0건이거나 낡았지만 이번 범위에서 남김)**

- D-23 뒤 소비자가 0건이 된 `ManualCheckEvalResult`, `manual_eval.py`(`ItemResult`, `judge`), `Manual` 엔티티, `CheckStatus`와 그 단위 시험, `model_pricing.py`의 `deepseek-v4-flash-vision-exp` 가격 항목.
- D-20 뒤 필요 없어진 `scripts/seed/seed_franchise_demo.py`의 `_non_golden_tick_errors`.
- 낡은 설명: `scripts/dev/run_manager_demo.py:57,271`의 '일반 dev API의 /tick'(D-25), `src/infrastructure/composition/runtime.py:176-179`의 월 누적 주석(D-02), PLAN_45 표의 `PolicyBoundSearch`·`TavilySearcher` 행(D-32), `web/lib/write-action.ts:143-151`의 자율도 문구(D-42), `e2e/specs/exe-01-manual-check.md` 1.4(P2-1).
- 결함 후보: `api/control_plane.py:156-175`가 월 비용을 항상 '조회 불가'로 돌려줍니다(D-02 담당 추정). `PostgresGrantService.attach_dossier_artifact`는 호출처가 0건입니다(D-52).
- D-51 센서에 등재된 subprocess `text=True` 17건(16개 파일)에 `encoding`을 지정합니다.
- `tenant_policies.effect_kill_switch`를 쓰는 도구가 없습니다. D-44 도구에 넣을지 정합니다.
- PG 시험을 실행하면 프로세스 종료 때 닫히지 않은 psycopg 연결 풀(`pool-1`)의 스레드 정지 경고가 찍힙니다. 시험 실패는 아니며, Phase 3의 여러 PG 실행에서 실행한 파일 묶음과 관계없이 같은 모양으로 나왔습니다. 풀을 만들고 닫지 않는 곳은 확인하지 못했습니다.

**사용자 결정이 필요한 항목**

- `eval_sampling_retention` 출시 게이트 행을 차단 조건으로 유지할지(D-14). 새 증거는 표본 비율 검증만 재고, 요구 이름이 뜻하는 '오류·고비용·저점수 run 보존'은 제품에 없습니다.
- 개인정보 목적 외 이용 금지를 제품 어디에서 강제할지(D-14). 지금은 공백 센서에만 등재되어 있습니다.
- 법령 적재(`run_law_ingest.py`)를 출시 범위에 넣을지(D-21).
- D-44 운영 절차: 전용 DB 역할을 둘지, 정지를 지시하는 사람과 실행하는 사람, 도구를 배포 이미지에 싣고 운영 DB 접근 경로를 미리 마련할지.
- 계좌번호 모양을 가리는 규칙을 만들지(D-57).
- `_document`의 테넌트 조건이 service-role 경로(`drain_document_revisions`)에서 유일한 방어라는 사실을 별도 항목으로 등재할지(D-54).
- D-14 담당이 이름 부재 센서로 단정하지 못하고 남긴 규칙 3가지(직원 자료 동의가 근무표 생성에 적용되는지, 캐시·대기열·예산의 테넌트 격리 직접 시험, 다른 테넌트 자격 증명 사용 금지의 직접 시험)를 시험으로 확인할지.
- Phase 2에서 넘긴 확인 항목(8.4절의 `traceLabel`, 캠페인 BFF, `margin-trend`, `[web-wire-7]`, `decrypt_at_rest`)은 아직 답을 받지 않았습니다.

**사람이 할 일**

- D-38: 카카오 콘솔 설정 → GitHub `production` 변수 `NEXT_PUBLIC_OAUTH_PROVIDERS` 등록 → web 배포 뒤 `/login` 버튼 확인 순서로 합니다. 이 변경을 합친 뒤에는 변수를 등록하기 전까지 web 배포가 첫 검증에서 멈춥니다.
- D-40: 배포 워크플로가 요구하는 GitHub 변수 37개(D-38로 1개 늘어남)가 `production` 환경에 없습니다. `GCP_PROJECT_ID`가 계정 교체 전 값(`store-os-prod`)인지 먼저 확인하고, Terraform 적용 뒤 `scripts/ops/emit_github_variables.py`로 파생 가능한 변수를 등록합니다.
- D-37: `PLAN40_ENABLED_FEATURE_FLAGS`에 `ASSISTANT_CONVERSATION`을 포함한 값을 등록하기 전에 모델 비용 상한과 질문 문장의 개인정보 처리를 확인합니다.
- D-21: 소스 감시 Cloud Run Job과 Scheduler를 만듭니다. 만들기 전까지 운영의 모든 소스가 '수집 멈춤'으로 판정됩니다.
- D-56: `pnpm run e2e:live`를 1번 실행해 08 spec의 tick 호출과 검토함 단언을 확인합니다.
- hosted DB: migration 0178을 적용하기 전에 `rendered_results` 행 수를 확인합니다(0177과 같은 행 수 가드). 0179는 새 표 2개만 만듭니다.
- `deploy/api/Dockerfile`이 바뀌어 api 이미지의 실행 digest가 바뀝니다.
