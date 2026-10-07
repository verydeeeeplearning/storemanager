# PLAN_66 — 프랜차이즈 B2B 상용화 보강 계획

**Status**: Accepted

> **2026-09-10 완료 판정 정정:** 이전 `complete` 22개 중 수용 조건을 충족하지 못한 17개의 완료 판정을 철회했다. §14의 모듈/국소 시험 기록은 제품 기능 전체의 완료 증거가 아니다. 실제 동의 경로·반복 청구 연결·파기 효과 등의 코드 공백도 남아 있다. 최신 판정은 [완료 주장 감사](../release/plan66/completion-claim-audit.md)와 [실행 대장](../release/plan66/implementation-status.json)을 따른다.

| 항목 | 내용 |
|---|---|
| 작성일 | 2026-09-09 |
| 목적 | 9개 독립 관점 리뷰의 발견을 프랜차이즈 본사·다점포 고객에게 도입·운영·판매할 수 있는 실행 계획으로 전환 |
| 기준 커밋 | 440817a6e8737261938f9e8890ef5fef90c7c167 |
| 구현 상태 | 사용자 구현 지시에 따라 진행 중. 전체 45개 작업·8개 게이트는 [실행 대장](../release/plan66/implementation-status.json), 현재 검증 범위는 §14.5와 [실행 로그](../release/plan66/execution-log.jsonl)로 관리한다 |
| 우선 고객 | 프랜차이즈 본사와 다점포 운영 조직. 첫 현장 검증 단위는 본사 1곳·대표 매장 2~3곳 |
| 확정 조건 | Langfuse Open Source 자체 호스팅. Langfuse Cloud 도입을 계획하지 않는다 |
| 계획 구조 | 7개 Phase, 13개 작업 묶음, 45개 작업. 작업 수는 신규 결함 수가 아니다 |
| 상태 관리 | 문서 상태·구현 상태·상용 출시 판정을 구분한다. 문서 완성은 출시 게이트 통과를 뜻하지 않는다 |
| 역할 | BE=백엔드, FE=웹, SRE=인프라·운영, QA=검증, PM=제품, CS=도입·지원, FIN=수금·원가, PRIV=개인정보·계약 담당 |
| 실행 정본 | 이 문서는 상용화 보강의 범위·순서·수용 증거를 소유한다. 세부 도메인 계약은 기존 SPEC·ports·PLAN의 위계를 유지한다 |

## 목차

