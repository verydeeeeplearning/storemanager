# 전체 기능의 ADLC와 Engine 적용 설계

작성일: 2026-10-10 · 전체 적용의 목표 설계. 계약별 실제 구현 상태는 공통 인계·실행 대장이 소유합니다. LangSmith/Engine 연결·배포·성능 인수는 미완료입니다.

구현은 후속 Claude가 [PLAN_71](../plans/PLAN_71_adlc_engine_product_completion.md)의 순서·검증·인수 기준과 [기능 작업표](../release/plan71/feature-work-packages.md)를 사용해 진행합니다. 실행 상태는 [공통 대장](../release/plan71/implementation-status.json)에 기록합니다.

이 설계는 [전체 기능 제품화 계획](adlc-engine-product-completion-20261010.md)의 제품 기능 64개와 공통 기반 7개에 LangChain 개발 생태계를 적용합니다. [기능별 적용표](adlc-engine-feature-application-20261010.md)와 [구조화 설계](adlc-engine-application-design-20261010.json)는 71개 항목의 입력, 업무 정본, 실행 패턴, 현재 코드, 정상·실패 시나리오를 연결합니다. 142개 시나리오는 설계 사례이며 아직 실행 가능한 fixture나 통과 결과가 아닙니다.

기존 원문 ID 165개는 대응표의 기계 추출 항목 수입니다. 별도 앱이 소유한 PLAN67 공개 체험도 71개 기능 적용에 포함하지만, 이 165개 집계에는 더하지 않았습니다.

참고자료는 사용자가 제공한 [Agent 개발 트렌드 문서](<C:/Users/aquap/Desktop/ADLC/agent-trends-interrupt-nyc.md>)입니다. ADLC 환류, 하네스 재사용, 작업별 평가, Engine의 재현·개선 흐름을 설계에 반영했습니다. 문서의 발언·해석·제품 로드맵을 구별하며, 실제 API와 제공 조건은 설치본과 공식 문서로 확인합니다.

## 1. 적용 구조와 선택

제품 실행은 기존 API·worker·PG 실행권·Case·승인·outbox를 사용합니다. LangSmith는 추적, 데이터셋, 실험 비교, 사람 검토를 맡고 Engine은 실패 분석·수정 제안·재발 추적을 맡습니다. 평가용 Agent Server는 읽기 전용 의미 재현을 제공합니다. 실제 업무 변경·복구는 LangSmith SDK 평가와 기존 PG·브라우저 검증을 연결해 검사합니다.

```mermaid
flowchart LR
    UI["점주·직원·본사 웹"] --> API["현재 API와 업무 서비스"]
    API --> RUN["실행권·Case·승인·예산·outbox"]
    RUN --> AG["Deep Agents·LangChain·LangGraph"]
    AG --> TOOLS["업무 도구·원천·공급자"]
    TOOLS --> RUN
    RUN --> PROJ["가림을 거친 관측 projection"]
    AG --> PROJ
    PROJ --> LS["LangSmith 추적·실험·검토"]
    LS --> ENG["Engine 이슈·수정 제안"]
    ENG --> CI["수정 후보와 기존 CI"]
    CI --> EVAL["전 기능 평가·연결 회귀"]
    EVAL --> GATE["기존 출시 판정"]
```

### 설계 결정

| 결정 | 선택과 이유 | 대가·확인 조건 |
|---|---|---|
| 실행 환경 | 현재 업무 실행을 보존하고 관측·평가부터 LangSmith로 연결 | Agent Server의 queue를 현재 PG queue와 동시에 업무 소유자로 만들지 않음 |
| 전체 적용 단위 | 71개 검토 항목 모두 같은 추적·평가 계약 사용 | 별도 Agent 71개를 만들지 않음; 비생성 기능은 결정론·브라우저 평가 |
| 매니저 확장 | 도구·원천·완료·정책을 갖춘 workload만 등록 | prompt만 바꿔 지원 범위를 넓히지 않음 |
| 관측 목적지 | 새 run에 단일 목적지를 고정하고 하위 호출·재개가 상속 | 전환 기간의 옛 run은 옛 목적지에서 종료; 실 run 복제 금지 |
| 데이터 | 합성 평가에 충분한 의미 기록, 실제 자료는 현 정책의 metadata/ref 기본 | 실제 confidential payload를 자동 추적으로 우회하지 않음 |
| 평가 권위 | 업무 상태·금액·권한은 DB/API/provider oracle, 모델 판단은 rubric·검토 | 높은 judge 점수로 안전 실패를 상쇄하지 않음 |
| Engine 자동 재현 | 읽기 전용으로 의미가 유지되는 기능의 제한된 projection | 쓰기·승인·복구의 동등성을 증명하지 않음 |
| 업무 변경 평가 | 실제 접수·run_tick·정책·DB를 격리 환경에서 실행 | 외부 효과 대역과 실제 provider 검증 결과를 분리 |
| 출시 | 기존 experiment gate·readiness·G66/G68·사람 조건 유지 | Engine PR·분석 성공을 출시 승인으로 취급하지 않음 |

