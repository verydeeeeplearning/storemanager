# PLAN66 별도 작업 세션 배정

사용자 요청에 따라 **기능 담당 8개(T1~T8)와 현재 통합 담당 1개(T9)**로 분류한다. PLAN66의 45개 ID마다 주 담당을 하나씩 지정했다. 같은 파일과 계약을 자주 바꾸는 작업은 한 담당에게 묶고, 다른 담당의 결과를 받아야 끝나는 부분은 후행 조건으로 표시한다.

T1~T4는 이미 별도 Codex 작업과 worktree가 있다. T5~T8은 다음 독립 작업에 전달할 배정안이며 아직 별도 작업 생성 사실을 뜻하지 않는다. T9는 현재 작업이 맡는다. 9개 역할을 정한 것이며, 9개 작업을 모두 동시에 실행한다는 뜻은 아니다.

최신 기준일은 2026-09-11이다. 통합 검증과 수용 조건 대조 후 실행 대장은 **완료 11개·진행 25개·대기 9개**, 출시 게이트는 **8개 모두 not_run**이다. 완료 근거는 [통합 검증 기록](session-integration-verification-20260911.md)을 따른다. 완료 항목도 담당 영역에 포함하되 새 구현으로 다시 세지 않고 관련 회귀를 유지한다.

## 1. 전체 45개 작업의 주 담당

| 담당 | 영역 | 소유 작업 ID | 전체 / 미완료 | 배정 |
|---|---|---|---|---|
| T1 | 본사 기준·매장 예외·버전 전환 | HQ-01, HQ-02, HQ-03, HQ-04 | 4 / 4 | 기존 본사 작업 |
| T2 | 구성원·권한·소속 생명주기 | IAM-01, IAM-02, IAM-03 | 3 / 1 | 기존 권한 작업 |
| T3 | 구독·청구·예산·원가 | BIL-01, BIL-02, BIL-03, BIL-04, BUD-01, BUD-02, BUD-03 | 7 / 3 | 기존 청구 작업 |
| T4 | 실행·승인·장애 복구 | RUN-01, RUN-02, RUN-03 | 3 / 1 | 기존 실행 복구 작업 |
| T5 | POS 연동·데이터 도입·납품 명세 | POS-01, POS-02, POS-03, POS-04, IMP-01, IMP-02, IMP-03, IMP-04 | 8 / 7 | 후속 별도 작업 |
| T6 | 고객 문의·답변·운영지원 | SUP-01, SUP-02, SUP-03 | 3 / 3 | 후속 별도 작업 |
| T7 | 동의·자료 반환·매장 이탈·파기 | GOV-01, GOV-02, GOV-03 | 3 / 3 | 후속 별도 작업 |
| T8 | 배포·원복·OSS Langfuse 관측 | DEP-01, DEP-02, DEP-03, DEP-04, OBS-01, OBS-02, OBS-03, OBS-04 | 8 / 8 | 후속 별도 작업 |
| T9 | 통합·출시 증거·복원 인수·파일럿 판정 | QA-01, QA-02, QA-03, REL-01, REL-02, REL-03 | 6 / 4 | 현재 통합 작업 |
| 합계 | | | **45 / 34** | 완료된 11개는 회귀 유지 |

상세 구현 계약과 완료 의존성의 정본은 PLAN66 §5.4·§6이다. T9가 T1의 브라우저 시험이나 T8의 복원 시험에 참여해도 주 담당 ID는 중복 배정하지 않는다. T1은 HQ-04의 기능별 증거를 제출하고 T9는 통합 후보에서 최종 인수를 수행한다.

## 2. 착수 순서와 통합 의존성

기존 구현과 고정된 계약을 이용한 개발·합성 시험은 선행 작업의 최종 인수와 병행할 수 있다. 아래의 “먼저 가능”은 선행 완료 조건을 삭제한다는 뜻이 아니다.

