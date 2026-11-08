# 매장 업무 방식 — 저장·API·실행 계약 설계

작성일: 2026-10-24 · 상태: 제안 계약, 구현·migration·실제 실행 전

상위: [제품·화면 설계](b2c-workflow-studio-20261024.md) · [기존 제품 철학](../../MEMORY.md) · [구현 순서 WP00~12](../../.omx/plans/b2c-release-completion-20261024.md)

아래 타입·필드·경로는 이번 설계의 제안입니다. 기존 제품에 해당 API나 표가 이미 있다는 뜻이 아닙니다. 구현 시 ports·현재 DTO·SQL·runtime과 함께 계약을 확정하며, 새 실행 엔진을 만들지 않습니다.

## 1. 현재 자산과 확장 경계

| 소유 자산 | 재사용 | 확장할 부분 |
|---|---|---|
| [PlanState·PlanChange](../../src/domain/entities/manager_plan_revision.py) | head revision CAS, 단계 generation, 의미 digest, 유지 단계 보존 | 현재 단계 추가·취소와 활성 8개 상한을 범용 편집기로 오해하지 않음. 지원 행동별 계약을 넓히며 제한을 단순 삭제하지 않음 |
| [manager_plan 도구](../../src/infrastructure/agents/tools/manager_plan.py) | 현재 계획 조회·수정의 도구 연결 | 현재 커널 F03/F05/F06/F07 허용 목록과 제품 F001~064를 명시적으로 대응. 새 기능은 reader/action/verifier/복구를 연결한 뒤 노출 |
| [WorkPlan 저작 포트](../../src/domain/interfaces/ports/work_plan_authoring.py) | 미완 초안·revision-bound review·원자 발행·진행 업무 전환 | 현장 점검 정의의 의미는 유지. 공통 저작 패턴을 재사용하되 재무·예약 업무를 점검 항목으로 위장하지 않음 |
| [운영 지시](../../src/domain/entities/operating_instruction.py) | 원문 인용·지원 행동·allow/revoke·현재 정책 | 행동별 유효기간·대상·금액·횟수·조건을 추가. 기존 코드가 미지원한 한도를 저장만 하고 무시하지 않음 |
| [내구 실행](../../src/infrastructure/agents/tick_driver.py) | 기존 LangGraph checkpoint·Command resume·동기 내구 저장 | 정의 적용과 실행 회차 연결, 새 버전 전환·수신 trace·같은 효과 대사 |
| [대화 패널](../../web/components/ManagerConversationPanel.tsx) | 신원/매장별 대화 수명·초안·접수 불명·같은 업무 복귀 | 현재 workflow·선택 블록·정의 revision을 조회 문맥으로 전달. UI가 실행 권한을 전달하지 않음 |