대안은 현재 경로를 유지하는 방식, native manager를 곧바로 Agent Server로 노출하는 방식, 제품 실행 전체를 Cloud로 이전하는 방식입니다. 현재 manager는 run·lease·원천 TTL·접수자 권한·종결 영수증에 결속돼 있어 단순 그래프 노출이 안전한 대체가 아닙니다. 따라서 현재 실행과 평가용 배포를 먼저 연결합니다. 운영 실행 전체의 Cloud 이전은 내구 실행·지속 업무·데이터 경계의 동등성 증거가 생긴 뒤 별도 변경으로 판단합니다. 이 선택은 전체 기능의 ADLC 적용을 특정 기능의 이전 완료에 묶지 않습니다.

근거: [매니저 실제 조립](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/composition/manager_agent.py:325>), [완료 영수증 복구](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/manager_operational_runner.py:224>), [tick](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/runtime/tick.py:173>).

## 2. 현재 환경과 변경 경계

2026-10-10 설치본 조회 결과는 LangChain 1.3.15, langchain-core 1.5.4, LangGraph 1.2.11, Deep Agents 0.7.5, LangSmith 0.10.18, langgraph-sdk 0.4.2입니다. langgraph-api는 설치돼 있지 않습니다. Agent Server는 별도 평가 배포 의존성을 검증·고정해야 합니다.

현재 native mgr01의 도구 제안 schema와 업무 카탈로그는 F03/F05/F06만 허용합니다. [제안 schema](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/agents/tools/manager_propose_intents.py:40>), [업무 카탈로그](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/domain/services/manager_workload_catalog.py:15>)

확장 시 다음 묶음을 같은 변경 단위로 다룹니다.

1. 기존 제품/업무 ID와 typed 입력·출력·완료 계약.
2. 읽기 원천, 계산 서비스, 필요 도구와 효과 분류.
3. 현재 권한·동의·승인·비용·보존 조건.
4. 재개 사건·반복 책임·중지·실패/인계 처리.
5. 화면/BFF/도구 schema와 기능별 평가 사례.
6. readiness·활성화 조건과 실패 시 제한 표시.

제안하는 `WorkloadBindingV1`은 기존 카탈로그를 확장하는 설계입니다. 새 자유 문자열 workload를 모델이 등록하게 하지 않습니다. 필드는 기존 canonical ID, 업무 capability, source readers, compute/prepare 도구, 완료 oracle, 효과 종류, 필요한 정책/자료/연동, 재개 사건, skill, 평가 사례 참조입니다. 매니저의 허용 도구는 서버에서 현재 조건으로 선택합니다. 관측의 `view-*` 관리번호는 권한이나 capability를 만들지 않습니다.

마진·근무·노무·발주·예측·청구의 산식과 확정 경로는 기존 결정론 서비스가 맡습니다. 특히 근무표 확정안을 Agent가 다시 판단해 별도 집행하는 경로를 만들지 않습니다. 새 정산/입금·견적/미수·예약·의무문서·외부 계정 작업에는 해당 사실을 표현하는 typed 업무 계약이 필요합니다. 공통 Case는 진행과 책임을 연결하고 모든 업무 사실을 transcript나 자유 JSON 하나로 대신하지 않습니다.

### 생태계 공통 조립

- 여러 단계의 매니저 업무는 기존 create_deep_agent 조립을 재사용합니다. 좁은 추출·구조화 판단은 create_agent와 ToolStrategy를 사용하고 수동 JSON 파서나 별도 Agent loop를 만들지 않습니다.
- 기능마다 prompt에 모든 메뉴·직원·기억·도구를 넣지 않습니다. 공통 최소 문맥과 업무별 source reader를 나누고 skill은 필요한 시점에 읽습니다. 조회 결과의 기준 시각과 누락을 함께 전달합니다.
- 조사 하위 Agent는 이름 있는 읽기 전용 역할로 제한합니다. 부모의 현재 권한·가림·정책·예산을 child spec에 명시적으로 주입하고 실제 조립 결과를 검증합니다. 부모 middleware가 자동 상속된다고 가정하지 않습니다.
- 하위 조사 결과는 필요 시 ToolStrategy의 findings/evidence_refs/unknowns/as_of처럼 좁은 계약으로 받습니다. 근거 참조는 서버가 다시 확인하며 자식 보고를 업무 완료나 승인 증거로 승격하지 않습니다.
- 장기 기억은 선택된 agent_store와 현재 승인·보존 계약을 유지합니다. checkpoint와 매장 기억, 업무 원장을 각각의 용도로 사용합니다.
- 기성 호출 한도는 한 번의 invocation과 업무 run의 누적 한도를 구분해 사용합니다. 기존 durable 예산 원장과 현재 중지 검사는 유지합니다. retry의 소유자는 모델/provider 경계, 도구 경계, 업무 재개 경계별로 정해 중첩 재시도를 무제한 곱하지 않습니다.
- 작업별 모델·문맥·위임 프로필은 candidate manifest에 고정하고 같은 평가 세트에서 한 요소씩 비교합니다. 계산·권한을 작은 판단 모델로 대체하거나 모델 교체만으로 품질 유지가 입증됐다고 가정하지 않습니다.

이 조립은 현재 설치본의 공개 API를 우선 사용합니다. SDK 내부 구조에 기대는 기존 접합부는 별도 호환성 시험을 유지하고, 공개 API 대체가 자식 권한·filesystem 제한·복구 경계를 보존한다는 증거가 있을 때 줄입니다.

## 3. 기능 구현 패턴