| 담당 | 먼저 가능한 일 | 최종 인수 전에 받아야 할 결과 |
|---|---|---|
| T1 | 기준 개정·매장 예외·keep/switch 구현과 전용 UI/PG 시험 | T2의 IAM-02 권한 회수 검증, T4의 RUN-03 실행 경계 |
| T2 | 기존 역할 정책 아래 소속 종료·역할 변경·재로그인·dispatch 차단 시험 | 완료된 QA-02/IAM-03 기준 유지; 실제 인증 공급자 왕복은 해당 환경 필요 |
| T3 | 모의 결제 transport로 청구 경합·응답 유실·예산/원가 대사 | 영역 내부 BIL/BUD 선행 관계와 기존 IAM-03 정책; 실제 수금 증거는 별도 |
| T4 | 격리 worker·PG·checkpointer의 중단/재시작·실패 주입 | RUN-01→RUN-02→RUN-03 순서, D66-10의 처리 창 및 운영 인수 조건 |
| T5 | 지원 원천 계약 조사, 정규화/대사 회귀, 합성 import preview 준비 | POS-03→IMP-01/02→IMP-03, T2 권한, T3 예산; 실제 자료는 T7, 납품 종료는 T8 DEP-04 |
| T6 | 기존 지원 역할로 접수→답변→고객 확인 화면과 합성 인수 | T2 IAM-01/02; SUP-03 종료는 T4 RUN-03·T8 DEP-02 및 실제 담당자 인수 |
| T7 | 동의 이력·반환 manifest·합성 파기 dry-run/효과 시험 | GOV-02 종료는 IAM-02/03·RUN-03·POS-03·BIL-04; GOV-03은 GOV-01/02 이후 |
| T8 | 기존 배포 계약·OSS 수신 증거 인계, 격리 환경 원복/복원 준비 | DEP/OBS 내부 순서와 기존 외부 환경 조건; 실제 GCP rollout은 보류 유지 |
| T9 | 결과 검토·공유 배선·증거 수집기와 최종 시나리오 준비 | QA-03은 §5.4 선행 결과, REL-02 복원 증거를 합쳐 REL-01 종료, 이후 REL-03 |

실행 순서는 다음으로 정한다.

1. T1~T4의 기존 후보는 T9가 합류·검증했다. 같은 작업을 재사용해 각 영역의 실제 잔여 조건을 진행하며, 이미 검증한 기능을 다시 구현하지 않는다. T1의 다음 구현은 [문서 개정 재검토 연결](tasks/T1_document_revision_recheck.md)이다.
2. 후속 작업은 **T8과 T6을 우선**, **T7과 T5를 다음**으로 배정한다. T8은 복원 환경 준비를, T6은 현재 구현된 고객 흐름의 인수를 독립적으로 진행할 수 있다. T7은 교차 기능 계약이 많고 T5는 지원 POS/파일 형식 계약 확인이 먼저 필요하다.
3. T2/T3/T4 결과를 합류시킨 뒤 T1/T6/T7의 교차 권한·실행·과금 인수를 수행한다. T5의 import는 원천 계약→preview→실행 순서로 진행한다.
4. T9가 같은 통합 후보와 환경에서 전체 인수·복원 증거를 모은다. 실제 운영 환경·담당자 인수가 필요한 종료 조건은 합성 시험으로 대체하지 않는다.

독립 작업은 각자 DB/브라우저를 사용한다. 공용 DB에서 여러 pytest나 E2E를 동시에 실행하는 방식으로 병렬화하지 않는다.

## 3. 작업별 전달 범위와 완료 기준

### T1 — 본사 기준·매장 예외·버전 전환

- 최신 잔여: 수기 저작·개정·매장 예외·keep/switch와 기본 수신/수행은 현재 통합 후보에서 검증됐다. [문서 개정→영향 항목 재검토 작업 명세](tasks/T1_document_revision_recheck.md)를 다음 구현으로 맡는다. 명시된 완료 의존성도 유지한다.