LangChain/Graph/Deep Agents 설치본은 직전 점검의 1.3.15/1.2.11/0.7.5입니다. 구조화 변경안은 명시 `ToolStrategy`를 사용합니다. `interrupt(value)` 등 설치 signature를 지키고 최신 문서의 미지원 옵션을 그대로 쓰지 않습니다. [생태계 규약](../agents/langchain-ecosystem.md) · [공식 구조화 출력](https://docs.langchain.com/oss/python/langchain/structured-output) · [공식 상태 지속성](https://docs.langchain.com/oss/python/langgraph/persistence)

## 2. 서로 다른 여섯 수명

| 제안 객체 | 핵심 필드 | 정본·수명 |
|---|---|---|
| Workflow | workflow_id, tenant/store, title, current_definition_revision, current_activation_id | 매장의 지속 업무 식별자. 채팅을 닫아도 유지 |
| DefinitionRevision | revision, goal/criteria, triggers, steps, dependencies/branches, fixed_constraints, required_capabilities, source_refs, semantic_digest | 불변 업무 의미. 바뀌지 않은 step_id 보존 |
| LayoutRevision | layout_revision, definition_revision, positions, collapsed_groups | 표현 전용. 위치 이동은 의미 버전·운영 회차를 바꾸지 않음 |
| Draft / ChangeProposal | draft_revision, base_definition_revision, source_message_ref 또는 GUI command, typed_patch, semantic_diff, validation_ref | 미완 저장·제안. 권한·실행 근거가 아님 |
| Activation | activation_id, definition_revision, authorization_ref/epoch, effective_from, in_flight_policy, state | 어떤 정의를 언제 어떤 위임으로 운영하는지 결정 |
| Occurrence / RunBinding | occurrence_key, activation_id, definition_revision, goal/case/run/thread, plan_revision, result_refs | 한 회차의 실제 실행. 정의가 바뀌어도 과거 결과 보존 |

이는 논리적 구분이며 여섯 새 테이블을 확정하는 요구가 아닙니다. 기존 goal/Case/책임·회차/정책 원장과 중복하지 않도록 WP01에서 저장 소유권을 매핑합니다. 새 자료는 반환·보존·파기·파생 접근권 대장에 같은 변경으로 등록합니다.

### 업무 정의에 들어갈 것

- 목표: 무엇을 달성할지, 관찰 기간, 완료 조건과 자료 부족 시 판정.
- 시작: 수동·시각/요일·사건, 매장 시간대, 효력 기간, 휴무·밀린 회차 처리.
- 단계: 안정적인 step_id, 사용자 이름, 등록 capability와 버전, typed 입력·출력, 접근 가능한 원천 참조.
- 연결: 정상/조건/실패 등 명시된 의미, 자료형과 선행 결과, 조건별 기본 경로.
- 고정 제약: 반드시 지킬 순서·금지 행동·대상·행동 경계. 권한 한도 자체는 별도 운영 정책이 소유.
- 결과: action receipt, 실제 outcome, goal observation을 구분하는 verifier 및 필요한 현장 사실.
- 복구: 허용된 재조회·같은 효과 재개·다음 확인·인계 조건, 횟수·시간·비용 상한.

tenant/store/actor·현재 권한·실행 신원은 서버가 정합니다. 모델이 임의로 쓰는 자유 필드가 아닙니다. 실제 자격은 기존 vault/연결 참조로만 다루고 JSON·템플릿·채팅에 비밀을 저장하지 않습니다.

## 3. 편집 연산과 의미 비교

공통 편집 명령은 `command_id`, `expected_draft_revision`, `base_definition_revision`, `operations`, `source_ref`를 갖습니다. 서버는 같은 command_id+같은 본문이면 기존 receipt를 반환하고, 같은 ID로 다른 본문을 보내면 충돌을 반환합니다.

| 연산 | 의미 | 검증 |
|---|---|---|
| create_from_goal / instantiate_template / create_empty | 세 저작 진입점 | 같은 정의 타입·매장 범위·자료 접근; 템플릿의 계정·위임 복제 금지 |
| add_step / remove_step / update_step | 행동·입력·대상 변경 | 등록 행동·필수 결과 검사·연결 자료형·남은 참조 검사 |
| connect / disconnect / set_branch | 선행 관계·조건 분기 | 도달 가능성·타입·기본 경로·루프 제한·금지 순서 |
| set_trigger / set_goal / set_constraint | 반복 시점·업무 목표·제약 변경 | 목표 기준 변경과 실행 계획 변경 구분, 시간대·효력·필요 권한 재검사 |
| set_layout | 위치·접힘 등 표현 변경 | 별도 layout revision; 의미 digest/실행 버전 유지 |

JSON 객체 키 순서·자동 연결 ID 재번호·화면 크기·좌표는 업무 의미 변경량에 넣지 않습니다. 노드/단계 ID를 보존하고, 의미 hash는 정해진 canonical projection으로 계산합니다. 이 projection은 독립 평가 대상이며 배열 정렬만으로 모든 분기의 의미가 같다고 보지 않습니다.

채팅은 전체 정의를 무제한 재생성하는 경로보다 typed patch를 기본으로 사용합니다. 필수 구조를 크게 바꾸는 제안은 영향받는 행동·결과·기존 회차를 명시합니다. 원문과 적용 영수증을 연결하고 새 입력 없이 다른 매장의 초안을 바꾸지 못하게 합니다.

## 4. 검사·시험·적용

### 검사 결과 계약

ValidationResult는 정의 revision/digest, capability registry version, policy epoch, 원천/연결 revision과 검사 시각을 묶습니다. 오류는 `path`, `reason_code`, 사용자 문구, 가능한 복구, 재검사 필요 조건을 반환합니다.

검사 순서는 다음과 같습니다.

1. 신원·매장·현재 역할·정의 접근권.
2. 스키마·안정 ID·자료형·연결·도달 가능성·bounded 반복.
3. 지원 행동·현재 provider 지원·필수 reader/action/verifier/복구 경로.
4. 현재 자료·기간·단위·완전성·출처·파생 접근권.
5. 행동별 위임·대상·금액·횟수·기간·금지 조건·비용 예약 가능성.
6. 필요한 시험·영향받는 기존 회차·전환 가능성.

ValidationResult는 영구 실행 권한이 아닙니다. 적용과 효과 직전에 현재 상태를 다시 검사합니다. 원천의 freshness는 도메인 계약으로 정하며 모든 행동에 동일한 임의 TTL을 적용하지 않습니다.

### 시험 계약

Trial은 별도 trial_id·합성/비식별 입력 snapshot·도구 모드·모델/프롬프트/정의 버전·trace·사용량·expected/actual을 저장합니다. 운영 run의 replay를 그대로 사용하지 않습니다. 실제 효과를 내는 행동은 검토된 대역/비효과 경로가 있을 때만 시험하며, 없으면 `trial_not_supported`로 표시합니다. 실제 provider 인수는 별도 허용 환경에서 수행합니다.

‘경로 확인’, ‘실모델 시험’, ‘실공급자 확인’, ‘실제 목표 결과’를 별도로 기록합니다. 그래프 컴파일 성공이나 모델의 자기평가만으로 실제 완료를 판정하지 않습니다.

### 적용 계약

적용 명령은 `expected_active_revision`, `draft_revision`, `validation_ref`, `requested_effective_mode`, `in_flight_policy`, `command_id`를 갖습니다. 서버는 기존 위임 또는 명확한 점주 지시의 source_ref로 허가를 판단합니다.

- 기본은 **다음 회차부터 적용·현재 회차 유지**입니다. 다음 발생 시각과 적용할 버전을 사용자에게 알려 줍니다.
- 현재 회차까지 바꾸는 경우, 실행되지 않은 단계의 영향·예약·중복 효과·결과 기준을 검사합니다. 이미 dispatch한 효과는 취소되지 않은 기존 효과로 계속 대사합니다.
- 정의의 새 revision·활성화 결정·후속 회차 생성 근거는 원자적으로 저장합니다. scheduler는 저장된 activation을 읽어 회차를 만들며 UI 성공 응답만으로 예약하지 않습니다.
- 같은 작업이 중복 생성되지 않도록 workflow/activation/영업일·발생 사건으로 회차의 업무 키를 정합니다. 공급자 효과의 멱등키는 정의 revision만으로 새로 만들지 않고 기존 사업 수요·실행 원장에 결속합니다.
- 생성·부분 수정·GUI 저장·업무 실행의 idempotency 경계는 서로 다릅니다. 한 key를 모든 계층에 재사용하지 않습니다.

## 5. 제안 API 표면

경로 이름은 제안이며 구현 시 기존 `/v1/manager` 라우팅·BFF·OpenAPI 생성 규약에 맞춥니다. store scope는 인증된 현재 문맥에서 확인합니다.

| 제안 경로/명령 | 책임 | 중요한 응답 |
|---|---|---|
| GET `/v1/manager/workflows` | 현재 매장에서 접근 가능한 업무 정의 목록 | 적용/작성 상태, 다음 회차, 현재성 |
| GET `/v1/manager/workflow-capabilities` | GUI와 채팅이 쓸 지원 행동·필요 자료·제약 | 입력/출력 schema ref, 효과 종류, 준비/미지원 사유 |
| POST `/v1/manager/workflows` | 빈 정의·템플릿·목표 기반 초안 생성 | workflow_id, draft_revision, 초기 누락 |
| GET `/v1/manager/workflows/{id}` | 초안·적용 정의·현재 version과 표시 | 각각의 revision과 권한별 projection |
| PATCH `…/{id}/draft` | 공통 typed patch 적용 | receipt, 의미 diff, 저장 revision, 남은 문제 |
| PATCH `…/{id}/layout` | 표현 배치만 저장 | layout revision; 의미/실행 상태 변경 없음 |
| POST `…/{id}/validate` | 현재 정의와 환경 검사 | bound ValidationResult, 사실/연결/권한 부족 |
| POST `…/{id}/trials` | 효과 없는 시험 접수 | trial_id, 접수 상태, 실제 결과 조회 경로 |
| POST `…/{id}/activate` | 위임 안의 운영 적용·예약 | activation receipt, 적용 시점, 기존 회차 영향 |
| POST `…/{id}/control` | pause/resume/stop/restore_revision | 요청 상태와 실제 반영 상태, 진행 효과·후속 |
| GET `…/{id}/revisions`·`…/{id}/occurrences` | 변경 이력·회차·실행 당시 정의 | 원천/결과 참조와 현재 접근권 |
| 기존 대화 message API + workflow context | 채팅 생성·수정·진단 요청 | 같은 command/definition/receipt와 대화 연결 |

409는 오래된 revision 또는 같은 command의 다른 본문, 403은 현재 범위·권한 거절, 422는 정의/연결/의미 오류, 202는 비동기 접수입니다. 공급자 결과 불명은 네트워크 성공/실패 상태만으로 단정하지 않고 도메인 상태로 반환합니다. 구체 DTO·문구는 생성 타입·BFF·클라이언트·시험에서 함께 변경합니다.

## 6. 중지·재개·복귀와 동시성

작성 상태는 draft/needs_facts/invalid/ready, 적용 상태는 inactive/scheduled/active/pausing/paused/stopping/stopped, 실행 상태는 기존 Case/run의 실제 상태를 사용합니다. 새 상태를 기존 enum에 무조건 합치지 않고 projection 경계를 둡니다. 기존 책임 엔티티의 active/stopped에 없는 pause/resume은 별도 구현·전환 검증이 필요합니다.

- pause: 신규 회차·dispatch를 차단하고 진행 중 효과는 현재 규칙으로 조회합니다. 반영 전에는 ‘멈춤 완료’로 표시하지 않습니다.
- resume: 현재 위임·입력·연결을 재검사하고 원칙적으로 다음 정상 회차부터 이어 갑니다. 놓친 기간의 주문을 몰아서 실행하지 않습니다.
- stop: 새 업무를 중지하고 미완 약속·외부 결과 불명·보존할 원장은 남깁니다. 재사용은 새 활성화로 기록합니다.
- restore_revision: 과거 정의 내용으로 새로운 적용 결정을 만듭니다. 기존 원장·효과·실행 결과를 되돌리지 않습니다.
- 동시 수정: CAS로 하나만 채택하고 다른 쪽은 최신본과 diff를 받습니다. 표현 변경끼리는 의미 변경과 분리하지만 삭제된 단계의 layout 쓰기는 거절합니다.
- 철회와 실행 시작: 기존 정책 epoch·dispatch 획득 순서로 결정합니다. 철회가 먼저면 새 효과가 없고, 실행이 먼저면 기존 효과의 대사만 이어 갑니다.

## 7. 실행 엔진 연결

업무 정의는 사용자 목표·고정 제약·지원 행동·결과 기준으로 기존 매니저에 전달합니다. 기존 LangGraph는 내구 실행, LangChain/Deep Agents는 판단·도구 조합, Store OS 포트는 권한·예산·저장·외부 효과를 소유합니다.

`상황에 맞게 처리` 블록은 허용된 capability 집합과 고정 제약 안에서 조사·대안을 구성할 수 있습니다. 고정한 순서·조건을 모델이 무시하거나 새로운 실행 도구를 임의 등록할 수 없습니다. 커널의 제한을 넓힐 때는 API·포트·도구·영수증·verifier·복구·회귀를 같은 묶음으로 완성합니다.

전문 하위 Agent는 필요한 문맥 분리 등에 기존 조립 경로로 사용합니다. 노드마다 별도 Agent를 만들어 목표·예산·중복 효과의 책임을 흩뜨리지 않습니다. 원시 hidden reasoning 대신 허용된 입력·선택 이유·도구·실제 결과를 관찰합니다.

## 8. 관측·자료 생애주기

trace에는 workflow/definition/activation/occurrence/goal/Case/run·하위 실행·command·trial·정책/도구 버전과 결과 참조를 연결합니다. actor_id·비밀·원문 개인정보를 외부 sink에 무조건 보내지 않습니다. 기존 단일 sink·명시 exporter·불투명 참조 정책을 따릅니다.

원천/응답 참조는 권한 있는 조회로 의미를 확인할 수 있어야 합니다. 해시나 ‘완료’ 이벤트만으로 검증하지 않습니다. 초안·제안·배치·채팅·시험·trace 참조·검색/기억 파생물도 반환·삭제·보존·복원 후 재삭제의 소유 범위를 정합니다.

운영 모니터링은 담당자·조회 경로·경보 조건·실제 수신·복구 확인을 갖출 때만 작동 중으로 표시합니다. UI 진행 점이나 캐릭터 동작은 실행 관측을 대체하지 않습니다.

## 9. 구현 순서와 미결

1. WP01/02: 정의·배치·위임·행동 카탈로그와 현재 코드 호환 경계를 고정합니다.
2. WP03/04: 채팅·GUI의 같은 patch·검사·영수증을 연결하고 GUI만으로 생성하는 정상 경로를 먼저 완성합니다.
3. WP05/06/07: 비효과 시험·활성화·실제 자료·마감/마진의 수직 업무를 같은 후보로 인수합니다.
4. 다른 모듈·실제 공급자·중지/복구·반환/파기·운영 경보를 기존 B2C 계획 순서로 확장합니다.

미결은 실제 그래프 라이브러리, 정의별 입력 크기·단계 수·반복 상한, 도메인별 freshness/시험 요구, rollout의 실제 공급자·환경 조건입니다. 기존 상한을 근거 없이 해제하거나 새 숫자를 임의 출시 기준으로 정하지 않습니다. [인수 시나리오](assets/b2c-workflow-20261024/acceptance.json)를 구현 전에 고정하고 실제 trace·DB·UI·공급자 결과로 대조합니다.