| 패턴 | 데이터와 실행 | 주 평가 |
|---|---|---|
| CONV | 메시지→의도 구분→답변/검토 초안→원자 접수 | 멱등·인가와 의도/질문 품질 |
| WORK | Case·원천·예약·회차·실행·중지·완료 | PG 상태 전이·복구와 다음 행동 |
| CALC | 정본 산식/solver→근거 있는 해석 | 수치·단위·효력일·제약 oracle |
| EFFECT | immutable 준비본→정확한 승인→outbox→결과 대사 | 승인·중복·취소·UNKNOWN |
| DOC | 원본·revision·ACL·인용→산출물·검토/공유 | 근거·버전·권한과 요약 품질 |
| HUMAN | 판정·수락·수령·검수의 실제 사람 사건 | 사람 증거와 상태 일치 |
| CRUD | 인증된 API·동의·현재 권한·CAS | 단위·PG·브라우저 |
| PROJECTION | 서버 상태와 근거의 읽기 모델 | 집계·신선도·접근성·표현 |
| MEDIA | 음성은 입력, 3D는 서버 상태 표현 | 전사 정정·취소·기기·텍스트 대체 |
| ENABLER | 공통 실행·보안·관측·배포·평가 | 계약·통합·부하·복원·증거 |

각 기능은 여러 패턴을 조합할 수 있습니다. 기능별 적용표에 기존 경로, 인접 기반, 신규 계약, 외부 소유를 구분했습니다. 파일이 있다는 사실은 전체 기능 인수 통과를 뜻하지 않습니다.

제품 UI는 기존 업무 상태·근거·필요한 행동을 보여줍니다. LangSmith/Engine의 내부 상태와 비용 단위는 개발·운영 도구에서 다룹니다. 전사·3D·관측 도구가 업무 승인이나 완료 권위를 가져가지 않습니다.

## 4. 추적 설계

### 실행 경로별 연결

| 경로 | 연결할 기존 위치 | 필요한 기록 |
|---|---|---|
| native mgr01 | composition/manager_agent.py, manager_runner.py, manager_operational_runner.py | 입력 종류·부모/자식·도구 거절·복구·종결 |
| 기존 bounded 경로 | manager_intelligence.py, agents/tick_driver.py, composition/runtime.py | 강제로 꺼둔 추적 문맥을 정책별 opt-in으로 교체 |
| MON03 dossier | dossier_runner.py, dossier_graph_seam.py | claim·읽기/초안·취소·complete/fail·부모 인과 참조 |
| tick·재개 | runtime/tick.py, application/run_context.py | attempt·lease·대기 이유·retry·settle |
| 승인·outbox | runtime_trace.py의 기존 outbox 사건 | 준비·승인·적재·수락·UNKNOWN·대사 |
| 결정론 API | 기능별 application use case | 입력 참조·계산/상태 결과·오류 code; 가짜 LLM span 없음 |
| UI/기기 | 기존 브라우저·기기 시험과 요청 상관 ID | 사용자 동작과 서버 결과; 브라우저에 추적 secret 없음 |

기존 [ObservabilityEnvelope](../../src/domain/interfaces/ports/state_runtime.py:95)와 [DB 영속화 후 export](../../src/infrastructure/observability/runtime_trace.py:809)를 재사용합니다. 기존 봉투를 우회해 raw graph state를 직접 보내지 않습니다.

### 식별자와 생명주기

업무 run은 DB의 논리적 상위 단위입니다. 외부 trace는 기본적으로 tick/invocation attempt마다 닫히는 root를 사용합니다. 한 attempt 안에서는 parent·child agent·model·tool의 실제 계층을 보존합니다. 서로 다른 tick과 독립 background job은 같은 불투명 business reference 및 causal reference로 연결합니다. 수일간 SDK context가 열려 있다고 가정하지 않습니다.

- 내부 원본 ID: 인증/DB에서 얻은 tenant/store/run/Case/acting_for/lease/version.
- 외부 참조: 승인된 불투명 ID 또는 고정 keyed pseudonym. actor_id·실명·인증 토큰은 제외.
- 권위 없는 metadata: primary feature, related canonical/view IDs, scenario, execution path, candidate, 버전, attempt, fixture/eval mode, 결과 범위.
- metadata의 기능 ID는 서버 카탈로그가 부여합니다. 입력에서 온 feature/tenant/traceparent는 권한 근거로 쓰지 않습니다.
- 복구한 저장 결과는 새 provider 요청으로 세지 않습니다. 실제 retry에는 별도 attempt/request ID를 부여합니다.
- active 시간, provider 시간, 승인 대기, 예약 대기, 전체 경과 시간을 구별합니다.
- 비용은 distinct request/reservation/cost_ref를 합산합니다. 부모 합계와 자식 leaf를 함께 더하지 않습니다. 교차 기능 태그에 같은 비용을 여러 번 귀속해 전체 합계를 부풀리지 않습니다.

### 제안하는 내부 계약

| 계약 | 주요 필드 | 불변식 |
|---|---|---|
| TraceRouteBindingV1 | run 또는 operation ref, sink, endpoint/workspace/project ref, credential ref, projection policy version | 최초 접수 시 고정, 재개/자식 상속, 사용자 override 금지 |
| TraceExecutionBindingV1 | business ref, attempt, invocation, parent, vendor run ID, source event sequence | 재전송에 같은 ID, 실제 재시도에는 새 attempt |
| TraceProjectionV1 | 승인된 name/type/metadata, safe inputs/outputs 또는 refs, usage, safe error, timestamps | 미분류 필드·원문 첨부·동적 임의 tag 차단 |
| TraceDeliveryState | 원본 event ref, route ref, vendor ID, accepted/received/verified/failure, tombstone | SDK enqueue와 실제 조회 확인 분리 |