- 목적: 본사가 기준을 작성·개정하고, 매장 예외와 진행 중 업무의 원본을 일관되게 관리하게 한다.
- 순서: 기존 읽기 API/UI 후보 인계 → 실제 개정·매장 예외·미래 효력·과거 내용의 새 버전 발행 → 영향 목록 → 기존 세션 유지 또는 취소+새 세션 전환 → 구/신 관계 표시.
- 소유 영역: `src/domain/interfaces/ports/work_plan_authoring.py`, `src/infrastructure/persistence/work_plan_authoring.py`, `src/infrastructure/api/operation_standards.py`, `web/components/OperationStandardsAuthor*`, 전용 BFF·파서·시험. 세션 전환 관련 API/domain 변경도 T1이 제안한다.
- 공용 경계: `InspectionSession*`의 현재 기본 수행 UI, 기존 `e2e/hq/hq03-execution*` helper, 공용 생성 타입은 T9가 합류시킨다. 전환 컴포넌트는 별도 파일로 제출한다.
- 완료 증거: 본사 원문·순서·SHA 보존, 브랜드/매장 버전 번호가 같아도 정체성 혼동 없음, 미래 효력과 CAS 충돌 처리, 기존 증빙 불변, 중복 전환 0, 권한 없는 연결 세션 조회 거절, 두 매장 실제 직원 수행과 관리자 마감.
- 범위 밖: 법정 게이트 값을 임의로 정하거나 미평가 규칙의 실행을 허용하는 변경.

### T2 — 구성원·권한·소속 생명주기

- 목적: 소속 종료와 역할 변경이 화면·API·실제 실행 직전까지 적용되게 한다.
- 순서: 기존 회원 관리 인계 → 역할 변경/소속 종료 → 이전 토큰·열린 화면·대기 승인·outbox 접근 재검증 → 재초대·재로그인 → 경합·감사 인수.
- 소유 영역: `web/components/MemberRoster*`, `web/lib/member-roster*`, `web/app/api/members/`, 구성원 lifecycle API와 전용 보안/PG 시험.
- 공용 경계: `src/infrastructure/api/onboarding.py`, `authz.py`, 공용 dispatch/authorizer는 변경한 함수와 이유를 구분해 T9에 제출한다. T4/T7은 이 정책을 재구현하지 않고 소비한다.
- 완료 증거: 종료/강등된 사용자의 기존 읽기·쓰기·기승인 집행 차단, 새 역할의 허용 동작 확인, 마지막 관리자 보호, 타 tenant/매장 보존, 변경 이유·행위·효력 감사 기록.
- 범위 밖: 보류된 tenant 이전·관리주체 양도·새 역할 체계 도입. IAM-03은 완료된 계약을 회귀로 유지한다.

### T3 — 구독·청구·예산·원가

- 목적: 사용권, 청구 의도와 결과, 모델 예산, 실제 비용을 제품과 운영 흐름에서 대조할 수 있게 한다.
- 순서: 사용권/등록 재시도 → 주기별 청구·취소 경합 → 미확정 결과 조회·대사 → 가격/효력일 개정 → 모델 예약/정산 → 실비·지원 노동·공헌이익 증거.
- 소유 영역: `src/infrastructure/billing/`, billing 도메인/포트, `src/infrastructure/model/monthly_budget.py`, `budget_reconciliation.py`, `scripts/workers/run_recurring_billing.py`, `scripts/ops/manage_cost_evidence.py`, billing/원가 UI와 전용 시험.
- 공용 경계: onboarding·finance·공용 자격 검사는 함수별 변경안으로 제출한다. GOV의 이탈 요청은 확정된 취소/UNKNOWN 정책을 호출하며 청구 이력을 직접 수정하지 않는다.
- 완료 증거: 두 worker·응답 유실·취소 경합에서 중복 수금 0, 과거 청구 불변, 구독 자격의 실제 기능 API 집행, UNKNOWN의 무분별한 재수금 방지, 예산 예약/실비 분리, 대사 전후 금액 합계 일치.
- 범위 밖: 실제 고객 수금과 임의 가격 정책 확정. BUD-01은 완료된 회귀를 유지하고 실제 고객 실적은 REL-03에 연결한다.

### T4 — 실행·승인·장애 복구

