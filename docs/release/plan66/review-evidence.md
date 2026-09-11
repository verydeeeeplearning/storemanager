# PLAN_66 리뷰 근거와 출시 증거 분류

**기준 커밋:** `440817a6e8737261938f9e8890ef5fef90c7c167` · **기록일:** 2026-09-09

이 문서는 기존 9관점 리뷰를 [PLAN_66 §3](../../plans/PLAN_66_franchise_b2b_commercial_readiness.md#3-리뷰-근거와-작업-연결)의 E01~E25에 맞춰 기록한 QA-02 산출물이다. 새 코드 감사나 운영 환경 조사를 수행한 결과가 아니다. 기계가 읽을 수 있는 동일 기록은 [review-findings.json](review-findings.json)에 있다.

**완료 주장 없음.** QA-01·RUN-01·POS-01의 현재 수정과 QA-02 문서 작업은 진행 중으로 표시하되 기준 발견을 삭제하지 않는다. 이 문서는 테스트 통과·작업 완료·출시 허용을 판정하지 않는다. 현재 실행 상태와 실행 증거는 [implementation-status.json](implementation-status.json) 및 해당 실행 기록을 따른다.

아래 소스 줄 번호는 **원 리뷰가 기준 커밋에서 인용한 위치**다. 현재 작업 트리의 같은 줄은 수정으로 달라질 수 있다. 링크는 파일 탐색용이며 현재 동작의 재증명으로 사용하지 않는다. 계획의 E-ID·절 번호가 의미상 참조 정본이다.

## 분류와 증거의 의미

| 주 분류 | 건수 | 의미 |
|---|---:|---|
| 코드 결함 (`code_defect`) | 11 | 기존 구현/배선의 잘못된 동작 또는 무결성·인가·상태 전이 결함. R이면 로컬 재현, C만이면 정적 근거임을 구분한다. |
| 제품 공백 (`product_gap`) | 9 | 고객이 약속된 업무를 수행하는 writer·표면·연결·운영 가능한 경로의 공백. 이미 존재하는 하위 엔진을 미구현으로 되돌리지 않는다. |
| 운영·인수 증거 미확인 (`operational_unverified`) | 5 | 전체 고객 여정·실제 배포/복원·계약·운영 실적에 필요한 증거를 확인하지 못한 상태. 기능/운영 자체가 없다는 뜻이 아니다. |

주 분류는 담당·완료 증거를 정리하기 위한 것이며 심각도나 독립 취약점 개수가 아니다. 혼합 항목의 R/C/G/U 근거를 분리하므로 제품 공백이 운영 피해로, 증거 미확인이 기능 부재로 바뀌지 않는다. E13·E18은 기존 조직/상속 계약 자체를 결함으로 판단하지 않는다.

| 근거 | 의미 |
|---|---|
| R | 기존 리뷰의 로컬 생산 함수 재현. 이 문서에서 재실행하지 않음. |
| C | 기존 리뷰의 코드·테스트·선언 확인. |
| G | 명시적으로 등재된 공백. dedicated gap sensor 존재는 gap_sensors 필드로 별도 표현. |
| U | 기존 리뷰에서 관련 운영/계약/실측 증거를 확인하지 못함. 부재를 단정하지 않음. |

기존 리뷰의 101 passed는 당시 제한된 테스트 묶음의 기록이다. 이 문서 작성에서 재실행한 숫자가 아니며 실 PG·브라우저·실클라우드·고객 업무 전체를 증명하지 않는다.

## 기존 readiness 계약을 재사용하는 방법

1. [readiness manifest](../../../test/readiness/readiness_manifest.json)와 [스키마·수집 드리프트 센서](../../../test/readiness/test_readiness_manifest.py):18,127~165의 `source_plan`, `owner`, `implementation_state`, `awaiting_impl_source`, `blocking`, `collected_by_readiness`, `last_result`, `release_claim_allowed`를 먼저 재사용한다. 이 문서 때문에 병렬 상태 체계나 범용 checker를 만들지 않는다.
2. [기존 판정 함수](../../../src/domain/services/release_gates.py):220는 정적 준비 상태와 fresh passing을 함께 요구한다. [JUnit checker](../../../scripts/checks/check_readiness_manifest.py)는 누락과 실패를 판정 경계로 전달한다. 이번 inventory JSON은 runtime/readiness schema가 아니다.
3. 기존 LAB 사인오프 및 [CI의 제한된 외부 승인 유예](../../../.github/workflows/backend-tests.yml):276~282를 확대하지 않는다. 새 상용 게이트는 기존 배포/readiness 계약과 중복·모순을 확인하고 연결한다.
4. **부재 센서 GREEN을 제품 준비의 양성 증거로 사용하면 안 된다.** 기능을 구현한 뒤 센서가 RED가 되면 기존 공백 항목과 고객 범위 문서를 갱신하고 실제 writer·인가·사용자 여정의 양성/음성 검증으로 대체한다. 센서를 삭제하거나 skip하는 것만으로 closure가 성립하지 않는다.
5. 로컬 unit·실 framework·실 PG·API/BFF·브라우저·실 외부 수신·파일럿 증거를 구분한다. 서로 다른 후보/환경·누락·skip은 해당 출시 요구의 충족으로 간주하지 않는다.

Owner=tenant 전 매장, manager/staff의 매장 지정, Group·가게 양도 보류와 Identity Platform 전환 방향을 유지한다. Langfuse는 OSS 자체 호스팅이며 프로젝트 API key는 우리 서비스 간 인증이다. 여기서 이 결정을 재승인 대상으로 만들지 않는다.

## 발견 목록

| ID | 주 분류 | 근거 | 연결 작업 | 현재 보강 기록 |
|---|---|---|---|---|
| [E01](#e01) | 코드 결함 | R/C | POS-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E02](#e02) | 코드 결함 | R/C | POS-01, POS-03 | POS-01 진행 중 |
| [E03](#e03) | 코드 결함 | R/C | POS-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E04](#e04) | 제품 공백 | C/U | POS-04 | 이 문서에서 현재 구현 판정 안 함 |
| [E05](#e05) | 코드 결함 | R/C | RUN-01, RUN-03 | RUN-01 진행 중 |
| [E06](#e06) | 코드 결함 | R/C | RUN-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E07](#e07) | 제품 공백 | C | BUD-01, BUD-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E08](#e08) | 운영·인수 증거 미확인 | C/U | BUD-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E09](#e09) | 코드 결함 | C | BIL-01 | 이 문서에서 현재 구현 판정 안 함 |
| [E10](#e10) | 코드 결함 | C | BIL-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E11](#e11) | 제품 공백 | C/G | BIL-03, BIL-04 | 이 문서에서 현재 구현 판정 안 함 |
| [E12](#e12) | 제품 공백 | G/C | IAM-01, IAM-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E13](#e13) | 운영·인수 증거 미확인 | C/U | IAM-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E14](#e14) | 코드 결함 | C/G | DEP-02 | 이 문서에서 현재 구현 판정 안 함 |
| [E15](#e15) | 코드 결함 | C/U | DEP-01, DEP-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E16](#e16) | 제품 공백 | C/G/U | OBS-01, OBS-02, OBS-03, OBS-04 | 이 문서에서 현재 구현 판정 안 함 |
| [E17](#e17) | 제품 공백 | G | HQ-01, HQ-02, HQ-03, HQ-04 | 이 문서에서 현재 구현 판정 안 함 |
| [E18](#e18) | 제품 공백 | C | HQ-02, IAM-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E19](#e19) | 제품 공백 | C/U | IMP-01, IMP-02, IMP-03, IMP-04 | 이 문서에서 현재 구현 판정 안 함 |
| [E20](#e20) | 제품 공백 | C/G | SUP-01, SUP-02, SUP-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E21](#e21) | 운영·인수 증거 미확인 | C/U | GOV-02, GOV-03 | 이 문서에서 현재 구현 판정 안 함 |
| [E22](#e22) | 코드 결함 | C/U | GOV-01, REL-01 | 이 문서에서 현재 구현 판정 안 함 |
| [E23](#e23) | 코드 결함 | R/C | QA-01 | QA-01 진행 중 |
| [E24](#e24) | 운영·인수 증거 미확인 | C/G | QA-02, QA-03, HQ-04 | QA-02 진행 중 |
| [E25](#e25) | 운영·인수 증거 미확인 | C/U | DEP-04, REL-01, REL-02, REL-03 | 이 문서에서 현재 구현 판정 안 함 |

## 항목별 근거와 필요한 양성 증거

<a id="e01"></a>

### E01 — 본문만 인증하고 이벤트 메타데이터 변경으로 새 행 키 생성 가능

**주 분류:** 코드 결함 · **작업:** POS-02

**기준 근거:** [src/infrastructure/api/pos_webhooks.py](../../../src/infrastructure/api/pos_webhooks.py):313,360,447.

- **R:** 기준 리뷰의 로컬 함수 재현에서 서명된 본문을 유지하고 이벤트 메타데이터를 바꿔 새 행 키를 만들 수 있었다.
- **C:** 본문 서명 검증과 이벤트 ID·시각·연결/행 식별 계산 경계가 분리된 코드 근거다.

**한계:** 실제 공격·운영 데이터 변조가 발생했다고 확인한 것은 아니다. 지원 공급자의 공식 서명 계약 전체를 이 문서에서 새로 확인하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 연결별 계약 버전을 고정하고 이벤트 ID·시각·연결 범위를 바꾸는 음성 요청을 실제 API에서 거절한다.
2. 동일한 정상 봉투 재전송은 실제 PG의 이벤트·판매행·후속 집계에 중복 효과를 만들지 않는다.
3. 구 계약 종료·연결 이전과 원천 행 ID 부재의 허용 정책을 문서·시험으로 일치시킨다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e02"></a>

### E02 — N/A 숫자→0, 손상 행 탈락 후 품질 1.0

**주 분류:** 코드 결함 · **작업:** POS-01, POS-03

**기준 근거:** [src/infrastructure/drivers/pos_sales.py](../../../src/infrastructure/drivers/pos_sales.py):35,59; [src/domain/entities/phase2_foundations.py](../../../src/domain/entities/phase2_foundations.py):388.

- **R:** 기준 리뷰에서 N/A의 0 변환과 손상 행 탈락 뒤 높은 품질 평가를 로컬 재현했다.
- **C:** 숫자 정규화·행 순회·품질 평가 코드가 근거다.

**한계:** 기준 커밋의 발견이며 현재 POS-01 수정 파일의 같은 줄이 같은 동작을 한다는 뜻이 아니다. 과거 0값의 의미는 원천 자료 없이 복원할 수 없다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 정상 0은 보존하고 N/A·누락·bool·비유한/분수/범위 초과 값과 손상 행을 명시적으로 거절하거나 격리한다.
2. 실제 API와 PG에서 오류 배치가 성공으로 저장되지 않고 선언 행 수·합계와 반영량이 대사된다.
3. 격리 상태가 마진·HQ 합계 eligibility까지 반영되며 POS-03 양성 대조가 통과한다.

**현재 보강:** POS-01 진행 중. 기준 발견은 보존하며 이 문서에서는 완료 또는 통과를 주장하지 않는다.

<a id="e03"></a>

### E03 — 저품질 상태와 마진 조회가 분리돼 있고 정상 POS도 USER_INPUT 분류

**주 분류:** 코드 결함 · **작업:** POS-03

**기준 근거:** [src/infrastructure/api/finance.py](../../../src/infrastructure/api/finance.py):476,560.

- **R:** 기준 리뷰에서 입력 품질과 마진 조회의 분리 및 정상 POS 원천의 USER_INPUT 분류를 재현했다.
- **C:** finance API의 원천 분류·조회 경로를 직접 확인한 기록이다.

**한계:** 정상 POS 전체가 항상 잘못 계산된다는 주장은 아니다. 실제 고객 매출의 오염 규모는 조사하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 유효 POS 행은 정확한 provider/source로 표시되고 정상 합계에 반영된다.
2. 보정 전 오류행은 마진과 HQ 합계에서 제외되고 수신·격리·반영 총량이 실제 PG에서 일치한다.
3. 과거 원천 분류 교정은 증거 있는 행만 대상으로 진행한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e04"></a>

### E04 — 수신 창 이후 정상 backfill·정정·대사 경로 부족

**주 분류:** 제품 공백 · **작업:** POS-04

**기준 근거:** [src/application/use_cases/phase2_foundations.py](../../../src/application/use_cases/phase2_foundations.py):285.

- **C:** 현재 수신 시간 창을 적용하는 use case가 정적 근거다.
- **U:** 수신 창 이후 backfill·정정·대사를 끝내는 지원 운영 절차의 증거는 기준 리뷰에서 확인하지 못했다.

**한계:** 웹훅 창 제한 자체를 잘못된 보안 정책으로 판단하지 않는다. 외부 POS에 재전송·정정 기능이 없다고 단정하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 권한 있는 backfill로 10분 이상 장애 후 원천 행 수·총액을 실제 API·PG와 대사한다.
2. 정상 재전송과 오류행 재처리를 구분하고 정정 계보를 남기며 중복 합산을 막는다.
3. 실자료 처리는 승인된 원천 계약과 GOV 보존 정책에 따른다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e05"></a>

### E05 — 실패 체크포인트 재claim 후 노드 미재개

**주 분류:** 코드 결함 · **작업:** RUN-01, RUN-03

**기준 근거:** [src/infrastructure/agents/tick_driver.py](../../../src/infrastructure/agents/tick_driver.py):106; [src/infrastructure/runtime/tick.py](../../../src/infrastructure/runtime/tick.py):196,251.

- **R:** 기준 리뷰에서 일반 pending 체크포인트가 재claim되어도 실패 노드를 재개하지 못하는 경로를 재현했다.
- **C:** driver 상태 분기와 tick의 claim/release 경로가 근거다.

**한계:** 현재 RUN-01 수정의 성공 여부를 이 기준선 기록으로 판정하지 않는다. 당시 재현은 전체 운영 PG·프로세스 재시작 시험이 아니었다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 실제 그래프·tenant-scoped PostgreSQL saver·run queue에서 일회성 노드 오류 뒤 새 실행 주체가 같은 체크포인트를 성공 완료한다.
2. 이미 완료한 노드·completed run의 재claim에서 중복 외부 효과가 없고 승인 없는 interrupt는 전진하지 않는다.
3. 반복 실패 중 다른 매장 진행, 재시도 상한·정체 탐지·최종 실패가 RUN-03 처리 창을 만족한다.

**현재 보강:** RUN-01 진행 중. 기준 발견은 보존하며 이 문서에서는 완료 또는 통과를 주장하지 않는다.

<a id="e06"></a>

### E06 — 승인 저장 실패가 승인 행 없는 대기 상태로 전이

**주 분류:** 코드 결함 · **작업:** RUN-02

**기준 근거:** [src/infrastructure/agents/tick_driver.py](../../../src/infrastructure/agents/tick_driver.py):142,172; [src/infrastructure/kernel/approval_expiry.py](../../../src/infrastructure/kernel/approval_expiry.py):59.

- **R:** 기준 리뷰에서 staging 실패 후 durable 승인 행 없이 waiting_approval로 전이하는 경로를 재현했다.
- **C:** 승인 저장 예외 처리와 만료 sweep의 처리 대상 경계가 근거다.

**한계:** 활성 승인 bridge 전체가 없다는 주장이 아니다. 발견 시점의 orphan 수나 운영 피해를 확인하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. INSERT 전 실패·커밋 후 응답 유실·프로세스 종료를 실제 PG와 큐에서 주입하고 승인 요청 정확히 1건 또는 명시적 실패로 수렴시킨다.
2. durable 승인 요청을 확인하기 전에는 회복 불가능한 승인 대기로 주차하지 않는다.
3. 승인·거절·만료·권한 회수 양성/음성 대조와 기존 orphan의 발견·회복을 검증한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e07"></a>

### E07 — 본사 월 합산 예산과 대화 비용 durable 정산 공백

**주 분류:** 제품 공백 · **작업:** BUD-01, BUD-02

**기준 근거:** [src/infrastructure/model/budget_ledger.py](../../../src/infrastructure/model/budget_ledger.py):474; [src/infrastructure/model/spend_ledger.py](../../../src/infrastructure/model/spend_ledger.py):85.

- **C:** 월 합산 admission 및 runless 지출 정산의 현재 코드 경계를 직접 확인한 기록이다.

**한계:** 기존 호출당·run별 한도가 없다는 주장이 아니다. 실제 월 비용 초과 사고나 공급자 청구 누락은 확인하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 서로 다른 매장 run과 대화가 tenant·KST 월 원자적 예약을 공유하고 동시 cap 경계를 넘으면 provider 호출 전에 거절된다.
2. provider 성공 후 저장 실패·재시작·정산 재시도에서 비용 식별자와 미확정 예약을 보존한다.
3. 월 경계·취소·환입과 타 tenant 격리를 실제 PG에서 검증한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e08"></a>

### E08 — 예산 추정값은 실제 인보이스·계약 원가가 아님

**주 분류:** 운영·인수 증거 미확인 · **작업:** BUD-03

**기준 근거:** [src/domain/services/model_pricing.py](../../../src/domain/services/model_pricing.py):5.

- **C:** model_pricing은 예산용 추정값이라는 코드 역할이 근거다.
- **U:** 실제 공급자 인보이스·수금·도입/지원 노동을 계약별로 대사한 실적을 확인하지 못했다.

**한계:** 추정 단가 모델을 사용하는 것 자체는 결함이 아니다. 원가·이익률 수치나 외부 인보이스의 존재 여부를 추정하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. BUD-03에서 검증 데이터의 공급자 비용·추정 차이·미배부액·도입/지원 시간을 출처까지 추적한다.
2. 실제 고객 수금·지출·지원 노동과 공헌이익은 REL-03의 후행 파일럿 증거로 별도 기록한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e09"></a>

### E09 — 유료 자격 판정과 실제 F05 API 접근 강제 분리

**주 분류:** 코드 결함 · **작업:** BIL-01

**기준 근거:** [src/domain/services/feature_gate.py](../../../src/domain/services/feature_gate.py):137; [src/infrastructure/api/finance.py](../../../src/infrastructure/api/finance.py):539; [web/components/FeatureScreenShell.tsx](../../../web/components/FeatureScreenShell.tsx):71.

- **C:** 유료 자격 판정과 실제 F05 API/BFF·UI 접근 강제의 분리를 코드로 확인한 기록이다.

**한계:** 모든 유료 API가 동일하게 우회된다고 확대하지 않는다. 현재 ACTIVE 의미를 실제 수금 완료와 동일시하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. ACTIVE→취소/거절 뒤 저장된 직접 URL·API·BFF 우회 요청이 합의된 유료 자격 정책을 따른다.
2. 정상 유료 이용 및 허용한 기록 읽기·반환·결제 복구는 유지한다.
3. 역할·tenant·매장 인가와 유료 자격을 실제 API에서 각각 검증한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e10"></a>

### E10 — 외부 등록 응답이 최신 구독 상태를 무조건 덮음

**주 분류:** 코드 결함 · **작업:** BIL-02

**기준 근거:** [src/infrastructure/api/onboarding.py](../../../src/infrastructure/api/onboarding.py):812,823,904.

- **C:** 외부 등록 응답 이후 최신 구독 상태를 덮을 수 있는 쓰기 경로가 정적 근거다.

**한계:** 실 PG 동시 실행이나 결제 공급자 장애를 이 문서에서 새로 재현하지 않았다. 카드 등록 race와 실제 청구 race는 별도 수용 증거가 필요하다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 등록 시작→취소 확정→늦은 성공 응답에서도 최신 취소 revision을 보존한다.
2. 기존 ACTIVE의 등록 실패·중복 callback·응답 유실과 명시적 재가입이 operation별로 수렴한다.
3. 실제 PG의 조건부 갱신과 API 응답을 함께 검증한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e11"></a>

### E11 — 빌링키 등록·취소는 존재, 실제 반복 청구·연체 writer 부재

**주 분류:** 제품 공백 · **작업:** BIL-03, BIL-04

**기준 근거:** [src/domain/interfaces/ports/onboarding.py](../../../src/domain/interfaces/ports/onboarding.py):100; [test/integration/test_billing_cancellation_pg.py](../../../test/integration/test_billing_cancellation_pg.py):202.

- **C:** 현재 결제 포트와 취소 경로는 빌링키 등록/취소와 실제 수금을 구분할 근거다.
- **G:** PAYMENT_FAILED를 적용하는 production writer 부재를 등재한 실제 센서가 존재한다.

**한계:** Toss 선택이나 결제 어댑터 전체를 미착수로 되돌리지 않는다. 센서는 연체 writer 부재를 검사하며 모든 반복 청구 기능의 부재를 단독 증명하지 않는다.

**실제 gap sensor:**

- [test_the_overdue_trigger_is_still_missing_and_that_gap_is_registered](../../../test/integration/test_billing_cancellation_pg.py):202 — GREEN은 PAYMENT_FAILED production caller의 부재를 확인한다. 반복 청구 준비를 증명하지 않는다.

**Closure에 필요한 양성 증거:**

1. 최초·반복 청구의 의도/주기/revision/provider ref를 durable하게 기록하고 동시 worker·응답 유실을 대사한다.
2. 전송 전후 취소·폐점·늦은 성공과 계약 매장 수 변경을 청구/환불/크레딧 정책에 맞게 처리한다.
3. 연체 writer 센서를 실제 실패 통지→상태/자격 전이 양성 흐름과 기록 보존 회귀로 교체한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e12"></a>

### E12 — 멤버십 종료 제품 경로 부재. 회수 후 집행 거절 장치는 존재

**주 분류:** 제품 공백 · **작업:** IAM-01, IAM-02

**기준 근거:** [test/integration/test_member_roster_pg.py](../../../test/integration/test_member_roster_pg.py):255; [src/infrastructure/api/authz.py](../../../src/infrastructure/api/authz.py):85.

- **G:** 멤버십 종료 writer의 부재를 검사하는 실제 센서가 존재한다.
- **C:** 회수된 소속의 접근·집행을 거절하는 기존 enforcement는 별도로 존재한다.

**한계:** 권한 회수 검증기가 있다는 사실은 고객이 회수 요청을 실행할 수 있다는 증거가 아니다. 사용자 전역 삭제나 보류된 가게 양도를 필수 작업으로 추가하지 않는다.

**실제 gap sensor:**

- [test_nothing_in_production_ends_a_membership_and_that_gap_is_registered](../../../test/integration/test_member_roster_pg.py):255 — GREEN은 멤버십 종료 writer가 아직 없음을 확인한다. 인사 생명주기 완성이 아니다.

**Closure에 필요한 양성 증거:**

1. 관리자가 허용된 특정 소속을 UI/API로 종료하고 마지막 관리자·타 매장/tenant·자기 권한 초과를 보호한다.
2. 종료 이후 기존 JWT·캐시·승인 대기·outbox에서 이전 매장 읽기/쓰기/효과가 차단된다.
3. 합법적 이동·후임 조회·재초대 의미를 검증하고 부재 센서를 실제 종료 흐름 회귀로 교체한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e13"></a>

### E13 — tenant-wide HQ 권한의 내부 브랜드 분할은 고객 조직 계약에 달림

**주 분류:** 운영·인수 증거 미확인 · **작업:** IAM-03

**기준 근거:** [src/infrastructure/api/authz.py](../../../src/infrastructure/api/authz.py):19,99.

- **C:** tenant-wide HQ 접근은 기존 인가 계약이다.
- **U:** 내부 브랜드 분할이라는 추가 요구의 고객 계약 적합성을 기준 리뷰에서 확인하지 못했다.

**한계:** cross-tenant IDOR나 잘못된 Owner 권한으로 분류하지 않는다. Owner=tenant 전 매장, 매장 지정=manager/staff, Group·가게 양도 보류는 이미 확정된 결정이다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. IAM-03의 기존 역할별 허용 매장 집합과 API/RLS 양성/음성 대조를 일치시킨다.
2. 마지막 관리자 보호와 초대 범위를 기존 계약 내에서 확인한다.
3. 새 브랜드 분할·양도 요구는 별도 변경 제안으로 남기며 이 항목 closure의 필수 승인 대기로 삼지 않는다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e14"></a>

### E14 — 워커의 tick을 API 주소로 배포·스모크 호출

**주 분류:** 코드 결함 · **작업:** DEP-02

**기준 근거:** [.github/workflows/backend-deploy.yml](../../../.github/workflows/backend-deploy.yml):723,744,781; [src/infrastructure/api/worker_main.py](../../../src/infrastructure/api/worker_main.py):138.

- **C:** API에서 분리한 worker tick 경로와 배포·스모크 호출 대상의 불일치가 코드 근거다.
- **G:** 계획에 등재된 배포 배선 공백이며 dedicated gap sensor를 이 항목에 새로 귀속하지 않는다.

**한계:** 잘못된 대상이 정상 스모크에서 실패할 수 있으므로 무음 배포 성공을 전제하지 않는다. 실제 Cloud Run 배포 상태는 이 문서에서 조회하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. workflow URL 생산자→Scheduler/tick smoke 소비자가 실제 worker 라우트를 가리키는지 fake 명령 실행으로 검증한다.
2. API·worker·필수 Job의 bundle/digest·SERVICE_VERSION·runtime manifest를 함께 후보 승격한다.
3. 승인된 staging에서 실제 서비스 접근과 관련 서비스/Scheduler 원복 증거를 남긴다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e15"></a>

### E15 — 최초 bootstrap 이미지 공급 순서와 웹 승격 후 원복 공백

**주 분류:** 코드 결함 · **작업:** DEP-01, DEP-03

**기준 근거:** [infra/terraform/envs/prod/main.tf](../../../infra/terraform/envs/prod/main.tf):335; [.github/workflows/web-deploy.yml](../../../.github/workflows/web-deploy.yml):191.

- **C:** 최초 이미지 공급 순서와 웹 후보 승격 후 finalizer/원복 경계의 선언을 확인했다.
- **U:** 빈 환경 bootstrap 완주와 실제 웹 트래픽 복원의 운영 증거를 확인하지 못했다.

**한계:** Terraform ignore_changes를 그 자체로 결함이라고 판단하지 않는다. 현재 운영 환경에 이미지나 복구 절차가 존재하지 않는다고 단정하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 기반 생성→이미지 공급→서비스 생성의 최초 절차와 기존 자원 import/소유권을 검증한다.
2. 웹 후보 성공 뒤 활성 실패·취소에서 이전 트래픽을 복원하는 fake 실행 증거를 남긴다.
3. 허용된 staging의 실제 승격/원복 결과와 시간을 별도 기록한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e16"></a>

### E16 — Langfuse 자체 호스팅 키 공급·운영 스택·수신 증거 보강 필요

**주 분류:** 제품 공백 · **작업:** OBS-01, OBS-02, OBS-03, OBS-04

**기준 근거:** [.github/workflows/backend-deploy.yml](../../../.github/workflows/backend-deploy.yml):331; [deploy/local/langfuse/compose.yaml](../../../deploy/local/langfuse/compose.yaml):44,81.

- **C:** 로컬 OSS Compose 및 운영 Secret 전달 allowlist가 근거다.
- **G:** 자체 호스팅 Secret 공급 공백이 배포 선언에 등재되어 있다.
- **U:** 실제 자체 호스팅 스택·프로젝트 수신·회전·복원 증거를 기준 리뷰에서 확인하지 못했다.

**한계:** Langfuse Cloud 계약·Enterprise 라이선스가 필요하다는 뜻이 아니다. 배포 주석은 부재 센서 테스트가 아니므로 gap_sensors에 넣지 않는다. configured_unverified나 exporter 접수만으로 실제 delivery를 주장하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 환경별 자체 호스팅 프로젝트 key를 Terraform·bootstrap·allowlist·런북에 일관 공급한다.
2. 고정된 OSS 버전/digest에서 합성 trace가 우리 프로젝트에 수신·조회되고 잘못된/폐기 키는 거절된다.
3. actor_id·원문 개인정보·raw secret 비수출과 opt-out을 검사하고 키 회전·스택 복원·업그레이드 런북을 실제 증거로 확인한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e17"></a>

### E17 — HQ 작성 화면·배포·도달 처리 production caller 부재

**주 분류:** 제품 공백 · **작업:** HQ-01, HQ-02, HQ-03, HQ-04

**기준 근거:** [test/harness/test_operation_authoring_surface_gap.py](../../../test/harness/test_operation_authoring_surface_gap.py):81; [test/harness/test_distribution_engine_gaps.py](../../../test/harness/test_distribution_engine_gaps.py):94.

- **G:** HQ 작성 화면 및 배포·개정·도달·초안 작성 production caller의 부재를 실제 센서로 등재했다.

**한계:** 백엔드 엔진과 개별 통합 테스트가 없다는 주장이 아니다. 호출자 존재만으로 고객 화면·인가·전체 업무의 성공을 주장할 수 없다.

**실제 gap sensor:**

- [test_no_screen_creates_a_template_or_a_session_yet](../../../test/harness/test_operation_authoring_surface_gap.py):81 — GREEN은 저작 화면이 아직 없음을 확인한다.
- [test_distribution_engine_callers_are_still_absent](../../../test/harness/test_distribution_engine_gaps.py):94 — GREEN은 등재한 production caller가 없음을 확인한다. 개별 엔진 테스트의 통과와 별개다.

**Closure에 필요한 양성 증거:**

1. 빈 tenant에서 고객이 UI로 템플릿 작성·검토·version 생성·배포를 수행한다.
2. 두 매장 별도 직원의 수신/수행과 HQ 결과·미도달·재검토까지 API 선행 업무 시드 없이 관통한다.
3. 부재 센서 목록과 실제 caller·인가·version/override 회귀를 함께 갱신한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e18"></a>

### E18 — 배포 수신 목록 밖 매장도 브랜드 선언 상속

**주 분류:** 제품 공백 · **작업:** HQ-02, IAM-03

**기준 근거:** [test/integration/test_declaration_distribution.py](../../../test/integration/test_declaration_distribution.py):202.

- **C:** 수신 목록 밖 매장의 브랜드 선언 상속은 기존 명시 계약이다.

**한계:** 상속 동작 자체를 새 보안 결함으로 판단하지 않는다. Group 층이나 일부 매장만 적용하는 새 의미를 사용자 확정 없이 재설계하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 화면이 적용 범위와 수신 목록을 구분하고 고객이 확인한 범위와 실제 상속/도달 상태가 일치한다.
2. 정당한 manager의 브랜드 기준 읽기와 과거 version pin 유지 양성 대조를 보존한다.
3. 부분 적용 요구가 새로 채택되는 경우에만 PLAN_61 계약 변경 및 이전 회귀를 별도로 검증한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e19"></a>

### E19 — POS 연결·메뉴 매핑·일괄 도입의 내부 운영 의존

**주 분류:** 제품 공백 · **작업:** IMP-01, IMP-02, IMP-03, IMP-04

**기준 근거:** [src/infrastructure/composition/parts.py](../../../src/infrastructure/composition/parts.py):437; [web/components/MarginEntryForm.tsx](../../../web/components/MarginEntryForm.tsx):102.

- **C:** 연결 조립 및 메뉴/원가 입력 표면이 정적 근거다.
- **U:** 고객이 반복 도입을 개발자/SQL 없이 끝내는 운영 실적을 확인하지 못했다.

**한계:** 모든 POS 연결 또는 수기 입력이 불가능하다는 주장이 아니다. 지원하지 않는 공급자 연동의 구현이나 효과를 추정하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 지원 POS 하나의 자격증명 ref·계약 버전·연결 검증과 raw key 비노출을 실제 API에서 검증한다.
2. 매장/직원/메뉴/원가/alias import preview→확정→제한 배치의 행 수·중복·부분 실패를 대사한다.
3. C0 설정·C1 매핑·C2 코드변경의 납품 범위, 지원 커넥터·자동 실행 수준과 반복 도입 인계서를 일치시킨다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e20"></a>

### E20 — 운영지원 문의 접수 이후 답변·종결 경로 미완결

**주 분류:** 제품 공백 · **작업:** SUP-01, SUP-02, SUP-03

**기준 근거:** [web/lib/support-inquiry.ts](../../../web/lib/support-inquiry.ts):169; [web/components/SupportInquiry.tsx](../../../web/components/SupportInquiry.tsx):267.

- **C:** 문의 목적지·본문·화면 상태의 실제 코드가 근거다.
- **G:** 접수 뒤 답변/종결이 완결되지 않은 제품 공백으로 계획에 등재되어 있다.

**한계:** 코드/문서상 공백과 별도로 실제 수동 CS 조직이 존재하지 않는다고 단정하지 않는다. 전용 부재 센서는 이 기준 리뷰에서 확인된 것으로 연결하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. HQ/매장 고객과 적법한 담당자가 같은 사건번호의 본문·목적지·상태를 조회한다.
2. A1/A2 문의를 접수→배정→답변→확인→종결하고 타 tenant 노출·중복 답변을 방지한다.
3. 외부/수동 지원을 선택하면 실제 담당자·접수 확인·종결 기록·지원 접근 감사로 동일 수용 조건을 증명한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e21"></a>

### E21 — 부분 매장 이탈·반환·전체 파기 흐름 미입증. 개별 파기는 존재

**주 분류:** 운영·인수 증거 미확인 · **작업:** GOV-02, GOV-03

**기준 근거:** [src/infrastructure/api/onboarding.py](../../../src/infrastructure/api/onboarding.py):893; [src/infrastructure/api/knowledge.py](../../../src/infrastructure/api/knowledge.py):385.

- **C:** 구독 취소와 개별 문서 purge 경로는 존재한다.
- **U:** 부분 매장 이탈·권한 있는 전체 반환/파기·복원 후 재삭제가 한 흐름으로 동작하는 증거를 확인하지 못했다.

**한계:** 백업·개별 파기 장치의 부재를 주장하지 않는다. GOV 자료 인계를 보류된 관리주체 양도 기능으로 확대하지 않는다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 본사+2매장에서 A2만 이탈할 때 반환 manifest·행 수와 실제 자료를 대사하고 A1 자료를 보존한다.
2. 원본/파생/색인/trace/백업별 파기 완료·보존·실패를 추적하고 legal hold 및 재시도를 검증한다.
3. 격리 복원 후 파기 대상의 재노출을 차단하며 승인된 권리/보존 정책의 출처를 남긴다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e22"></a>

### E22 — 동의 문안 초안·같은 버전 변경 이력 덮어쓰기·LAB 사람 게이트

**주 분류:** 코드 결함 · **작업:** GOV-01, REL-01

**기준 근거:** [web/lib/consent-terms.ts](../../../web/lib/consent-terms.ts):27; [src/infrastructure/api/control_plane.py](../../../src/infrastructure/api/control_plane.py):296; [test/readiness/test_lab01_calc_accuracy_gate.py](../../../test/readiness/test_lab01_calc_accuracy_gate.py):21.

- **C:** 동의 문안 상태와 같은 버전 변경을 덮는 쓰기 경로 및 기존 LAB 게이트가 근거다.
- **U:** 최종 승인 문안·독립 전문가 사인오프 증거는 기준 리뷰에서 확인하지 못했다.

**한계:** 문안의 위법성이나 법정 보존 기간을 이 기록에서 판단하지 않는다. LAB 사람 게이트는 제품 부재 센서가 아니며 별도 기존 승인 계약이다. 저장하지 않은 과거 동의 사건을 재구성된 사실로 만들 수 없다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 승인된 문안 version/digest와 동의→철회→재동의 사건의 시각·행위자를 실제 PG/API에서 재구성한다.
2. 현재 동의 차단과 불변 이력·projection을 검증하고 과거 자료는 출처 불명 baseline으로 명시한다.
3. LAB 독립 서명은 해당 검토 대상 digest·기존 배포/readiness 계약에 맞는 실제 증거로 별도 충족한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

<a id="e23"></a>

### E23 — 매개변수 JUnit 결과 마지막 값 덮어쓰기. 현재 CI 우회는 미입증

**주 분류:** 코드 결함 · **작업:** QA-01

**기준 근거:** [scripts/checks/check_readiness_manifest.py](../../../scripts/checks/check_readiness_manifest.py):49,58.

- **R:** 기준 리뷰에서 같은 정규화 nodeid의 앞선 failure/skipped가 마지막 passing에 덮이는 것을 재현했다.
- **C:** JUnit testcase를 순회해 dict 값을 덮는 코드가 근거다.

**한계:** 현재 CI 전체가 이 결함 때문에 통과했다고 입증한 것은 아니다. 현재 QA-01 변경의 완료 여부는 별도 실제 실행/독립 검토 기록을 따른다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. pass/failure/error/skipped의 모든 2항 조합과 역순에서 최악 결과를 보존한다.
2. 실제 pytest가 생성한 JUnit을 파싱해 누락/skip/failure/error가 blocking readiness를 통과시키지 못함을 확인한다.
3. 일반/외부 승인 유예 CLI와 기존 manifest schema·수집·LAB 서명 경계를 유지한다.

**현재 보강:** QA-01 진행 중. 기준 발견은 보존하며 이 문서에서는 완료 또는 통과를 주장하지 않는다.

<a id="e24"></a>

### E24 — gap 센서와 API 선행 시드 E2E가 전체 HQ 고객 업무를 증명하지 않음

**주 분류:** 운영·인수 증거 미확인 · **작업:** QA-02, QA-03, HQ-04

**기준 근거:** [e2e/live/tests/07-operations-and-tasks.spec.ts](../../../e2e/live/tests/07-operations-and-tasks.spec.ts):55,71,100.

- **C:** live E2E가 템플릿/세션을 API로 미리 심는 경로가 근거다.
- **G:** HQ 작성 및 배포 호출자 부재 센서의 GREEN은 제품 부재를 확인한다.

**한계:** 현재 E2E가 검사하는 목록/상세/수행 흐름의 가치를 부정하지 않는다. 부재 센서 성공과 기존 101 tests를 전체 HQ 고객 업무·운영 출시의 증거로 합산하지 않는다.

**실제 gap sensor:**

- [test_no_screen_creates_a_template_or_a_session_yet](../../../test/harness/test_operation_authoring_surface_gap.py):81 — E17과 같은 센서의 재사용이며 독립 결함 수로 중복 집계하지 않는다.
- [test_distribution_engine_callers_are_still_absent](../../../test/harness/test_distribution_engine_gaps.py):94 — E17과 같은 부재 증거다. 고객 관통 성공 증거가 아니다.

**Closure에 필요한 양성 증거:**

1. 기본 계정/매장 외 검증할 고객 업무를 fixture에서 대신 수행하지 않는 HQ UI 여정을 추가한다.
2. gap 센서·정적 검사·실 PG·브라우저·실 운영 증거를 분류하고 각 판매 주장에 필요한 양성 증거를 연결한다.
3. 누락/skip/다른 후보·환경 증거를 상용 완료로 판정하지 않고 기존 checker·사람 게이트와 동기화한다.

**현재 보강:** QA-02 진행 중. 기준 발견은 보존하며 이 문서에서는 완료 또는 통과를 주장하지 않는다.

<a id="e25"></a>

### E25 — 백업 선언은 있으나 실 복원·용량·SLO·외부 rollout 증거 미확인

**주 분류:** 운영·인수 증거 미확인 · **작업:** DEP-04, REL-01, REL-02, REL-03

**기준 근거:** [infra/terraform/modules/data/main.tf](../../../infra/terraform/modules/data/main.tf):66,191; [docs/operations/REMAINING_WORK_20260906.md](../../../docs/operations/REMAINING_WORK_20260906.md) (문서 전체; PLAN_66 §4는 §7·8 연결).

- **C:** SQL/KP 백업 관련 인프라 선언과 운영 잔여 문서가 근거다.
- **U:** 실제 복원·용량·SLO·외부 rollout·장기간 파일럿 성과를 확인하지 못했다.

**한계:** 백업이 없거나 운영 배포가 실패했다고 단정하지 않는다. 현재 운영 계정·서비스 가용성·고객 재무 실적은 조회하지 않았다.

**실제 gap sensor:**

이 항목에 귀속할 dedicated 부재 단언 센서를 기준 리뷰에서 확인한 것으로 기록하지 않는다. 소스·통합 시험·배포 주석을 임의로 gap sensor로 바꾸지 않는다.

**Closure에 필요한 양성 증거:**

1. 동일 후보·환경의 인증/DB/RLS/MCP/sandbox/outbox/관측 가용성과 AT-01~15의 실제 리허설 증거를 남긴다.
2. SQL·KP·object·Langfuse의 격리 복원에서 시점/시간/정합성·파기 재노출·효과/수금 중복을 검증한다.
3. REL-03에서 실제 유료 파일럿과 반복 도입·AT-16 용량·수금/비용 결과를 별도 후행 증거로 수집한다.

**현재 보강:** 현재 구현 완료 여부를 이 문서에서 새로 판정하지 않았다.

## 기록 검증 범위

이 산출물 작성에서는 JSON parse·필수 구조, E01~E25의 25개 고유 ID, PLAN_66 실행 대장의 45개 작업 ID에 대한 참조 유효성, 링크 대상 파일 존재만 확인한다. 제품 테스트·PG·브라우저·외부 서비스 호출은 실행하지 않는다. 이 검증의 성공은 문서 무결성 증거이며 QA-02 전체 수용 조건이나 출시 게이트의 통과가 아니다.