계약은 미구현 제안입니다. 별도 업무 감사 원장을 복제하지 않고 기존 trajectory와 작은 전송/route 결속만 사용합니다. 새 영속 필드가 필요하면 기존 포트·정본·forward migration·센서를 함께 변경하며 migration 번호는 구현 시 할당합니다.

### 전송과 실패 처리

명시적 LangSmith Client에 고정 endpoint·project·credential을 주입합니다. `api_urls`, replica, request별 endpoint/key override, 환경변수에 숨은 다중 전송은 허용하지 않습니다. 같은 모델 호출의 비용을 gateway와 SDK model callback 양쪽에서 동시에 계상하지 않습니다.

외부 전송 오류가 이미 성공한 업무 효과를 되돌리거나 재실행시키지 않아야 합니다. 기존 DB/audit의 fail-closed 조건은 유지하고, 외부 전송 누락은 살균된 실패·재시도 상태와 후보 readiness에 반영합니다. 원문이 가림을 통과하지 못하면 해당 전송을 차단하며 다른 sink로 우회하지 않습니다. 전송 재시도는 이미 허용된 projection만 사용하고 보존 만료·파기 tombstone을 먼저 확인합니다.

## 5. 데이터 공개와 개인정보

현재 confidential/restricted payload는 redacted 정책에서도 외부 전송을 허용하지 않으며 native manager는 metrics_only입니다. [현재 분류 경계](../../src/domain/services/observability.py:87), [native 설정](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/src/infrastructure/composition/manager_agent.py:516>)

| 모드 | LangSmith에 보낼 수 있는 내용 | 허용 범위 |
|---|---|---|
| production_metadata_refs | 닫힌 metadata·상태·원장 참조·usage·살균 오류 | 현 정책을 통과한 내용 |
| synthetic_semantic | 합성 메시지·읽기 결과·도구 trajectory·평가 결과 | 개인정보와 실제 자격증명이 없는 fixture |
| approved_eval_projection | 검토·가림·단언을 거친 평가 사례 | 목적·범위·보존이 고정된 파생 자료 |

분류 판정은 서버에서 합니다. 데이터에 synthetic이라는 tag를 붙이는 것만으로 모드가 바뀌지 않습니다. raw error/HTTP repr/SQL detail, serialized config, events, tags, name, metadata, attachments, 평가 comment/correction도 같은 경계를 통과합니다.