- 목적: worker가 죽거나 저장이 실패해도 승인과 효과의 정합성을 지키며 다른 매장의 처리를 계속한다.
- 순서: checkpoint 실패 → 실제 프로세스 강제 종료/재시작 → 승인 저장·settlement 실패 → lease/CAS → 유한 재시도·타 매장 처리 → 운영 복구 절차.
- 소유 영역: `src/infrastructure/runtime/tick.py`, `src/infrastructure/kernel/run_queue.py`, 실행 복구 전용 코드·PG/프로세스 시험·운영 문서.
- 공용 경계: composition과 인가 정책은 T9/T2와 조율한다. T7은 이탈 시 사용할 취소·정지 동작을 이 계약에서 가져온다.
- 완료 증거: 같은 checkpoint의 재개, 이미 완료한 노드/효과 중복 0, 승인 없는 전진 0, 실패 시 원자성, stale lease 거절, 실제 시간 기준 retry/backoff와 타 tenant/매장 완료 시각.
- 범위 밖: 측정값만으로 D66-10 운영 SLO 통과를 선언하거나 독립 운영자 인수를 대신하는 행위.

### T5 — POS 연동·데이터 도입·납품 명세

- 목적: 고객별 연동과 초기 자료를 재현 가능한 mapping·preview·배치·대사로 도입한다.
- 순서: D66-02 지원 원천/버전 확인 → 서명/연결 이전 → 정상·오류·취소/반품 대사 → import preview/mapping → 승인된 제한 배치·실패 행 재처리 → 고객사 납품 명세.
- 소유 영역: `src/infrastructure/api/pos_webhooks.py`, `pos_reconciliation.py`, `src/infrastructure/drivers/pos_sales.py`, 전용 연결/import 코드·화면·시험과 IMP-04 문서. import 신규 파일은 이 영역 안에서 추가한다.
- 공용 경계: 연결 관리의 공용 onboarding은 T9가 합류시킨다. 예산 집행은 T3, 권한은 T2, 원본 보존/반환은 T7, 실행 후보·환경은 T8 계약을 소비한다.
- 완료 증거: 원천 건수/금액=정상+격리+미처리, 같은 파일의 결정적 preview, 확정 전 변경 0, mapping version 기록, 실패분만 재처리, 중복 취소/반영 0, 합성 10개점 배치의 결과 대사.
- IMP-04 산출물: C0 제품 설정·C1 연결/매핑·C2 코드 변경, 지원/제외 기능, 제품 digest, 이전·복구 책임, 도입 증거와 후행 SUP/GOV/BIL/REL 담당 연결.
- 선행 제약: 업체별 원천 의미나 승인된 수기 형식이 없으면 임의로 범용 ETL을 만들지 않는다. 계약 조사와 형식 독립적인 검증 준비를 먼저 한다. POS-01 완료분은 회귀로 유지한다.

### T6 — 고객 문의·답변·운영지원

- 목적: 고객 문의가 실제 허용된 담당자에게 전달되고 고객이 답변을 읽어 종결할 수 있게 한다.
- 순서: 수신 역할/목적지 확인 → 접수/배정 → 답변 → 고객 확인/종결 → 제한된 조사·복구 또는 개발자 이관 → 운영 인계서.
- 소유 영역: `web/components/SupportInquiry*`, `web/lib/support-inquiry*`, `/support`·`/work/support` 관련 페이지/BFF, `src/domain/services/support_inquiry.py`, 지원 전용 인수 시험.
- 공용 경계: `src/infrastructure/api/internal_operations.py`는 지원 함수별 변경을 제출한다. 일반 RBAC·run 복구 동작·배포 절차를 이 영역에 복제하지 않는다.
- 완료 증거: 고객과 담당자가 같은 사건번호의 본문/상태/답변 확인, 두 매장 사건 분리, 중복 답변/종결 0, stale CAS 거절, 권한 회수 후 접근 거절, 지원 접근의 이유·범위·기간·결과 기록.
- 후행 조건: SUP-03의 독립 CS 인수와 실제 담당자·대체 담당자·응답 목표는 합성 계정 테스트와 구분한다. 매장 소비자 CRM인 `/store/inquiries`는 이 작업의 대상이 아니다.