1. [목표·판정·범위](#1-목표판정범위)
2. [Langfuse 자체 호스팅과 API 키](#2-langfuse-자체-호스팅과-api-키)
3. [리뷰 근거와 작업 연결](#3-리뷰-근거와-작업-연결)
4. [기존 계획과의 소유권](#4-기존-계획과의-소유권)
5. [Phase·의존관계·착수 순서](#5-phase의존관계착수-순서)
6. [상세 작업 명세](#6-상세-작업-명세)
7. [데이터·마이그레이션·롤백](#7-데이터마이그레이션롤백)
8. [검증 전략과 실행 명령](#8-검증-전략과-실행-명령)
9. [프랜차이즈 인수 시험](#9-프랜차이즈-인수-시험)
10. [사람의 결정과 외부 선행 조건](#10-사람의-결정과-외부-선행-조건)
11. [인력·공수·일정 관리](#11-인력공수일정-관리)
12. [출시 게이트·증거·중단 기준](#12-출시-게이트증거중단-기준)
13. [위험·대응·설계 결정](#13-위험대응설계-결정)
14. [인계·문서 검증 기록](#14-인계문서-검증-기록)

## 1. 목표·판정·범위

### 1.1 목표

본사 운영자가 기본 계정과 매장 준비 이후 개발자·SQL 개입 없이 다음 업무를 수행하고, 제공자가 그 결과와 실패를 운영할 수 있어야 한다.

1. 매장·사용자·원천 데이터를 등록하고 범위와 오류를 확인한다.
2. 본사 표준을 작성·검토·배포하고 매장별 적용·도달·수행 결과를 확인한다.
3. 점장 교체·직원 이동·퇴사·매장 이탈 시 접근권과 데이터 인계를 관리한다.
4. AI 작업의 오류·승인 대기·취소·재시도를 확인하고 중복 외부 효과 없이 회복한다.
5. 계약한 기능·매장 수·사용량으로 청구하고 해지·실패·정정을 추적한다.
6. 운영지원 문의를 답변·종결하고 데이터 반환·파기 요청의 결과를 증명한다.

서비스 제공자는 같은 제품 버전을 여러 고객사에 배포하면서 고객별 설정·연동·지원 비용을 설명할 수 있어야 한다. 고객마다 코드 포크를 만드는 방식을 기본 납품 모델로 삼지 않는다.

### 1.2 현재 판정과 도달 단계

현재 판정은 **프랜차이즈 정식 출시 보류**다. 커널·인가·버전 고정·승인/outbox·개별 파기·백업 선언은 존재하지만 무결성·복구 결함과 고객 운영 공백이 남았다.

| 단계 | 가능한 주장 | 필요한 선행 증거 |
|---|---|---|
| L0 로컬 검증 | 구현·실험 결과를 설명할 수 있다 | 현재 코드와 테스트·재현 근거 |
| L1 코드·배선 준비 | 외부 값과 배포가 준비되면 검증할 후보를 만들 수 있다 | Phase 0~4의 해당 계약·제품 흐름 및 배포 코드 검증 |
| L2 제한된 유료 파일럿 | 명시한 본사·매장·기능 범위의 서비스를 운영할 수 있다 | Phase 5 및 파일럿 전 필수 게이트, 실제 지원·수금·반환 체계 |
| L3 다점포 정식 상품 | 반복 도입·운영·청구·장애복구를 약속할 수 있다 | Phase 6의 반복 도입·운영 실측·용량·공헌이익 증거 |

이 문서는 L2에서 기능을 임의로 축소해 기존 필수 게이트를 우회하지 않는다. 예를 들어 LAB-01 제외 상품을 만들려면 기능 노출·readiness 범위의 정식 변경이 먼저 필요하다. 화면을 숨기는 것만으로 사인오프를 면제하지 않는다.

### 1.3 확정 조건과 계획상 제안의 구분

**확정:** 프랜차이즈 본사·다점포 우선, 웹 제품 유지, Langfuse 자체 호스팅, Langfuse 단일 관측·평가 싱크, actor_id 비수출, Store OS 인가·예산·감사 경계 유지.

**기존 조직 결정도 유지:** Owner는 tenant 전 매장, 매장 지정은 매니저/직원용, Group 층·가게 양도는 보류다. 신규 브랜드 분할이나 관리주체 양도는 이번 보강의 필수 범위가 아니며 별도 변경 제안으로 다룬다. 기존 범위의 HQ 구현을 이 결정을 다시 받는 대기로 묶지 않는다. [PLAN_25의 확정 결정](PLAN_25_phase1_wbs.md):101~105.

**계획상 제안:** 첫 파일럿 매장 수, 부하·복구 목표의 초기 값, 표준 템플릿 UX, 수금 방식·가격 구조, 운영 담당 배치. 이 값들은 아래 결정 대장과 실측으로 확정한다.

**이번 보강에서 자동으로 재개하지 않는 것:**

- 기존 보류 상태의 GCP 실제 작업·시크릿 회전·LAB-01 전문가 사인오프.
- 기존 결정으로 제외된 카카오 외부 알림과 지원사업 자동 제출.
- Expo 제품 개발 재개, LangSmith 도입, Langfuse 유료 Enterprise 기능을 전제로 한 운영.
- 고객 요구가 확정되지 않은 범용 플러그인 마켓·워크플로 언어·브랜드 계층 확장.

근거: [PLAN_00](PLAN_00_index.md) §1.1, [PLAN_60](PLAN_60_production_transition.md)의 U6·U7·U8, [생태계 규약](../agents/langchain-ecosystem.md) §5.

**SMB 업무 패키지와의 경계(2026-10-04 사용자 결정):** SMB 업무 패키지와 국내 업무 패키지의 작업은 [PLAN_69](PLAN_69_smb_work_packages.md)가 소유하며, PLAN_66은 해당 업무가 판매 범위에 들어갈 때 공통 상용화 조건(IMP-04, BIL-04, GOV, SUP)만 적용한다.

## 2. Langfuse 자체 호스팅과 API 키

### 2.1 왜 오픈소스에도 키가 필요한가

Langfuse를 자체 호스팅해도 Store OS와 Langfuse는 별도 서비스다. Langfuse는 들어오는 트레이스가 어느 프로젝트의 요청인지, 그 프로젝트에 접근할 자격이 있는지 인증해야 한다.

프로젝트 설정에서 만든 Public/Secret API key 쌍이 이 인증 정보다. Public key는 API 자격증명의 식별자이며 비대칭 암호의 공개키를 뜻하지 않는다. Secret key는 비밀로 보관한다. 키의 접근 범위를 수집 전용이라고 가정하지 않고 프로젝트 API 권한에 맞춰 취급한다.

프로젝트 키를 쓰는 것 자체는 Langfuse Cloud 계약이나 상용 라이선스 구매를 의미하지 않는다. 자체 호스팅 서버에서 조직·프로젝트·키를 초기화할 수 있다는 것이 공식 문서에 명시돼 있다. [공식: 자체 호스팅 초기화](https://langfuse.com/self-hosting/administration/headless-initialization)

공식 OTLP 경로는 Basic Auth를 사용하며, 인증 값은 프로젝트 public key와 secret key의 조합으로 만든다. Base64는 암호화가 아니므로 TLS가 필요하다. [공식: OpenTelemetry 연동](https://langfuse.com/integrations/native/opentelemetry)

### 2.2 서로 다른 키를 혼동하지 않는다

| 종류 | 발급·보관 주체 | 목적 | 이번 계획 |
|---|---|---|---|
| Langfuse 프로젝트 Public/Secret key | 우리 자체 호스팅 Langfuse의 프로젝트 설정 | 트레이스·프로젝트 API 인증 | 필요. 환경별 프로젝트와 키 분리 |
| Langfuse 서버 내부 비밀 | 우리 운영 환경 | 세션·서버 내부 암호화·스토리지 접근 등 | 프로젝트 키와 별도 생성·관리 |
| LLM 공급자 API key | 선택한 모델 공급자 | 모델 호출 | Langfuse 키와 별개. 기존 ModelGateway 경계 유지 |
| Enterprise 라이선스 키 | 상용 라이선스 계약에 따름 | 라이선스 대상 기능 | 이 계획의 선행 조건이 아님 |
| 고객의 Store OS 로그인 토큰 | 제품 인증 공급자 | 고객 역할·매장 범위 인증 | Langfuse 프로젝트 키로 대체하지 않음 |

### 2.3 레포에서 이미 확인한 것

- [로컬 Compose](../../deploy/local/langfuse/compose.yaml):44,96은 Langfuse web/worker의 v3 태그를 사용한다.
- 같은 파일 :81~90에 자체 호스팅 프로젝트와 API 키의 headless 초기화 설정이 이미 있다. 로컬 예제값을 운영에 복사하지 않는다.
- 같은 파일 :76은 사용 통계 전송을 끈다. 이 설정만으로 전체 배포의 외부 통신이 없다고 간주하지 않고 운영 egress도 검증한다.
- [parts.py](../../src/infrastructure/composition/parts.py):2667~2694는 프로젝트 키에서 OTLP Authorization 헤더를 생성한다.
- [backend-deploy.yml](../../.github/workflows/backend-deploy.yml):331~348은 Langfuse Secret key의 누락을 알려진 공백으로 기록하고, 허용목록 밖 바인딩을 거부한다.
- 현재 public key는 workflow의 GitHub variable에서 공급한다. §2.8의 환경별 Secret Manager 보관은 목표 배선이다. 또한 [parts.py](../../src/infrastructure/composition/parts.py):2678~2679는 `OTEL_EXPORTER_OTLP_HEADERS`가 있으면 자동 인증 파생을 건너뛴다. OBS-01에서 이 예외와 키 회전의 정합성을 검증해야 한다.

따라서 앞선 리뷰의 보강 대상은 **자체 호스팅 프로젝트 키의 운영 공급 경로**다. 키 한 줄만 추가하면 안 된다. Terraform Secret 지도·bootstrap·워크플로 허용목록·런북·검증 센서를 같은 변경에서 맞춘다.

### 2.4 목표 배선

~~~mermaid
flowchart LR
    SM[Secret Manager의 환경별 프로젝트 키] --> API[Store OS API]
    SM --> W[Store OS Worker / Jobs]
    API --> R[기존 redaction / tenant policy / OTLP exporter]
    W --> R
    R -->|TLS + 프로젝트 인증| LF[우리 Langfuse OSS 수집 endpoint]
    LF --> DATA[Langfuse 자체 데이터 저장소]
    OPS[운영 담당자] -->|운영 인증| UI[우리 Langfuse UI]
    UI --> DATA
~~~

기본 제안은 환경별 Langfuse 프로젝트 분리다. 고객에게 Langfuse 프로젝트 키나 내부 UI 접근권을 주는 요구는 현재 범위에 없다. 고객별 트레이스는 승인된 tenant 식별·마스킹 정책으로 구분한다. 운영자 권한 모델은 선택한 OSS 버전에서 실제 가능한 기능으로 설계한다.

### 2.5 설정 계약

| 위치 | 필요한 설정 | 검증 |
|---|---|---|
| Langfuse 초기화 | LANGFUSE_INIT_PROJECT_PUBLIC_KEY / SECRET_KEY | 지정한 조직·프로젝트가 존재하고 재기동으로 키가 임의 변경되지 않음 |
| Store OS 클라이언트 | LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY | 해당 자체 호스팅 프로젝트와 실제 인증 왕복 |
| 배포 변수 | LANGFUSE_OTLP_ENDPOINT / LANGFUSE_OTLP_HOSTS | 승인한 자체 호스팅 주소만 목적지가 됨 |
| 실제 런타임 | OTEL_EXPORTER_OTLP_ENDPOINT | 현재 exporter의 요청 경로와 대조. 접미 경로를 중복 추가하지 않음 |
| 전송 인증 | 기존 코드가 LANGFUSE_*에서 생성 | 수동 Base64 헤더와 비밀 키를 두 군데 정본으로 관리하지 않음 |
| 비밀 저장 | 운영 Secret Manager의 고정 버전 참조 | 레포·Terraform state·로그·웹 번들에 secret 값이 없음 |

예시 주소는 https://langfuse.example.invalid 같은 자리표시자만 문서에 사용한다. 실제 도메인·프로젝트 키는 여기 쓰지 않는다.

**이 레포의 endpoint 주의점:** [parts.py](../../src/infrastructure/composition/parts.py):2603~2627는 설정값을 exporter의 명시적 endpoint로 전달한다. 따라서 선택 버전의 최종 trace 요청 경로까지 넣어야 한다. 공식 OTLP trace 경로 예시는 `https://langfuse.example.invalid/api/public/otel/v1/traces`다. 일반 OTEL 환경변수 예제의 기본 경로 `/api/public/otel`을 그대로 복사한 뒤 SDK가 접미 경로를 붙일 것으로 가정하지 않는다. [공식: OTLP 경로와 인증](https://langfuse.com/integrations/native/opentelemetry)

### 2.6 버전과 호환성

2026-09-09 공식 문서는 v4 연동 설정도 설명한다. 현재 레포의 v3 Compose 태그와 같다고 가정하면 안 된다. 이 계획은 v4로 자동 업그레이드하지 않는다.

OBS-02에서 실행 중 버전과 image digest를 확인하고 지원할 버전을 고정한다. 선택 버전 기준으로 OTLP 형식·경로·속성·수집 후 조회 지연을 검증한다. 현재 공식 문서의 v4 ingestion 헤더를 기존 v3 설정에 무조건 복사하지 않는다. 버전 업그레이드가 필요하면 데이터 이전·백업·호환성 결과가 있는 별도 변경으로 처리한다. [공식: 자체 호스팅](https://langfuse.com/self-hosting)

### 2.7 완료 기준

1. 우리 서버·우리 프로젝트에 합성 트레이스 1건이 기록되고 식별자로 조회된다.
2. exporter의 접수 반환값과 실제 수신·조회 증거를 구분한다.
3. 틀린 키·다른 프로젝트 키·폐기된 키는 기대한 범위에서 거부되거나 다른 프로젝트로 잘못 수집되지 않는다.
4. 키 회전 후 새 키는 성공하고 폐기한 키는 거부된다. 키 값은 증거 파일에 남기지 않는다.
5. actor_id·원문 개인정보·raw secret·금지 속성이 저장되지 않으며 opt-out 정책이 유지된다.
6. 수집 장애는 관측 가능한 상태가 된다. 런타임 기동, 후보 승격, 실행 허용의 게이트는 각각의 기존 계약을 따라 판정한다.
7. Langfuse 저장소 복원 후 합성 트레이스와 프로젝트 인증이 유효하며 운영 절차로 재현된다.

### 2.8 실제 키 발급·연결 순서

1. **우리가 운영하는 Langfuse UI**에서 조직·프로젝트를 만들고 Project settings → API Keys에서 프로젝트 키 쌍을 만든다. 자동 초기화를 선택하면 §2.5의 headless 설정을 사용한다.
2. 이 프로젝트의 public/secret key를 환경별 Secret Manager에 저장하고 Store OS API·worker가 참조하도록 연결한다. 실제 키 값은 계획서·웹 클라이언트에 넣지 않는다.
3. 수집 주소를 **우리 Langfuse 서버의 주소**로 설정한다. 프로젝트 키만 바꾸고 endpoint가 Cloud를 가리키게 두면 자체 호스팅 배선이 완성된 것이 아니다.
4. 합성 실행의 트레이스를 우리 프로젝트에서 조회해 인증·프로젝트·목적지 세 가지가 맞는지 확인한다.

즉, 필요한 것은 우리가 설치한 서비스에 접근하는 인증 정보다. 키를 쓰기 위해 Langfuse Cloud 계정을 개설하거나 Cloud 구독을 구매하는 절차는 이 계획에 없다. OSS 서버·DB·스토리지·백업을 운영하는 비용은 BUD-03에서 별도로 측정한다. [공식: 프로젝트 API 인증](https://langfuse.com/docs/api-and-data-platform/features/public-api), [공식: 자체 호스팅 초기화](https://langfuse.com/self-hosting/administration/headless-initialization)

## 3. 리뷰 근거와 작업 연결

### 3.1 증거 등급

- **R:** 같은 대화의 2026-09-09 리뷰에서 현재 생산 코드 함수를 사용해 로컬 재현. 전체 운영 배포 재현은 아님.
- **C:** 코드·테스트·배포 선언의 직접 확인.
- **G:** 의도적으로 등재된 제품·배선 공백. 테스트 통과가 기능 완성을 뜻하지 않음.
- **U:** 저장소에서 운영·계약·실측 증거를 확인하지 못함. 존재하지 않는다고 단정하지 않음.

리뷰 당시 실행한 기존 테스트는 101 passed였다. 세부 묶음은 readiness 24, 구조·설정 공백 31, 인가·privacy 19, 승인 bridge 22, 멤버십 종료 공백 1, tick 배치·선언 4다. 전체 제품 회귀·실 PG·브라우저·실클라우드 검증은 그 숫자에 포함되지 않는다. 이 문서 작성 과정에서 이 101건을 다시 실행한 것으로 기록하지 않는다.

### 3.2 발견 → 작업

| 근거 ID | 관찰·한계 | 등급 | 현재 근거 | 연결 작업 |
|---|---|---|---|---|
| E01 | 본문만 인증하고 이벤트 메타데이터 변경으로 새 행 키 생성 가능 | R/C | [pos_webhooks.py](../../src/infrastructure/api/pos_webhooks.py):313,360,447 | POS-02 |
| E02 | N/A 숫자→0, 손상 행 탈락 후 품질 1.0 | R/C | [pos_sales.py](../../src/infrastructure/drivers/pos_sales.py):35,59; [score_sales](../../src/domain/entities/phase2_foundations.py):388 | POS-01, POS-03 |
| E03 | 저품질 상태와 마진 조회가 분리돼 있고 정상 POS도 USER_INPUT 분류 | R/C | [finance.py](../../src/infrastructure/api/finance.py):476,560 | POS-03 |
| E04 | 수신 창 이후 정상 backfill·정정·대사 경로 부족 | C/U | [인입 use case](../../src/application/use_cases/phase2_foundations.py):285 | POS-04 |
| E05 | 실패 체크포인트 재claim 후 노드 미재개 | R/C | [tick_driver.py](../../src/infrastructure/agents/tick_driver.py):106; [tick.py](../../src/infrastructure/runtime/tick.py):196,251 | RUN-01, RUN-03 |
| E06 | 승인 저장 실패가 승인 행 없는 대기 상태로 전이 | R/C | [tick_driver.py](../../src/infrastructure/agents/tick_driver.py):142,172; [approval_expiry.py](../../src/infrastructure/kernel/approval_expiry.py):59 | RUN-02 |
| E07 | 본사 월 합산 예산과 대화 비용 durable 정산 공백 | C | [budget_ledger.py](../../src/infrastructure/model/budget_ledger.py):474; [spend_ledger.py](../../src/infrastructure/model/spend_ledger.py):85 | BUD-01, BUD-02 |
| E08 | 예산 추정값은 실제 인보이스·계약 원가가 아님 | C/U | [model_pricing.py](../../src/domain/services/model_pricing.py):5 | BUD-03 |
| E09 | 유료 자격 판정과 실제 F05 API 접근 강제 분리 | C | [feature_gate.py](../../src/domain/services/feature_gate.py):137; [finance.py](../../src/infrastructure/api/finance.py):539; [shell](../../web/components/FeatureScreenShell.tsx):71 | BIL-01 |
| E10 | 외부 등록 응답이 최신 구독 상태를 무조건 덮음 | C | [onboarding.py](../../src/infrastructure/api/onboarding.py):812,823,904 | BIL-02 |
| E11 | 빌링키 등록·취소는 존재, 실제 반복 청구·연체 writer 부재 | C/G | [결제 포트](../../src/domain/interfaces/ports/onboarding.py):100; [취소 시험](../../test/integration/test_billing_cancellation_pg.py):202 | BIL-03, BIL-04 |
| E12 | 멤버십 종료 제품 경로 부재. 회수 후 집행 거절 장치는 존재 | G/C | [명부 센서](../../test/integration/test_member_roster_pg.py):255; [인가](../../src/infrastructure/api/authz.py):85 | IAM-01, IAM-02 |
| E13 | tenant-wide HQ 권한의 내부 브랜드 분할은 고객 조직 계약에 달림 | C/U | [인가](../../src/infrastructure/api/authz.py):19,99 | IAM-03 |
| E14 | 워커의 tick을 API 주소로 배포·스모크 호출 | C/G | [배포](../../.github/workflows/backend-deploy.yml):723,744,781; [워커](../../src/infrastructure/api/worker_main.py):138 | DEP-02 |
| E15 | 최초 bootstrap 이미지 공급 순서와 웹 승격 후 원복 공백 | C/U | [prod Terraform](../../infra/terraform/envs/prod/main.tf):335; [웹 배포](../../.github/workflows/web-deploy.yml):191 | DEP-01, DEP-03 |
| E16 | Langfuse 자체 호스팅 키 공급·운영 스택·수신 증거 보강 필요 | C/G/U | [배포](../../.github/workflows/backend-deploy.yml):331; [Compose](../../deploy/local/langfuse/compose.yaml):44,81 | OBS-01~04 |
| E17 | HQ 작성 화면·배포·도달 처리 production caller 부재 | G | [작성 센서](../../test/harness/test_operation_authoring_surface_gap.py):81; [배포 센서](../../test/harness/test_distribution_engine_gaps.py):94 | HQ-01~04 |
| E18 | 배포 수신 목록 밖 매장도 브랜드 선언 상속 | C | [명시 계약](../../test/integration/test_declaration_distribution.py):202 (이 시험은 PLAN_70 Phase 2에서 제거, 같은 계약은 `test_operation_effective_declaration_pg.py` 가 잰다) | HQ-02, IAM-03 |
| E19 | POS 연결·메뉴 매핑·일괄 도입의 내부 운영 의존 | C/U | [조립](../../src/infrastructure/composition/parts.py):437; [마진 입력](../../web/components/MarginEntryForm.tsx):102 | IMP-01~04 |
| E20 | 운영지원 문의 접수 이후 답변·종결 경로 미완결 | C/G | [지원 안내](../../web/lib/support-inquiry.ts):169; [지원 화면](../../web/components/SupportInquiry.tsx):267 | SUP-01~03 |
| E21 | 부분 매장 이탈·반환·전체 파기 흐름 미입증. 개별 파기는 존재 | C/U | [해지](../../src/infrastructure/api/onboarding.py):893; [문서 파기](../../src/infrastructure/api/knowledge.py):385 | GOV-02, GOV-03 |
| E22 | 동의 문안 초안·같은 버전 변경 이력 덮어쓰기·LAB 사람 게이트 | C/U | [동의 버전](../../web/lib/consent-terms.ts):27; [동의 쓰기](../../src/infrastructure/api/control_plane.py):296; [LAB 게이트](../../test/readiness/test_lab01_calc_accuracy_gate.py):21 | GOV-01, REL-01 |
| E23 | 매개변수 JUnit 결과 마지막 값 덮어쓰기. 현재 CI 우회는 미입증 | R/C | [readiness 집계](../../scripts/checks/check_readiness_manifest.py):49,58 | QA-01 |
| E24 | gap 센서와 API 선행 시드 E2E가 전체 HQ 고객 업무를 증명하지 않음 | C/G | [실 flow 시험](../../e2e/live/tests/07-operations-and-tasks.spec.ts):55,71,100 | QA-02, QA-03, HQ-04 |
| E25 | 백업 선언은 있으나 실 복원·용량·SLO·외부 rollout 증거 미확인 | C/U | [data Terraform](../../infra/terraform/modules/data/main.tf):66,191; [운영 잔여](../operations/REMAINING_WORK_20260906.md) | DEP-04, REL-01~03 |

E01~E25는 원 리뷰를 계획 관리용으로 묶은 항목이며 동일한 개수의 독립 보안 취약점을 의미하지 않는다.

### 3.3 기각·축소한 주장

1. 레거시 ApprovalGate/propose_write 미사용을 활성 승인 부재로 해석하지 않는다. 실제 bridge는 [composition/runtime.py](../../src/infrastructure/composition/runtime.py):1214에 있다. (2026-10-07 PLAN_70 Phase 2에서 두 레거시 표면을 삭제했다.)
2. Identity Platform 어댑터 존재만으로 현재 로그인 장애를 주장하지 않는다. 현재 기본 배포의 Supabase 일관성과 전환 리허설을 따로 본다.
3. HQ의 tenant 전체 권한을 cross-tenant IDOR로 부르지 않는다. 이미 확정된 조직 경계를 IAM-03에서 검증한다.
4. 백업 부재로 결론 내리지 않는다. 복원 결과·시간·외부 효과 중복 방지 증거가 부족하다.
5. 잘못된 API tick 대상은 정상 스모크에서 실패·복구로 드러날 수 있다. 무음 배포 성공을 전제로 테스트를 설계하지 않는다.
6. JUnit 집계 결함이 기존 CI gate를 통과시키는 것으로 확대하지 않는다. 보고 정확성과 CI 전체 결과를 각각 검사한다.
7. Toss 선택·샌드박스 제어 서비스 구현을 다시 미착수로 세지 않는다. 운영 값·실 배포·실효과 증거는 별도다.

## 4. 기존 계획과의 소유권

| 기존 정본 | 유지하는 소유권 | PLAN_66의 추가 책임 |
|---|---|---|
| [HARNESS_PROTOCOL](../HARNESS_PROTOCOL.md), [TESTING](../../TESTING.md), SPEC·ports | 계약 위계, TDD, 테스트·마커, 권한 모델 | 해당 규칙으로 상용화 보강을 검증 |
| [PLAN_27](PLAN_27_agent_runtime_orchestration_contract.md), PLAN_28/29 | 런타임·오버레이·관측 계약 | 실패 후 재진입·승인 orphan·실 수신 증거를 기존 계약에 결합 |
| [PLAN_60](PLAN_60_production_transition.md) | 실서비스 범위·제외 기능·기존 활성화 결정 | 새로 확인된 상용 결함의 closure 및 기능별 판매 주장 |
| [PLAN_61](PLAN_61_workflow_engine.md) | 기준·성숙도·워크플로·버전·분배 의미 | 본사 저작·배포·예외·도달 표면과 사용자 인수 시험 |
| [PLAN_62](PLAN_62_production_platform_v2.md) / PLAN_34 | GCP 토폴로지·배포·운영 자동화 | worker URL·승격/원복·최초 부트스트랩·Langfuse OSS 완결 |
| [PLAN_63](PLAN_63_supabase_exit_to_gcp.md) | 인증·저장소 이전 | 선택된 인증 배포의 왕복 증거. 무조건 이전 재실행하지 않음 |
| [PLAN_64](PLAN_64_agent_ready_remediation.md) | 기존 감사 remediation·미배선 목록 | 중복 작업을 연결하고 해결 시 센서·문서 함께 갱신 |
| [PLAN_65](PLAN_65_sandbox_control_service.md) | 샌드박스 제어·내구 원장·실행 엔진 | 새로운 샌드박스 재설계 없이 실 배포·효과·회복 증거 연결 |
| [운영 잔여 20260906](../operations/REMAINING_WORK_20260906.md) §7·8 | 사람 값·외부 선행·기존 배포 잔여 | 일감 중복 방지. 과거의 무음 성공 등 과장 설명은 실제 코드로 재확인 |

PLAN_66은 다른 계획의 완료 기록을 일괄 취소하지 않는다. 관련 작업을 끝낸 PR에서 이 문서, 실제 소유 PLAN, PLAN_00의 해당 행을 함께 갱신한다. 계약 변경이면 ports·계약 테스트·TESTING.md를 동기화한다.

## 5. Phase·의존관계·착수 순서

### 5.1 7개 Phase

| Phase | 목표 | 주 작업 | Exit |
|---|---|---|---|
| P0 기준선·결정 경계 | 리뷰를 재현 가능한 실패와 명시적 조건으로 고정 | QA-01/02, IAM-03 기존 계약 대조, 계약·환경 결정 대장 | 재현·기각·미확인 구분, 작업마다 담당·수용 시험 식별 |
| P1 무결성·복구 | 잘못된 데이터·정체·승인 orphan·권한/구독 오동작 해결 | RUN, POS-01~03, IAM-01/02, BIL-01/02 | 실패 주입·권한 회수·직접 API 우회·재전송 검증 |
| P2 배포·관측·예산 기반 | 배포/원복 가능한 후보와 OSS 관측·월 비용 통제 | DEP, OBS, BUD-01/02 | 로컬 배포 계약 및 자격 있는 환경의 수신·원복 증거 |
| P3 본사 도입·커스터마이징 | 본사 작성·배포·초기 데이터 공급을 제품 흐름으로 완결 | HQ, IMP, POS-04 | SQL·API 선행 시드 없이 HQ→매장 흐름 |
| P4 상업·고객 생명주기 | 반복 청구·지원 종결·동의·이탈 절차 완결 | BIL-03/04, BUD-03, SUP, GOV | 모의 거래·실권한·반환/파기·지원 인수 시험 |
| P5 사전 운영 리허설 | 실제 배포·데이터·역할·실패가 한 흐름으로 동작 | QA-03, REL-01/02 | 전체 출시 증거, 잔여 위험과 책임자 서명 |
| P6 파일럿·확대 판정 | 반복 도입·운영 비용·사용 결과를 측정 | REL-03 | 제한된 유료 파일럿 결과와 정식 확대 판정 |

P2~P4는 모든 작업을 직렬화하지 않는다. 아래 작업 의존성을 만족한 부분만 병렬 진행한다. 단, DB를 쓰는 테스트와 웹 E2E는 공유 환경 충돌을 피하도록 한 운영자가 순차 실행한다.

### 5.2 핵심 종속성

~~~mermaid
flowchart TD
    QA[QA-01/02 기준선] --> RUN[RUN 장애 복구]
    QA --> POS[POS-01/02/03 무결성]
    QA --> IAM[IAM-01/02 권한 회수]
    QA --> BILL[BIL-01/02 자격·상태 전이]
    DEC[미결 저작·상품·보존 결정] --> HQ[HQ 저작·분배]
    DEC --> IMP[IMP 도입·매핑]
    DEC --> GOV[GOV 동의·이탈]
    BILL --> CHARGE[BIL-03/04 반복 청구]
    BILL --> BUD[BUD 월 예산·정산]
    POS --> IMP
    POS --> BACKFILL[POS-04 정정·대사]
    IAM --> HQ
    IAM --> SUP[SUP 운영지원]
    IAM --> GOV
    DEP[DEP 배포·원복] --> OBS[OBS 자체 호스팅 수신]
    RUN --> REH[REL-01/02 사전 운영·복원]
    HQ --> REH
    IMP --> REH
    BACKFILL --> REH
    CHARGE --> REH
    BUD --> REH
    OBS --> REH
    SUP --> REH
    GOV --> REH
    REH --> PILOT[REL-03 파일럿·확대]
~~~

### 5.3 첫 구현 묶음

처음에는 범용 관리 플랫폼을 만들지 않는다. 다음 작은 묶음부터 현재 결함을 닫는다.

1. QA-01의 실제 JUnit 조합 시험과 집계 수정.
2. RUN-01의 실제 체크포인트 실패 후 재개. 이어 RUN-02의 승인 저장 실패 회복.
3. POS-01의 오류 보존·행 수/합계 대사. POS-02의 새 인증 계약을 버전으로 설계하고 기존 연결 이전 조건을 정한다.
4. IAM-01의 멤버십 종료와 BIL-01의 실제 기능 API 자격 집행을 별도 소유자로 진행한다.
5. SRE는 DEP-01/02·OBS-01의 로컬 선언/워크플로 정합성을 병렬 정리한다. 실제 GCP 작업 보류는 유지한다.

위 순서는 착수 시 실패 재현 결과에 따라 변경할 수 있지만, 보안·무결성 검증을 미완성 제품 화면 뒤로 미루지 않는다.

### 5.4 작업 실행 대장

각 작업의 상세 계약은 §6에 한 번만 정의한다. 아래는 실행 순서의 정본이며 계획 작성 당시 초기 상태는 **45개 모두 미착수**다. 이후 로컬 작업 상태는 §14.5와 실행 증거에서 구분한다. 선행 ID는 완료 의존성이다. 외부 값이 필요한 작업도 로컬 설계·mock 검증은 먼저 할 수 있다.

| Phase | 작업 ID | 주 책임 | 선행 작업 | 결정·외부 조건 |
|---|---|---|---|---|
| P0 | QA-01 | QA·BE | 없음 | 없음 |
| P0 | QA-02 | QA | 없음 | 없음 |
| P0 | IAM-03 | BE·PM | QA-02 | D66-01의 이미 확정된 범위 검증. 새로운 승인 대기 아님 |
| P1 | RUN-01 | BE | QA-02 | 현재 설치 framework 계약 |
| P1 | RUN-02 | BE | RUN-01 | 실제 PG 검증 환경 |
| P1 | RUN-03 | BE·SRE | RUN-01, RUN-02 | D66-10의 처리 창 |
| P1 | POS-01 | BE | QA-02 | 기술적 입력 무결성. 업체별 원천 의미는 POS-03·D66-02 |
| P1 | POS-02 | BE | QA-02 | D66-02 서명/전환 계약 |
| P1 | POS-03 | BE | POS-01, POS-02 | 과거 데이터 교정은 원천 증거 필요 |
| P1 | IAM-01 | BE·FE | QA-02 | 기존 역할 범위, 마지막 관리자 안전 규칙 |
| P1 | IAM-02 | BE·QA | IAM-01, IAM-03 | 기존 조직 결정 유지 |
| P1 | BIL-01 | BE·FE | QA-02 | D66-03 사용권·유예·보존 읽기 |
| P1 | BIL-02 | BE | QA-02 | 등록/재가입 정책 |
| P2 | BUD-01 | BE | BIL-01 | D66-04 예산 포함 범위 |
| P2 | BUD-02 | BE | BUD-01 | 미확정 provider 결과 정책 |
| P2 | DEP-01 | SRE | QA-02 | D66-06/11, 실제 GCP 작업 보류 |
| P2 | DEP-02 | SRE·BE | DEP-01 | runtime bundle·manifest |
| P2 | DEP-03 | SRE | QA-02 | 실제 검증은 staging 준비 후 |
| P2 | OBS-01 | SRE·BE | QA-02 | 자체 호스팅 프로젝트 키 계약 |
| P2 | OBS-02 | SRE | DEP-01, OBS-01 | D66-05/06, 실제 구축 보류 |
| P2 | OBS-03 | SRE·QA | OBS-02, DEP-02 | 우리 Langfuse의 실제 수신 |
| P2 | OBS-04 | SRE·PRIV | OBS-03 | D66-05/07/11 |
| P2 | DEP-04 | SRE | DEP-02, OBS-01 | 기존 외부 서비스·인증 전환·Secret·사인오프 조건 |
| P3 | HQ-01 | FE·BE | IAM-02, IAM-03 | D66-12의 저작 정보구조 |
| P3 | HQ-02 | BE·FE | HQ-01 | 기존 상속 의미 유지. 부분 적용 확장은 별도 변경 결정 |
| P3 | HQ-03 | BE·FE | HQ-01, HQ-02 | D66-12의 기준/진행 중 버전 정책 |
| P3 | HQ-04 | QA·FE | HQ-03, RUN-03 | 본사·별도 매장 직원 시험 계정 |
| P3 | IMP-01 | BE·CS | POS-03, IAM-02 | D66-02 지원 연결 |
| P3 | IMP-02 | BE·FE | POS-03, IAM-03 | D66-02/07 |
| P3 | IMP-03 | BE·CS | IMP-02, BUD-01 | 실행 한도·보존 정책 |
| P3 | POS-04 | BE | POS-03, IAM-01 | D66-02/07. 실제 자료 처리는 GOV 완료 후 |
| P3 | IMP-04 | PM·CS | IMP-01, POS-04, DEP-04 | 실제 지원 범위·제외 기능 확정 |
| P4 | BIL-03 | BE·FIN | BIL-02 | D66-03 및 결제 테스트 계정 |
| P4 | BIL-04 | BE·FIN | BIL-01, BIL-03, IAM-03 | 단가·효력일·청구/취소 경합 정책 |
| P4 | BUD-03 | FIN·BE | BUD-02, BIL-04 | 원가 측정 구조 완성. 실제 고객 실적은 P6 |
| P4 | SUP-01 | FE·BE | IAM-01, IAM-02 | D66-08 실제 수신 담당 |
| P4 | SUP-02 | FE·BE·CS | SUP-01 | D66-08 지원 방식 |
| P4 | SUP-03 | CS·SRE | SUP-02, RUN-03, DEP-02 | 지원 접근권·운영 인계 |
| P4 | GOV-01 | PRIV·BE·FE | QA-02 | D66-07 승인 문안·목적 |
| P4 | GOV-02 | PRIV·BE·CS | IAM-02, IAM-03, RUN-03, POS-03, BIL-04 | D66-07 반환 권리·범위·이탈 효력시각 |
| P4 | GOV-03 | PRIV·BE·SRE | GOV-01, GOV-02 | 보존/파기·실제 실행 권한 |
| P5 | QA-03 | QA | QA-01, HQ-04, RUN-03, BIL-04, GOV-03, DEP-03, OBS-03 | 후보·환경별 사전 증거 목록 |
| P5 | REL-01 | QA·SRE | QA-03, DEP-04, OBS-04, BUD-03, IMP-03, IMP-04, SUP-03, REL-02 | AT-01~15 및 파일럿 전 게이트. REL-02의 AT-15 복원 증거를 합쳐 종료. 고객 파일럿 결과는 요구하지 않음 |
| P5 | REL-02 | SRE·QA | DEP-04, GOV-03, BIL-03, RUN-03, OBS-04 | 격리 복원 환경·승인한 시험 효과 |
| P6 | REL-03 | PM·CS·FIN·SRE | REL-01, REL-02 | 실제 파일럿·AT-16·G66-SCALE |

REL-01의 준비와 REL-02 복원 시험은 병렬로 진행할 수 있지만, REL-01 종료 판정에는 REL-02의 AT-15 증거가 필요하다. 두 작업을 통과한 뒤 파일럿을 시작하고 REL-03에서 운영 실적을 수집한다. BUD-03은 P4에서 측정 구조와 검증 데이터 대사를 완성하며, 실제 고객의 공급자 청구·지원 노동·공헌이익 확인은 REL-03의 후행 증거다.

## 6. 상세 작업 명세

모든 작업은 다음 공통 완료 조건을 갖는다: 근거 확인 → RED 재현 → 최소 수정 → 해당 영향 범위 회귀 → 문서/게이트 동기화 → 독립 검토. 아래 새 테스트 파일명은 **신규 제안**이며 아직 존재하거나 실행됐다고 주장하지 않는다. 기존 파일 확장이 더 작으면 신규 파일 대신 기존 시험에 추가한다.

### 6.1 QA — 증거와 회귀 체계

**근거:** E23·E24. **책임:** QA, 집계 코드 변경은 BE. **선행:** 없음.

| ID | 구현·산출물 | 수용 조건 |
|---|---|---|
| QA-01 | JUnit nodeid 정규화와 집계를 분리. 매개변수 결과를 순서 독립적으로 합산하고 비통과 증거 보존 | pass/failure/error/skipped의 모든 2항 조합과 역순 결과 동일. 하나라도 비통과이면 passing 아님. 실제 pytest JUnit도 같은 결과 |
| QA-02 | 9관점 발견을 코드 결함·제품 공백·운영 미입증으로 등재. gap 센서와 release claim의 의미 연결 | 부재 센서 통과만으로 출시 허용되지 않음. 공백을 해소하면 목록·센서·상용 범위 문서가 함께 변경됨 |
| QA-03 | HQ 인수 시험과 배포/장애/과금 시험을 출시 증거 목록에 연결 | 필요한 결과 누락·skip·다른 커밋/다른 환경 증거는 해당 출시 판정에서 미충족. 기존 CI 성공 조건을 약화하지 않음 |

**변경 지점:** [readiness checker](../../scripts/checks/check_readiness_manifest.py), [manifest](../../test/readiness/readiness_manifest.json), [readiness 시험](../../test/readiness/test_readiness_fresh_results.py), [웹 E2E](../../e2e/live/tests/07-operations-and-tasks.spec.ts).

**시험:** 기존 fresh-results 시험 확장; 신규 제안 test/readiness/test_readiness_param_aggregation.py. 문서에 적힌 명령과 실제 CI coverage를 대조한다. manifest의 사람 사인오프·기존 release_claim_allowed를 임의로 바꾸지 않는다.

**롤백·관측:** 집계 수정은 데이터 이전이 없다. 새 checker가 미충족을 발견하면 원인별 결과를 보존하고 과거의 마지막 값 우선 방식으로 되돌려 통과시키지 않는다.

### 6.2 RUN — 실행 재개·승인 저장·정체 처리

**근거:** E05·E06. **책임:** BE, QA 독립 검증. **선행:** QA-02.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| RUN-01 | fresh / completed / approval interrupt / 재개 가능한 일반 pending / 종결해야 할 오류를 명시적으로 분기. 현재 설치본의 durable resume 사용 | 첫 노드 실패 후 다음 실행이 같은 checkpoint에서 완료. completed 재호출의 노드·외부 효과 증가 0. 승인 없는 interrupt는 전진 0 |
| RUN-02 | 승인 요청의 durable 존재가 확인되기 전 waiting_approval로 주차하지 않음. staging 실패는 기존 큐에서 재처리되거나 내구 재시도 상태로 표현 | INSERT 전 실패·커밋 후 응답 유실·프로세스 종료 각각에서 요청 정확히 1건 또는 명시적 실패. 승인 행 없는 대기 run은 발견·회복 가능 |
| RUN-03 | 정체 탐지·재시도 상한·운영 회복 절차. 오래된 run이 반복 claim되어 다른 매장을 막는지 측정 후 필요한 최소 조정 | 한 매장의 반복 실패 중 다른 매장 작업이 정의한 처리 창 안에 완료. 무한 재시도 0. 운영 회복 조작은 현재 권한·감사·효과 중복 방지를 만족 **추가 수용 조건(2026-10-04 조사 반영):** 한 매장에서 같은 이상이 반복해서 감지되는 경우에도 다른 매장 작업은 정의한 처리 창 안에 완료되어야 한다. 따라서 반복 실패와 반복 감지 이상을 각각 시험해야 하며, 처리 창은 외부 제품의 값을 복사하지 않고 D66-10과 실측으로 정한다. 근거: Gumloop 조사 수용 조건 1. |

**변경 지점:** [tick_driver](../../src/infrastructure/agents/tick_driver.py), [tick](../../src/infrastructure/runtime/tick.py), [run_queue](../../src/infrastructure/kernel/run_queue.py), [approval_expiry](../../src/infrastructure/kernel/approval_expiry.py), [현재 staging 조립](../../src/infrastructure/composition/runtime.py).

**설계 제한:** 모든 next checkpoint를 무조건 재실행하지 않는다. 프레임워크의 interrupt/resume·체크포인터 계약을 존중하고, fresh seed 재주입으로 이미 수행한 효과를 반복하지 않는다. 승인 생성과 상태 전이를 원자적으로 묶을 수 있는 기존 트랜잭션 경계를 먼저 확인한다. 묶을 수 없으면 작은 durable 상태·재조정으로 불확실성을 표현한다.

**시험:** 기존 test/unit/agents/test_tick_driver.py와 test_interrupt_becomes_an_approval_row.py 확장. 신규 제안 test/integration/test_agent_recovery_pg.py, test/integration/test_approval_staging_recovery_pg.py. 한 번 실패하는 실제 그래프 + PostgreSQL saver + 실제 run queue 조합을 필수로 한다.

**관측:** run 진행 시각, retry 횟수, staging 실패, 승인 행 없는 대기 수, 재개 성공·최종 실패. pending을 실제 노드 진행과 같은 성공 지표로 집계하지 않는다.

**롤백:** 이미 바뀐 checkpoint·실행 버전의 호환성을 먼저 검사한다. 상태 의미가 바뀌었다면 구 버전으로 무조건 되돌리지 않고 drain·pin 또는 forward fix한다.

### 6.3 POS — 입력 무결성·서명·정정

**근거:** E01~E04. **책임:** BE·연동 담당, QA. **선행:** QA-02. POS-04는 POS-01~03·GOV 보존 정책에 의존.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| POS-01 | 숫자 파싱 결과에 정상값/누락/오류를 보존. 비객체 행·NaN/Infinity·bool·범위 초과·금액 정밀도 처리 명시. 행 수와 선언 합계 대사 | N/A가 정상 0이 되지 않음. 손상 행이 성공 배치에서 사라지지 않음. 0 매출과 표현 가능한 음수의 기술적 값 보존을 검증. 업체별 취소/반품 의미와 집계 허용은 POS-03에서 검증 |
| POS-02 | 이벤트 ID·발생 시각·연결 범위를 인증하는 버전된 봉투 계약. 안정적인 원천 행 키 정책 | 동일 봉투 재전송은 중복 효과 0. 이벤트 ID·시각·연결 변경은 거부. source_row_id 부재의 허용 여부가 품질 임계값의 우연한 결과가 아님 |
| POS-03 | 격리/검토 필요 상태와 실제 집계 eligibility 연결. provider/source vocabulary 단일화. 지원 업체·버전별 취소/반품·음수 의미를 D66-02와 연결 | 보정 전 오류행이 마진·본사 합계에 포함되지 않음. 정상 tossplace/codef/pos_partner가 정확한 원천으로 표시. 수신 총량·격리량·반영량의 합 일치. 업체별 원천 대조로 취소/반품의 합계·중복 취소·음수 처리 검증 **추가 수용 조건(2026-10-04 조사 반영):** 공급가액과 세액은 원천이 제공한 값만 사용해야 하며, 고정 비율로 역산하지 않는다. POS 원천은 판매·취소·환불만 소유하고, 정산 예정과 실제 입금은 별도 원천([PLAN_69](PLAN_69_smb_work_packages.md) P69-W01)으로 받아야 한다. 또한 `pos_sales.py`의 DRAFT 토스플레이스 경로는 현행 공식 주문·결제 API와 대조한 결과에 따라 교체하거나 폐기해야 하며, 공식 문서 대조만으로 제품 검증을 완료한 것으로 기록하지 않는다. 마지막으로 CODEF 카드 승인 총액도 정산이나 입금으로 표시하지 않는다. 근거: 국내화 조사 '한국형 데이터와 대화 계약'의 거래 금액 행과 '기존 코드와 계획에 연결할 변경 후보'의 pos_sales.py 행, 같은 파일의 CODEF 드라이버 코드 확인. |
| POS-04 | 권한 있는 backfill·정정·대사. 원본/정정 관계·이벤트 감사·진행 상태 제공 | 10분 이상 장애 후 원천 총액·행 수 일치. 정정은 새 이력으로 연결되고 중복 합산 0. 이미 처리된 정상행 재전송과 검토 중 오류행 재처리를 구분 **추가 수용 조건(2026-10-04 조사 반영):** API 원천과 사업주 제공 파일이 같은 거래를 가리키면 원천 식별자 대조로 중복 반영을 막아야 하며, 불명확한 매칭은 검토 대상으로 보존해야 한다. 반면 금액이나 시각이 근사하게 일치한다는 이유만으로 자동 병합하지 않는다. 근거: 국내화 조사 인수 시나리오 '같은 거래가 API와 엑셀로 유입'. |

**변경 지점:** [POS mapper](../../src/infrastructure/drivers/pos_sales.py), [웹훅 API](../../src/infrastructure/api/pos_webhooks.py), [도메인 품질](../../src/domain/entities/phase2_foundations.py), [인입 use case](../../src/application/use_cases/phase2_foundations.py), [마진 조회](../../src/infrastructure/api/finance.py).

**계약 결정:** 숫자 정밀도·타임존·취소/반품·원천 ID는 지원 업체·버전별로 문서화한다. 현재 mapper를 모든 POS의 사실로 사용하지 않는다. 합계 불일치 tolerance는 통화·원천 반올림 규칙에서 정하며 임의로 1원·1% 같은 값을 넣지 않는다.

**이전 방식:** 구 서명 계약에 무기한 fallback하지 않는다. 연결별 contract_version과 전환 완료 상태를 갖추고, v2를 요구하는 연결에서 v1을 받아들이지 않는다. 유효한 원천 ID가 없는 구 입력은 제한된 기간의 권한 있는 수동 대사/격리 경로로 처리한다.

**시험:** 기존 test/integration/test_pos_webhook_api_pg.py 확장. 신규 제안 test/security/test_pos_signed_envelope.py, test/integration/test_pos_reconciliation_pg.py, test/integration/test_pos_margin_eligibility_pg.py. 본문을 한 번만 서명한 뒤 메타데이터를 바꾸는 음성 시험과 정상 재전송 양성 시험을 함께 둔다.

**데이터·롤백:** 과거 0을 실제 0인지 파싱 실패인지 자동 추정하지 않는다. 원본·원천 대사로 확인된 행만 교정하고 나머지는 검토 대상으로 남긴다. raw payload 보관은 GOV 목적·retention·암호화 계약에 따른다.

### 6.4 IAM — 회수·이동·조직 경계

**근거:** E12·E13. **책임:** BE·FE, 조직 의미는 기존 확정 결정을 따른다. **선행:** QA-02. IAM-03은 현재 계약의 검증이며 기존 HQ 구현을 재결정 대기로 만들지 않는다.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| IAM-01 | 기존 멤버십의 종료·역할 변경 API와 명부 UI. 자기 권한 초과·다른 매장·마지막 관리자 제거 규칙 | 권한 있는 관리자가 특정 소속만 종료. 무권한·타 tenant 요청은 효과 0. 이미 종료한 요청은 안전하게 수렴. 누가/누구의/어느 범위를/왜 변경했는지 기록 |
| IAM-02 | 기존 JWT·캐시·승인 대기·outbox에서 현재 소속 재검증을 관통. user-scope 로그인/토큰 갱신 시 `subject`로 DB의 단일·명확한 active 멤버십을 provider claim에 동기화하고 `requiresTokenRefresh`를 반환한다. 역할 변경 writer는 같은 grant를 가리키는 `users` claim projection만 갱신하며 tenant↔store 자동 변환은 하지 않는다 | A→B 이동·퇴사 이후 A의 읽기/쓰기·기승인 대기 효과 차단. B 접근과 합법적 이력 조회 유지. 기존 역할 토큰은 DB 재검증에서 즉시 거절되고, 새 로그인은 새 역할을 받는다. projection이 여러 active grant와 맞지 않으면 provider write 0·명시적 ambiguity 409. 재초대가 종료/역할 변경 상태를 의도 없이 되살리지 않음 |
| IAM-03 | Owner=tenant 전 매장, 매장 지정=매니저/직원, Group·가게 양도 보류라는 확정 계약을 허용 매장 표·시험에 반영. 마지막 관리자 보호와 초대 범위 확인 | 기존 역할별 허용 매장 집합과 API/RLS 일치. 새 Group/브랜드 분할·관리주체 양도 기능을 필수 범위로 추가하지 않음. 새 요구는 별도 변경 제안으로만 등재 |

**변경 지점:** [authz](../../src/infrastructure/api/authz.py), [invitations](../../src/infrastructure/api/invitations.py), [workspace provisioning](../../src/infrastructure/api/onboarding.py), [member role writer](../../src/infrastructure/api/control_plane.py), [MemberRoster](../../web/components/MemberRoster.tsx), [dispatch authorizer](../../src/infrastructure/outbox/aggregate_dispatch.py).

**시험:** 기존 test/integration/test_member_roster_pg.py, test/security/test_dispatch_revoked_membership.py, test/unit/api/test_authz_membership_scope.py 확장. `test/integration/test_workspace_claim_sync_pg.py`, `test/integration/test_member_role_change_pg.py`, 신규 제안 e2e/live/tests/member-lifecycle.spec.ts와 member-role-change.spec.ts를 사용한다. 회수/역할 변경 writer, user-scope provider claim 동기화, 회수를 읽는 enforcement를 함께 테스트한다. 실제 Identity Platform·Supabase 왕복은 합성 directory 대역과 분리해 staging에서 검증한다.

**롤백:** 회수된 소속을 배포 롤백으로 자동 재활성화하지 않는다. 잘못된 회수의 복원은 새 인가·감사 사건으로 처리한다. 계정 삭제와 특정 매장 소속 종료를 혼동하지 않는다.

**provider claim 생명주기:** 기존 role writer가 대상의 provider `subject`를 역산하지 않는다. `users.role/store_id`는 다음 user-scope 진입에서 provider에 기록할 projection이며, 현재 active grant와 일치하지 않는 다중 소속은 자동 선택하지 않는다. directory 실패는 DB projection·owner backfill과 함께 되돌리고, 이전 토큰은 DB 역할 검사를 계속 통과하지 못한다. 로그인 콜백은 이미 provisional 응답의 `requiresTokenRefresh`를 처리하므로, user-scope sync 성공 뒤 provider 세션을 갱신하는 경로를 유지한다. 이 로컬 계약을 실제 공급자·갱신 token으로 검증하기 전에는 IAM-02나 G66-LIFECYCLE을 완료 처리하지 않는다.

### 6.5 BIL — 자격 집행·구독 전이·실제 수금

**근거:** E09~E11. **책임:** BE·FE·FIN, 상품 정책은 PM. **선행:** QA-02. BIL-03은 BIL-02와 상품/수금 결정, BIL-04는 BIL-03에 의존.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| BIL-01 | 유료 기능 목록과 서버 enforcement 연결. 역할/tenant/store 권한과 별개로 결제 자격·유예·보존 조회 정책 평가 | 동일 계정의 ACTIVE→CANCELLED/DECLINED 전후 실제 F05 URL/API 읽기·쓰기·실행 결과가 정책과 일치. BFF 우회도 같은 판정. 결제 복구·해지·허용한 기록 반출은 접근 가능 |
| BIL-02 | 등록·재등록·교체·취소의 revision/operation 전이. 외부 호출 전 작업 식별·현재 버전 기록, 응답 후 조건부 확정 | 등록 시작→취소 완료→늦은 성공에서도 취소 유지. ACTIVE의 등록 실패가 기존 계약을 훼손하지 않음. 명시적 재가입은 성공. 중복 callback/응답 유실은 한 결과로 수렴 |
| BIL-03 | 기존 PaymentGatewayPort를 확장해 최초·반복 charge와 결과 조회/대사를 구현. 청구 의도·기준 revision·주기·provider 참조를 durable 기록 | 같은 tenant·주기·청구 버전을 두 worker가 처리해도 중복 수금 0. 성공 응답 유실→조회/대사로 회복. 전송 직전 취소·전송 후 취소·늦은 청구 성공도 정책에 따라 대사 |
| BIL-04 | 계약 단가·매장 수 산정 기준·유효기간·해지/폐점 효력일·부가세/청구서·유예·환불/크레딧의 합의된 정책 | 3개점→5개점→1개 폐점→해지의 기간별 수량·금액 일치. 청구 진행 중 해지/폐점에서도 확정한 revision·효력일에 따른 청구/환불/크레딧이 중복 없이 반영. 과거 청구를 현재 수량으로 덮지 않음 |

**변경 지점:** [결제 포트](../../src/domain/interfaces/ports/onboarding.py), [onboarding API](../../src/infrastructure/api/onboarding.py), [Toss transport](../../src/infrastructure/drivers/toss_billing.py), [feature gate](../../src/domain/services/feature_gate.py), [실제 유료 API](../../src/infrastructure/api/finance.py), [BillingPanel](../../web/components/BillingPanel.tsx), [공통 상세 shell](../../web/components/FeatureScreenShell.tsx).

**설계 결정:** 카드 등록, 실제 수금, 서비스 사용권은 서로 다른 사실이다. 기존 BillingState에 어떻게 표현할지 계약을 먼저 정하고, 카드 등록 성공을 수금 성공으로 기록하지 않는다. 과금 자격이 없는 상태에도 어떤 기록을 읽게 할지 BIL-01 정책표로 정한다. 모든 읽기를 일괄 403 처리해 데이터 반환과 결제 복구를 막지 않는다.

**외부 경계:** 실제 결제 기능은 Toss의 현재 계약·API·멱등/결과조회 지원을 구현 착수 시 공식 문서와 테스트 계정으로 확인한다. 금액·과세·환불 규칙을 개발자가 추측하지 않는다. 애매한 타임아웃은 실패로 확정하고 다시 charge하지 않고 미확정 상태에서 대사한다.

**시험:** 기존 test/integration/test_billing_cancellation_pg.py, test/integration/test_billing_methods_pg.py, test/unit/drivers/test_payment_gateway.py 확장. 신규 제안 test/integration/test_paid_feature_enforcement_pg.py, test/integration/test_subscription_races_pg.py, test/integration/test_recurring_billing_pg.py, e2e/live/tests/billing-lifecycle.spec.ts.

**관측:** 청구 의도·성공·실패·미확정·대사 미완료 수, 연체 전이, 자격 거절 원인. PG token·billing key·raw 응답을 일반 로그에 싣지 않는다.

**롤백:** charge 활성화를 별도 게이트로 둔다. 기능을 끌 때 신규 청구 생성은 멈추되 이미 전송된 청구의 조회·대사는 계속한다. 배포를 되돌려 이미 성공한 수금을 취소된 것처럼 표시하지 않는다.

### 6.6 BUD — 월 합산 예산·정산·계약 원가

**근거:** E07·E08. **책임:** BE·FIN. **선행:** BIL-01의 자격 정책, QA-02. 가격 확정과 무관하게 기술적 한도 시험은 합성 값으로 가능.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| BUD-01 | tenant·KST 월 단위 예약/정산 경계. 여러 매장 run·대화·포함하기로 한 인입 비용에 같은 admission 적용 | 동시 요청의 예약 합이 한도를 초과하지 않음. 월 경계·서로 다른 tenant·재시도·취소에서도 격리. 한도 초과 시 provider 호출 전에 일관된 중단 이유 반환 |
| BUD-02 | runless 응답 비용의 사전 durable 기록과 정산 재시도/대사. 응답 후 DB 실패를 잃지 않음 | 예약 후 사망·provider 성공 후 저장 실패·정산 재실행에서 식별자와 보수적 잔액이 유지. 정산 합계는 정확히 한 번 반영. 미확정 건이 목록/알림에 나타남 |
| BUD-03 | 예산 추정 원장과 실제 비용·수금·도입/지원 노동 원가를 구분해 계약별 원가표 구성 | P4에서는 검증 데이터로 공급자 청구 차이·미배부액·출처 추적을 확인. 실제 본부의 매장 수·지원 시간·수금·공헌이익 증거는 REL-03에서 수집 **추가 수용 조건(2026-10-04 조사 반영):** 계약별 원가표는 계약 원가와 고객 업무별 비용([PLAN_68A](PLAN_68A_agent_manager_contracts.md) K17)을 같은 원장 안에서 서로 다른 항목으로 구분해야 하며, 같은 공급자 호출을 두 항목에 중복 계산하지 않는다. 또한 비용 항목에 외부 데이터 조회, 메시지 발송, 문서 처리(파싱·OCR), 연동 운영을 추가해야 한다. 가격과 절감률은 실측 전에 확정하지 않는다. 근거: Gumloop 조사 수용 조건 4, 국내화 조사 '기존 코드와 계획에 연결할 변경 후보'의 PLAN66 행과 측정 지표 문단. |

**변경 지점:** [budget ledger](../../src/infrastructure/model/budget_ledger.py), [spend ledger](../../src/infrastructure/model/spend_ledger.py), [정책 공급자](../../src/infrastructure/policy/postgres_policy_provider.py), [모델 가격 추정](../../src/domain/services/model_pricing.py), [대시보드 합산](../../src/infrastructure/api/dashboard.py), [대화 조립](../../src/infrastructure/composition/runtime.py).

**예산 계약:** 예약액은 사용 가능한 최대 토큰·도구/모델 재시도 범위와 연결한다. 예상 비용과 실제 공급자 청구는 같다고 가정하지 않는다. 알 수 없는 provider 결과를 예약 해제로 처리해 추가 호출을 무한 허용하지 않는다. 운영 예산의 보수적 초과분과 실제 청구 대사는 별도 상태로 남긴다.

**월 경계:** 요청의 예약 월, 완료 월, 환입 정책을 명시한다. 월말 시작·월초 완료 요청을 어느 월에 정산할지 바꿀 때 중복/누락을 막는다. 시간대 계산은 기존 korea_time 경계를 재사용한다.

**시험:** 신규 제안 test/integration/test_tenant_monthly_budget_pg.py, test/integration/test_runless_spend_recovery_pg.py. 서로 다른 매장 2개 run과 대화 요청을 동시에 실행하고 cap-1, cap, cap+1 경계를 본다. 실제 모델 호출은 mock transport와 별도 허용된 live 시험으로 나눈다.

**롤백:** enforcement 비활성화가 곧 무제한 호출이 되지 않도록 보수적 실행 상한과 호출 중지 경로를 유지한다. 예산 원장의 미정산 예약을 삭제해 잔액을 복구하지 않는다.

### 6.7 DEP — 최초 환경·일관 배포·원복

**근거:** E14·E15·E25 및 기존 운영 잔여 §7·8. **책임:** SRE, BE의 runtime 계약 지원. **선행:** 로컬 설계는 P0 이후 가능. 실제 GCP는 기존 보류 해제·계정/프로젝트 결정 후.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| DEP-01 | bootstrap과 Terraform 자원 소유권·최초 이미지·런타임 manifest 공급 순서 정의 | 빈 격리 환경에서 기반 생성→이미지 공급→서비스 생성→변수 산출이 한 절차로 성립. 이미 있는 자원은 import/소유권 이전이 명시. 재실행은 중복 자원 생성 없이 수렴 |
| DEP-02 | API·worker·필수 Job을 같은 실행 bundle/digest·SERVICE_VERSION·manifest로 후보 배포. Scheduler와 tick smoke는 worker URL | workflow가 만든 URL의 서비스와 실제 라우트가 일치. API에 tick 없음, worker에 존재. API만 신버전·worker 구버전 조합을 승격하지 않음. 복구 snapshot에 관련 서비스·Scheduler 포함 |
| DEP-03 | 웹 후보→승격→활성 확인의 실패/취소 finalizer. 기존 트래픽 상태 복원 | fake gcloud/curl에서 후보 성공→활성 실패와 취소 각각에 이전 트래픽 복원. 실제 staging에서 같은 결과와 복원 소요 기록 |
| DEP-04 | 외부 필수 서비스·인증 전환·Secret 회전·권한·배포 변수의 실제 가용성 증거 수집 | 선택한 인증 왕복, DB/RLS·MCP·sandbox·outbox receiver·관측의 대상별 확인. 단순 URL 생성이나 env 존재를 가용성으로 세지 않음. 이전 키의 폐기 여부는 실제 담당자 증거로 판정 |

**변경 지점:** [.github/workflows/backend-deploy.yml](../../.github/workflows/backend-deploy.yml), [web-deploy.yml](../../.github/workflows/web-deploy.yml), [runtime Terraform](../../infra/terraform/modules/runtime/main.tf), [prod Terraform](../../infra/terraform/envs/prod/main.tf), [bootstrap](../../deploy/gcp/bootstrap-production.sh), [복구 스크립트](../../deploy/gcp/restore-production-snapshot.sh), [변수 이미터](../../scripts/ops/emit_github_variables.py).

**중요한 경계:** runtime image/env의 ignore_changes는 기존 소유권 방어다. 두 도구의 값이 다르다는 이유로 제거하지 않는다. 먼저 실제 manifest 생산자와 각 자원 소유자를 확정한다. 런타임 digest 계약상 다른 이미지로 worker를 임의 경량화하지 않는다.

**outbox 수신 서비스:** worker URL이 존재한다는 것만으로 /internal/outbox/dispatch 수신자가 구현됐다고 추정하지 않는다. 기존 운영 잔여의 배달 수신 서비스 항목을 담당 계획에 연결하고, 실제 수신 handler·서명 검증·effect receipt를 검증한다. 제외된 카카오를 되살리는 작업으로 해석하지 않는다.

**인증:** PLAN_63의 Identity Platform 전환 방향은 유지한다. 전환 전 현재 Supabase 조합이 일관된다는 사실과 목표 전환의 완료 여부를 구분한다. 전환 실행 시 필요한 IAM·회원 소속 쓰기·허용 도메인·메일 공급·웹/백엔드 동시 전환을 검증한다. 전환 시점과 실 환경은 담당자가 확정하며 키나 공급자를 임의로 혼합하지 않는다.

**시험:** 기존 test/unit/deploy/test_tick_moved_to_worker.py, test_runtime_definition_parity.py, test_runtime_config_ownership.py, test_identity_platform_layout.py 확장. 신규 제안 test/unit/deploy/test_release_target_reachability.py, test/unit/deploy/test_web_rollback_paths.py. 소스 문자열 존재 검사 외에 workflow 단계의 URL 생산자→소비자와 fake 명령 실행 이력을 본다.

**롤백:** DB migration은 별도 호환성 계약이다. 트래픽 원복 성공이 DB 복원 성공을 뜻하지 않는다. irreversible 단계 후에는 명시된 forward fix/복원 절차로 전환하고 스크립트가 자동 역마이그레이션하지 않게 한다.

### 6.8 OBS — Langfuse OSS 프로젝트 인증·스택·수신·운영

**근거:** E16, §2 공식 문서·현재 코드. **책임:** SRE·BE, 데이터 목적은 PRIV. **선행:** OBS-01 로컬 가능, OBS-02 실제 구축은 DEP-01과 인프라 결정 후.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| OBS-01 | 자체 호스팅 project key 공급 계약을 Terraform·bootstrap·Secret allowlist·런북에 일관 반영 | 키 생성·보관·주입의 정본 하나. Secret 추가만으로 개수/allowlist 검사가 실패하지 않음. 틀린 키/미설정/정상 키의 결과 구분 |
| OBS-02 | OSS 버전·image digest·web/worker·DB·분석 저장소·queue·object storage·네트워크·초기 프로젝트를 배포 선언으로 구성 | 선택 버전의 공식 요구사항을 만족. 로컬 예제 비밀·가변 latest/major 태그를 운영에 그대로 사용하지 않음. 재기동 후 데이터/프로젝트 보존 |
| OBS-03 | 합성 trace를 보내 실제 프로젝트 조회까지 확인하는 후보 검증과 실패 관측 | 접수·수신·조회 상태 분리. 정상 trace 1건의 이름/필수 span/tenant-safe 식별자 일치. 잘못된 키·인덱스 지연·저장 장애가 성공으로 보고되지 않음 |
| OBS-04 | 키 회전·retention·권한·자체 스택 백업·업그레이드·장애 런북 | 새 키 성공/폐기 키 거부, 복원 후 과거 합성 trace 조회, 선택 버전 업그레이드 후 계약 회귀. telemetry off 및 승인된 egress 정책 유지 |

**현재 출발점:** [deploy/local/langfuse/compose.yaml](../../deploy/local/langfuse/compose.yaml)은 web/worker·Postgres·ClickHouse·Redis·MinIO 설정을 갖는다. 이것을 그대로 운영 복사하는 대신 선택한 운영 버전·스토리지·복원 요구와 대조한다. 새로운 Langfuse SDK로 전면 이식하는 것을 이 작업의 전제로 삼지 않는다. 현재 OTLP exporter의 privacy·schema 계약을 먼저 유지한다.

**시험:** 기존 test/security/test_trace_tenant_optout.py와 trace schema/privacy 시험 유지. [기존 Langfuse 실험 시험](../../test/e2e/evaluation/test_langfuse_experiment_live.py)을 선택 버전에서 재사용할 수 있는지 확인. 신규 제안 test/unit/deploy/test_langfuse_selfhost_bindings.py, test/integration/test_langfuse_delivery_contract.py. 인증·수신 시험에 실 LLM 호출은 필요하지 않으며 합성 span을 사용한다.

**관측 실패 정책:** 일시 수집 장애에 제품 전체를 무조건 정지시키거나 trace를 무조건 버리는 새 정책을 임의로 넣지 않는다. 기존 readiness/실행 계약에서 관측 필수 경계를 확인하고 운영자와 허용 지연·버퍼 상한·승격 차단을 확정한다. configured_unverified를 실제 delivery_success로 표시하지 않는다.

**롤백:** 프로젝트 키를 서버 내부 세션/암호화 키와 혼용하지 않는다. 키 회전은 새 키 주입·검증 후 구 키 폐기 순서이며, 비밀이 들어간 출력은 증거에 포함하지 않는다. 스토리지 데이터 형식이 바뀐 업그레이드는 이미지 태그만 되돌려 복구한다고 가정하지 않는다.

### 6.9 HQ — 본사 저작·배포·예외·결과

**근거:** E17·E18. **책임:** FE·BE, 정보구조와 기준 값은 PM·도메인 담당. **선행:** IAM-03, IAM-01/02. HQ-04는 RUN·POS 해당 품질 보강 후.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| HQ-01 | 기존 WorkPlan/템플릿을 쓰는 본사 저작·초안·검토·version 생성 화면/API. 매장 override와 유효 기준 preview | 빈 tenant에서 SQL/API seed 없이 첫 템플릿 작성. 불완전 추출·M0/M1 기준을 확정된 규칙처럼 표시하지 않음. 저장 버전과 화면 preview 동일 **추가 수용 조건(2026-10-04 조사 반영):** 본사 기준 preview는 대상 매장 집합, 기준 버전, 정책 버전을 preview hash에 포함해야 한다. 저장 시점에 이 값 중 하나라도 바뀌었으면 저장을 거부하고 새 preview를 요구해야 한다. 또한 같은 기준을 두 관리자가 동시에 저장하면 먼저 저장된 버전만 반영되고, 나중 요청은 충돌로 거부되며, 두 요청 모두 이력에 남아야 한다. 근거: Gumloop 조사 수용 조건 2·6. |
| HQ-02 | 배포·수신·도달·개정 재검토 경로 연결. 적용 범위와 수신 목록을 명확히 구분 | 대상 밖 매장 상속이라는 현재 계약을 화면이 숨기지 않음. 일부 매장만 적용하는 요구는 정식 scope 계약 변경 후 시험. 예약·중복 클릭·권한 거절·부분 도달 결과 일치 |
| HQ-03 | 세션 생성·담당 배정·진행 중 버전 keep/switch·매장 예외·새 버전 복귀를 운영 가능한 흐름으로 제공 | 이미 진행 중 세션이 조용히 새 규칙으로 바뀌지 않음. switch 영향 목록 확인 후 취소/새 세션 관계 기록. 과거 선언은 덮어쓰지 않음 **추가 수용 조건(2026-10-04 조사 반영):** switch를 확정하면 영향 세션의 미실행 승인은 무효로 표시되어야 하며, 새 기준으로 다시 검토하기 전에는 실행할 수 없어야 한다. 따라서 이전 기준에서 받은 승인을 새 기준의 실행에 재사용하지 않는다. 근거: Gumloop 조사 수용 조건 2. |
| HQ-04 | HQ 작성→두 매장 별도 직원 수신/수행→HQ 결과·미도달·재검토까지 웹 관통 | beforeAll에서 업무 템플릿/세션을 API로 만들지 않음. 계정·매장 최소 준비 외 고객 행동은 화면으로 수행. 다른 매장 결과가 섞이지 않음 |

**변경 지점:** [WorkPlan ports](../../src/domain/interfaces/ports/work_plan.py), [배포 use case](../../src/application/use_cases/distribute_declaration.py), [배포 저장소](../../src/infrastructure/persistence/declaration_distributions.py), [operations API](../../src/infrastructure/api/operations.py), [기준 API](../../src/infrastructure/api/standards.py), web의 /ops 및 본사 설정 표면.

> **2026-10-07 PLAN_70 개정.** 위 '변경 지점' 중 배포 use case(`distribute_declaration.py`)는 `src/` 호출처가 없어 삭제했다. HQ 발행과 재승인은 `work_plan_authoring.py`가 `capture_session_impacts`, `replace_reviewed_sessions`로 수행하고, 수신 기록과 도달 확인은 `declaration_distributions.py`, `declaration_inbox.py`가 소유한다. 어댑터 `PostgresInFlightSessions`는 이 use case 의 유일한 소비자가 사라져 정의만 남았고, 어댑터와 포트 `InFlightSessionPort`는 이후 PLAN_70 Phase 2(B7n)에서 삭제했다.

**커스터마이징 원칙:** 브랜드 공통 기준·매장 예외·유효일·버전·근거는 기존 도메인 모델로 표현한다. 프롬프트 문자열에 고객별 권한·기준을 숨기지 않는다. 전체 JSON 편집기를 먼저 만들기보다 실제 도입 업무에 필요한 필드와 preview부터 제공한다.

**시험:** 기존 test/integration/test_declaration_distribution.py와 두 gap 센서를 실제 caller/권한 검증으로 전환한다. 신규 제안 e2e/live/tests/hq-standard-rollout.spec.ts. 정당한 store_manager가 브랜드 기준을 읽을 수 있는 양성 대조도 유지한다.

> **2026-10-07 PLAN_70 Phase 2 개정.** 위 '시험' 문장이 가리키는 `test_declaration_distribution.py`와 `test_distribution_engine_gaps.py`의 두 부재 항목(`_AWAITING_CALLER`)은 삭제했다. 대상 목록 밖 매장의 브랜드 선언 상속(E18)은 `test/integration/test_operation_effective_declaration_pg.py::test_effective_brand_inherits_without_any_notification_target`이 같은 계약을 잰다. 삭제한 배포 권한 시험 4개(`distribute_declaration`의 역할 거부, 거절 시 쓰기 없음, 타 테넌트 대상 거부, 점장 거부)에 대응하는 시험은 `work_plan_authoring.py`의 `_require_hq` 경로에서 찾지 못했다. 이 규칙을 시험으로 지켜야 하면 새로 만들어야 한다.

**롤백:** 적용 범위 변경은 기존 PLAN_61 계약 변경으로 명시한다. 과거 version pin을 수정하지 않으며, 되돌림은 새 버전·새 배포의 기록으로 설명 가능해야 한다.

### 6.10 IMP — 반복 가능한 고객사 구축·연동·데이터 도입

**근거:** E19와 POS 원천 계약. **책임:** BE·FE·CS, 지원 범위는 PM. **선행:** POS-01~03, IAM-03. 대량 반영은 BUD 한도·GOV 보존 정책과 정합.

| ID | 구현·산출물 | 수용 조건 |
|---|---|---|
| IMP-01 | 연결별 상태·자격증명 ref·원천 계약 버전·연결 검증·회전 상태를 안전한 관리 경로로 제공 | 다른 tenant의 ref 지정은 거절. 화면/로그/내보내기에 raw key 노출 0. 연결 실패·미설정·정상 수신 시각 구분 **추가 수용 조건(2026-10-04 조사 반영):** 연결별로 연결을 설정한 주체와 대상 매장을 기록해야 한다. 그 주체의 소속이나 권한이 회수되면 해당 연결을 사용하는 예약 실행, 조회, 외부 효과를 현재 권한으로 다시 검증해야 하며, 다른 매장이 공유하는 연결은 유지한다. 회수된 연결에 의존하는 업무는 '권한 회수로 대기' 상태로 표시되어야 하고, 후임자의 연결로 자동 교체되지 않는다. 또한 연결 관리 화면은 대상 매장, 연결 주체, 사용 범위, 마지막 정상 수신 시각, 최근 실패 사유, 이 연결에 의존하는 업무 수를 표시해야 한다. 국내 연결은 판매자 ID, POS merchant ID, 매장 앱 설치 상태를 연결 상태로 기록해야 하며, 판매자 ID는 식별자로만 기록하고 판매자 비밀번호를 연결 수단으로 수집하지 않는다. 근거: Gumloop 조사 수용 조건 5, 국내화 조사 '국내 연동의 확인 결과'의 토스플레이스 행과 네이버 커머스솔루션 설명. |
| IMP-02 | 매장·직원·메뉴·원가·POS alias의 검증 가능한 import preview와 mapping version | 파일 검증·중복/오류행·대상 매장·변경 수량을 확정 전 확인. 같은 파일 재실행은 중복 0. 원천 코드가 다른 동일 메뉴의 매핑을 추적 가능 **추가 수용 조건(2026-10-04 조사 반영):** 연결별로 사업자등록번호, 판매자 ID, POS merchant ID, 예약 사업장 ID를 store와 명시적으로 매핑해야 한다. 상호가 같다는 이유로 매핑을 자동 생성하지 않는다. 근거: 국내화 조사 '한국형 데이터와 대화 계약'의 사업자와 영업점 행. |
| IMP-03 | 승인된 import의 제한된 배치 실행·진행·부분 실패·재실행·취소·대사 | 10개점 합성 데이터에서 완료/실패/미처리 수 합계 일치. 실패한 일부만 재실행. 대량 작업이 정상 제품 요청/다른 tenant 실행을 정의한 목표 이상 방해하지 않음 |
| IMP-04 | 지원 커넥터·수기/제안/자동 실행 수준의 제품 표시와 도입 인계서 | 현재 지원하지 않는 vendor endpoint·Google reply·Kakao send·자동 발주를 지원한다고 표시하지 않음. 입력부터 효과·receipt까지 실제 지원한 범위를 계약과 대조 가능 **추가 수용 조건(2026-10-04 조사 반영):** 국내 채널은 [PLAN_69](PLAN_69_smb_work_packages.md)의 국내 연동 확인 대장(P69-C01)에서 '제품 검증' 상태인 항목만 지원으로 표시해야 한다. 따라서 공식 문서 확인만 끝난 채널은 지원으로 표시하지 않는다. 근거: 국내화 조사 '국내 연동의 확인 결과'. |

**변경 지점:** [POS API](../../src/infrastructure/api/pos_webhooks.py), [POS mapper](../../src/infrastructure/drivers/pos_sales.py), [마진/원가](../../src/infrastructure/api/finance.py), [도입 API](../../src/infrastructure/api/onboarding.py), [현재 마진 입력 UI](../../web/components/MarginEntryForm.tsx), 연결별 secret resolver 조립.

**가장 작은 출발:** 첫 고객의 실제 지원 POS·내보내기 형식 하나를 확정한다. 임의의 3종 POS용 범용 ETL을 먼저 만들지 않는다. 10개점·혼합 원천 시험은 지원 범위가 확정된 뒤 실시하며, 지원하지 않는 원천은 명시적 수기 import로 구분한다.

**납품 경계:** C0=제품 설정(기준·예외·역할), C1=검토된 원천 매핑/connector package, C2=도메인 계약·코드 변경. C2는 고객 전용 포크보다 공통 포트 확장·기능 범위·버전 호환성으로 검토한다. 각 요청은 작업 범위·회귀 대상·업그레이드 책임·종료 조건을 기록한다.

#### 고객사 납품 명세와 변경 관리 — IMP-04의 필수 산출물

고객사마다 아래 명세를 버전으로 보관한다. 초기에는 승인된 문서와 기존 설정 저장소로 시작할 수 있으며, 별도 범용 설정 플랫폼 구축을 전제하지 않는다.

**완료 시점:** IMP-04는 명세의 필수 필드·현재 도입/연동 증거·후행 증거의 담당 작업과 연결 항목을 갖추면 완료한다. 후행 SUP/GOV/BIL 결과는 해당 작업 완료 시 첨부하고 REL-01의 파일럿 전 인수에서 확인한다. REL-03의 공통 업그레이드·실제 파일럿 결과는 G66-SCALE 완료 조건이며 IMP-04의 선행 조건이 아니다. 아직 없는 결과는 미검증으로 기록한다.

| 항목 | 반드시 남길 내용 | 인수 때 확인할 증거 |
|---|---|---|
| 고객·범위 | tenant·대상 매장, 본사/매장 역할, 지원 기능과 제외 기능 | 계약 범위·화면·서버 자격이 같은 범위를 가리킴 |
| 제품 기준선 | 제품 commit/image digest, schema/runtime 버전 | 실제 실행 후보와 일치 |
| C0 설정 | 기준·템플릿·예외·유효일·설정 버전과 변경 이유 | 최종 유효값 preview와 저장값 일치 |
| C1 연동 | 지원 업체/버전, connector·mapping 버전, 연결별 secret ref | 합성 원천→집계 대사. 키 원문은 명세에 포함하지 않음 |
| C2 변경 | 공통 계약 변경 범위, 소유자, 회귀 대상, 지원 종료 조건 | 공통 제품에 반영할지 별도 범위 변경으로 처리할지 결정 기록 |
| 도입 데이터 | source batch, 성공/격리/미처리 수, 정정·대사 결과 | IMP-02/03 결과와 최종 manifest 일치 |
| 운영 인계 | 고객 담당자·CS·대체 담당자, 지원 창구, 허용 조치·이관 조건 | SUP-03의 독립 담당자 인수 시험 |
| 업그레이드 | 설정/매핑 호환 버전, 이전·복구 책임, 공지·적용 시점 | 서로 다른 설정을 가진 두 tenant의 공통 버전 업그레이드 결과 |
| 상업 범위 | 기본 구독·매장/사용량 범위, 도입·추가 변경·지원의 비용 부담 주체 | BIL-04의 합의된 과금 기준과 BUD-03의 실제 노동/비용 분리 |
| 인수·이탈 | 인수 시나리오·결과, 데이터 반환 범위와 이탈 효력시각 | REL·GOV 증거와 연결 |

**변경 요청 처리:** CS가 요청을 C0/C1/C2로 분류하고 PM·해당 구현 소유자가 영향 매장, 데이터 이전, 회귀 시험, 비용·지원 책임을 기록한다. 합의된 범위를 제품에 반영한 뒤 명세 버전을 올리고 담당자가 인수한다. 실현되지 않은 예외를 영업 문구나 프롬프트에만 남기지 않는다.

**업그레이드 인수:** REL-03에서 서로 다른 C0/C1을 가진 두 독립 tenant를 같은 제품 digest로 구성한다. 다음 공통 후보로 올릴 때 두 고객의 유효 기준·매핑·권한·기존 자료가 보존되는지 확인한다. 비호환 변경은 배포 전에 식별하고, 이전 또는 명시적 보류를 거친다. 고객 A만 먼저 올리거나 되돌리는 기능은 별도 배포 구조가 입증된 경우에만 약속한다.

**시험:** 신규 제안 test/integration/test_customer_import_pg.py, test/security/test_connector_credential_scope.py, e2e/live/tests/hq-import-preview.spec.ts. 개인정보가 포함된 실 파일 대신 재현 가능한 합성 파일로 자동 시험을 만든다.

**롤백:** import 전후 diff와 source batch를 기록한다. 성공 행을 무조건 삭제해 되돌리지 않는다. downstream에서 사용된 행은 정정 이력 또는 승인된 보상으로 처리하고, 실패 원본 파일의 보존·파기는 GOV에 따른다.

### 6.11 SUP — 실제 운영지원과 담당자 인계

**근거:** E20. **책임:** FE·BE·CS. **선행:** IAM-01/02와 지원 책임 결정.

| ID | 구현·산출물 | 수용 조건 |
|---|---|---|
| SUP-01 | /support의 실제 수신 역할·보여주는 목적지·문의 본문·상태·사건번호 정합성 | HQ 문의가 누구에게 가는지 UI/API가 동일. 접수자와 적법한 담당자가 같은 사건번호로 본문/상태 조회. 다른 고객 문의 노출 0 |
| SUP-02 | 접수→배정→답변→고객 확인→종결 또는 검증 가능한 외부 지원 연동 | 두 매장 장애를 서로 다른 사건으로 끝까지 처리. 답변 재전송/새로고침 중복 0. 미구현 상태에서 화면 내 답변 확인을 약속하지 않음 |
| SUP-03 | 고객사 운영 인계서·서비스 중단/재개·정체 작업 조사·제한된 운영 회복 절차 | CS가 허용된 조치와 개발자 이관 기준을 구분. 지원 접근의 이유·범위·시간·결과 기록. 읽기 전용 조사만으로 해결되지 않는 쓰기는 별도 권한과 감사 요구 **추가 수용 조건(2026-10-04 조사 반영):** 인계 기록에는 문제, 영향 매장, 시급성, 확인한 근거, 이미 시도한 조치, 남은 결정, 담당자, 다음 확인 시점을 필수 항목으로 포함해야 한다. 또한 외부 채널의 전달 실패, 전달 수락, 담당자 확인은 서로 다른 상태로 표시되어야 하며, 전달 수락을 담당자 확인으로 기록하지 않는다. 근거: Gumloop 조사 수용 조건 8. |

**변경 지점:** [support-inquiry](../../web/lib/support-inquiry.ts), [SupportInquiry](../../web/components/SupportInquiry.tsx), [internal_operations](../../src/infrastructure/api/internal_operations.py):1573,1626,2105. 고객 매장의 소비자 CRM인 /store/inquiries와 혼동하지 않는다.

**시험:** 신규 제안 test/integration/test_support_inquiry_lifecycle_pg.py, e2e/live/tests/support-inquiry-lifecycle.spec.ts. 고객·본사·플랫폼 담당자를 분리하고 role alias·잘못된 to_role 입력도 검증한다.

**제품 밖 지원 선택지:** 외부 티켓 시스템이나 수동 연락을 첫 파일럿에 사용할 수 있으나 실제 담당자·연락처·접수 확인·종결 기록이 있어야 한다. 단순 문구 변경만으로 운영지원 준비가 끝났다고 하지 않는다.

**독립 인수 — SUP-03:** 구현에 참여하지 않은 CS 담당자가 인계서와 허용된 운영 도구로 합성 사건의 접수·조사·허용 조치 또는 개발자 이관·고객 안내·종결을 수행한다. 구두 설명이나 수동 SQL이 필요했던 단계는 인계 미완료로 기록한다. 담당자 부재 시 대체 담당자와 응답 목표 초과 시 이관 경로를 D66-08에 확정한다.

**롤백:** 이관·답변 기록은 보존한다. 기능을 끄더라도 고객의 기존 사건 조회와 실제 지원 연락 경로를 유지한다.

### 6.12 GOV — 동의·반환·부분 이탈·파기

**근거:** E21·E22. **책임:** PRIV·PM·BE·FE·CS. **선행:** 조직/데이터 권리·보존 결정, IAM-01/02. 기술 골격은 합성 정책으로 검증할 수 있으나 실제 문안·보존값은 담당자가 확정.

| ID | 구현·계약 | 수용 조건 |
|---|---|---|
| GOV-01 | 승인된 문안 version과 동의 사건 이력. 현재 상태 projection과 불변 변경 사건 구분 | 같은 version 동의→철회→재동의의 각 시각·문안·행위자가 재구성됨. 현재 동의 차단은 유지. 이전에 저장하지 않은 이력을 만들어내지 않음 |
| GOV-02 | 매장/tenant별 데이터 목록·반출·인계·부분 이탈의 권한 있는 요청 흐름 | 본사+2매장 중 1매장 이탈 시 허용 범위 파일/행 수 대사. 다른 매장 자료 포함 0. 실행·근태·증빙·원천/파생자료의 포함/제외 사유 설명 가능 **추가 수용 조건(2026-10-04 조사 반영):** 외부 전문가(세무사, 노무사 등)에게 주는 자료 접근은 대상 기간, 자료 목록, 만료 시각을 가진 제한 접근으로 기록해야 하며, 일반 운영 권한과 구분해야 한다. 새 외부 역할을 IAM에 추가하려면 D66-01과 IAM-03이 정한 별도 변경 제안 절차를 따라야 한다. 또한 노무 판단은 LAB-01 보류(D66-09)를 유지하며, 이 조건을 보류 해제 근거로 사용하지 않는다. 근거: 국내화 조사 '한국형 데이터와 대화 계약'의 전문가 협업 행. |
| GOV-03 | 보존 예외·법적 보존·원본/파생/색인/트레이스/백업의 파기·복원 후 재삭제 조정 | 파기 요청별 완료/보존/실패 목록 합계 일치. 개별 문서 purge/retention 워커 재사용. 백업 복원 후 종료·파기 대상이 다시 노출되지 않음 |

**변경 지점:** [consent terms](../../web/lib/consent-terms.ts), [ConsentTermsForm](../../web/components/ConsentTermsForm.tsx), [control plane](../../src/infrastructure/api/control_plane.py), [개별 문서 삭제](../../src/infrastructure/api/knowledge.py), [OKF purge](../../src/infrastructure/okf/ingest_processor.py), [checkpoint retention](../../src/infrastructure/runtime/checkpoint_retention.py), [구독 취소](../../src/infrastructure/api/onboarding.py):893.

**권리 모델:** 비용을 내는 본사와 데이터 주체·반환 권한자가 항상 같다고 가정하지 않는다. 가맹/직영·점주 양도·직원 기록의 인계 범위를 결정 대장에 남긴다. 구독 해지와 데이터 삭제를 한 버튼의 부수효과로 결합하지 않는다.

이번 GOV의 인계는 허용된 자료 반환·소속 회수·매장 이탈의 처리 범위다. 보류된 관리주체 변경 화면이나 가게 양도 기능을 구현하라는 지시가 아니다. 향후 양도 지원은 별도 변경 결정과 그에 맞는 권리 모델 검토를 거친다.

#### 매장 이탈의 종료 순서 — GOV-02/03의 필수 수용 조건

1. 요청 권한·대상 매장·이탈 효력시각·반환 범위·보존 예외를 확정하고 대상 manifest를 만든다.
2. 효력시각 이후 대상 매장의 신규 인입 반영·예약 실행·새 외부 효과 생성을 차단한다. 이미 대기 중인 작업도 집행 직전 현재 상태를 다시 확인한다.
3. 진행 중 run·승인·미전송 outbox를 취소 또는 종결할 대상을 결정한다. 이미 전송된 효과·미확정 수금은 결과 조회·대사를 계속하며 단순 삭제나 실패 간주 후 재전송으로 끝내지 않는다.
4. 늦게 도착한 POS 자료·외부 결과를 거절·격리·대사 중 어떤 경로로 처리할지 정한다. 이탈 이후 도착한 결과가 활성 매장의 새 업무로 재진입하지 않게 한다.
5. 반환 기준시점과 최종 수량·미확정 목록을 명시하고 자료를 생성한다. 기준시점 이후 확정된 결과는 정정/추가 manifest로 인계해 누락을 숨기지 않는다.
6. 매장 전용 연결·자격증명 접근과 소속을 회수한다. 다른 매장이 공유하는 연결·업무는 유지한다. 자료 반환을 위한 제한된 접근은 일반 운영 권한과 구분한다.
7. GOV-03 보존·파기 절차를 수행하고 재시도·백업 복원 후에도 종료 매장의 신규 자료 노출·효과 집행이 재개되지 않는지 확인한다.

AT-13에는 이탈 직전/직후 인입, 대기 승인, 이미 전송한 효과, 늦은 수금 응답과 공유 연결을 포함한다. 과거 전송의 최종 결과를 대사하는 것과 종료 뒤 새 효과를 발생시키는 것을 구분한다. 업무 전체를 멈추는 전역 스위치로 매장별 이탈을 대신하지 않는다.

**법무 경계:** 이 계획은 위법 판정이나 법률 문안을 생성하지 않는다. 법정 기간·동의 문안·LAB 독립 검수는 적격 담당자의 승인 자료를 받아 version·digest와 연결한다. 기존 사람 서명 게이트를 낮춰 출시하지 않는다.

**시험:** 신규 제안 test/integration/test_consent_event_history_pg.py, test/integration/test_store_offboarding_pg.py, test/integration/test_purge_reconciliation_pg.py, e2e/live/tests/store-offboarding.spec.ts. 삭제 자체의 성공 외에 타 매장 보존·legal hold·재시도·복원 후 노출 차단을 검증한다.

**롤백:** 불변 사건의 projection은 재생 가능하게 하고 원본 사건을 되돌리지 않는다. 비가역 파기는 dry-run·대상 manifest·권한 확인·사람 확인이 끝난 뒤 실행한다. 파기 완료를 표시한 후 백업에서 무조건 원복하는 절차를 두지 않는다.

### 6.13 REL — 사전 운영·복원·파일럿

**근거:** E25 및 전체 작업의 교차 경계. **책임:** QA·SRE·PM·CS·FIN. **선행:** 판매 범위에 해당하는 P1, 실제 외부 환경·계약·사인오프.

| ID | 구현·산출물 | 수용 조건 |
|---|---|---|
| REL-01 | 동일 후보 버전의 실제 배포·다역할·다매장·원천 인입·승인·과금·지원·관측 리허설과 파일럿 규모 사전 부하 측정 | AT-01~15와 §12의 파일럿 전 필수 게이트를 충족. 실제 고객 파일럿 실적·확대 시험·G66-SCALE은 요구하지 않으며 REL-03 종료 조건으로 둠. 외부 필수 항목 미실행은 pass 아님 |
| REL-02 | 격리 환경에서 SQL·KP·Langfuse·object 자료·키 참조·run 버전의 복원 리허설 | 복원 지점·소요·데이터 정합성 기록. 타 tenant 노출 0, 파기 대상 재노출 0, 외부 효과·수금 중복 0. 현재의 서비스 트래픽 원복과 DB 복원 구분 |
| REL-03 | 본사 1곳·대표 매장 2~3곳 유료 파일럿 운영 후 반복 도입·공통 업그레이드·정식 확대 판정 | 실제 관리자·직원 첫 가치·지원 건·도입시간·성공/실패·지출·수금 측정. 다른 설정/매핑의 두 번째 독립 tenant를 같은 제품 digest로 도입하고 공통 업그레이드의 호환성을 증명. D66-10의 사전 수용 기준 충족 |

**시험과 실제 업무:** 실제 결제·발신·파기는 고객/운영 담당자가 승인한 검증 범위에서 실행한다. 승인 없는 실제 효과를 검증 목적으로 발생시키지 않는다. 합성·sandbox로 증명 가능한 부분을 먼저 끝내고 실제 작업에 필요한 명확한 대상·금액·시간·복구안을 준비한다.

**관측:** tenant·매장·capability별 지연, 오래된 대기, 실패·재시도·수동 개입, 유료 자격 거절, 미정산 비용, 청구 미확정, 문의 미응답, 인입 미수신을 운영 대시보드에서 확인한다. 개인정보 최소화·actor_id 비수출은 지표·트레이스에서도 유지한다.

**파일럿 종료:** 증거가 부족하면 정식 확대를 보류하고 어떤 고객 범위·기능·효과를 중지할지 결정한다. 전체 고객을 한꺼번에 중지하는 것보다 tenant/기능별 범위를 정확히 제한할 수 있는지 사전 검증한다.

**반복 도입의 증거:** 두 번째 tenant는 독립 합성/staging 환경에서 CS가 명세만으로 설정·매핑·첫 업무를 완성해 검증할 수 있다. 소요시간·추가 작업·개발자 개입·수동 SQL 필요 여부를 기록한다. 이 증거를 실제 두 번째 고객의 도입·판매 실적이라고 보고하지 않으며 두 번째 유료 고객 확보를 출시 선행으로 요구하지 않는다. 첫 실제 파일럿 운영 실적은 여전히 필요하다.

**성과 판정:** D66-10에 파일럿 측정 기간, 지표 정의·분모·출처, 필요한 관측량, 고객 가치·반복 도입·지원 부담·원가의 수용 기준을 시작 전에 기록한다. 보고서 작성만으로 G66-SCALE을 통과시키지 않는다. 미달·관측 부족은 확대 보류이며, 결과를 본 뒤 기준을 바꾸면 이유·책임자·재검증 범위를 남긴다.

## 7. 데이터·마이그레이션·롤백

### 7.1 변경 단위와 호환성

아래는 필요한 데이터 의미다. 테이블·컬럼·마이그레이션 번호를 이 문서에서 선점하지 않는다. 구현 직전 실제 최신 스키마·ports 계약을 확인하고 기존 테이블/이력을 재사용할 수 있는지 판단한다.

| 영역 | 추가·정비할 의미 | 호환·이전 방식 | 금지 |
|---|---|---|---|
| 실행 복구 | staging 확정/미확정, retry 가능 여부·시각·원인 | 기존 running 상태로 안전한 재처리가 가능한지 먼저 확인. 새 enum이면 SQL·domain·DTO·UI·지표 동시 변경 | 알려지지 않은 상태를 completed로 처리 |
| POS | 오류 원인, 계약/매핑 버전, 집계 eligibility, 정정 계보 | 새 입력부터 명확히 기록. 과거 불명확한 0은 원천 확인 뒤 교정 | 과거 오류를 정상값으로 추측 |
| 권한 | 멤버십 변경 사건, 현재 projection, 이관 의도 | 기존 활성 소속은 유지하되 회수 writer와 조회·dispatch 재검증 연결 | 사용자 전역 삭제로 매장 소속 회수 대체 |
| 구독·청구 | 계약 revision, 등록 operation, 주기별 청구 의도/결과, provider ref | 기존 구독을 실제 수금 완료로 변환하지 않음. 과거 결제 여부는 별도 확인 | ACTIVE를 paid invoice로 자동 백필 |
| 월 예산 | tenant·월 예약/정산, 미확정 provider 비용 | run/runless 모두 정당한 authority 계약으로 연결. 가짜 run ID로 run-only 검사를 우회하지 않음 | 미확정 예약 삭제로 잔액 복구 |
| 본사 기준 | 적용·수신·도달 의미, version pin, override 이력 | 기존 PLAN_61 상속/append-only 유지. 변경할 의미는 명시적 새 계약 | 대상 목록을 설명 없이 적용 범위로 재해석 |
| 도입 import | source batch, mapping version, preview/확정, 행별 결과 | 작은 배치와 재실행 키부터. 중간 상태를 고객에게 구분해 표시 | 부분 성공을 전체 성공으로 응답 |
| 지원·동의·이탈 | 사건/동의 이력, 반환 manifest, 보존/파기 결과 | 기존 현재 상태는 역사적 출처가 불명확한 baseline으로 표시 | 없던 동의 시각·지원 답변을 생성 |

### 7.2 표준 migration 절차

1. 기존 reader/writer, 복합 FK, RLS, append-only 제약, service-role 경로, 테스트 DB 청소 목록을 조사한다.
2. 필요한 ports와 domain 계약을 먼저 검토한다. infrastructure 타입을 domain/application에 유출하지 않는다.
3. 가능한 경우 expand → 호환 writer/reader → 제한된 backfill → 검증 → 전환 → 후속 contract 순서로 나눈다.
4. backfill에는 대상 manifest·검증 합계·재실행 키·중단/재개 기록을 둔다.
5. 새 테이블은 tenant/store 범위, USING/WITH CHECK, FK, 실제 app-role 양성/음성 시험을 함께 작성한다.
6. 마이그레이션을 포함한 묶음은 관련 국소 시험 이후 레포 규약에 따른 전체 커널 검사를 실시한다. 공유 DB 세션은 하나다.
7. 코드 리비전 원복 가능 여부와 데이터 원복 가능 여부를 따로 승인한다. 이미 실행된 외부 효과는 DB 복원만으로 취소되지 않는다.
8. 작업 종료 시 schema version·image digest·runtime manifest·실패/복원 증거를 함께 남긴다.

근거: [HARNESS_PROTOCOL](../HARNESS_PROTOCOL.md) §4·5·7, [테스트 DB fixture](../../test/conftest.py), [E2E 컨트롤](../agents/e2e-control.md).

### 7.3 외부 효과와 복원

복원된 outbox·청구 의도가 이미 외부에서 성공했을 수 있다. 효과마다 안정적인 식별자·provider receipt·조회/대사 결과를 확인하기 전에는 재집행하지 않는다. 외부 결과가 불명확하면 UNKNOWN/대사 필요 상태를 보존한다.

복원 리허설은 적어도 다음 세 조합을 포함한다.

- 애플리케이션만 이전 버전으로 원복하고 DB는 새 스키마인 상태.
- DB를 과거 시점으로 복원했지만 외부 메시지/결제는 이미 실행된 상태.
- SQL·KP·object storage·Langfuse 복원 시점이 서로 다른 상태.

이 조합을 자동 지원할 수 없으면 지원하지 않는 조합과 수동 복구 책임을 명시한다. 이미지 태그만으로 전체 시스템을 원복할 수 있다고 약속하지 않는다.

## 8. 검증 전략과 실행 명령

### 8.1 계층별 질문

| 계층 | 증명할 것 | 대표 대상 | 증명하지 못하는 것 |
|---|---|---|---|
| Unit | 상태·파싱·키·예산 계산의 경계 | POS 숫자, JUnit 조합, 구독 전이 | 실제 PG 트랜잭션·HTTP·배포 |
| 실제 framework | checkpoint 상태·interrupt·재개 의미 | RUN-01/02 | 프로세스 재시작·PG 영속성 전체 |
| PG integration/security | 원자성·동시성·RLS·재처리·현재 권한 | POS, 구독, 월 예산, 회수 | 브라우저 사용자 여정·실 외부 효과 |
| API/BFF | 실제 경로·상태코드·자격·payload·오류 분류 | 직접 유료 API, 지원 문의, import | 화면의 사용성·시각 정보 전달 |
| 웹 E2E | 다역할·다매장 고객 흐름 | HQ 작성→배포→직원 수행 | 실제 vendor/운영 환경 가용성 |
| 배포 모의 시험 | URL/리소스/digest 배선·실패 finalizer | API/worker, web 원복 | 실제 IAM·Cloud Run 동작 |
| Staging/live | 실 인증·수신·원복·외부 결과 대사 | Langfuse, POS 지원 경로, 결제 sandbox, 실제 배포 | 장기간 현장 도입·수익성 |
| 파일럿 | 첫 가치·운영 부담·반복 사용·계약 원가 | 대표 본사/매장·직원 | 더 큰 모든 부하·모든 업종 |

### 8.2 구체적 음성·양성 대조

| 대상 | 실패 입력 | 필수 대조 |
|---|---|---|
| POS 숫자 | N/A·빈값·bool·비유한 수·잘못된 행 | 정상 0·정상 판매·계약상 반품 |
| POS 서명 | 같은 서명에서 ID/시각/연결 변경 | 같은 봉투 정상 재전송·새로운 정상 이벤트 |
| checkpoint | 노드 첫 실패·worker 종료 | 정상 완료 후 재claim의 효과 중복 0 |
| staging | INSERT 전 실패·응답 유실 | 정상 승인·거절·만료·권한 회수 |
| 과금 자격 | 취소 후 직접 URL/API·토큰 재사용 | ACTIVE 합법 사용과 허용한 기록/복구 접근 |
| 구독 전이 | 늦은 등록 응답·동시 취소 | 명시적 재가입·정상 결제수단 교체 |
| 월 예산 | 동시 잔액 초과·월 경계·정산 실패 | 다른 tenant의 정상 요청·정상 환입 |
| Langfuse | 잘못된 키·프로젝트 불일치·폐기 키·수집 장애 | 자체 호스팅 프로젝트에서 실제 합성 trace 조회 |
| 배포 | 후보 실패·승격 후 실패·중간 취소 | 정상 후보 승격·기존 트래픽 복원 |
| 이탈/파기 | 다른 매장 포함·legal hold·중간 저장 장애 | 정당한 부분 반환·타 매장 보존·재시도 |

### 8.3 테스트 실행 운영

코드를 고치는 실행자는 먼저 [E2E 컨트롤](../agents/e2e-control.md)의 해당 절과 [e2e/SSOT](../../e2e/SSOT.md)를 연다. 이 문서는 환경 설정·시드 절차를 복제하지 않는다.

- 한 Phase마다 전체 스위트를 반복하지 않는다. 바뀐 계약과 영향 디렉터리의 국소 시험을 먼저 실행한다.
- 실제 PG 시험은 한 세션만 실행한다. 기본 테스트 DB와 dev/live/qa 데이터베이스를 혼동하지 않는다.
- 시드·마이그레이션 실행 전 대상 DSN의 host/database를 확인한다. 시크릿 값은 로그에 출력하지 않는다.
- 웹 E2E는 기존 서버·env·캐시 영향을 확인한다. 대량 실패 시 테스트를 고치기 전에 환경·trace·서버 로그를 진단한다.
- 웹 dev/E2E와 production build를 섞지 않는다. 관련 웹 스위트를 순차 실행한 뒤 build한다.
- fixture E2E 통과를 live flow 통과로 기록하지 않는다. 실 PG가 필요한 항목이 skip이면 그 게이트는 미검증이다.
- 테스트 수·통과 수는 실제 실행 결과만 증거와 커밋 메시지에 적는다.

### 8.4 명령 예시

아래는 **앞으로 구현할 때의 실행 지침**이다. 문서 작성 시 실행 완료로 표시하지 않는다. 새로 제안한 테스트 파일은 생성한 뒤에만 명령에 넣는다.

기존 파일로 시작하는 국소 확인:

~~~powershell
uv run --frozen --no-sync pytest test/readiness/test_readiness_fresh_results.py
uv run --frozen --no-sync pytest test/unit/agents/test_tick_driver.py test/unit/agents/test_interrupt_becomes_an_approval_row.py
uv run --frozen --no-sync pytest test/unit/api/test_authz_membership_scope.py
~~~

PG·웹 환경을 SSOT대로 준비한 뒤, 관련 계약 묶음:

~~~powershell
uv run --frozen --no-sync pytest test/integration/test_pos_webhook_api_pg.py
uv run --frozen --no-sync pytest test/integration/test_billing_cancellation_pg.py test/integration/test_billing_methods_pg.py
pnpm run e2e:live
~~~

묶음 종료 시 품질 게이트의 정본은 package.json이다:

~~~powershell
pnpm run verify:static
pnpm run verify
~~~

웹 변경의 해당 스위트와 production build는 환경 충돌 없이 별도로 수행한다. 실제 배포 후보에는 현재 CI 결과, live smoke, 수신·원복 증거를 추가한다. CI 상태를 로컬 성공으로 대신하지 않는다.

### 8.5 증거 파일 규칙

🔴 **이 절은 2026-09-12 점검에서 실제 구조에 맞게 정정했다.** 계획 최초 작성 당시에는 `docs/release/plan66/<run-id>/` 한 층을 제안했지만, 구현하면서 증거는 아래 두 층으로 갈렸다. 제안과 실제가 다른 채로 두면 다음 사람이 없는 디렉터리를 찾는다.

| 층 | 위치 | git 추적 | 담는 것 |
|---|---|---|---|
| 요약·판정 | `docs/release/plan66/` 평면 파일 | 추적함 | 45개 작업과 8개 게이트의 판정 정본인 `implementation-status.json`, `execution-log.jsonl`, 묶음별 `*-evidence-*.json`·`*-verification-*.md`, 후속 명세 `tasks/` |
| 원시 실행 산출물 | `.omx/plan66/<run-id>/` | **추적하지 않음** | JUnit XML, 실행 로그, 소스 manifest와 sha256, 독립 검토 기록 |

요약 층의 evidence JSON에는 commit 또는 소스 manifest의 sha256, 환경, 시나리오 ID, 실행시각, 명령/runner, passed/failed/skipped, 실제 검증 범위, 증거 경로, 검토자와 판정, 알려진 한계를 기록한다. 비밀·원문 개인정보·승인 없는 실제 고객 파일은 넣지 않는다.

⚠️ **`.omx/` 는 [.gitignore](../../.gitignore):3 이 제외하므로 추적 파일이 0개다.** 그 결과 `docs/release/plan66/` 의 증거 JSON 과 `execution-log.jsonl` 이 경로 필드로 인용하는 313건 가운데 **123건이 이 기계에만 있다**(2026-09-12 실측). 다른 사람이 클론하면 그 123건은 존재하지 않는다. 이 수치는 증거가 쌓이면 달라지는 snapshot 이므로, 실제 강제는 산문이 아니라 아래 센서가 한다. 따라서 `.omx/` 경로만 근거로 삼은 주장은 **전달 가능한 증거가 아니며, 그것만으로 출시 게이트를 승격하지 않는다.** 외부에 제출할 증거는 요약 층의 추적 파일에 수치·범위·한계를 함께 적어야 한다.

새 증거 경로를 추가할 때는 추적 트리 안이거나, 위 표가 선언한 기계 한정 루트여야 한다. 새 루트를 쓰려면 표에 먼저 등재한다. 이 규약은 [test_plan66_evidence_roots_are_declared.py](../../test/harness/test_plan66_evidence_roots_are_declared.py)가 강제한다.

이미지·schema·계약·해당 코드 변경으로 무효화된 증거는 유지하되 superseded로 표시하고 다시 검증한다. 단순 날짜만으로 유효하다고 판단하지 않는다.

## 9. 프랜차이즈 인수 시험

### 9.1 공통 fixture와 실제 사용자

자동 시험에는 합성 tenant A/B, 본사 관리자, 서로 다른 매장의 점장·직원, 제한된 지원 담당자를 준비한다. tenant A의 매장 A1/A2와 tenant B의 B1을 사용한다. 기본 계정·매장 준비는 fixture가 할 수 있지만 검증할 고객 업무를 fixture에서 대신 수행하면 안 된다.

실제 파일럿에서는 승인한 본사·매장·사용자만 참여한다. 개인 식별자와 인증 키를 시험 보고서에 복사하지 않는다.

### 9.2 시나리오별 완료 조건

아래 16개는 [인수 시나리오 대장](../release/plan66/acceptance-tests.json)에 같은 ID 로 등재돼 있다. QA-03 이 각 시나리오를 실제 출시 증거에 연결하기 전까지 16개 전부 `not_run` 이며, 개별 시험의 초록을 해당 시나리오의 통과로 세지 않는다. 계획서와 대장의 일치·연결 작업 실재·선행 미완료 상태의 통과 주장은 [test_plan66_acceptance_tests_are_registered.py](../../test/harness/test_plan66_acceptance_tests_are_registered.py)가 검사한다.

| 시나리오 | 사용자 여정·장애 | Pass 조건 | 연결 작업 |
|---|---|---|---|
| AT-01 첫 본사 설정 | 본사 계정→매장 등록→직원 초대→유효 권한 조회 | 대상 매장 집합과 실제 접근 일치. 계정 공급자 왕복 확인 | IAM, DEP-04 |
| AT-02 혼합 원천 도입 | 지원하는 POS/파일→매핑 preview→일괄 확정→원천 대사 | 오류행 분리, 성공/미처리 합계 일치, 중복 반영 0 | IMP, POS |
| AT-03 본사 기준 | 빈 템플릿→작성→검토→배포→A1/A2 별도 직원 수행→본사 결과 | API 시드 없이 고객이 수행, version·범위·도달 상태 일치 | HQ, QA-03 |
| AT-04 부분 개정 | 진행 중 세션이 있는 상태에서 기준 개정·매장 예외·keep/switch | 사용자가 본 영향과 실제 취소/유지 일치, 과거 기준 보존 | HQ-02/03 |
| AT-05 POS 무결성 | 손상값·행 누락·서명 봉투 변경·중복·장애 후 backfill | 합계 오염·중복 0, 원본/정정 관계 추적, 정상 0 허용 | POS-01~04 |
| AT-06 AI 회복 | 노드 오류→프로세스 재시작→다음 tick | 일회성 오류는 같은 checkpoint에서 성공 완료, 비재시도 오류는 명시적 실패 종결. completed 재claim과 외부 효과 중복 0 | RUN-01/03 |
| AT-07 승인 회복 | 승인 저장 전 실패→재시도→사람 결정→outbox | 승인 행 정확히 1건, 승인 없는 효과 0, orphan 미검출 0 | RUN-02 |
| AT-08 인사 변경 | A1 점장→A2 이동→퇴사, 이전 세션·기승인 대기 작업 재사용 | 과거 소속 효과 0, 합법적인 후임·기록 인계 유지 | IAM |
| AT-09 유료 자격 | ACTIVE→해지→저장된 직접 기능 URL/API 접근→명시적 재가입 | 실제 서버 자격 집행, 결제 복구·허용한 반출 유지 | BIL-01/02 |
| AT-10 청구·대사 | 최초/차기 청구·응답 유실·동시 retry·매장 증감·전송 직전/후 해지·폐점·늦은 청구 성공 | 주기·기준 revision·효력일별 금액/수량 일치. 합의된 청구/환불/크레딧이 중복 없이 대사되고 미확정 명시 | BIL-03/04 |
| AT-11 본사 월 예산 | A1/A2 run·대화 동시 사용, 월말 시작·월초 완료 | 예약 불변식 유지, 미확정 비용 누락 0, 다른 tenant 정상 | BUD |
| AT-12 운영지원 | A1/A2 장애 문의→구현에 참여하지 않은 CS→답변/이관→고객 확인→종결 | 인계서·허용 도구만으로 처리. 사건별 본문·역할·상태 일치, 타 고객 노출 0, 대체 담당자·초과 이관 경로 확인 | SUP |
| AT-13 매장 이탈 | A2 신규 인입·작업 차단→진행/미확정 건 대사→반환·보존 검토·파기, A1 계속 운영 | 타 매장 영향 0, 효력시각 뒤 신규 효과 0, 늦은 결과 대사·공유 연결 유지·최종/정정 manifest 일치, 보존 사유 명시 | GOV, RUN, POS, BIL |
| AT-14 관측 수신 | 자체 호스팅 키로 합성 trace→조회→키 회전→수집 장애 | 올바른 프로젝트 수신, 금지 속성 0, 폐기 키 거부, 실패 관측 | OBS |
| AT-15 배포·복원 | 신규 환경→후보 배포→승격 후 실패→복원→업무 재개 | 실제 대상 서비스 일치, 원복·데이터·효과 정합성 증거 | DEP, REL-02 |
| AT-16 본사 확대 | 파일럿 이후 합성 10/50개점·동시 실행·대량 import·두 번째 독립 tenant 도입·공통 버전 업그레이드 | 합의한 SLO·용량 상한과 사전 성과 기준 충족. 고객별 설정/매핑·기존 자료 보존, 타 tenant 피해 제한, 실제 파일럿과 합성 반복 도입 증거 구분 | REL-03, IMP-04 |

### 9.3 초기 성능·운영 목표 제안

아래 값은 계약 SLA가 아니라 리허설의 **초기 제안값**이다. P0에서 고객 업무·실제 인프라 비용과 맞춰 PM·SRE가 확정한다. 확정 전 외부에 약속하지 않는다.

| 지표 | 초기 제안·측정 조건 |
|---|---|
| 일반 목록/상세 API | 모델 호출 없는 요청, 합성 10/50개점 각각 동시 사용자 20에서 p95 ≤ 1초, 5xx < 0.5%. warm/cold를 분리 기록 |
| 자율 작업 착수 | 건강한 공급자·정상 용량에서 p95가 설정된 tick 주기의 2배 이내. 장시간 모델 실행의 완료 지연과 분리 |
| 승인 요청 회복 | staging 일시 실패 해소 뒤 2회 정상 tick 이내 요청 생성 또는 명시적 실패 전이 |
| 사건 가시성 | 정체·영구 실패·미정산·인입 미수신을 2회 관측 주기 내 운영자가 볼 수 있음 |
| Langfuse 조회 | 선택한 OSS 버전에서 합성 trace가 60초 내 조회되는 것을 초기 목표로 측정. 버전상 지연과 수집 결함을 구분하고 목표 확정 |
| 복구 | DB RPO 24시간 이하·RTO 4시간 이하를 초기 검토값으로 두되, 데이터별·고객 계약별 허용 여부를 검토. PITR 선언만으로 충족으로 보지 않음 |
| 개인정보·효과 | 타 tenant 노출 0, 승인 없는 외부 효과 0, 중복 수금/외부 효과 0 |
| 본사 도입 | 대표 매장 기본 데이터가 준비된 조건에서 본사 첫 기준→첫 매장 수행을 1영업일 안에 완료하는지 측정 |

REL-01은 목표가 불합리하면 환경을 무조건 증설하는 대신 병목·비용·고객 영향을 제시해 목표 또는 지원 용량을 재결정한다. 캐시·풀·queue 개선은 실측 병목에만 적용한다.

## 10. 사람의 결정과 외부 선행 조건

### 10.1 결정 대장

| ID | 결정할 내용 | 결정 책임 | 필요한 시점 | 미결 시 가능한 일 |
|---|---|---|---|---|
| D66-01 | 확정 정책 유지: Owner=tenant 전 매장, 매장 지정=매니저/직원, Group·가게 양도 보류. 마지막 관리자 보호는 기존 범위에서 정리 | PM·BE | IAM-03에서 계약·시험 대조 | 재승인 요청 없이 기존 HQ 범위 구현 가능. 새 브랜드 분할·관리주체 양도 요구만 별도 변경 제안 |
| D66-02 | 지원 POS 업체·버전·서명 계약·메뉴 ID·취소/반품 | PM·연동 담당·고객 | POS-02 운영 전환·IMP 시작 전 | 로컬 버전된 계약·오류 보존·격리 구현 |
| D66-03 | 단가·과금 매장 산정일·유예·부가세/청구서·환불·재가입 | PM·FIN | BIL-03/04 실제 수금 전 | 합성 금액의 포트·전이·대사 구현 |
| D66-04 | 월 예산에 포함할 비용, 미확정 예약, 초과 시 중단/유예 기능 | PM·FIN·BE | BUD-01 production 정책 전 | 합성 cap과 동시성·정산 회복 시험 |
| D66-05 | Langfuse OSS 운영 버전·도메인·스토리지·retention·운영자 접근 | SRE·PRIV | OBS-02 실제 구축 전 | OBS-01 배선·합성 span 계약·버전 호환성 조사 |
| D66-06 | PLAN_63 전환 방향을 유지하며 실행 시점·순서, GCP 계정·프로젝트·DNS·메일 확정 | 소유자·SRE | DEP 실제 적용 전 | 현재 기본 조합과 목표 전환의 배포/인증 계약 시험. 방향 자체를 재결정하지 않음 |
| D66-07 | 본사·점주·직원 데이터 귀속·동의 문안·보존·반환·법적 보존 | PRIV·PM·고객 | GOV 실자료 처리 전 | 합성 정책·반출 dry-run·개별 purge 재사용 설계 |
| D66-08 | 지원 채널·담당자·대체 담당자·근무시간·응답 목표·목표 초과 이관·지원 접근권 | CS·PM | SUP-02·파일럿 전 | 문의 경로·권한·상태 모델 구현 |
| D66-09 | LAB-01 독립 전문가 서명, 검토 대상 digest·요율·자격 노출 | 지정 전문가·제품 소유자 | 기존 readiness/배포가 요구하는 시점 | 기술 시험. release_claim과 서명 값을 변경하지 않음 |
| D66-10 | 파일럿 본사/매장·시나리오·계약 범위·측정 기간·지표 분모/출처/필요 관측량·가치/지원/원가 수용 기준·SLO | PM·CS·SRE·고객 | REL-01/03 전, 파일럿 기준은 시작 전 고정 | 합성 리허설·부하 계획 |
| D66-11 | 과거 노출 키 폐기·새 Secret 값·회전 증거 | 자격증명 소유자·SRE | 운영 배포 전 | 이름/권한/전달 경로 검증. 키 값은 문서에 쓰지 않음 |
| D66-12 | PLAN_61의 미결 저작 정보구조·적용/수신 의미·도메인 기준값을 해당 소유자와 확정 | PM·도메인 담당, 법정 값은 적격 검토자 | HQ 저작 화면·해당 기준값 사용 전 | 합성 prototype·M0/M1·현재 상속 계약 구현. 새 법정 수치나 부분 적용 의미를 임의 확정하지 않음 |

미결 항목은 관련 production 작업을 막는다. 다른 독립적인 로컬 구현까지 정지시키는 전역 승인 게이트로 사용하지 않는다. 사용자가 이미 결정한 내용은 다시 묻지 않는다.

### 10.2 기존 보류와의 관계

기존 GCP 접촉/배포·노무 사인오프 보류는 계획 작성이나 보완만으로 해제되지 않는다. 후속 구현 지시에 따른 로컬 진행은 §14.5와 실행 대장에서 관리한다. 외부 작업을 시작할 때는 이미 주어진 권한과 아직 필요한 구체적 대상을 확인한다.

외부 승인이나 값이 필요한 경우에도 로컬 코드·선언·테스트·dry-run·복원 계획을 먼저 구체화해, 담당자가 추상적인 계획이 아닌 실제 변경을 판단하도록 한다.

## 11. 인력·공수·일정 관리

### 11.1 작업 소유권

기존 PLAN_25의 2 FTE 가정은 계획 참고값이며 현재 가용 인력을 측정한 값은 아니다.

- BE-A: RUN·BUD·POS의 도메인/영속성.
- BE/FE-B: IAM·BIL·HQ·IMP·SUP의 제품 API/웹. 범위가 크므로 두 명으로 병렬 완주할 수 있다고 가정하지 않는다.
- SRE: DEP·OBS·REL 복원. 전담이 없으면 BE의 가용 시간이 줄어드는 것으로 공수에 반영한다.
- QA: 독립 반증·실 PG·다역할 웹·배포 실패 주입. 구현자의 자기 확인과 구분한다.
- PM·CS·FIN·PRIV: 각 결정과 인수 조건을 책임진다. 문서 작성이나 에이전트 출력이 사람의 서명을 대체하지 않는다.

에이전트 수는 개발 FTE가 아니다. 여러 구현 에이전트를 쓰더라도 동시 수정 파일은 소유자를 정한다. 특히 composition/parts.py·runtime.py, onboarding.py, finance.py, 공통 feature gate, 배포 workflow, TESTING.md·PLAN_00은 한 묶음의 통합 담당자가 충돌을 조정한다.

### 11.2 초기 공수 범위

아래는 **측정 전의 계획용 대략 범위**다. 구현·국소 시험·해당 문서 동기화를 포함하며 외부 심사/계정 대기·고객 데이터 준비·현장 운영 기간을 포함하지 않는다. 기존 기능 재사용과 P0 재현 결과에 따라 줄거나 늘어난다.

| 묶음 | 개발 인일 범위 | 주요 불확실성 |
|---|---:|---|
| QA | 2~4 | 현 manifest·CI 증거 구조에 흡수 가능한 정도 |
| RUN | 4~8 | checkpoint·approval·queue 트랜잭션 경계 |
| POS | 6~11 | 지원 원천 계약·과거 데이터 교정 가능성 |
| IAM | 5~9 | 조직 경계·이관·마지막 관리자 정책 |
| BIL | 9~16 | 실 수금 계약·대사 API·정책 폭 |
| BUD | 5~9 | runless authority·월 경계·미확정 결과 |
| DEP | 5~9 | 기존 Terraform/bootstrap 소유권·필수 수신 서비스 상태 |
| OBS | 4~8 | OSS 버전·스토리지·운영 형태·업그레이드 필요 여부 |
| HQ | 9~16 | 저작 정보구조·부분 적용 계약 변경 |
| IMP | 8~14 | 실제 지원 POS 수·원천 파일·매핑 예외 |
| SUP | 4~7 | 내부 답변 제품화 또는 외부 지원 연동 |
| GOV | 7~13 | 데이터 권리·보존·반출 범위·역사 복원 한계 |
| REL | 5~9 | staging 구성·복원 재현·인수 실패량 |
| **합계** | **73~133** | 단순 일정 약속으로 사용하지 않음 |

2 FTE가 매주 5일 전부 이 일만 할 수 있다면 단순 나눗셈은 약 7.3~13.3주다. 실제로는 운영/검토·직렬 종속성·외부 대기·전담 SRE 여부가 있으므로 이 값은 납기 예측이 아니다. 예를 들어 집중 가용률 70%만 적용해도 약 10.4~19주가 되며, 실제 임계 경로는 다시 계산해야 한다.

**재산정 시점:** P0 종료, 지원 POS/과금 정책 확정, RUN·POS 첫 PG 회복 시험 종료, P3 UX 검증 종료. 각 시점에 남은 일·재사용된 일·새 발견·대기 시간을 별도로 기록한다.

### 11.3 순서를 바꿀 때의 기준

1. 이미 재현한 무결성·권한·복구 결함은 영업용 화면 추가보다 우선한다.
2. 사람 값이 필요한 작업은 설계·시험을 먼저 진행하고 실제 값/외부 작업만 기다린다.
3. 같은 파일을 바꾸는 작업은 묶되, 하나의 거대 PR로 모든 제품 영역을 합치지 않는다.
4. 첫 도입에서 입증되지 않은 범용성은 만들지 않는다. 지원 원천·고객 조직·상품을 명시적으로 제한한다.
5. 공수를 줄이기 위해 수금·권한·데이터 반환·지원 책임을 제품 밖으로 넘기면 그 운영 방식과 비용도 인수 시험에 포함한다.

## 12. 출시 게이트·증거·중단 기준

### 12.1 게이트별 완료 증거

| Gate | 대상 | 필요 증거 | 판정 책임 |
|---|---|---|---|
| G66-TRUST | POS·권한·유료 자격 | AT-05/08/09, 실 PG·실 API 양성/음성, 데이터 합계·효과 기록 | BE·QA |
| G66-RECOVER | run·승인·외부 효과·수금 복구 | AT-06/07/10, 프로세스 종료·응답 유실·중복 재시도 기록 | BE·QA·FIN |
| G66-DEPLOY | 최초 생성·동일 버전·원복 | DEP-01~04, AT-15, 실제 후보·트래픽·schema/runtime digest | SRE·QA |
| G66-OBS | 자체 호스팅 Langfuse 수신 | AT-14, 올바른 프로젝트 조회·키 회전·금지 속성 검사 | SRE·PRIV |
| G66-HQ | 고객이 직접 도입·작성·운영 | AT-01~04, 실제 역할별 관통·지원 범위 선언 | PM·CS·고객 |
| G66-COMMERCIAL | 반복 수금·계약·월 예산·원가 측정 준비 | 파일럿 전 AT-09~11의 검증 거래 원장·대사·합의된 정책·원가 수집 구조. 실제 고객 지출/수금/노동 실적은 G66-SCALE 후행 증거 | FIN·PM |
| G66-LIFECYCLE | 지원·동의·이탈·복원 | AT-12/13/15, 담당자·반환 manifest·보존/파기 증거 | CS·PRIV·SRE |
| G66-SCALE | 반복 도입·업그레이드·용량·파일럿 성과 | AT-16, 독립 tenant의 도입/공통 업그레이드, 실제 파일럿 실 사용·수금/비용이 D66-10 기준을 충족한 증거 | PM·SRE·FIN |

이 게이트 표는 기존 release/readiness 계약을 대체하지 않는다. 코드·인프라·사람 사인오프·실사용 증거를 합쳐 판단한다. 새로운 게이트를 실제 checker에 연결할 때 기존 게이트와 중복/모순을 검토한다.

### 12.2 게이트 상태

계획 작성 시 위 게이트는 모두 **미검증**이다. 사용할 상태는 다음과 같다.

- not_run: 실행하지 않음.
- failed: 실제 실행에서 불충족.
- blocked: 구체적인 외부 값·권한·환경·결정이 없어 실행 불가.
- passed: 해당 커밋/환경/범위의 증거가 존재.
- superseded: 관련 코드·schema·계약·환경 변경으로 새 증거 필요.

이 상태 이름을 기존 readiness schema에 그대로 추가하라는 지시는 아니다. 실행 증거 대장의 표현이며 실제 구현 시 기존 상태 계약과 매핑한다.

### 12.3 파일럿과 정식 출시

- **유료 파일럿 전:** REL-01/02에서 AT-01~15, 파일럿 규모의 사전 부하와 판매 범위에 필요한 G66-TRUST/RECOVER/DEPLOY/OBS/HQ/COMMERCIAL/LIFECYCLE 및 기존 필수 게이트를 충족한다. 실제 고객 파일럿 실적·AT-16·G66-SCALE은 이 단계의 선행 조건이 아니다. 외부 수금·외부 지원을 선택했다면 검증 거래/지원 사건과 실제 운영 절차의 증거로 판정하며 자동 기능이 있다고 표시하지 않는다.
- **정식 확대 전:** 파일럿 결과와 G66-SCALE, 고객사별 반복 도입·장애복구·원가를 추가 확인한다.
- 특정 기능을 제외하려면 기능 화면·API·자동 실행·계약·문서·게이트가 같은 범위를 말해야 한다. 제외 결정은 테스트 skip으로 표현하지 않는다.

외부 수금·수동 대사는 BIL-03/04와 AT-10의 자동 면제가 아니다. 자동 반복청구를 제외하는 상품을 선택한다면 위 범위 변경 절차로 계약·원장 기록 주체·사용권 전이·대사·연체/환불 절차와 관련 작업·게이트의 수용 조건을 함께 갱신한다. 그 변경 전에는 §5.4의 BIL 선행 조건이 그대로 적용된다.

### 12.4 즉시 중단·확대 보류 조건

| 관찰 | 즉시 조치 | 재개 증거 |
|---|---|---|
| 타 tenant 노출·승인 없는 효과·권한 회수 실패 | 영향 범위 기능/연결 중지, 증거 보존·담당자 이관 | 원인·노출 범위·회수·회귀 결과 |
| 매출 오염·중복 수금/효과 | 신규 반영/집행 제한, 원천 대사, 고객별 영향 확인 | 교정 manifest·provider 대사·중복 방지 검증 |
| 승인 orphan·일반 pending 정체 재발 | 해당 작업의 자동 재집행을 무작정 반복하지 않고 회복 절차로 전환 | 동일 checkpoint/요청의 안전한 회복과 후속 작업 진행 |
| trace 수신 미확인·관측 인증 실패 | 후보 승격 보류, 운영 계약에 따라 기능 제한/관측 복구 | 실제 자체 호스팅 프로젝트 수신 |
| 배포 복구 실패·DB 호환성 불명확 | 확대 중지, 기존 승인된 복구 또는 forward fix 절차 | 서비스·데이터·외부 효과 정합성 |
| 문의/반환 요청이 담당자 없이 방치 | 신규 도입 확대 중지, 수동 책임자 지정 | 실제 사건 종결·처리시간·후속 재발 방지 |

## 13. 위험·대응·설계 결정

### 13.1 사전 실패 가정

| 실패 가정 | 조기 신호 | 예방·대응 |
|---|---|---|
| 새 POS 검증을 붙였지만 구 서명 fallback이 남아 같은 판매가 두 번 들어간다 | contract_version 없는 연결·미확정 원천 ID·원천 합계 차이 | POS-02의 연결별 전환·구 계약 종료, POS-04 대사 |
| 체크포인트 문제를 고치면서 모든 pending을 재실행해 승인/효과가 중복된다 | 승인 없는 resume·completed 후 호출 수 증가 | RUN-01/02의 상태별 양성/음성 시험, 실제 PG·provider receipt 대조 |
| 결제 타임아웃을 실패로 처리해 다음 주기에 다시 청구한다 | 미확정 상태 부재·provider 조회 없이 재charge | BIL-02/03 작업 원장·멱등·미확정 대사 |
| 자체 호스팅이라 인증을 생략하거나 로컬 예제 키를 운영에 복사한다 | 키 출처 불명·Secret 값이 state/로그에 존재 | OBS-01 환경별 키 공급, OBS-03 거부/수신 대조, OBS-04 회전 |
| 본사 예외 설정이 고객별 코드 포크로 늘어난다 | 같은 기능의 고객명 분기·수동 SQL·업그레이드 실패 증가 | HQ/IMP의 설정·매핑·코드변경 분류와 공통 계약 회귀 |
| 데이터 삭제 후 복원에서 개인정보가 다시 살아난다 | purge 대장과 복원 데이터 불일치 | GOV-03의 삭제 이력·복원 후 재삭제, REL-02 리허설 |

### 13.2 주요 설계 결정 기록

| 결정 | 선택 | 대안과 판단 | 결과·후속 |
|---|---|---|---|
| 관측 배포 | Langfuse OSS 자체 호스팅 + 프로젝트 키 인증 | Cloud 전환은 사용자 확정 조건과 불일치. 인증 제거는 프로젝트 접근 경계를 잃음 | OBS 전체, 실제 운영비·백업 책임 포함 |
| 실행 복구 | 현재 framework/ports/queue를 보강 | 자체 agent loop·임의 JSON parser·무조건 재실행은 기존 계약과 충돌 | RUN, installed API·실 PG 검증 |
| 고객별 차이 | 기존 version/override + 검토된 mapping | 고객별 코드 포크는 업그레이드·지원 비용 증가 | HQ/IMP, 첫 지원 범위부터 검증 |
| 출시 판단 | 고객 여정·효과·실 배포 증거 | 테스트 수 또는 gap 센서 GREEN만으로는 범위가 부족 | QA/REL, commit/환경별 증거 |
| 수금·권한 | 등록·수금·사용권을 명시적으로 연결 | 카드 등록=유료 사용권 또는 UI 잠금만으로 대체하면 현재 결함 유지 | BIL, 직접 API·응답 유실·취소 경합 시험 |
| 데이터 생명주기 | 현재 상태와 사건 이력·반환/파기 결과 구분 | 모든 것을 append-only로 복제하거나 구독 해지 시 일괄 삭제하는 방식 모두 범위가 과함 | GOV, 목적별 최소 사건과 기존 purge 재사용 |

새 상태·테이블·서비스가 필요한지는 각 작업의 RED와 기존 계약 조사 후 결정한다. 이 계획은 45개 작업 각각에 새 추상화나 서비스를 만들라는 지시가 아니다.

## 14. 인계·문서 검증 기록

### 14.1 구현 작업 인계 양식

각 작업의 PR/실행 기록은 다음 항목을 포함한다.

~~~text
작업 ID / 근거 E-ID:
현재 commit / 실제 소유 PLAN:
해결할 고객 사건:
수정할 파일·계약 / 수정하지 않을 인접 범위:
RED 명령·결과:
GREEN 및 영향 회귀 명령·결과:
실제 PG·브라우저·외부 경로 검증 여부:
migration·복구·재처리 방법:
관측 이벤트·증거 경로:
남은 결정·환경·사람 게이트:
독립 검토 결과:
PLAN_00 / 소유 PLAN / TESTING 동기화:
~~~

### 14.2 문서 관리

- 정본은 본 문서다. .omx/plans의 대응 파일은 정본 링크만 담는다.
- PLAN_00 §1.1에 PLAN_66을 등재한다. 기존 PLAN_62/63/65 등의 상태를 이 문서 작성만으로 변경하지 않는다.
- 모든 작업은 미착수로 시작한다. 완료 체크는 실제 검증 증거와 함께만 바꾼다.
- 신규 테스트 파일명은 제안이다. 구현 시 기존 시험에 흡수하면 작업의 증거 경로를 실제 파일로 바꾼다.
- 기각된 리뷰 주장을 다시 작업으로 되살리지 않는다. 새 증거가 있으면 변경 이유와 영향 범위를 기록한다.

### 14.3 이번 문서 작성의 검증

문서 작성 이후 아래를 확인하고 실제 결과를 이 절에 기록한다.

- 파일·앵커 링크, 근거 경로의 존재.
- 작업 ID 45개 중복·누락, 13개 묶음·7개 Phase·16개 AT·8개 Gate 정합성.
- 계획 상태와 PLAN_00 행 상태 일치. 최초 Proposed에서 사용자 구현 지시 후 Accepted로 전환.
- 기존 계획 레지스트리 센서와 변경 diff.
- 독립 검토에서 발견한 모호한 의존성·게이트·과장 주장 보완.

현재 이 절의 항목은 문서 검증 절차이며, 제품 보강 구현이나 출시 게이트 통과의 증거가 아니다.

### 14.4 2026-09-09 문서 검증 결과

| 검증 | 실제 결과 | 범위·한계 |
|---|---|---|
| 기존 계획 레지스트리 센서 | test/harness/test_plans_are_registered.py — 11 passed | 계획 등재·상태·표의 정합성. 제품 기능 검증 아님 |
| 파일·목차 링크 | 링크 대상 파일 및 목차 앵커 확인, 누락 0 | 외부 문서는 §2의 공식 출처를 조회했으며 나머지 로컬 링크는 파일 존재 검사 |
| 작업·실행 대장 | 상세 정의 45개와 대장 45개 일치, 중복·미정의 참조 0 | 의미상 선행 조건은 독립 검토와 함께 평가 |
| 의존 그래프 | 45개 작업 위상 정렬 성공, 순환 0, 후행 Phase 의존 0 | 외부 대기 시간이나 실제 실행 시간을 증명하지 않음 |
| 구조 | 7개 Phase·13묶음·16개 AT·8개 Gate·12개 결정 항목 확인 | 결정 대장의 확정 조건과 미결 값은 각각 구분 |
| 독립 계획 검토 1차 | REVISE: 필수 3건·선택 1건 | 읽기 검토. 코드 수정·제품 테스트·외부 실행 없음 |
| 독립 계획 검토 2차 | APPROVE: 지정한 수정 범위의 잔여 중대 문제 없음 | 완성된 제품이나 실제 운영 게이트의 승인이 아님 |
| 변경 검사 | git diff --check 통과 | 소스·실행 설정 변경 없음. PLAN_00의 새 행과 본 문서, 로컬 정본 링크 작성 |

**독립 검토 반영 사항**

1. REL-01의 파일럿 전 증거와 REL-03·AT-16·G66-SCALE의 파일럿 이후 증거를 분리했다.
2. Owner=tenant 전 매장, Group·가게 양도 보류를 확정 정책으로 복구했다. GOV의 자료 인계와 보류된 관리주체 양도를 구분했다.
3. 청구 worker 간 중복 외에 실제 charge의 전송 전/후 해지·폐점·늦은 성공 경합을 BIL-03/04·AT-10에 추가했다.
4. AT-06에서 일회성 오류의 성공 재개와 비재시도 오류의 실패 종결을 구분했다.
5. 45개 작업의 담당·선행·외부 조건 대장을 추가하고, BUD-03의 측정 준비와 실제 고객 재무 실적의 시점을 구분했다.
6. PLAN_63의 이미 정해진 전환 방향을 재결정 대상으로 만들지 않도록 문구를 고쳤다.

위 검증 표는 계획 작성 당시의 문서 검증 기록이다. 이후 로컬 변경이 생긴 현재 작업 트리 전체에 대해 소스 미변경이나 전 작업 미착수를 주장하는 기록이 아니다. 출시 게이트는 여전히 미검증이다.

### 14.5 후속 로컬 작업과 계획 기준선의 구분

2026-09-09 사용자 구현 지시에 따라 작업을 진행 중이다. 개별 작업의 완료 증거와 전체 45개 작업의 상태는 [실행 대장](../release/plan66/implementation-status.json)이 기록한다. §3의 결함 근거와 줄 번호는 상단 기준 커밋에서의 리뷰 기록이며 후속 수정본의 줄 번호와 다를 수 있다.

| 작업 | 확인한 로컬 변경 범위 | 현재 증거·남은 확인 |
|---|---|---|
| QA-01 | JUnit 매개변수 결과의 최악 상태 보존 | 국소 완료. manifest·레지스트리 포함 36 passed, 관련 정적 검사·독립 검토, 소스 해시를 실행 대장에 기록 |
| QA-02 | 25개 리뷰 근거의 코드 결함·제품 공백·운영 미입증 분류 | 국소 완료. [분류 기록](../release/plan66/review-evidence.md)과 JSON inventory에 실제 부재 센서·양성 완료 증거·한계를 연결. 제품 결함의 해결이나 QA-03의 출시 판정을 대신하지 않음 |
| RUN-01 | checkpoint 재개·동기 저장·저장 중 프로세스 종료·불가역 손상 실패 종결 | 7,471 passed clean-full 및 실제 PG recovery 증거. 운영 후보·외부 효과·최종 독립 검토는 남음 |
| RUN-02 | staging 오류 보존·기존 orphan 재큐잉·canonical 승인/nonce ack 연결 | 7,471 passed clean-full 및 staging/crash/ack PG 증거. 운영 후보·외부 효과·최종 독립 검토는 남음 |
| POS-01 | 엄격한 숫자·행/합계 검증, 최초 JSON 파싱부터 Decimal 보존, 422와 무저장 | 국소 완료. POS PG 19 passed·공급자 계정 라이브 스모크 1 skipped, 관련 단위 299 passed 보고와 독립 검토·4소스 정적 검사 기록. 공급자 계약 의미와 품질 집계는 POS-02/03·D66-02로 유지 |
| POS-02 | v2 signed envelope·legacy 전환 상태·source row binding | POS webhook PG 13 passed, security/migration/normalization unit 및 clean-full 통과. 실제 업체 서명·전환 runbook·취소/반품은 D66-02/POS-03/04가 소유 |
| IAM-01 | 소속 종료 writer·중복 grant 회수·마지막 관리자 보호·종료 전 초대 차단·역할 변경 | role/claim PG 33 + multiprojection 7 passed, member-role live 3 passed, clean-full 통과. 외부 provider claim과 CS 인수는 IAM-02/03 후행 |
| IAM-02 | active membership 기반 provider claim sync와 초대 수락 token refresh | role/claim PG·web full·claim sync rollback/ambiguity/multiprojection 통과. 실제 Identity Platform/Supabase 왕복과 초대 live refresh는 남음 |
| IAM-03 | owner/hq tenant-wide, manager/staff/auditor store-bound, Group/brand/tenant transfer 명시적 보류를 계약·API 시험에 반영 | `iam03-roster-final.xml` 13 passed + `test_iam03_scope_policy.py` 11 passed | 확정된 조직 범위의 local 증거. 새로운 양수도/그룹 기능과 외부 rollout은 범위 밖 |
| BIL-01 | F05/F06 서버 entitlement enforcement | grants PG 24 passed 및 clean-full 통과. frontend entitlement·dossier enqueue 경계와 provider lifecycle은 BIL-02~04 후행 |
| BIL-02 | durable subscription operation ledger·revision/CAS·cancel 선반영·늦은 provider key 회수 | subscription/onboarding PG 29 passed 및 clean-full 통과. 실제 수금·가격·세금·환불/credit 정책은 BIL-03/04 후행 |
| BIL-03 | recurring charge intent/result ledger·worker lease·UNKNOWN query-first recovery·inactive NOT_SENT | 공유 PG 9 passed, focused commercial unit 41 passed, ruff/format/mypy 통과 | opaque amount/plan reference만 고정했다. 실제 provider 계정·가격·세금·청구서·유예·환불/credit은 BIL-04/D66-03 후행 |
| BUD-01 | run/runless가 공유하는 tenant·KST 월 예산 reservation과 atomic cap admission | `bud01-pg-final.xml` 28 passed, ruff/format/mypy 통과 | UNKNOWN queue·provider 결과 대사·운영 알림은 BUD-02에 연결 |
| BUD-02 | provider/settlement UNKNOWN queue·원래 월 귀속·bounded usage·retry/exactly-once 정산 | 공유 PG bundle 32 passed, focused commercial unit 41 passed, ruff/format/mypy 통과 | 운영 알림 전달·provider 청구 대사·계약별 원가는 BUD-03/D66-04 후행 |
| POS-04 | create_app production wiring·append-only backfill/correction·source/correction link·read model | 공유 PG 6 passed, focused unit/static 통과, migration 0114 적용 | 업체별 취소/반품 의미·보존/반환·실제 장애 대사는 D66-02/07 및 GOV/SRE 후행 |
| BIL-04 | 명시적 policy revision·효력기간·매장 lifecycle event·기간별 immutable roster/amount snapshot을 BIL-03 입력으로 연결 | `.omx/plan66/bil04-policy-pg-shared.xml` 3 passed, `bil04-policy-unit.xml` 8 passed, migration 0115 적용, ruff/format/mypy 통과 | 숫자 단가·세금·청구서·유예·환불/credit·provider 의미는 D66-03에서 PM/FIN이 확정하기 전까지 계산하지 않음 |
| OBS-01/02 | 자체 호스팅 Langfuse OSS project key/server secret 분리, private key Secret Manager binding, public key variable, web/worker와 의존 이미지 explicit version pin | `.omx/plan66/obs01-02-focused.xml` 21 passed; `docker compose config --quiet`, `terraform fmt -check` 통과 | 실제 key 발급·회전·폐기, 운영 digest·저장/백업·복원과 trace ingest/query는 OBS-03/04 외부 staging 후행 |
| DEP-02 | API·tick worker 후보를 같은 image digest·`SERVICE_VERSION`·runtime manifest로 함께 배포하고 Scheduler/active tick을 worker URL로 결속. API·worker·Scheduler 복구 상태를 같은 snapshot으로 보존. worker `internal` ingress는 VPC 임시 Job이 scheduler OIDC로 candidate/active `/readyz`·`/tick`를 확인 | `test_release_target_reachability.py`·기존 deploy/parity/bootstrap 센서 **48 passed**; workflow YAML parse·두 restore script `bash -n` 통과, 내부 smoke script ruff/mypy 통과 | 실제 Cloud Run candidate digest·Scheduler/Job 도달성·IAM·staging smoke는 실행하지 않음. G66-DEPLOY/DEP-04 외부 증거 필요 |
| DEP-03 | 웹 candidate 전 traffic/IAM snapshot과 artifact 보존, promotion 실패·취소 시 finalizer로 기존 traffic/tag/IAM 복원·candidate 삭제 | `test_web_rollback_paths.py` **6 passed**; fake gcloud + bounded jq shim의 성공/traffic 실패(exit 70) 실행 통과 | 실제 staging traffic 전환·취소·복원 시간 측정은 실행하지 않음. G66-DEPLOY 외부 증거 필요 |

이 표는 진행 요약이며 원 실행 증거·해시·독립 검토·미완 사항은 실행 대장에서 확인한다. 국소 작업 완료를 상용 출시 게이트 통과로 해석하지 않는다. 실제 작업 종료 시 §14.1의 기록을 채우고 PLAN_00·해당 계약·시험 정본을 함께 갱신한다.

**최종 독립 문서 검토:** READY, 중대 계획 누락 없음. 조직 경계의 재결정 표현을 제거하고, AT-16을 REL-03에 연결하며, REL-01의 완료 선행에 REL-02를 명시하고, 초기 기준선과 후속 작업 상태를 분리했다. 이 판정은 제품 구현이나 출시 승인에 해당하지 않는다.

**최종 변경 후 재검증:** `uv run --frozen --no-sync pytest test/harness/test_plans_are_registered.py -o addopts='--strict-markers' -q --tb=short -p no:cacheprovider` — **11 passed**. 문서 검사에서 상세 정의·대장 45개 일치, 7 Phase·13묶음·16 AT·8 Gate, 의존 그래프 순환/후행 Phase 의존 없음, 로컬 파일·목차 링크 누락 없음, PLAN_00 상태 일치를 확인했다. 제품 회귀·실 PG·브라우저·외부 운영 검증을 이 결과에 포함하지 않는다.

### 14.6 상세 보강 및 Langfuse 재확인 — 2026-09-09

기존 9관점 리뷰를 다시 실행한 기록이 아니다. 이번 문서 보완은 고객사 도입·운영 인수, 작업 의존성·수용 기준, Langfuse 로컬 배선의 세 독립 검토와 공식 Langfuse 문서 확인을 거쳤다.

**반영한 보완**

1. IMP-04에 고객별 제품·설정·연동·데이터·지원·상업 범위·업그레이드 책임을 담는 납품 명세를 추가했다. 명세 작성과 후행 운영 증거 확보의 완료 시점을 구분했다.
2. REL-03·AT-16에 두 번째 독립 tenant의 반복 도입과 공통 버전 업그레이드를 추가했다. 합성 증거와 실제 고객 실적을 구분하며 두 번째 유료 고객 확보를 새 선행 조건으로 만들지 않았다.
3. GOV-02/03·AT-13에 이탈 효력시각, 신규 작업 차단, 진행/미확정 결과 대사, 최종/정정 manifest, 공유 연결 보호를 명시했다.
4. SUP-03에 구현에 참여하지 않은 CS의 실제 인수 시험을 추가하고 D66-08에 대체 담당자·응답 목표 초과 이관을 연결했다.
5. D66-10·G66-SCALE에 파일럿 시작 전 지표·관측량·수용 기준 확정과 미달 시 확대 보류를 명시했다. 외부 수금을 선택해도 자동 반복청구 작업이 묵시적으로 면제되지 않게 했다.
6. QA-03→QA-01, SUP-01→IAM-02, GOV-02→RUN-03/POS-03/BIL-04의 완료 의존성을 실행 대장과 동기화했다.
7. POS-01의 기술적 숫자 보존과 POS-03의 업체별 취소/반품·집계 의미 검증의 책임을 분리했다. 기존 원천 계약 검증을 삭제하거나 출시 조건에서 면제하지 않았다.
8. Langfuse 프로젝트 키·서버 비밀·모델 키·라이선스를 구분하고, 현재 public key 공급 위치·수동 OTLP 헤더 우선 예외·최종 trace endpoint 경로를 설명했다. 자체 호스팅 프로젝트에서 발급한다는 공식 근거를 재확인했다.

| 검증 | 이번 실행 결과 | 한계 |
|---|---|---|
| 문서·대장 일치 | 45개 작업의 phase·책임·선행·외부 조건 일치 | 구현 완료 판정 아님 |
| 구조·연결 | 7 Phase·13묶음·16 AT·8 Gate, 로컬 링크·목차 앵커 누락 0 | 외부 운영 수신 증거 아님 |
| 의존관계 | 87개 의존선, 순환·후행 Phase 의존 0, REL-03까지 전체 45개 작업 연결 | 일정·공수 실측 아님 |
| 계획 레지스트리 | 위와 같은 pytest 명령 — **11 passed in 0.17s** | 계획 등록 센서만 실행 |
| 독립 검토 | 기존 지적 해결 확인. 최종 지적한 IMP-04와 REL-03의 의미상 순환을 완료 시점 문장으로 해소 | 제품 인수·출시 승인 아님 |
| 변경 검사 | git diff --check 통과 | 기존 소스 작업의 기능 회귀를 재실행한 결과 아님 |

이번 보완은 계획과 실행 대장의 조건을 갱신했다. 기존 작업 상태·게이트 상태를 승격하지 않았으며 새 소스 구현·실제 배포·키 발급/회전은 수행하지 않았다. 공식 문서의 현재 버전과 레포의 v3 선언 차이는 §2.6의 호환성 검증 대상으로 유지한다.

### 14.7 구현 진행 증거 — 2026-09-09

사용자의 구현 지시에 따라 계획의 선행 작업을 실제 코드·로컬 PostgreSQL·브라우저에서 진행했다. 아래 수치는 특정 작업 범위의 증거이며, 실제 고객·외부 공급자·GCP staging 증거와 출시 게이트 통과를 뜻하지 않는다.

| 작업 | 이번 진행 | 증거 | 남은 경계 |
|---|---|---|---|
| RUN-01/02 | 체크포인트 저장 전/후 종료, orphan·승인 응답 유실·lease 회수와 typed retry를 보강 | `backend-seven-repair-final.xml` 7 passed, 최종 clean-full `backend-final-clean.xml` 7,471 passed/40 skipped | local full regression은 green. 운영 candidate·외부 효과·독립 최종 검토와 rollback evidence는 별도 |
| RUN-03 | outer retry의 시도 수·backoff·실패 격리와 scheduler opportunity fairness 센서를 추가 | `retry-fairness-final.xml` 12 passed | 60초 처리 창의 합성 fairness bound만 검증. 실제 quota·트래픽·SLO는 DEP/QA에서 확인 |
| IAM-01/02 | 소속 종료·역할 변경·현재 grant projection·user-scope provider claim sync와 웹 토큰 refresh 경로를 보강 | `iam02-role-claim-final.xml` 33 passed, `claim-sync-multiprojection-final.xml` 7 passed, role/member live 3 passed, `web/components/InviteAccept.test.tsx` 포함 focused 28 passed | 실제 Identity Platform/Supabase provider 왕복, 초대 수락 live refresh, CS 인수는 남음. 다중 active grant는 유효 projection을 우선하고 그 외 모호하면 fail-closed |
| IAM-03 | 확정된 역할·매장 범위를 owner/HQ·manager/staff/auditor API·명부 시험으로 고정하고 Group/brand/tenant transfer payload를 거부 | `iam03-roster-final.xml` 13 passed, `test_iam03_scope_policy.py` 11 passed | 기존 조직 결정의 local 검증 완료. 새로운 관리주체 양도·그룹 기능은 별도 변경 제안으로 남음 |
| BIL-01 | F05 유료 기능과 F06 dossier 준비/연구/쓰기 경로에 서버 entitlement gate를 연결 | `grants-pg-final.xml` 24 passed 및 기존 finance/margin PG 증거 | 실제 결제 provider·프론트 BillingPanel·수금 원장과 dossier enqueue 전 admission 경계는 BIL-02~04에서 완료해야 함 |
| BIL-02 | 등록·결제수단·취소 intent를 provider 호출 전에 durable ledger에 기록하고 revision/operation_id CAS로 늦은 응답을 격리 | `bil02-pg-final.xml` 29 passed, 관련 unit·ruff·mypy 통과 | 가격·세금·반복 charge·환불/credit과 실제 결제 provider 결과조회는 D66-03 및 BIL-03/04의 외부 정책·연동 증거 필요 |
| BUD-01 | run/runless 공통 tenant·KST 월 reservation, advisory-lock cap, retry/cancelled run admission | `bud01-pg-final.xml` 28 passed, ruff/format/mypy 통과 | 미확정 비용 환입·결과 대사·알림은 BUD-02 후행 |
| POS-01 | Decimal/정수 보존, 행·합계 검증, 422 무저장과 credential transport를 적용 | 기존 POS PG 19 passed, provider credential smoke 1 skipped | 업체별 계약·취소/반품·전환은 POS-02/03 및 D66-02의 외부 계약 증거 필요 |
| POS-02 | v2 서명 봉투에서 연결·tenant·매장·event/time·source row를 함께 인증하고 legacy 연결은 명시적 전환 전 차단 | `pos02-pg-final.xml` 13 passed, security/migration·normalization unit 통과 | 현재 구현은 local HMAC 경계다. 업체별 서명 알고리즘·전환 runbook·취소/반품/대사는 D66-02 및 POS-03/04에 남음 |
| DEP-01 | outer retry 0108을 live DB에 적용하고 Knowledge Plane fresh DB의 pgcrypto 선행 migration을 추가 | `.omx/plan66/live-migrate-0108.log`, `backend-failure-repair-complete.xml` 66 passed, final clean-full 7,471 passed/40 skipped | POS/BIL 추가 migration의 local fresh 적용은 PG suite에서 확인했지만, GCP candidate·digest·secret·rollback은 미완료 |

이번 진행에서 **완료**로 승격한 것은 실행 대장의 국소 작업과 그 범위의 증거뿐이다. 최종 clean-full은 local backend regression의 green을 증명하지만 고객 파일럿이나 외부 rollout을 승인하지 않는다. IAM-02는 백엔드 claim sync가 통합됐어도 실제 provider 왕복과 초대 수락 브라우저 refresh가 남아 `in_progress`를 유지한다. Langfuse는 OSS 자체 호스팅 프로젝트 키 인증을 전제로 하며, Cloud 구독이나 Enterprise license를 전제로 하지 않는다. 다만 실제 OBS-01~04 수신·회전·금지 속성 검증은 아직 실행하지 않았다.

**최종 clean-full 재검증(2026-09-10):** `uv run --frozen --no-sync pytest -o addopts='--strict-markers' -q --tb=short -p no:cacheprovider --junitxml=.omx/plan66/backend-final-clean.xml` — **7,471 passed, 40 skipped, 9 warnings; failures=0, errors=0**. 전체 local backend 회귀는 green이지만, 이 결과로 G66 게이트나 외부 운영 증거를 승격하지 않는다.

### 14.8 후속 구현 증거 — 2026-09-10

새로 통합한 BIL-03·BIL-04·BUD-02·POS-04와 OBS-01/02 배포 계약은 공용 PostgreSQL·정적 배포 센서에서 각 작업의 수용 경계를 실행했다. 이 결과는 2026-09-09의 clean-full 이전 코드 기준을 대체하지 않으며, 아래 변경 후에는 최종 clean-full을 다시 실행해야 한다.

| 작업 | 구현 결과 | 국소 증거 | 남은 경계 |
|---|---|---|---|
| BIL-03 | tenant·billing period·subscription revision을 고정한 charge intent/result 원장, worker lease, provider timeout UNKNOWN, query-first reconcile, inactive subscription NOT_SENT를 연결 | `.omx/plan66/bil03-recurring-shared.xml` 9 passed; `.omx/plan66/commercial-new-units.xml` 41 passed; migration `0113_billing_charges.sql`; ruff/format/mypy 통과 | `amount_ref`는 정책 참조일 뿐 숫자 가격·세금·청구서·유예·환불/credit이 아니다. 실제 Toss 계정·charge/query 계약과 scheduler는 BIL-04/D66-03 후행 |
| BUD-02 | run/runless provider·settlement UNKNOWN을 원래 KST 예약 월에 묶고 bounded usage만 queue에 저장, retry와 exactly-once source/monthly settlement를 적용 | `.omx/plan66/bud02-shared-bundle.xml` 32 passed; focused unit/static 통과; migration `0112_model_budget_reconciliation.sql` | queue `pending()`은 운영 조회 원장이다. 알림 전달, provider 청구 대사, 계약별 도입/지원 원가는 BUD-03/D66-04 후행 |
| POS-04 | `create_app` builder/router wiring, owner/HQ write와 operations read 권한, ready/pending/quarantined 상태 분기, 원본 보존·수동 보정 append·source/correction link·idempotency를 연결 | `.omx/plan66/pos04-pg-shared.xml` 6 passed; `test/unit/api/test_pos_reconciliation.py` 포함 focused unit 41 passed; migration `0114_pos_reconciliation.sql`; ruff/format/mypy 통과 | 업체별 서명·취소/반품 의미, 보존·반환·이탈 효력시각, 10분 장애 후 실제 원천 대사는 D66-02/07·GOV/SRE와 외부 staging 후행 |
| BIL-04 | 정책 revision·효력기간·store lifecycle event와 기간별 immutable roster/amount snapshot을 만들고 BIL-03 request로 변환 | `.omx/plan66/bil04-policy-pg-shared.xml` 3 passed; `.omx/plan66/bil04-policy-unit.xml` 8 passed; migration `0115_billing_policy_snapshots.sql`; ruff/format/mypy 통과 | 숫자 가격·세금·청구서·유예·환불/credit·provider 호출은 D66-03/PM·FIN 확정 전까지 수행하지 않음 |
| OBS-01/02 | Langfuse OSS 자체 호스팅 key 분리·Secret Manager/private key binding·public variable·explicit image version pin과 운영 preflight를 연결 | `.omx/plan66/obs01-02-focused.xml` 21 passed; compose config와 terraform fmt 통과 | 실제 project key 발급·OTLP 수신/조회·회전/폐기·retention·backup/restore는 OBS-03/04 외부 staging 후행 |
| BUD-03 | immutable 원가 증빙·명시적 배부·계약/월별 replayable 원가표를 만들고 모델 추정·공급자 인보이스·고객 수금·도입/지원 노동·공헌이익을 분리 | `.omx/plan66/bud03-cost-pg-shared-final.xml` 3 passed; `.omx/plan66/bud03-cost-unit-final.xml` 6 passed; migration `0116_commercial_cost_evidence.sql`; ruff/format/mypy 통과 | 실제 고객 인보이스·공급자 정산·승인 원가율/근무기록·세금/환불/credit·파일럿 공헌이익은 FIN/PM 및 REL-03 후행 |
| DEP-02 | API와 tick worker를 동일 digest·SERVICE_VERSION·runtime manifest 후보로 묶고 worker URL 기반 Scheduler/tick smoke와 API·worker·Scheduler 복원을 연결 | 배포 focused `.omx/plan66/dep02-03-focused.xml` 47 passed; GitHub variable coverage 7 passed; workflow YAML/bash -n/ruff/format/mypy 통과 | 실제 GCP candidate·traffic/IAM/Secret Manager 승격과 staging 복원 시간은 DEP-01/04 및 외부 실행 후행 |
| DEP-03 | 웹 후보 mutation 전에 snapshot을 보존하고 후보·승격 실패/취소 finalizer에서 traffic/IAM 복원·후보 삭제를 수행 | `.omx/plan66/dep03-web-rollback-local.xml` 6 passed; fake gcloud success/traffic failure(exit 70) 포함 | 실제 staging Cloud Run 전환·취소·복원 시간은 외부 실행 후행 |
| GOV-01~03 | 승인된 동의 문안 digest/reference와 불변 사건·projection, 매장 이탈 manifest/write fence, legal hold·purge·reconciliation·tombstone 복원을 연결 | `.omx/plan66/gov-lifecycle-pg-final.xml` 4 passed; governance pure/API unit 7 passed; migration `0117_governance_lifecycle.sql`; ruff/mypy 통과 | 실제 법무 문안·보존기간·외부 object/KP/trace/backup 물리 파기·복원 후 재삭제는 PRIV/SRE 외부 인수 후행 |
| SUP-01~03 | 역할에서 서버가 수신 대상을 결정하고 durable case/event/message와 CAS lifecycle(received→assigned→answered→customer_confirmed→closed), 웹 상세·CS 인계서를 연결 | `.omx/plan66/sup-lifecycle-pg-current.xml` 2 passed; support-inquiry web unit 21 passed; migration `0118_support_inquiry_lifecycle.sql` | 외부 티켓 수신자·on-call·응답 SLO·실제 escalation은 D66-08/CS 결정 후행 |
| OBS-03/04 | 합성 OTLP 전송의 accepted/received/query_verified를 분리한 self-host probe와 redacted evidence, key rotation·retention·권한·backup/restore·upgrade 런북을 연결 | `.omx/plan66/obs03-04-focused.xml` 21 passed; `scripts/checks/smoke_langfuse_delivery.py`; `docs/operations/LANGFUSE_SELFHOST_OBSERVABILITY_RUNBOOK.md`; ruff/format/mypy 통과 | 실제 Langfuse OSS staging 수신·조회·키 폐기·보존 삭제·스토리지 복원·업그레이드는 외부 SRE/PRIV 인수 후행 |

이번 묶음에서 append-only 테이블의 기존 작업 조회는 `FOR UPDATE`를 사용하지 않는다. app 역할에 UPDATE 권한을 넓히지 않고 tenant/idempotency key별 transaction advisory lock으로 check/insert를 직렬화한다. `create_app`에 서비스가 주입된 통합 시험으로 수동 router 중복 등록에 의한 503 그림자도 제거했다.

BUD-03 원가표는 현재 KRW 단일 통화 입력을 전제로 하며 통화가 섞이면 합산하지 않고 검증 오류로 닫힌다. 다중 통화 고객을 판매 범위에 포함하려면 D66-03/FIN에서 환율 기준시각·환산 원장·반올림 정책을 먼저 확정한다.

### 14.9 완료 판정 정정 후 보강 검증 — 2026-09-10

17개 완료 판정 철회 이후 실제 원가 CLI·배부 version/출처, 결제 직전 lifecycle 판정·재시도, 동의 기존 고객 업그레이드·실제 BFF→HTTP→PG 경로, 파기 효과/영수증과 부모 요청 범위의 보존 경합을 보강했다. 수정 내용·실패 기록·제한은 [수정 검증 기록](../release/plan66/repair-verification-20260910.md)을 따른다.

동결한 후보에서 전체 backend는 **7,700 passed / 39 skipped / failures=0 / errors=0**(coverage 89.6%), 별도 security는 **845 passed / skipped=0 / failures=0 / errors=0**다. 3,602개 파일과 Git 상태의 동일성을 검사 전후 확인했다. 이 수치가 §14.7~14.8의 이전 전체 검사 대신 현재 **보강 묶음**의 회귀 증거다. 그 후 별도 후보에서 개발하는 HQ 작성·검토·발행과 지원 화면 변경은 포함하지 않는다.

국소 완료 수치와 전체 수용 조건을 구분하며, 이번 회귀 통과로 작업이나 8개 출시 게이트를 완료 처리하지 않았다. 실제 GCP rollout·시크릿 회전·외부 인수의 기존 보류를 유지하고 나머지 구현을 계속한다.

### 14.10 본사 첫 발행과 지원 화면 통합 — 2026-09-10

`/ops/standards`에서 수기 초안→검토→첫 v1 발행→두 매장 유효 기준·digest 확인→재진입/새로고침 복구를 실제 브라우저·BFF·HTTP·PG로 통과시켰다. 초기화부터 5회 반복한 결과도 모두 통과했다. HQ-01은 첫 발행 범위를 구현했으며 기존 기준 개정/매장 예외 저작 등이 남아 `in_progress`다. HQ-02 수신함/확인은 별도 후보에서 구현 중이다.

지원 화면의 원래 요청 보존·실제 영수증 확인·매장 전환·모바일 버튼 가림과 구 동의 표면의 철회/재동의 계약을 보강했다. 지원 7개 흐름 × 5회와 주변 10개 흐름이 fixture 브라우저에서 통과했다. 실제 플랫폼 담당·독립 CS 운영 인수는 여전히 남아 있다.

통합 웹 게이트는 **2,373 passed / 6 skipped**, 타입·lint·mock guard·모바일 61·OpenAPI 일치와 프로덕션 빌드가 통과했다. 통합 backend 영향 검사 **57 passed**, 프로그램 ruff/format **1,604파일**, mypy **618소스**가 통과했다. HQ 격리 backend의 138건 및 새 인수 25건과 범위가 겹치므로 합산하지 않는다. 새 HQ 계약을 포함한 최종 전체 backend/security는 후속 통합 묶음에서 실행한다.

세부 실패·수정·범위·환경은 [HQ·지원 검증 기록](../release/plan66/hq-support-verification-20260910.md)에 남겼다. 원래 45개 작업·8개 게이트 목표는 유지하며 이번 결과로 완료 상태나 출시 게이트를 승격하지 않았다.

### 14.11 OBS 자체 호스팅 실제 로컬 수신·장애·복원 검증 (2026-09-10)

별도 합성 데이터 전용 Langfuse OSS `3.225.2` 스택에서 POST→저장→trace 상세/name/필수 span 조회를 확인했다. 실제 목록 API가 observation 이름 대신 ID를 반환하는 결함을 찾아 검증기를 특정 trace 상세 조회로 수정했다. 잘못된 키 401, ClickHouse 중지 시 접수와 query 실패 구분, 전체 스택 재기동, 처리 전 trace의 Redis 컨테이너 교체 후 처리도 확인했다.

Postgres·ClickHouse·MinIO·Redis를 정지 상태에서 백업해 별도 새 volume/스택으로 복원했으며, 과거 합성 trace 5건과 새 trace를 모두 조회했다. 이후 probe에 저장된 합성 tenant hash·smoke ref 대조 및 finite 시간 설정 검사를 추가했다. 관련 관측·배포·경계 최종 회귀는 154 통과다. 로컬 Compose의 worker telemetry 비활성화·loopback 노출·Redis named volume/AOF도 보강했다.

정확한 범위·초기 실패·잔여 조건은 [로컬 OSS 검증 기록](../release/plan66/langfuse-local-verification-20260910.md)과 [redacted 증거](../release/plan66/langfuse-local-evidence-20260910.json)를 따른다. 실제 GCP 후보·운영 키 회전·retention 삭제·업그레이드·전체 Store OS 런타임 수신은 이 결과로 검증되지 않는다. OBS-01~04는 계속 `in_progress`, 출시 게이트는 승격하지 않는다.

### 14.12 HQ02 실제 수신 확인 관통과 잔여 실행 경계 (2026-09-10)

HQ02 API·수신함·영수증과 0128/0129의 본문·수신 명부·권한 보강을 통합했다. 실제 본사 UI 첫 발행→매장 A 직원 확인→동일 요청/새로고침→별도 매니저 확인→본사 집계를 독립 초기화 5회로 통과했다. 확인 영수증 2건을 확인 매장 1곳으로 집계하고 매장 B는 미확인으로 남는다. 타매장 요청과 권한 회수 후 replay/history는 403이다. 업무 세션·기준 승인 행은 0건으로, 수신 확인과 수행 완료를 구분했다.

실제 autocommit reset과 모바일 링크 대비 결함을 수정했다. 통합 PG 94건, 최종 웹 2,420 통과/6 skip, 브라우저 5개 고객 흐름+10개 준비 검사가 통과했다. 원 3,656파일/Git snapshot과 실패·화면·DB 증거는 보존했다. [실제 검증 기록](../release/plan66/hq02-browser-verification-20260910.md)이 수치와 범위의 정본이다.

전체 harness에서는 4 실패/653 통과/2 skip을 확인했다. 세 등록 문제는 관련 51개 검사로 보강했고, **gate writer가 있는데 평가기가 없는 문제는 실제 안전 경계로 취급하여 수리 중**이다. 미평가를 준수·법률 위반으로 지어내거나 오래된 센서를 지워 통과시키지 않는다. 이 때문에 전체 harness 및 최종 backend/security/출시 게이트는 아직 미완료다.

HQ03은 `in_progress`로 전환했다. 별도 도메인 후보의 선언 SHA·실행 매장 분리 검사 25건은 통과했지만, 실제 명시 선언 기반 세션 API/full snapshot은 후보 구현 중이고 아직 활성 소스에 들어오지 않았다. keep/switch·개정/매장 예외·두 매장 수행과 본사 결과는 남아 있다. 완료 수나 8개 출시 게이트를 승격하지 않았다.

### 14.13 HQ03 첫 세션 API와 미평가 규칙 실행 차단 통합 (2026-09-10)

§14.12 이후 명시 선언 기반 세션 생성·불변 snapshot·실제 배정 권한·실행 후 본문 추가 금지 13파일과 미평가 규칙의 workflow 실행/재개 차단 9파일을 활성 소스에 통합했다. 규칙을 평가하지 않은 경우 빈 위반 목록을 성공으로 간주하지 않고, 세션 생성은 409로 거절하며 workflow는 효과 발생 전에 실패와 원인 이벤트를 기록한다. 이미 최종 확정된 과거 run은 보존한다.

3,667파일/Git을 대조한 통합 검증은 777 통과/2 실패/2 skip이었다. 실패 2건은 이전 센서 주석의 인용 수가 색인에 남은 문제였으며, 실제 수치로 문서를 갱신한 뒤 관련 8개 검사가 통과했다. 원 실패 기록을 성공으로 바꾸지 않았다. 프로그램 Ruff/format 1,622파일·Mypy 624 source 검사는 통과했다. 독립 후보의 272·47·158 통과와 이 통합 결과는 서로 겹치므로 합산하지 않는다.

추가 독립 검토에서 `depends_on`을 저장하지만 선행 항목 완료 전에 후속 항목의 완료 제출을 허용하는 P2를 확인했다. 도메인·HTTP/PG 경로를 별도 보강 중이다. 현재 유효 기준 조회 API와 웹 생성/배정 caller도 아직 후속 후보에서 작업 중이며 keep/switch·매장 예외·두 직원 수행 인수는 남아 있다. 상세 범위와 파일 SHA는 [세션·runtime 검증 기록](../release/plan66/hq03-runtime-verification-20260910.md)을 따른다. 작업 상태 5 완료/30 진행/10 대기와 출시 게이트 8개 미검증 상태를 유지한다.

이어 현재 유효 기준 조회 API 4파일을 통합했다. 별도 실제 HTTP/PG 회귀 67 통과/0 skip과 활성 코드 typed ASGI 4 통과를 확인했다. 위 전체 harness snapshot 이후 변경이므로 같은 검증으로 묶어 주장하지 않는다. 웹 caller·선행 작업 순서 수리·두 번째 매장 직원의 브라우저 검증 준비는 계속 진행 중이다.

### 14.14 실행 화면 통합과 첫 고객 브라우저 실패 기록 (2026-09-10)

선행 항목 완료 검사, 관리자 마감·과거 snapshot 호환, 본사/점주의 담당 배정, 정확한 원본 역할을 유지하는 재배정과 직원 `/work` 목록·전용 상세 화면을 통합했다. 시작 전 재배정은 예정 상태를 유지하고, 0132는 정확한 관리자 감사·배정·버전·generation을 갖춘 상태 변경만 허용한다. 관련 통합 실제 PG·도메인·구조 검사 80개가 통과했다.

그 이전 3,711파일의 전체 구조 검사와 영향받은 PG는 913 통과/1 실패/2 skip이었다. 새 세션 생성 화면이 존재하는데도 부재를 기대하던 과거 센서를 실제 caller와 고객 시나리오 연결 검사로 바꾼 뒤 관련 8개가 통과했다. 웹 통합에서 날짜 표시·로딩 접근성 누락을 수정했고, 재실행한 전체 웹 2,541 통과/6 skip과 타입·lint·mock·보존된 모바일 61개·OpenAPI 확인이 통과했다. 실행별 범위가 겹치므로 합산하지 않는다.

**실제 두 매장 고객 흐름은 아직 실패 상태다.** 첫 실행은 화면의 초안 작성·검토·발행을 통과했지만, 임의 항목 ID 정렬 때문에 작성 순서가 발행 원문에서 뒤집혔다. 작성 순서 검사를 완화하지 않고 과거 검토·발행 이력 호환과 함께 수정 중이다. 이후 반복 실행 준비에서는 직원 B 계정의 FK 때문에 테스트 매장 삭제가 거절되는 reset 결함을 확인해, 고정된 합성 계정만 안전하게 정리하는 보강을 진행하고 있다. 직원 수신·수행·관리자 마감까지 통과했다는 증거는 아직 없다.

현재 작업 대장은 **5 완료/31 진행/9 대기**, 출시 게이트 8개는 미검증이다. HQ04는 실제 브라우저 검증 착수로 진행 상태가 됐으며 완료로 승격하지 않았다. keep/switch·기준 개정·매장 예외·새 버전 복귀와 후속 인수도 남아 있다. 최신 상세는 [세션·runtime 검증 기록](../release/plan66/hq03-runtime-verification-20260910.md), [첫 브라우저 증거](../release/plan66/hq03-first-browser-evidence-20260910.json), [실행 대장](../release/plan66/implementation-status.json)을 따른다.

### 14.15 두 매장 기본 수행의 브라우저 검증 통과 (2026-09-10)

§14.14의 실패 이후 작성 순서·기존 검토 호환, 시험용 직원 B 정리, 모바일 항목 버튼 겹침을 보강했다. 본사 첫 원문 작성·발행→두 매장 별도 직원 수신→점검 생성·명시적 시작→직원 개인 목록의 두 항목 수행→관리자 마감이 **독립 초기화 5회 모두 통과**했다. 매회 고객 흐름 1건과 reset/auth 2건이며, DB에서 closed 세션 2건·실제 직원 증빙 4건·원문 순서/SHA와 권한 경계를 대조했다. 375px 화면 가독성도 확인했다.

이 증거는 다른 작업의 신규 후보 합류 전 3,724파일 사본에 한정된다. 기준 개정·매장 예외·keep/switch와 전체 HQ04 인수는 별도다. 실패 기록을 보존했고, POST body 캡처 정체의 원인 규명이나 전송 계층 수정으로 해석하지 않는다. 상세는 [기본 수행 검증](../release/plan66/hq03-basic-browser-verification-20260910.md)과 [실행 근거](../release/plan66/hq03-basic-browser-evidence-20260910.json)를 따른다. HQ03/04 완료 상태와 출시 게이트는 승격하지 않는다.

### 14.16 병렬 작업 배정과 실행 종료 저장 보강 통합 (2026-09-10)

전체 45개 작업을 [기능 담당 8개와 통합 담당 1개](../release/plan66/session-assignment-20260910.md)에 중복·누락 없이 배정했다. 본사·권한·청구·실행 복구는 실제 별도 작업/worktree가 있고, POS/도입·지원·거버넌스·배포/관측은 후속 담당 범위를 고정했다.

실행 복구 후보 6파일은 기준/후보 SHA 대조 후 원 프로젝트에 통합했다. 큐의 완료/승인 대기 전환과 감사 기록을 같은 트랜잭션으로 저장하고, driver 이후 저장 실패도 기존 유한 재시도로 처리한다. 통합된 3,728파일 사본에서 실제 PG·프로세스 종료/재시작·인가·queue/tick·구조 회귀 **152개 통과, 실패/오류/skip 0**을 확인했다. 파일별 Ruff/format과 production 2파일 mypy도 통과했다.

30초 lease의 실제 만료 후 재개에서 완료 노드 호출은 총 1회였다. 반복 실패 중 같은 tenant의 다른 매장과 다른 tenant가 각각 완료되는 것도 측정했다. 이 수치로 운영 처리 창·대표 부하 SLO·실제 알림 전달·담당자 인수를 완료 처리하지 않는다. 자세한 후보와 범위는 [실행 종료 저장 검증](../release/plan66/runtime-settlement-verification-20260910.md)을 따른다.

본사 개정/전환과 권한 후보는 아직 통합 후보 검증이 남아 있다. 권한 작업의 전체 커널 검사에서 발견한 초기 기준 생성의 시각 기반 재실행 결함도 추적한다. 현재 대장은 **5 완료/31 진행/9 대기**, 출시 게이트 8개 미검증을 유지한다. 과거 전체 검사나 개별 후보의 통과 수를 새 통합 후보의 전체 통과로 재사용하지 않는다.

### 14.17 별도 세션 결과 합류와 추가 통합 결함 검증 (2026-09-11)

권한 최종 9파일, 본사 S1·청구 44파일, 본사 S2 39파일과 공용 생성 타입을 합류시켰다. 공유 파일에서는 권한 작업의 연결 문자열 검사와 초기 기준 생성 계약을 보존했다. 권한은 실제 소속 종료/역할 변경 고객 흐름 2개와 커널·harness 865 통과/2 보존 skip, 해당 사본의 전체 웹 2,548 통과/6 skip을 확인했다. 본사 S1·청구의 통합 PG/API/도메인 229개도 통과했다.

초기 기준 생성 재시도의 시각 충돌을 수정해 관련 125개를 통과했고, 과거 관측 통계 시험 데이터를 실제 직원·매장 범위로 준비하게 고쳐 49개를 통과했다. production 정책 0131과 일반 발행의 효력 불변 검사는 유지했다. 전체 웹의 로딩 접근성 실패 1개는 수정 후 관련 19개가 통과했다.

본사 S2의 root 인수, 수정 후 전체 웹·백엔드·보안·빌드, 신규 화면 QA의 실제 콘텐츠 인수는 남아 있다. QA 시드의 지원사업 조회 403과 전환 원장/발행 검토 ID의 DB 결속 반례를 별도로 확인하고 있다. 상세한 범위와 미완료 조건은 [세션 통합 검증](../release/plan66/session-integration-verification-20260911.md) 및 [증거 JSON](../release/plan66/session-integration-evidence-20260911.json)을 따른다. 서로 다른 사본의 결과를 합산하지 않으며 **5 완료/31 진행/9 대기, 출시 게이트 8개 미검증**을 유지한다.

### 14.18 통합 회귀 완료와 6개 로컬 작업 종료 (2026-09-11)

§14.17 이후 문서에 기록한 검증과 통합 결함 보강을 완료했다. 잘못된 발행 검토를 참조하는 점검 전환은 새 0135의 commit 검증에서 거절하고 전체 변경을 되돌린다. 전환된 점검의 기존 예외 사건을 같은 publication 트랜잭션에서 종결하며, 지연된 사건 생성은 최신 점검 상태·버전과 사건/이벤트/링크 기록을 같은 잠금 경계에서 확인한다. 실제 반례와 정상·rollback·동시성 대조를 보존했고 통합 관련 PG·보안·계약 61개를 통과했다.

고정된 3,778파일 사본의 전체 백엔드는 **8,458 통과/39 skip/실패·오류 0**이다. skip은 외부 자격증명이 필요한 live 검사 37개와 기존 배포 파일 보존 2개다. 이후 AST가 동일한 QA 시험 import 공백 교정만 적용했고 production 코드는 동일하다. 별도 보안 **989 통과/skip 0**, 프로그램 lint·format·mypy, 웹 빌드·빌드 후 타입 검사를 통과했다. 전역 정적 검사에는 기존 사업 보고서 생성기의 E501 25건이 남는다.

현재 사본에서 본사 개정 1회·전환의 독립 초기화 2회, 부분 수신 흐름 1회, 두 매장 기본 수신·수행·마감의 독립 초기화 5회가 통과했다. 신규 화면 QA는 실제 API 준비 exit 0 후 본사/직원 화면 5개와 setup 3개를 통과했다. 청구의 실제 BFF/제품 API/PG 및 로컬 공급자 대역을 사용한 데스크톱·모바일 2개도 통과했다. 이 수치를 서로 다른 고객 시나리오 수로 합산하지 않는다.

원문 수용 조건·완료 의존성·독립 검토를 대조해 **RUN-01, RUN-02, IAM-01, BIL-01, BIL-02, BUD-02**를 완료 처리했다. 현재는 **11 완료/25 진행/9 대기**, 출시 게이트 **8개 미검증**이다. IAM-02 실제 공급자 왕복, RUN-03 처리 창, BIL-03/04 외부·상업 조건과 BUD-03 완료 의존성은 유지한다. HQ-02/04의 문서 개정→영향 항목 재검토 production 연결도 남아 있으며 [T1 후속 명세](../release/plan66/tasks/T1_document_revision_recheck.md)에 배정했다. 전체 계획이나 출시 완료를 선언하지 않는다.

최신 결과와 정확한 사본/명령/실패 기록은 [통합 검증](../release/plan66/session-integration-verification-20260911.md), [최종 증거](../release/plan66/integrated-candidate-evidence-20260911.json), [세션 분담표](../release/plan66/session-assignment-20260910.md)를 따른다.

### 14.19 문서·증거 정합성 정정과 재현 조건 고정 (2026-09-12)

전체 45개 작업의 구현 상태를 대장·코드·센서로 대조한 점검에서 네 가지 불일치를 찾아 고쳤다. 이번 변경은 문서와 시험 하네스만 건드리며, **제품 코드와 작업·게이트 판정은 그대로 둔다.** 현재도 11 완료/25 진행/9 대기, 출시 게이트 8개 미검증이다.

| 고친 것 | 무엇이 어긋나 있었나 | 어떻게 막는가 |
|---|---|---|
| 전체 스위트 재현 조건 | `test_consent_upgrade_consumers_pg.py`만 `os.environ["STOREOS_TEST_ADMIN_DSN"]`를 기본값 없이 읽어, DB 를 올려도 setup error 3건이 났다. 레포의 다른 DB 시험은 전부 `.get(기본값)`을 쓴다 | conftest 와 같은 기본값과 graceful skip 을 적용했다. [test_db_test_dsn_always_has_a_default.py](../../test/harness/test_db_test_dsn_always_has_a_default.py)가 규약 이탈을 막는다 |
| PLAN_00 레지스트리 행 | `implementation_status`가 §14.5/§14.8 을 가리키고 갱신일이 2026-09-10 이라, 11 완료/25 진행/9 대기라는 현재 판정과 어긋났다 | 행을 현재 수치와 §14.18 기준으로 고쳤다 |
| §8.5 증거 파일 규칙 | 제안한 `docs/release/plan66/<run-id>/manifest.json` 구조가 한 건도 없었다. 실제 원시 산출물은 추적하지 않는 `.omx/plan66/<run-id>/`에 있다 | §8.5 를 실제 두 층 구조로 정정하고, `.omx/` 전용 증거가 전달 가능한 근거가 아님을 명시했다. [test_plan66_evidence_roots_are_declared.py](../../test/harness/test_plan66_evidence_roots_are_declared.py)가 선언하지 않은 루트와 깨진 추적 인용을 막는다 |
| AT-01~16 등재 | 16개 인수 시나리오가 산문 표에만 있어, 어느 시나리오가 아직 안 돌았는지 셀 자리가 없었다 | [인수 시나리오 대장](../release/plan66/acceptance-tests.json)에 16개를 등재했다. 전부 `not_run` 이며 실제 출시 증거 연결은 QA-03 이 소유한다 |

재현 조건을 실측으로 고정했다. `deploy/local/compose.yaml`의 `storeos-db`·`kp-db`를 올린 뒤 환경변수 없이 전체 backend 를 돌리면 **8,588 수집·8,548 통과·40 skip·실패와 오류 0**이다. 수집 수가 늘어난 13건은 이번에 추가한 센서 셋이며, 변경 전 트리는 8,575 수집이었다. 같은 조건에서 위 DSN 수정 전에는 error 3건이 붙었고, `STOREOS_TEST_ADMIN_DSN`을 내보내야만 0이 됐다. 별도 보안은 **989 통과·skip 0**으로 대장의 수치와 일치한다. 로컬 Postgres 가 없으면 835건이 조용히 skip 되므로 그 결과를 대장 수치와 비교하지 않는다.

새 센서 셋은 전부 뮤테이션으로 발화를 확인했다. 인수 대장에서 행을 빼거나, 제목을 바꾸거나, 없는 작업을 연결하거나, 선행 미완료 상태에서 `passed` 로 올리거나, 증거 없이 통과를 적으면 각각 빨개진다. 증거 루트 센서도 선언 밖 루트·추적 인용 파손·기계 한정 선언의 거짓을 각각 잡는다. 이번 변경으로 작업이나 출시 게이트를 승격하지 않았다.