SDK의 hide_inputs/outputs/metadata와 anonymizer는 추가 보호 수단입니다. 그 옵션만으로 첨부·오류·모든 필드가 차단된다고 가정하지 않습니다. 현재 SDK의 create_example에는 원 source run의 IO/attachment 복사 옵션이 있고, create_feedback의 extend_trace_retention 기본값은 true입니다. 자동 원문 복사와 의도하지 않은 보존 연장을 막고 원격 상태를 확인합니다. [공식 가림 기능](https://docs.langchain.com/langsmith/mask-inputs-outputs)

adapter의 기본값은 source run IO/attachment 복사 비활성, dangerously_allow_filesystem=false, feedback의 extend_trace_retention=false입니다. 조직의 보존 정책이 다른 값을 요구하면 정책 version과 실제 결과를 함께 검증합니다. Cloud Agent Server 자체의 자동 추적에는 검토된 합성 입력만 들어가게 하며 실제 고객 자료를 평가 배포에 넣고 가림을 기대하지 않습니다.

실제 사례는 내부 ACL/TTL 안에서 검토하고 기존 [FeedbackFlywheelEntry](../../src/domain/interfaces/ports/eval_automation.py:86)의 전문가 승인·가림·assertion 통과 뒤 데이터셋으로 승격합니다. ref는 형식 검사뿐 아니라 서버에 등록된 대상·소유 범위·digest를 확인합니다. 현재 단순 콜론 기반 ref 검증을 새 adapter의 충분한 보호로 재사용하지 않습니다.

환경별 project와 운영자 역할을 분리합니다. metadata의 tenant_id는 접근 제어가 아닙니다. 고객에게 LangSmith 직접 조회 권한을 기본 제공하지 않고 제품의 인가된 결과 화면을 사용합니다. 직접 조회가 필요한 배포는 실제 backend RBAC를 별도 인수합니다.

## 6. 데이터셋과 평가 계약

전 기능 회귀 dataset에 feature별 split을 둡니다. 예시 이름 `storeos-feature-regression-v1`은 설계명이며 아직 생성하지 않았습니다. 교차 기능 SEAM·국내화·업종/연동은 별도 split과 metadata로 관리합니다. 기능마다 플랫폼이나 평가 실행기를 만들지 않습니다.

### FeatureEvalCaseV1

- case_id/revision, primary view key, canonical IDs, scenario kind.
- input/initial-state/authority/clock/connector fixture refs.
- 기대 DB/API 상태, 금지 효과, 허용 도구 제약, 근거 참조.
- 필요한 semantic rubric과 전문가 검토 참조.
- 데이터 분류·허용 목적·retention, dataset content digest.
- 외부 provider/모델/자료/효과 중 무엇이 실제이고 무엇이 대역인지 명시.

### EvalCandidateManifestV1

- commit와 dirty file manifest, source tree·lockfile·image·schema digest.
- graph·model/provider·prompt·skill·tool registry·policy version.
- dataset content digest와 vendor dataset version pin, grader/rubric version.
- seed/clock/환경/대역, baseline pair, 사전 고정한 수용 기준.

현재 미커밋 Phase 6 후보는 HEAD만으로 재현할 수 없습니다. fixture나 skill 변경도 후보 manifest에 포함합니다. [HoldoutDatasetRef.sha_ref](../../src/domain/interfaces/ports/eval_automation.py:26)는 vendor version pin이며 content SHA가 아니므로 두 값을 분리합니다.

### FeatureEvalObservationV1

- candidate/case/repetition/environment와 실행 상태.
- observed state·도구/provider 영수증·trace 참조.
- oracle 결과·judge 결과·사람 검토, 생략/대체 범위.
- distinct 비용·미확정 예약·통화, 시간 분해·호출 수.
- 오류·대기·재현 불가 사유·기존 gate 참조.

금액·계산·현재 권한·완료는 결정론 oracle이 우선합니다. 모델 평가는 근거, 적절한 질문, 계획·해석의 유용성을 판단합니다. 사람이 해야 하는 확인을 judge가 대신하지 않습니다. 평가자가 판단하지 못하거나 원천이 없으면 미판정/재현 불가로 남깁니다.

기존 [experiment_gate](../../src/infrastructure/evaluation/experiment_gate.py:79)는 고정 표본 수·효과·안전·비용·p95와 candidate Wilson 하한 0.90을 검사합니다. 이 전환에서 기준을 완화하지 않습니다. 소수 smoke 실행은 연결 검증이며 승격 증거가 아닙니다. 기존 gate가 적용되는 승격과 일반 기능 인수를 구별하고 필요한 정본 기준을 모두 연결합니다.

LangSmith 점수를 기존 승격 gate로 변환하는 계약은 다음과 같이 고정합니다. baseline과 candidate 각각 최소 50개 이상이라는 기존 표본 조건을 지키고, 동일한 고정 holdout case 집합과 case별 고유 source run을 사용합니다. 기능을 임의로 섞거나 반복 실행으로 분모를 늘리지 않습니다. passed/total은 서버가 검증한 case 결과이며 평균 judge 점수를 통과 건수로 바꾸지 않습니다. 통과율 차이는 고정 minimum_effect 이상, candidate Wilson 하한은 0.90 이상, 양쪽 safety violation은 모두 0이어야 합니다. 비용은 candidate 개별 run의 최댓값이며 평균이 아닙니다. p95는 정렬한 지연 목록의 ceil(0.95 × n)번째 값으로 기존 구현과 같게 계산합니다. 관측 창·population digest·dataset·후보·평가자 버전이 일치해야 하며 누락·skip·UNKNOWN·미판정은 성공으로 변환하지 않습니다. 이 매핑은 기존 승격에만 적용하고 일반 기능 인수와 readiness를 대체하지 않습니다. [표본 조건](../../src/infrastructure/evaluation/experiment_gate.py:50), [집계 구현](../../src/infrastructure/evaluation/experiment_gate.py:437)

SDK evaluate는 기존 application scenario runner를 호출합니다. LangSmith Experiment 결과를 기존 EvalBacktestRun/JudgeVerdict와 서버 검증된 결과로 매핑합니다. 같은 실험 결과를 재사용하며 judge와 backtest 각각이 전체 모델 실험을 중복 실행하지 않도록 합니다. 현재 golden worker의 실행 factory 공백을 이 조립으로 채웁니다. [현재 운영 연결 공백](../../src/infrastructure/composition/runtime.py:453)

## 7. 두 가지 재현 경로

```mermaid
flowchart TD
    ISSUE["Engine 이슈·기능 실패"] --> CASE["승인된 재현 사례"]
    CASE --> SEM["읽기 전용 Agent Server"]
    CASE --> FULL["격리된 ApplicationScenarioEvaluator"]
    SEM --> LS["LangSmith 의미 실험"]
    FULL --> APP["실제 접수·tick·정책·PG·브라우저"]
    APP --> ORACLE["DB·영수증·완료 oracle"]
    LS --> REVIEW["범위가 표시된 수정 비교"]
    ORACLE --> REVIEW
    REVIEW --> GATE["기존 승격·출시 조건"]
```

### 읽기 전용 Engine baseline

제안 graph는 `prepare_readonly_context → execute_readonly_agent → project_result`입니다. 입력은 허용 workload, 메시지, immutable 합성 fixture 참조입니다. 신원·tenant·lease·승인은 입력 metadata에서 받지 않습니다. 인증된 평가 principal을 서버의 fixture 범위에 결속합니다.

같은 모델·skill·읽기 도구 schema를 재사용하되 업무 저장·예약·기억 변경·발송 도구는 제공하지 않습니다. 기존 native runner는 저장된 답변과 terminal receipt를 요구하므로 그대로 사용할 수 없습니다. 평가 실행기는 후보 답변·근거·미확인과 평가 범위를 반환합니다. 이 경로는 의미 재현이며 업무 트랜잭션 동등성 주장이 아닙니다.

기능 적용표의 읽기 전용 후보 8개는 브리핑 해석, 마진 설명, 공고 조사, 예측 설명, 입지, 확장 준비 설명, 지점 비교, 문서 검색입니다. 각 기능의 쓰기/후속 처리는 full application 평가에 남습니다. 다른 기능도 의미 동등성이 확인되면 같은 원칙으로 추가할 수 있습니다. 후보 표기가 배포 완료를 뜻하지 않습니다.

공식 Engine 재현 표시는 권한 증명이 아니며 권한을 줄이는 용도로만 사용합니다. Agent Server factory는 실행 외의 schema/read/update 호출에서도 사용되므로 topology를 유지하고 introspection에서 업무 쓰기·provider 호출을 하지 않습니다. 설치할 API 버전은 ServerRuntime 요구와 호환 시험으로 고정합니다. [Engine 재현 조건](https://docs.langchain.com/langsmith/engine#beta-validate-fixes-by-running-your-agent), [Graph factory](https://docs.langchain.com/langsmith/graph-rebuild)

### Full application 평가

1. 후보별 격리 DB에 합성 회원·매장·원천·정책·artifact를 정상 writer로 준비합니다.
2. 실제 제품 API/use case로 메시지·업무를 접수합니다.
3. 기존 run factory와 tick이 claim·lease·budget·graph·Case·receipt를 실행합니다.
4. 정정·원천 사건·승인·중지·재시작을 시나리오 순서로 적용합니다.
5. 실제 상태와 영수증을 oracle로 판정하고, 필요한 브라우저 흐름을 연결합니다.
6. provider 대역의 효과와 실제 외부 인수 결과를 별도 기록합니다.

baseline과 candidate는 같은 초기 fixture의 독립 복제본을 사용합니다. 상태를 공유해 먼저 실행한 후보가 뒤 후보를 오염시키지 않습니다. 현재 공유 PG 시험은 직렬 실행합니다. 병렬화할 때는 attempt별 독립 DB/검증된 격리 단위를 사용하며 보호된 demo DB를 reset/reseed하지 않습니다.

Engine replay는 새 실행을 만들지만 Store OS의 과거 DB 권한·Case·원천 TTL을 자동 복원하지 않습니다. 삭제/만료된 실제 자료나 옛 승인을 되살리지 않습니다. 허용된 snapshot/합성 자료로 재현하지 못하면 reproduction_unavailable입니다.

평가 배포에는 production DSN·발송·결제 secret을 넣지 않습니다. Agent Server의 자체 checkpoint는 읽기 전용 평가 진행만 저장하고 Store OS 업무 checkpoint를 대체하지 않습니다. 미구현 기능의 fixture는 형식·계약 준비를 증명할 뿐, 제품이 실행됐다고 판정하지 않습니다.

## 8. Engine 운영과 개발 작업 연결

Engine의 context에는 제품 전체 범위, 업무 정본, 효과 경계, 현재 미구현 범위, canonical IDs, 읽기 전용 평가 한계를 넣습니다. 모델이 정상 대기·사람 검수·법정 제약을 버그로 오판하지 않도록 기준을 제공합니다.

이슈는 기능과 원인으로 분류합니다. 의도·근거·시간/금액 의미·도구 선택·상태/완료·승인·회복·기억·문맥 유실·비용/지연을 구분합니다. 실제 분석 필터는 Engine이 지원하는 run name/metadata 범위 안에서 설정하고 임의의 새 grouping API를 만들지 않습니다. 71개 항목별 coverage는 기존 JSON 대장에서 확인합니다. 전용 관리 웹앱을 먼저 만들지 않습니다.

수정 제안은 실패 trace와 재현 case, 변경 후보, 기능 oracle, 관련 SEAM 회귀, 비용·지연 비교를 묶어 검토합니다. Engine은 초안/PR을 제안할 수 있지만 승격·merge·운영 배포 권위를 가지지 않습니다. 베타 자동 검증 접근이 없으면 기존 CI와 LangSmith SDK 실험을 사용합니다. 공개적으로 열리지 않은 기능을 사용할 수 있다고 가정하지 않습니다. [Engine 공식 기능](https://docs.langchain.com/langsmith/engine-overview)

평가 judge/자동 개선 작업도 별도 workload로 비용·실패를 남깁니다. Engine이 Engine을 무한히 분석하는 재귀를 기본 활성화하지 않습니다. 개선 workload의 표본 검토와 예산은 제품 workload와 구별합니다.

### ADLC를 매 구현 묶음에 적용하는 방법

| 과정 | Claude가 남길 결과 | 생태계 활용 |
|---|---|---|
| Build | 기능 작업표의 현재 경로·계약 차이·변경 후보 | 기존 LangChain/Graph/Deep Agents 조립과 도구·middleware 재사용 |
| Test | 같은 fixture·후보의 상태 oracle, 필요한 의미 평가, 관련 기능 회귀 | 기존 PG/E2E와 LangSmith SDK 실험·annotation queue |
| Deploy | 기존 출시 조건을 통과한 범위·되돌릴 후보·진행 업무 보존 | 현재 배포 경로 유지, Engine 검증용 Cloud 배포는 독립 인수 |
| Monitor → 다음 Build | 실패 원인·기능 ID·재현 사례·수정 후보의 연결 | 허용된 trace와 feedback → Engine 이슈 → 검토한 dataset 사례 |

ADLC의 네 단계와 운영 결과의 환류는 [공식 ADLC 설명](https://www.langchain.com/blog/the-agent-development-lifecycle)을 따릅니다. 이 표의 Store OS 작업 분할은 본 설계의 제안입니다. 각 기능에 새로운 agent loop나 분석 플랫폼을 만드는 방식으로 적용하지 않습니다.

Engine은 **일반 trace 분석·이슈·수정 제안**과 **Cloud 배포에서의 자동 재현·preview 검증**을 나누어 도입합니다. 후자는 현재 공식 문서상 접근이 허용된 조직의 비공개 베타이며 외부 호스팅 agent는 지원하지 않습니다. 계정 조건이 없으면 C05/C06과 기존 CI로 비교하고, 일반 분석에 필요한 연결부터 준비합니다. [공식 Engine 조건](https://docs.langchain.com/langsmith/engine#beta-validate-fixes-by-running-your-agent) · 확인일 2026-10-10.

참고 트렌드 문서의 ‘trace가 정본’은 agent 실행을 분석하는 기록으로 적용합니다. 주문·금액·현재 권한·완료의 정본은 Store OS DB/API/provider 영수증입니다. 발표 자료의 성능 수치나 로드맵을 우리 제품의 보장 성능·이미 사용 가능한 기능으로 옮기지 않습니다.

## 9. Langfuse에서 LangSmith로 전환

| 순서 | 바꿀 것 | 확인·복귀 |
|---|---|---|
| 계약 정리 | 생태계 규약·trace 목적지·설정·배포·센서를 같은 변경에서 갱신 | 옛 규칙을 env만으로 우회하지 않음 |
| 합성 검증 | 독립된 동일 fixture run으로 양쪽 결과 비교 | 실 고객 run을 복제하지 않음 |
| 개발·평가 연결 | 전 기능 dataset/trace 등록과 SDK runner·Engine context | 비연결 기능은 명시적 사유 |
| 새 run 전환 | 지정된 새 run만 LangSmith route pin | 기존 run은 옛 sink·artifact 유지 |
| 관측 복귀 | 새 접수 route를 이전 설정으로 되돌림 | 진행 run의 sink를 조용히 변경하지 않음 |
| 운영 인수 | 실제 수신·필드·비용·보존·권한·삭제 확인 | 조건 미충족이면 해당 실제 데이터 전송 제한 |
| 정리 | 옛 run drain·보존 책임 종료 뒤 미사용 배선 제거 | 보존 중 trace/dataset을 무조건 대량 이관하지 않음 |

새 adapter는 입력 projection을 받아 SDK를 사용하는 작은 접합부입니다. 기존 OTel 경로는 Langfuse에 남은 run의 배선으로 사용하고 동일 run의 LangSmith SDK와 함께 보내지 않습니다. `TraceRouteBindingV1`은 현재 authority DB의 서버 관리 필드로 고정합니다. bootstrap 때 이미 존재하는 run에는 승인된 기존 route를 결속하며, route 미상 run을 환경변수만 보고 임의 전송하지 않습니다.

전환 대상 정본은 AGENTS.md, docs/agents/langchain-ecosystem.md, PLAN29/51/66의 관측 조건, trace_destination·sink health, deployment secret allowlist, 생태계/trace schema 센서입니다. 본 설계는 이 파일들의 운영 결정을 이미 변경한 기록이 아닙니다. 구현 변경과 함께 정합화합니다.

삭제·보존은 trace뿐 아니라 example·feedback·annotation·attachment·Engine 파생 이슈·백업까지 대상을 식별합니다. 선택한 배포/플랜의 개별 삭제·retention API와 실제 반영을 검증해야 합니다. project 전체 삭제를 고객 한 명의 삭제 대용으로 쓰지 않습니다. 검증되지 않은 실제 자료의 전송은 열지 않고 합성 평가를 계속합니다.

## 10. 구현 접합부와 변경 순서

아래는 목표 연결점입니다. F에는 평가 계약·카탈로그·application scenario의 부분 구현이 있으며 W에는 아직 통합하지 않았습니다. 현재 증거는 [공통 인계](../release/plan71/HANDOFF_current.md)를 따릅니다. 나머지 제안 경로의 구현 여부는 실행 대장에서 확인합니다. 기존 재사용 파일은 기능별 적용표에 연결돼 있습니다.

| 묶음 | 제안 변경 | 기존 연결점 | 완료 확인 |
|---|---|---|---|
| AP-01 범위·계약 | 기능 application registry, candidate·scenario manifest 검증 | 기존 기능 대장·manager_workload_catalog | 71개 모두 실행 유형·원천·oracle·미구현 사유 존재 |
| AP-02 목적지·가림 | observability/langsmith_exporter.py, trace_route_binding.py | runtime_trace, observability, trace_destination | 모든 외부 채널의 PII·임의 route 차단 |
| AP-03 실행 추적 | observability/langsmith_scope.py, 제한 callback 설정 | native/legacy/dossier/tick/use case | parent/child·거절·재시도·종결·비용 1회 |
| AP-04 평가 adapter | evaluation/langsmith_adapter.py, dataset_mirror.py | eval_automation, golden_jobs, experiment_gate | 같은 version의 실제 실험과 기존 판정 연결 |
| AP-05 전체 시나리오 | evaluation/application_scenarios.py, fixture provider | 기존 API·run_factory·run_tick·PG/E2E | 각 기능 정상/실패 사례의 실제 결과와 대역 범위 표시 |
| AP-06 Engine 배포 | evaluation/readonly_replay.py, agent_server.py, replay_auth.py, 평가용 langgraph.json | 기존 graph 조립·읽기 도구·model gateway | auth·schema 무효과·읽기 전용·의미 parity |
| AP-07 업무 확장 | 기존 카탈로그·typed 도메인·도구·skills·API·UI 확장 | 64개 기능의 현재/인접 경로 | 기능별 source/compute/prepare/act/verify 계약과 사용 흐름 |
| AP-08 전환·수명 | route pin·전송 복구·삭제·retention·old run drain | trajectory·거버넌스·배포 | 단일 sink·업무 보존·복귀·파기 검증 |
| AP-09 전체 인수 | 영향 feature+SEAM+실환경+readiness 증거 | 기존 CI·G66/G68·출시 대장 | 범위별 관문 판정; 미실행/외부 차단은 통과 아님 |

AP-01 뒤 AP-02/04의 계약 준비와 AP-07의 독립 업무 설계·시험 작성은 병행할 수 있습니다. AP-03은 AP-02를, AP-05는 AP-04의 실행 계약을, AP-06은 AP-02/03의 안전한 추적과 평가 신원을 사용합니다. AP-08은 합성 경로 인수 뒤 진행합니다. Phase 6의 실제 전체 검증은 최신 후보의 업무 변경을 쌓기 전에 인계 순서대로 닫습니다. 그동안 다른 기능의 계약·사례·독립 경로 작업은 전체 대장에 유지합니다.

## 11. 검증 설계와 설계 실패 조건

| 검증 | 실패를 드러낼 입력·상황 | 통과 기준 |
|---|---|---|
| 범위 | 71개 중 하나의 adapter/oracle/미연결 사유 누락 | 대장 누락 0, 기존 165개 ID 연결 유지 |
| trace 가림 | input/output/error/tag/event/attachment/comment에 각각 시험 PII | 허용하지 않은 내용 수신 0, 차단 이유는 살균됨 |
| route | 위조 project/header/feature, replica 환경변수 | 고정된 단일 목적지 외 전송 0 |
| 계층·비용 | child·retry·복구·outbox가 섞인 실행 | 실제 provider 요청별 비용 1회, 원장 합계 일치 |
| 전송 장애 | enqueue 성공·수신 실패·query 불일치·process 종료 | 서로 다른 상태로 기록, 업무 효과 재실행 0 |
| dataset | 미검토 trace 복사·원문 ref 위장·attachment 복사 | 승격 거절, 유효한 공개 범위만 업로드 |
| 평가 동등성 | baseline/candidate schema·fixture·clock·모델 pin 불일치 | 비교 실패/미판정, 결과 혼합 금지 |
| 승격 | 소표본·skip·안전 실패·unknown 비용 | 기존 gate 통과로 변환되지 않음 |
| Agent Server | schema/read/update 요청·위조 replay marker | 업무 쓰기/provider 호출 0, 인증 우회 0 |
| readonly replay | 예약·기억 쓰기·발송·완료 도구 요청 | 해당 도구 실행 0, 제한된 평가 범위 명시 |
| full scenario | 접수 응답 유실·claim 뒤 kill·stop race·receipt 재생 | 같은 후보의 실제 상태/멱등/권한 불변식 충족 |
| 여러 기능 | 예약→캠페인, 단가→마진, 불만→절차 등 | 기존 SEAM-01~08과 해당 업무 결과 모두 확인 |
| 성능 | 사전 부하의 동시 대화·책임·due 집중·429·PG 포화 | 기존 고정 지연/예산 조건과 매장 간 격리 충족 |
| 전환·복원 | 진행 run 중 sink 전환/rollback·backup restore | run 권위 보존·중복 효과 0·파기 대상 재노출 0 |

실패 가설은 세 가지입니다. 첫째, 추적 편의를 위해 raw callback을 열어 개인정보가 나갑니다. 둘째, Engine 읽기 전용 시연의 성공을 실제 승인·쓰기·복구 성공으로 오인합니다. 셋째, 기존·새 실행과 sink를 동시에 켜 비용이나 외부 효과가 중복됩니다. 각각 전송 전체 표면의 canary, 평가 범위 분리와 DB oracle, 단일 run owner/route와 비용·효과 대사로 검증합니다.

## 12. 구현 시 채울 환경 값

LangSmith 조직/region/project·credential 공급, Engine 사용 권한과 베타 접근, 평가 Agent Server의 고정 버전, 격리 fixture DB/스토리지, 실제 데이터 공개·보존·삭제 정책, 기능별 모델/평가 예산과 기존 사전 임계값은 환경 값으로 남습니다. 값을 추측해 설정하거나 유료 기능을 켜지 않았습니다.

이 값이 필요한 배포·실환경 인수는 조건이 채워진 뒤 수행합니다. 문서·도구 계약·합성 사례·전체 기능 구현 연결은 그 전에도 진행할 수 있습니다. 고객 파일럿과 전문가 사인오프 등 기존 외부 조건은 전체 기능 목록에 남기고 실제 완료 근거와 연결합니다.