### T7 — 동의·자료 반환·매장 이탈·파기

- 목적: 동의 이력과 매장/tenant 이탈을 보존·반환·실행 정지·파기 효과까지 일관되게 처리한다.
- 순서: 동의 사건 이력 → 대상/권한/기준시점 manifest → 새 인입·실행 차단 → 대기 작업 정리와 외부 미확정 결과 대사 → 반환 → 연결/소속 회수 → 보존 예외·합성 파기 → 복원 후 재노출 차단.
- 소유 영역: `src/domain/services/governance.py`, `src/infrastructure/governance/`, `src/infrastructure/api/governance.py`, consent 계약/화면, 반환·이탈·purge 전용 시험.
- 공용 경계: 실행/승인/outbox는 T4, 청구 UNKNOWN은 T3, POS 늦은 입력은 T5, 소속 회수는 T2 계약을 사용한다. checkpoint retention·knowledge purge 변경은 해당 경계만 T9에 제출한다.
- 완료 증거: 동의→철회→재동의 재구성, 두 tenant 중 한 매장 이탈의 반환 건수/SHA 대사, 타 매장 보존, legal hold 보존, 완료/보존/실패 합계, 종료 이후 새 효과 0, 늦은 외부 결과의 대사 유지, 복원 후 종료 자료 재노출 0.
- 범위 밖: 실제 고객 자료 파기, 법률 문안·보존 기간·반환 권리의 임의 확정, 가게 양도 기능. 합성 정책과 합성 자료의 개발·dry-run·격리 효과 검증을 수행한다.

### T8 — 배포·원복·OSS Langfuse 관측

- 목적: 코드·schema·runtime artifact·환경을 식별해 배포/원복하고 자체 호스팅 관측 수신과 복구를 검증한다.
- 순서: 기존 DEP/OBS 결과와 로컬 Langfuse 증거 인계 → 배포 전 검사·bundle/manifest → 원복 호환성 → 인증/실수신/개인정보 경계 → 격리 장애·복원 → 운영 환경 인수 자료.
- 소유 영역: `deploy/`, `src/infrastructure/deploy/`, `src/infrastructure/observability/langfuse_delivery.py`, 관련 smoke/배포 workflow·시험·운영 문서. runtime artifact 변경은 T4/T9와 조율한다.
- 공용 경계: REL-02 전체 복원 인수의 주 담당은 T9다. T8은 SQL/KP/checkpointer/object/Langfuse 격리 복원 도구와 환경별 대사 자료를 제공한다. 기존 root/타 작업의 DB·volume·백업은 수정하지 않는다.
- 완료 증거: 실행 중인 image/schema/runtime 식별자 일치, 실패 시 안전한 원복, 우리 OSS Langfuse에서 실제 span 조회와 잘못된 키 거절, 민감 필드 비수출, 재시작/장애/복원 전후 건수·hash·수신 대사.
- 고정 정책: Langfuse는 자체 호스팅 OSS 단일 싱크다. 자체 인스턴스의 프로젝트 인증 키를 사용하고 SaaS나 LangSmith를 추가하지 않는다. 키 원문을 인계 파일·로그에 넣지 않는다.
- 후행 조건: 실제 GCP rollout·실제 시크릿 회전·운영 retention/독립 인수는 기존 보류를 유지한다. 이미 통과한 로컬 수신/복원 결과는 기준 후보를 확인해 재사용 여부를 판단하고 무조건 다시 구축하지 않는다.

### T9 — 현재 통합 작업

- 목적: 각 후보를 실제 통합 코드에서 검증하고 PLAN66의 완료 판단을 증거와 맞춘다.
- 소유 영역: 공용 배선·타입 생성·migration 번호 조율, 기본 HQ03 수행 UI/브라우저 흐름, 최종 readiness 연결, 전체 회귀, `implementation-status.json`·실행 로그·출시 게이트 대장.
- 통합 순서: 기준/후보 hash 확인 → 소유/공용 파일 차이 검토 → 선행 계약 반영 → 관련 PG/보안/웹 시험 → 같은 후보의 교차 인수 → 묶음 종료 품질 게이트. frontend build는 브라우저 검증 뒤에 수행한다.
- REL-02: T8의 격리 복원 환경에 T3의 결제 미확정/기성공 효과, T4의 run/outbox, T7의 종료/파기 manifest를 연결해 중복 효과·재노출 방지를 검증한다.
- 완료 판단: QA-03의 증거 누락/skip/다른 후보·환경을 거절하고, REL-02의 AT-15를 포함해 REL-01의 AT-01~15를 판정한다. REL-03의 실제 파일럿과 두 tenant 공통 업그레이드 결과는 후행 증거다.
- 기준: 후보 제출, 국소 테스트 통과, 통합 검증 통과, 해당 작업 완료, 출시 게이트 통과를 각각 구분한다. 작업 담당자가 전체 계획의 완료 상태를 직접 변경하지 않는다.

## 4. 이미 생성된 별도 작업

앱에서 아래 네 작업의 실제 ID와 worktree를 확인했다. T1~T4는 이 작업을 계속 사용한다. 대기 또는 후보 제출 상태가 되더라도 같은 범위의 중복 작업을 생성하지 않는다.

| 작업 | 실제 작업 ID | 전용 worktree |
|---|---|---|
| HQ | `01a08ad6-f8a5-73a0-8da5-adbbbb87984b` | `C:/Users/aquap/.codex/worktrees/c704/내 가게 매니저` |
| IAM | `01a08ad6-f867-7231-bfd3-f230ea205d3a` | `C:/Users/aquap/.codex/worktrees/51fd/내 가게 매니저` |
| Billing | `01a08ad6-f89b-78f2-bbef-6c0acda1348f` | `C:/Users/aquap/.codex/worktrees/cfb6/내 가게 매니저` |
| Runtime | `01a08ad6-f888-79d2-a029-614b157ba2c5` | `C:/Users/aquap/.codex/worktrees/917c/내 가게 매니저` |

HQ migration 0133~0134와 통합 보강 0135는 원본에 합류했고 root State/live/QA 로컬 DB에서 적용·검증했다. 목적은 선언 정체성을 포함한 세션 중복 키, 전환 관계 원장과 실제 발행 검토 결속이다. 운영 환경 적용은 별도다. 다음 미배정 번호는 0136이며 새 번호는 통합 담당자가 조율한다.

현재 상위 작업은 기존 HQ 작성→두 매장 직원 수신·수행→관리자 마감 흐름, 공유 배선, 전체 회귀와 완료 대장을 소유한다. 별도 세션의 후보가 통과해도 전체 PLAN66이나 출시 게이트 완료로 자동 승격하지 않는다.

## 5. 기준선과 안전한 인계

미커밋 구현을 포함한 3,720파일을 고정했으며 파일별 SHA와 압축 사본을 준비했다. 기준 source HEAD는 `440817a6e8737261938f9e8890ef5fef90c7c167`, 압축 사본 SHA256은 `ada63f12f826722b829b941c3e5e25da1f6af12a88532760a03f19069cb3ffea`다. 각 새 worktree는 원본 프로젝트를 건드리지 않고 이 기준선을 가져온 뒤 자기 변경을 파일별 hash로 구분한다.

실행 인계 폴더: `C:/Users/aquap/Desktop/내 가게 매니저/.omx/plan66/session-dispatch-20260910/`

이 폴더의 COMMON.md와 HQ.md/IAM.md/BILLING.md/RUNTIME.md에 소유 파일, 완료 시나리오, 시작 명령, 테스트 격리, 제출 형식을 기록했다. 원래 HQ UI 하위 에이전트는 동결 인계 후 수정을 종료했으므로 같은 파일을 중복 구현하지 않는다.

위 사본은 **기존 T1~T4의 시작 기준선**이다. 최신 통합 코드의 전체 백엔드 검증 사본은 `.omx/plan66/session-dispatch-20260911/`에 별도 보존했다(3,778파일, archive SHA `5aeae320ec5edc6e447230df69a021c09b73dc88d21f2fdce0447f9405ad28d4`).

**T5~T8의 최신 착수 인계는 `C:/Users/aquap/Desktop/내 가게 매니저/.omx/plan66/session-dispatch-20260911-final/README.md`를 사용한다.** 같은 폴더의 baseline.json·source.tar.gz·hydrate_worktree.py가 최신 미커밋 구현과 파일별 SHA를 제공한다. 새 linked worktree 초기화 시 T5=`pos_import`, T6=`support`, T7=`governance`, T8=`deploy_obs`를 사용한다. 이미 수정 중인 worktree에 초기화 도구를 다시 실행하지 않는다.

## 6. 공유 파일과 제출 규칙

- 각 세션의 변경 파일과 기준/후보 SHA, 검증 결과, 남은 외부 조건을 받아 상위 작업에서 통합한다.
- 공용 API/조립/인가·dispatch/생성 타입·migration 번호는 공유 변경으로 식별해 조율한다.
- 테스트 DB·컨테이너·브라우저·포트는 각 worktree가 따로 사용한다.
- 실제 배포·실수금·고객 파기·시크릿 회전·외부 사인오프는 기존 권한과 보류 조건을 유지한다.
- 원래 45개 작업과 8개 출시 게이트의 범위는 유지한다. 현재 코드가 있다는 이유로 해당 제품/운영 인수 조건을 생략하지 않는다.

공유 충돌이 많은 파일은 `api/main.py`, composition, `onboarding.py`, `finance.py`, `internal_operations.py`, 공용 인가/dispatch, ports export, `web/lib/api/generated.ts`, `test/conftest.py`, `package.json`, E2E 공통 설정이다. 각 담당은 자기 worktree에서 필요한 변경을 검증하되 **공유 파일의 함수/계약 변경을 따로 표시**한다. T9가 다른 후보와 합쳐 최종 반영한다.

제출 폴더에는 다음을 남긴다.

1. `HANDOFF.md`: 재현한 문제, 최종 동작, 담당 ID, 변경 파일, 미완료 조건.
2. `manifest.json`: 파일별 기준 SHA256, 후보 SHA256, 신규 파일 표시, 공유 파일 여부.
3. `files/`: 최종 변경 파일만. 전체 기준선 diff와 dependency cache를 자신의 변경으로 제출하지 않는다.
4. 실제 명령·환경·후보 식별자, 실패/통과 XML, 필요한 trace·화면·DB 건수/합계/hash 증거. 이전 실패를 덮어쓰지 않는다.

## 7. 새 작업에 전달할 공통 요청문

아래 요청문에서 담당 코드를 T5/T6/T7/T8 중 하나로 지정해 전달하면 된다. 영역별 상세 조건은 이 문서 §3을 함께 읽도록 한다.

> 내 가게 매니저의 PLAN66 구현을 맡는다. 담당은 **T번호**이며, `docs/release/plan66/session-assignment-20260910.md`의 해당 담당 ID·파일·선행 조건·완료 기준을 따른다. AGENTS.md 라우팅과 HARNESS_PROTOCOL, PLAN66 §5.4·§6, 현재 실행 대장을 먼저 읽는다. 기존 구현을 인계받아 남은 제품/API/실 DB 인수와 발견 결함 수정을 수행한다. 다른 작업자도 있으므로 타인의 변경을 되돌리지 않고, 제공된 기준선과 파일별 SHA에서 자신의 변경만 관리한다. 별도 worktree·DB·브라우저를 사용하고 원 프로젝트와 다른 작업 환경을 수정하지 않는다. 공용 파일과 migration 변경은 통합 담당자와 조율한다. 코드·관련 검증·변경 manifest·인계 문서를 제출하며 전체 계획 완료 상태는 변경하지 않는다. 외부 보류와 self-host Langfuse 단일 싱크 정책을 유지한다.

세부 A1~A9/B1~B5 단위의 이전 인수 목록은 `parallel-task-handoffs.md`를 참고한다. **실제 세션별 주 담당 분류는 이 문서의 T1~T9가 정본**이다.
