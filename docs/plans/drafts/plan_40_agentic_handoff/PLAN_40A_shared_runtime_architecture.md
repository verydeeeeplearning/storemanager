# PLAN_40A — 공통 Agent Runtime·위임 루프 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — 실행 소유권은 PLAN_28/39·07/27/33/34·23·08에 이관 |
| 상위 문서 | `PLAN_40_agentic_manager_implementation_index.md` |
| 기존 권위 | `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md`, `PLAN_39_agent_system_evolution.md`, `src/domain/interfaces/ports.py` |
| 범위 | F01~F10이 공유하는 감지·case·계획·승인·실행·모니터링·보고·학습 spine |

## 1. 핵심 아키텍처 결정

### ADR-40A-01 — 사용자 업무를 `ManagerCase`로 묶는다

기존 Store OS의 `graph_run`, `approval_request`, `outbox`, capability 결과는 각자 자기 lifecycle을
유지한다. F01은 이 데이터를 복제해 새로운 권위 저장소를 만들지 않고, 사용자가 관리할 하나의 업무
단위인 `ManagerCase`와 read projection으로 묶는다.

`ManagerCase`는 다음을 답한다.

- 무엇이 감지됐는가?
- 정상인가, 확인이 필요한가, 결정이 필요한가?
- 이 일이 해결되면 어떤 사용자 목표가 달성되는가?
- 누가 다음 행동의 owner인가?
- 어떤 run·approval·outbox·vendor receipt가 이 업무에 속하는가?
- 지금 사용자가 해야 할 일은 정확히 하나로 무엇인가?
- 언제 자동 재확인하고, 언제 사람을 다시 호출하는가?

`ManagerCase`는 **business coordination bounded context**다. 담당자·다음 점검·사용자 목표·수동 종결
사유는 canonical하게 소유하지만, graph/approval/outbox/vendor/capability의 기술 상태와 실행 권한은
소유하지 않는다. 기술 상태는 원 authority event를 읽어 projection하며 직접 덮어쓰지 않는다.

### ADR-40A-02 — 기능마다 graph를 복제하지 않는다

공통 graph skeleton을 유지하고 capability manifest와 domain handler를 주입한다.

```text
receive_event
  → correlate_case
  → sense
  → validate_freshness_and_completeness
  → select_decision_mode
  → decide_deterministically | typed_model_decision | bounded_inner_agent | async_dossier
  → policy_gate
  → internal_apply | stage_immutable_preview
  → interrupt_if_required
  → approval_transaction(approval + RESUMING + linked_outbox)
  → consume_single_use_resume | finish_without_effect
  → project_case_and_briefing
  → propose_learning
```

외부 effect run은 승인-linked outbox enqueue 또는 내부 결과를 남기면 짧게 끝난다. vendor callback,
status poll, timeout은 각각 새 event와 새 frozen run을 만들며, 최초 run이 며칠간 receipt를 기다리지 않는다.

기존 `build_capability_graph()`의 identity/checkpoint/resume/outbox semantics를 확장하되, 기능별로
LangGraph의 권한 시스템을 새로 구현하지 않는다.

### ADR-40A-03 — 판단 수단은 가장 단순한 것으로 선택한다

우선순위는 다음과 같다.

1. 결정론 코드로 완결되면 rule/domain service를 사용한다.
2. 불확실한 분류·요약이 한 번이면 typed single model call을 사용한다.
3. 제한된 여러 R0/R1 조회가 필요할 때만 bounded LangChain inner agent를 사용한다.
4. 장시간 여러 출처를 조사하고 artifact를 만들 때만 async Deep Agents job을 사용한다.

모델이 더 그럴듯하게 말할 수 있다는 이유로 결정론 로직을 모델로 옮기지 않는다. 특히 동의, 근무
제약, 임금·급여 계산, 소진일, 비용·마진, deadline, severity threshold, runbook transition은 코드가
소유한다.

### ADR-40A-04 — 외부효과의 유일한 문은 approval-linked outbox다

LangChain tool, Deep Agent, MCP, sandbox, API route, background worker가 vendor adapter를 직접 부르지
않는다. R3/R4의 허용된 effect는 다음 순서를 정확히 따른다.

1. server-owned `ToolSpec` 복원
2. canonical arguments와 evidence refs 검증
3. `ToolPolicyGateway.prepare()`
4. immutable preview/payload/recipient/time/cost hash 저장
5. durable interrupt
6. 사용자/관리자 승인 또는 거절
7. **하나의 승인 transaction**에서 approval=`approved`, run=`RESUMING`, linked outbox row 1개와
   aggregate action이면 immutable child-step journal까지 함께 생성; 하나라도 실패하면 전부 rollback
8. 다음 graph tick이 single-use resume nonce를 소비하고 승인된 outbox의 존재·hash binding을 확인
9. resume가 끝나 dispatch 가능해진 row를 lease owner worker가 claim하고, execution authorization·현재
   revocation/kill-switch를 재검사한 뒤 vendor effect 실행
10. normalized receipt 저장; callback/status event가 새 frozen run을 만들고 case projection 갱신

이 순서는 현행 `PostgresApprovalProcessor`와
`test/integration/test_approval_outbox_atomicity.py` 계약을 보존한다. outbox는 resume transaction에서
나중에 만드는 것이 아니다. 보장은 exactly-once **enqueue**, at-least-once dispatch attempt이며,
effectively-once는 provider idempotency/status API가 검증된 connector에만 주장한다. 지원하지 않는 connector는
자동 dispatch를 허용하지 않는다.

### ADR-40A-05 — 사용자 학습은 무승인 권한 승급이 아니다

사용자의 수정·선택은 다음 세 경로로 분리한다.

- 사실 수정: canonical domain record의 명시적 정정 workflow
- 직접 설정: versioned delegation policy의 명시적 사용자 변경
- 추론 선호: propose-only soft memory candidate

반복 승인 이력은 A1/A2를 무승인으로 바꾸지 않는다. 학습은 기본 정렬, 설명, 제안 내용, 묶음 구성,
질문 순서를 개선해 사용자의 판단 시간을 줄이는 데 사용한다.

## 2. 기존 코드와 변경 지점

표의 상태는 구현 상태가 아니라 계획상 수정 유형이다.

| 상태 | 경로 | 계획 |
|---|---|---|
| 유지 | `src/domain/interfaces/ports.py` | 기존 runtime/model/tool/HITL/outbox 포트를 우선 재사용한다. 신규 port가 불가피할 때만 contract PR로 추가한다. |
| 확장 | `src/application/capability_tick.py` | capability purpose/data-class/decision-mode registry를 manifest 기반으로 이동한다. |
| 확장 | `src/infrastructure/runtime/graph_driver.py` | case refs, decision-mode route, projection hook를 추가하되 checkpoint/resume/act semantics는 보존한다. |
| 확장 | `src/infrastructure/kernel/capability_sensors.py` | F01~F10 sensor adapter 등록과 freshness/completeness metadata를 표준화한다. |
| 확장 | `src/infrastructure/runtime/tool_execution.py` | 신규 domain handler를 등록한다. 실제 effect는 기존 outbox 경계를 유지한다. |
| 확장 | `src/infrastructure/composition.py` | capability manifest, sensor, handler, projector를 composition root에서만 조립한다. |
| 확장 | `src/infrastructure/api/main.py` | 채택된 router를 명시적으로 `include_router`한다. import만 있고 mount되지 않은 endpoint를 금지한다. |
| 유지 | `src/infrastructure/agents/inner_agent.py` | R0/R1 bounded read와 typed output 검증만 허용한다. |
| 유지/확장 | `src/infrastructure/agents/mon03_deep_agent.py` | F06 dossier artifact shape만 확장하고 타 capability의 범용 transactional agent로 재사용하지 않는다. |
| 신규 | `src/domain/entities/manager_case.py` | framework-independent case aggregate와 transition 불변식 |
| 신규 | `src/domain/value_objects/manager.py` | severity, next-user-action, delivery/data/effect evidence, confidence/freshness, receipt 상태 |
| 신규 | `src/application/manager/correlate_case.py` | event를 기존/new case에 deterministic 연결 |
| 신규 | `src/application/manager/project_briefing.py` | case/run/approval/outbox 결과를 user read model로 변환 |
| 신규 | `src/application/manager/update_case.py` | append-only event와 current snapshot CAS 갱신 |
| 신규 | `src/infrastructure/persistence/manager_case_repository.py` | tenant/store-scoped PG adapter와 projection query |
| 신규 | `src/infrastructure/api/manager.py` | manager read/action API; 실제 approval은 기존 API/service에 위임 |

Clean Architecture에 따라 domain과 application은 infrastructure를 import하지 않는다. 신규 domain type이
DB·FastAPI·LangChain type을 직접 참조하면 `test/harness/test_clean_arch_boundaries.py`가 실패해야 한다.

### 2.1 구현 전 P0 공백 — proactive event가 실제 frozen run을 만들지 않는다

현재 automation registry는 schedule/event trigger와 review inbox를 저장하지만, schedule service identity는
local metadata이며 실제 capability LangGraph invocation이 아니다. 일반 run factory도 사용자 대리
`on_behalf_of` 경로 중심이다. “사용자가 지시하지 않아도 먼저 감지”하려면 caller가 위조할 수 없는
서버 전용 경계가 필요하다.

계획상 `create_automation_run()`은 다음을 원자적으로 수행한다.

1. enabled automation과 trigger event를 tenant/store scope로 읽는다.
2. tenant에 등록된 UUID service principal을 server-side에서 resolve하고
   `platform_service_account` auth type을 생성한다. API caller가 actor id를 공급하지 못한다.
3. event idempotency key로 기존 run을 조회한다.
4. 현재 traffic-bearing artifact manifest에서 capability version을 resolve한다.
5. tenant policy와 delegation policy를 compile해 full `PolicySnapshot`을 freeze한다.
6. `RuntimeIdentity`, policy, event/case ref, budget를 기존 run queue에 저장한다.
7. 동일 event retry에는 기존 run ref를 반환한다.

이 API는 public FastAPI route로 노출하지 않는다. scheduler/event worker와 composition root만 호출한다.
R3+ `platform_service_account` action은 기존 계약대로 HITL을 강제한다.
tenant-wide automation은 명시적 null-store scope 정책을, store automation은 유효 membership을 요구한다.
service principal requester와 사람 approver는 항상 달라야 하며 credential rotation/revocation을 audit한다.

대표 신규/확장 후보:

```text
src/application/automations/create_automation_run.py
src/infrastructure/runtime/run_factory.py          # trusted service-run method
src/infrastructure/api/automation.py                # metadata/review와 invocation 의미 분리
test/integration/test_automation_to_graph_run_pg.py
test/security/test_automation_service_identity.py
```

### 2.2 구현 전 P0 공백 — capability 정의를 한 catalog로 수렴한다

현재 capability validation, run allowlist, model purpose/data class, sensor registry, composition readiness가
여러 파일에 분산돼 있다. 신규 기능을 추가할 때 일부만 갱신되면 unknown capability가 부정확한 목적이나
sensor로 실행될 수 있다.

server-owned `CapabilityDefinition` catalog를 도입한다.

```text
capability_id
feature_ids[]
purpose
default_data_class
sensor_key
decision_modes[]
tool_names[]
  required_artifact_kinds[]
default_runtime_controls
max_risk_tier
async_job_kind?
projector_key
readiness_requirements[]
```

API validation, run factory, `CapabilityTickService`, sensor selection, tool registry validation과 readiness가
동일 catalog의 compiled view를 사용한다. 단 catalog는 artifact version이나 traffic route를 소유하지 않는다.
실행 가능 version은 기존 `RuntimeArtifactManifest`와 DB `model_versions`에서만 resolve하고 catalog는
요구 artifact kind와 parity를 검증한다. catalog에 없는 capability는
`manual_check` 같은 fallback을 사용하지 않고 run 생성 단계에서 fail-closed한다.

기존 capability ID를 사용자 F01~F10과 1:1로 늘리지 않는다. 기본 조합은 다음과 같다.

```text
F02 = exe01 + peo02
F03 = peo01 + peo02
F04 = peo02 + lab01
F05 = mon02 (+ future settlement capability)
F06 = mon03
F07 = exe02 + int02
F08 = gro01 (+ customer-case lifecycle)
F09 = future inc01
F10 = gro03 consuming int01/int02/mon02 facts
```

## 3. 공통 도메인 모델

### 3.1 ManagerCase

계획상 최소 필드:

```text
ManagerCase
  id: UUID
  tenant_id: UUID
  store_id: UUID | null
  feature_id: F01..F10
  primary_capability_id: existing capability ID
  contributing_capability_refs[]: immutable capability/run/result refs
  case_type: server-owned enum
  source_fingerprint: stable dedupe/correlation digest
  goal_ref: immutable goal/policy reference
  title: safe user-facing summary
  severity: normal | info | attention | urgent | critical
  lifecycle: detected | assessing | planned | awaiting_approval |
             executing | monitoring | resolved | cancelled | failed | needs_takeover
  user_attention: none | digest | decision | immediate
  next_user_action: zero-or-one structured action
  owner_kind: agent | staff | store_manager | hq_admin | owner | scoped_specialist | external
  owner_ref: opaque subject ref
  due_at / next_check_at
  confidence: 0..1 plus basis
  freshness: observed_at, source_watermark, stale_after, stale_reason
  delivery_evidence_level: CONTRACT_ONLY | LOCAL_INTEGRATED | HOSTED_VERIFIED |
                           PILOT_VERIFIED | PRODUCTION_ACTIVE
  data_source_mode: LIVE | USER_INPUT | CSV | MANUAL_ATTESTATION | FIXTURE | MIXED
  effect_capability: READ_ONLY | PROPOSAL_ONLY | INTERNAL_WRITE | EXTERNAL_EFFECT | BLOCKED
  canonical_refs: domain records only
  run_refs / approval_refs / outbox_refs / receipt_refs
  version: CAS integer
  opened_at / updated_at / resolved_at
```

불변식:

- tenant_id와 store_id는 생성 후 변경하지 않는다.
- `critical`이라고 모델이 주장해도 server severity policy가 재계산한다.
- `resolved`는 기능별 completion predicate와 required receipt가 모두 충족될 때만 가능하다.
- `primary_capability_id`가 case type·completion contract·대표 지표를 소유한다. contributing capability는
  독립 identity/policy/run/receipt를 유지하며 권한이나 terminal state를 합치지 않는다.
- `EXTERNAL_EFFECT`는 connector 능력만 나타낸다. 실제 외부 완료는 normalized provider receipt와 기능별
  completion predicate가 모두 있어야 한다.
- `next_user_action`은 동시에 하나만 활성이다. 추가 선택은 명시적 선택지 배열로 그 action 안에 둔다.
- canonical record의 값은 projection payload로 덮어쓰지 않는다.
- `failed`와 `needs_takeover`를 “완료” count에 넣지 않는다.

### 3.2 CaseEvent

모든 변화를 append-only event로 남긴다.

```text
CaseEvent
  event_id
  case_id / tenant_id / store_id
  event_type
  actor_type / actor_ref
  source_type / source_ref
  occurred_at / ingested_at
  idempotency_key
  payload_ref / payload_hash
  evidence_refs
  runtime_identity_ref / policy_snapshot_ref
  redaction_profile
```

현재 snapshot은 event를 replay할 수 있는 projection이다. audit 목적의 원 event는 수정·삭제하지 않고,
개인정보 삭제 요청은 payload crypto-erasure/redaction tombstone과 법정 보존 메타데이터로 처리한다.

### 3.2.1 필드별 authority matrix

| 필드/상태 | canonical owner | ManagerCase 동작 |
|---|---|---|
| 담당자, 다음 점검, 사용자 목표, 수동 종결 사유 | ManagerCase | CAS와 append-only CaseEvent로 변경 |
| capability 계산/도메인 결과 | owning capability aggregate | ref와 safe summary만 projection |
| graph run status/checkpoint | graph runtime | runtime event에서 projection; case API 직접 변경 금지 |
| approval decision/hash | approval service | 기존 approval API를 호출하고 결과만 projection |
| outbox lease/dispatch/cancel | outbox service | authority service를 호출하고 결과만 projection |
| vendor accepted/delivered/completed | normalized receipt store | provider 상태를 재해석하지 않고 projection |
| business `resolved` | ManagerCase completion contract | 위 authority facts가 predicate를 충족할 때만 전이 |

`reopen`, `stop`, `cancel` API도 case row부터 바꾸지 않는다. 먼저 owning authority command를 호출하고,
성공 event를 받아 case를 갱신한다. projector가 기술 lifecycle을 직접 쓰는 경로는 architecture test로 막는다.

### 3.3 CompletionContract

각 case type은 코드로 등록한 completion contract를 가진다.

```text
required_facts
required_internal_writes
required_approvals
required_external_receipts
allowed_terminal_states
stale_policy
reopen_signals
human_attestation_required
forbidden_claims
```

예:

- F07 MVP는 export artifact와 사용자 `ordered_manually` 기록이면 `resolved_manual`이다. supplier receipt가
  없으므로 `ordered_external`로 끝낼 수 없다.
- F06은 dossier artifact가 준비돼도 `submitted`가 아니다. 사용자 접수번호와 제출 확인을 기록하기
  전에는 `ready_for_user_submission`이다.
- F08은 reply draft 저장만으로 고객 사건이 해결되지 않는다. manual publish와 고객 후속 상태 또는
  점주 종료 사유가 필요하다.

## 4. Event intake와 감지

### 4.1 입력 유형

| 입력 | 예시 | intake 방식 |
|---|---|---|
| scheduled | 출근 전, 마감 후, D-7, 주간 근무표 | `automation_registry` + hosted scheduler/event worker가 idempotent event 생성 |
| domain change | clock-out, shift change, manual check, grant update | same-transaction domain event 또는 outbox-to-internal-event |
| webhook | POS, vendor receipt, review | signature 검증→raw 저장→normalized event |
| user report | incident, 재고 입력, 고객 재응답 | authenticated product API가 event 생성 |
| runtime signal | outbox dead-letter, budget exhausted, connector stale | observability/runtime event adapter |

### 4.2 EventEnvelope

가능하면 기존 port vocabulary를 사용하되, application 입력에는 다음 필드를 강제한다.

```text
event_id, event_name, tenant_id, store_id, subject_refs,
occurred_at, observed_at, source_watermark, idempotency_key,
schema_version, payload_ref, payload_hash, trust_level, data_class
```

raw vendor payload를 graph state에 넣지 않는다. raw는 격리 저장하고 graph에는 normalized safe reference만
전달한다.

### 4.2.1 짧은 run과 긴 business case를 분리한다

직원 응답·공급사 접수·고객 재응답처럼 며칠 이어지는 업무를 하나의 LangGraph invocation이 계속
점유하게 만들지 않는다. `ManagerCase`가 장기 business lifecycle을 소유하고 각 event는 짧은 frozen
run을 새로 만든다.

```text
event A → run A → case planned/awaiting
receipt B → run B → case monitoring
timeout C → run C → case escalated
```

run들은 case_id와 parent correlation ref로 연결된다. 이 방식은 현재 DB-as-queue `/tick` 구조,
artifact version pin, checkpoint resume와 잘 맞고 오래된 graph/policy를 며칠 뒤 live state로 재사용하는
문제를 줄인다.

### 4.3 Dedupe와 correlation

- ingestion dedupe: `(tenant_id, source, external_event_id)` unique
- semantic dedupe: case type별 `source_fingerprint`
- correlation window: feature policy가 소유하며 모델이 정하지 않는다.
- 동일 문제의 재발: 기존 resolved case의 `reopen_signals`가 맞으면 reopen event; 아니면 새 case
- 여러 기능이 같은 원인: child case를 독립 유지하고 F01 briefing에서 `group_ref`로 묶는다.
- correlation confidence가 낮으면 자동 merge하지 않고 관련 후보만 표시한다.

### 4.4 Freshness와 데이터 부족

센서는 값뿐 아니라 다음 메타데이터를 반환한다.

```text
observed_at
source_watermark
stale_after
completeness_ratio
missing_required_fields[]
trust_level
source_mode: LIVE | USER_INPUT | CSV | MANUAL_ATTESTATION | FIXTURE | MIXED
```

stale 또는 필수 사실 누락 시 선택지는 세 가지뿐이다.

1. no-op과 다음 재확인 예약
2. 사용자에게 묶음 질문 1개 요청
3. 낮은 위험의 proposal-only 결과에 불확실성을 명시

가짜로 최신값을 채우거나 모델이 누락 사실을 추정해 실행하지 않는다.

## 5. 목표·정책 확인

### 5.1 정책 원천

- `tenant_policies`: 예산, 허용 모델/tool, connector secret refs
- `autonomy_state`: capability-level 기존 자율성 상태
- 신규 versioned delegation policy: 사용자 목표, 브리핑 시각, 묶음 기준, escalation, 금액·빈도 cap
- `RuntimeIdentity`와 `PolicySnapshot`: run 생성 시 위 원천을 frozen 실행 계약으로 변환

신규 정책은 기존 `tenant_policies`를 대체하지 않는다. 사용자 친화적 delegation policy를 server policy로
compile하고, runtime에는 compile된 snapshot만 전달한다.

채택 시 `PolicySnapshot` schema v2에 `delegation_policy_ref`, `delegation_policy_version`,
`delegation_policy_hash`, `compiled_authorization_digest`, `revocation_epoch`를 추가한다. provider,
graph-run encoder/decoder, DB constraint, frozen replay, artifact/canary parity를 같은 contract PR에서 바꾼다.
v1 decoder는 명시적 safe default로만 읽고 신규 proactive run은 v2 없이는 생성하지 않는다.

### 5.2 DelegationPolicyVersion

```text
policy_id, tenant_id, scope_kind(TENANT|STORE|FEATURE|STORE_FEATURE), store_id?, feature_id?, version,
goal, thresholds, digest_schedule, escalation_chain,
allowed_a0_actions, a1_bundle_limits, forbidden_actions,
effective_from, expires_at?, created_by, approved_by?,
supersedes_version, canonical_json, canonical_hash
```

정책 편집 UX는 diff, 적용 시각, 영향받는 기능, 기존 대기 run 처리 방식을 보여준다. 이미 생성된 run은
frozen snapshot을 유지하고, 새 정책이 기존 approval payload를 조용히 변경하지 못한다.

compile precedence는 `platform hard deny → 법률/동의/kill-switch deny overlay → tenant base → store override
→ feature override → store+feature override`로 고정한다. 같은 우선순위 충돌은 fail-closed, 모든 deny는
allow보다 우선, cap은 더 작은 값, retention은 더 짧은 값, escalation은 더 강한 값을 택한다. 미설정
매장에는 server-owned conservative tenant default를 상속하고 UI는 전체 JSON이 아니라 실제 override와
compiled diff만 보여준다. `owner`/허용된 `hq_admin`만 tenant policy를 activate하고, store scope override는
membership과 제품 결정에 따라 제한한다.

### 5.3 정책 승격과 강등

- A0 내부 자동화: eval·pilot·오류율 gate를 통과하면 범위를 넓힐 수 있다.
- A1/R3: 매 사건 immutable bundle 승인을 유지한다.
- A2/R4: 상시 위임을 지원하지 않는다.
- connector 오류, stale data, false positive, override 급증, 사용자 이의제기 시 자동 강등한다.
- 일반 정책 version 변경은 이미 생성된 run의 frozen snapshot을 바꾸지 않는다. 권한 회수·동의 철회·
  kill-switch·법적 금지처럼 즉시 효력이 필요한 항목만 별도 `revocation_epoch/current_deny_overlay`로
  승인 시점과 dispatch 시점에 재검사해 pending approval/outbox를 중단한다.

## 6. Decision mode 상세

### 6.1 DeterministicDecision

입력과 출력은 typed domain object이며 ruleset version을 기록한다. 추천·분류 결과는 다음을 포함한다.

```text
decision_code
facts_used[]
rule_refs[]
thresholds_used[]
alternatives[]
confidence_or_applicability
required_next_action
```

규칙 변경은 model prompt 변경과 분리해 eval하고, 재현 가능한 fixture/golden case를 둔다.

### 6.2 Typed single model decision

`ModelGatewayPort.complete()`만 호출한다. structured output은 최소 다음 shape를 따른다.

```text
action: NO_ACTION | USE_TOOL
tool_name?
arguments
evidence_refs[]
reason
uncertainty
```

모델의 evidence refs가 admitted context의 selected refs 부분집합이 아니면 block한다. free-form `reason`은
설명용이며 policy 판단 입력으로 사용하지 않는다.

현재 `AgentDecision` parser와 `ModelRequest.purpose`가 이 shape/purpose를 모두 수용하지 않으므로 암묵적으로
필드를 늘리지 않는다. `agent-decision.v2` 또는 기능별 typed result schema, allowed purpose migration,
provider prompt/parser, gateway compatibility decoder, inner-agent adapter, eval fixture와 회귀 test를 한
contract PR로 동결한다. v1 응답의 unknown field를 조용히 버리는 fallback은 금지한다.

### 6.3 Bounded LangChain inner agent

기존 `create_agent` 기반 `InnerAgentPort`를 사용한다.

허용:

- R0/R1 read/context tool
- 서버가 고정한 max turns/tool calls/token/cost/runtime
- before-model context trim/redaction
- tool-policy wrapper와 output sanitizer
- after-model structured output validator

금지:

- 자체 checkpointer와 별도 thread authority
- `interrupt()` 또는 사람 승인 UI 생성
- R2+ write, notify, publish, order, refund, commit
- 직접 memory write
- runtime identity/policy/tool schema 변경
- final answer를 external effect 완료로 표현

inner agent가 여러 read를 끝내면 outer graph에 typed proposal만 반환한다. outer graph는 이를 다시
server policy와 completion contract로 검증한다.

### 6.4 MON-03 Deep Agents

Deep Agent parent/child job은 F06 장기 dossier에만 사용한다.

- parent run이 goal, allowed sources, budget, artifact schema, deadline을 고정한다.
- child는 격리 VFS와 R0/R1 도구만 사용한다.
- source citation, stale marker, conflict, missing fact를 artifact에 포함한다.
- artifact는 proposal이고 신청 자격 확정·외부 제출 권한이 없다.
- cancel은 parent/child 모두 durable 상태로 전파한다.
- 완료/실패/cancel rollup은 parent trace와 case timeline에 join한다.
- 향후 다른 기능이 Deep Agents를 요구하면 별도 ADR과 subagent eval을 통과해야 한다.

## 7. 계획 수립과 사용자 질문 최소화

Agent plan은 자유 텍스트 목록이 아니라 typed `CasePlan`이다.

```text
plan_id / case_id / plan_version
goal_ref
steps[]:
  step_id, kind, owner, preconditions, risk_tier,
  expected_output_ref, deadline, compensation_ref
approval_bundle_ref?
monitoring_conditions[]
completion_contract_ref
```

질문 정책:

- 필수 사실이 여러 개면 한 번에 묶어 질문한다.
- 이미 canonical profile/domain record에 있는 값은 다시 묻지 않는다.
- 추론값을 사실처럼 prefill하지 않는다.
- 질문마다 “이 답이 어떤 결정에 쓰이는지” 표시한다.
- 답이 없어도 안전하게 진행할 수 있는 step은 먼저 처리한다.
- 동일 사실을 다른 기능이 다시 요구하면 purpose와 freshness가 허용하는 범위에서 reference로 재사용한다.

## 8. 승인 묶음과 HITL

### 8.1 ApprovalBundle

사용자 클릭 수를 줄이기 위해 관련 R3 action을 하나의 immutable bundle로 묶을 수 있다.

```text
bundle_id
case_id / run_id / policy_snapshot_ref
action_type
store_id
recipients[]
channel
payload_preview
scheduled_at
cost_cap
frequency_or_count
effect_scope
compensation
expires_at
payload_hash / preview_hash
required_role
```

bundle 안의 모든 action이 동일 목적·사건·승인 역할·위험 경계를 가져야 한다. 한 action이라도 payload,
수신자, 비용, 시각, 매장이 바뀌면 전체 또는 해당 하위 action을 새 version으로 재승인한다.

유일한 예외는 envelope에 미리 포함된 server-owned `mandatory_exclusion_policy`에 따른 **단조로운 안전
축소**다. 예를 들어 승인 후 수신 거부한 고객을 최종 audience에서 제거하는 것은 허용할 수 있다.
조건은 신규 수신자 0, 내용/시각/혜택 불변, 비용·blast radius 비증가, 제거 사유와 before/after hash
감사 기록이다. 수신자 추가·대체·재포함은 항상 재승인한다.

`expires_at`은 UI 만료 문구가 아니라 immutable **effect execution deadline**이다. approval CAS 시점,
outbox claim 직전, aggregate child step 시작 직전에 같은 hash-bound `execute_before`를 DB clock으로 검사한다.
만료 전 이미 provider가 accepted한 요청은 취소된 것으로 바꾸지 않고 monitoring/reconciliation을 계속하지만,
만료 뒤 새 vendor request나 아직 시작하지 않은 child step은 실행하지 않는다.

### 8.1.1 현재 outbox 단일-row 계약과 후속 step

현재 DB 계약은 `approval_request_id`당 outbox row 1개다. PLAN_40 초기 구현은 이 unique 계약을
깨뜨려 임의 fan-out하지 않는다.

한 번의 승인으로 후속 업무를 묶을 수 있는 경우는 server-owned `AggregateSagaToolSpec`의 canonical
arguments에 하나의 `aggregate_saga` job schema가 content-addressed payload로 저장된 때뿐이다.

```text
ordered child steps
step별 tool_name/tool_schema_hash/risk_tier/target/payload_hash/idempotency key
step별 retry/timeout/compensation
다음 step 진행 조건
전체 monitoring 종료 조건
bundle expiry
```

전체 canonical bytes와 root hash는 기존 `agent_tool_authorizations`를 재사용하거나 동등한 immutable
payload store에 보관하고 approval의 payload hash와 bind한다. outbox에는 aggregate job row 하나를 넣고,
worker는 authorized loader로만 payload를 복원해 step별 durable receipt를 저장한다. 승인 envelope에
없던 child step, 수신자, 금액, 수량을 실행 중 추가할 수 없다. 서로 다른 approver·risk·목적의 effect는
한 bundle로 묶지 않고 별도 approval을 받는다.

계획상 step journal:

```text
approved_action_steps
  tenant_id
  approval_request_id
  aggregate_outbox_id
  step_index / step_id
  step_kind
  tool_name / tool_schema_hash / risk_tier
  target_ref
  payload_ref / payload_hash
  idempotency_key
  precondition_step_ids[]
  compensation_ref?
  execute_before
  status(pending|leased|completed|failed|cancelled|outcome_unknown)
  attempt_count
  receipt_ref?
  started_at / finished_at
```

approval approved, run RESUMING, aggregate outbox, 모든 step row는 **같은 transaction**에서 생성한다.
`(tenant_id, approval_request_id, step_index)`와 `(tenant_id, idempotency_key)`를 unique로 하고, row의
tool/schema/risk/target/payload/idempotency는 생성 후 immutable trigger로 보호한다. worker는 각 step 전
original frozen snapshot을 넣은 `ToolPolicyGateway`와 current safety revocation/kill-switch overlay를 다시 검사하고, 선행 step terminal receipt와 cancel
flag를 같은 tenant transaction에서 확인한다. resume가 기존 use case를 직접 호출하지 않으며 승인된
aggregate dispatcher만 `confirm_and_share_schedule` 같은 handler를 실행한다.

outbox와 각 step의 `execute_before`는 approval envelope hash에 bind하고 생성 후 변경하지 못한다. claim과
만료 sweeper가 같은 row lock/CAS 조건을 사용해 race 결과를 `dispatch 시작` 또는 `expired_unexecuted` 중
하나로 만든다. 만료된 outbox, 아직 시작하지 않은 step, case next-action은 한 transaction에서 terminalize하고
receipt가 없는 외부 완료를 만들지 않는다.

crash test는 transaction 전/중/후, nonce 소비 전/후, step lease 전/후, provider accepted 후 receipt 저장
전, compensation 전/후를 모두 다루며 재실행 시 새 step·새 effect를 만들지 않는지 검증한다.

향후 child outbox row가 필요하면 `UNIQUE (approval_request_id)`와 exactly-once contract, migration,
approval reader, worker, crash test를 함께 바꾸는 별도 Accepted PLAN이 먼저다.

### 8.2 승인 UX 상태

| 상태 | 사용자 문구 | 실행 |
|---|---|---|
| `preview_ready` | “보낼 내용이 준비됐어요” | 0 |
| `awaiting_approval` | “승인하면 지정 범위만 처리해요” | 0 |
| `approved_queued` | “승인을 기록했고 전송 준비 중이에요” | approval+RESUMING+outbox가 원자 생성, vendor effect 0 |
| `ready_for_dispatch` | “전송 대기 중이에요” | nonce 소비와 resume 완료, outbox dispatch 가능 |
| `dispatched_unconfirmed` | “전송을 요청했지만 결과 확인 중이에요” | 성공 단정 금지 |
| `provider_accepted` | “상대 시스템이 요청을 접수했어요” | accepted receipt; 전달·업무완료 아님 |
| `provider_delivered` | “상대 시스템이 전달을 확인했어요” | delivered receipt가 있을 때만 |
| `business_completed` | 기능별 완료 조건을 충족한 문구 | completion predicate+요구 receipt |
| `manual_attested` | “사용자가 직접 처리했다고 기록했어요” | provider 확인과 구분 |
| `failed_retryable` | “아직 완료되지 않았고 재시도 예정이에요” | retry policy 표시 |
| `failed_takeover` | “자동 복구를 멈췄어요. 직접 처리하거나 다시 시도하세요” | 추가 effect 0 |
| `outcome_unknown` | “요청 결과를 확인하지 못했어요” | 자동 재실행 중단, reconcile 또는 takeover |
| `expired_unexecuted` | “승인한 실행 기한이 지나 처리하지 않았어요” | provider effect 0 |
| `cancel_requested` | “취소를 요청했어요” | 취소 확인 전 완료 단정 금지 |
| `cancel_confirmed` | “취소가 확인됐어요” | provider 또는 내부 terminal receipt 필요 |

이 표의 runtime 상태는 [PLAN_40B §3.5](./PLAN_40B_product_surface_data_api.md#35-execution-status)의
canonical API vocabulary와 같은 코드값을 사용한다. 단, 승인 전용 `preview_ready`와
`awaiting_approval`은 API `execution_status`에서 각각 `not_executed`, `approval_required`로 투영한다.
의미가 모호한 단일 `queued`·`failed` 값은 신규 응답에서 금지한다.

### 8.3 승인 만료·거절·정책 drift

- 만료/취소: sweeper/control service가 approval과 `waiting_approval` run을 한 transaction에서 terminal
  전이하고 case event를 남긴다. stale preview 재사용과 영구 주차를 모두 금지한다.
- 승인 후 실행 만료: `approved` 상태라도 outbox/미시작 step의 `execute_before`가 지났으면
  `expired_unexecuted`로 원자 종료하고 effect 0을 보장한다. 이미 provider accepted인 step은 outcome
  reconciliation로 분기한다.
- 거절: reason optional, 같은 payload 자동 재요청 금지
- 수정: 기존 approval cancel 후 새 payload/hash 생성
- 일반 정책 version drift: original frozen snapshot으로 계속한다.
- safety revocation drift: 권한 철회·동의 철회·kill-switch·hard deny epoch가 달라지면 effect 0,
  `SAFETY_REVOCATION` 종료 후 최신 정책으로 새 proposal 후보만 생성한다.
- actor 권한 상실: 승인 시점과 outbox dispatch 시점 모두 membership/subject scope를 재검사한다.

## 9. 실행·모니터링·복구

### 9.1 internal apply

R2 내부 저장도 idempotency, optimistic CAS, audit를 사용한다. 예:

- briefing item acknowledge
- case 담당자 지정
- draft 저장
- 다음 점검 시각 예약
- manual external result 기록

사용자가 undo할 수 있는 범위와 retention을 action registry에 명시한다.

### 9.2 external receipt

adapter는 raw response와 normalized receipt를 분리한다.

```text
provider, operation, external_request_id,
accepted_at, delivered_at?, business_completed_at?, terminal_at, terminal_status,
provider_code, retry_after, raw_ref, normalized_hash,
recipient_or_target_ref, amount_or_cost?, correlation_id
```

HTTP 2xx만으로 `confirmed` 처리하지 않는다. `provider_accepted`, `provider_delivered`,
`business_completed`를 분리하고 마지막 상태는 capability completion predicate와 요구 receipt가 모두
충족할 때만 설정한다. `manual_attested`는 provider receipt가 아니며 별도 actor/time/evidence를 가진다.
callback 유실 시 status 조회 후에만 재실행 여부를 판단한다.

### 9.3 복구 순서

1. 동일 idempotency key의 provider receipt와 manual attestation을 구분해 조회
2. outbox lease와 remote request status 확인
3. 이미 accepted면 재호출하지 않고 monitoring 재개
4. transient이고 미수행이 증명되면 제한 재시도
5. outcome unknown이면 자동 재실행 금지, takeover
6. compensation이 허용되면 새 승인 또는 정책에 따라 별도 compensating action

### 9.4 중단·takeover

사용자 action:

- `stop_after_current_step`: 현재 안전 step 후 정지
- `cancel_pending_effect`: dispatch 전 outbox CAS cancel
- `take_over`: Agent의 다음 자동 step 비활성, 현재 context/evidence package 제공
- `revise_plan`: 기존 plan supersede, 실행된 step은 보존
- `resume_monitoring`: effect 없이 monitoring만 재개

이미 외부 시스템이 접수한 작업을 “취소됨”으로 표시하지 않는다. 취소 요청과 취소 확인 receipt를
분리한다.

### 9.5 outbox cancel state 계약

현재 outbox vocabulary에는 feature-level cancel lifecycle이 충분하지 않다. 채택 시 다음 상태 전이를
기존 outbox 정본과 동기화하는 contract PR이 필요하다.

| 현재 상태 | 취소 요청 동작 | 사용자 결과 |
|---|---|---|
| pending | CAS로 dispatch 금지 terminal 전이 | `cancel_confirmed` |
| leased, effect 전 | lease owner가 cancel flag 확인 후 effect 0회 | `cancel_confirmed` |
| in-flight/accepted | provider cancel API가 있을 때 별도 compensating request | `cancel_requested` |
| dispatched/terminal | 수행 사실과 기존 canonical `execution_status` 유지; 가능한 compensation만 새 action | `cancel_outcome=NOT_CANCELLABLE_ALREADY_EXECUTED` |
| outcome_unknown | 자동 cancel/재실행 금지, status reconcile 후 takeover | `outcome_unknown` |

취소와 lease 획득의 race는 PG integration test로 effect 0 또는 1회만 허용한다. `SideEffectJob`의
`compensation_ref`는 실행 증거가 확인된 뒤에만 사용하고, compensation이 원 effect를 지운 것처럼
audit를 수정하지 않는다.

`already_executed`는 `execution_status` 코드가 아니다. 취소 mutation 결과인 `cancel_outcome`으로만
반환하고 원래 provider/business 상태를 덮지 않는다.

## 10. 결과 보고와 브리핑 projection

### 10.1 정상 결과

정상 결과는 개별 알림을 만들지 않고 다음 briefing cycle에 요약한다.

```text
오늘 자동 확인한 것 N개
정상으로 끝난 것 N개
사용자 시간을 요구하지 않은 결정 N개
다음 자동 점검 시각
```

### 10.2 예외 결과

즉시 알림은 다음 조건 중 하나에만 허용한다.

- deadline 전에 사용자 결정이 반드시 필요
- 금전·직원 권리·개인정보·안전 영향
- 정상 업무를 막는 connector/runtime failure
- 사용자가 정한 urgent threshold 초과

같은 원인의 알림은 case 하나로 합친다. 사용자에게는 원인·영향·Agent가 이미 한 일·지금 필요한
결정·미응답 시 안전 동작을 보여준다.

### 10.3 설명 가능성

각 사용자 판단에는 다음 evidence drawer가 있다.

- 관측 사실과 확인 시각
- 사용한 운영 방침과 version
- 결정론 규칙·threshold 또는 모델/agent route
- 제외한 선택지와 이유
- 실행 범위와 아직 실행하지 않은 것
- approval/outbox/receipt timeline
- 수정·중단·takeover action

모델 chain-of-thought를 노출하지 않는다. 제품 근거는 typed facts, rules, citations, policy와 action log다.

## 11. Feedback와 memory

### 11.1 feedback event

```text
accepted_as_is
accepted_after_edit
rejected
corrected_fact
changed_policy
manual_takeover
reopened
false_positive
late_or_missing_alert
```

edit diff는 raw PII를 trace에 넣지 않고 semantic diff ref로 저장한다.

### 11.2 자동 개선 경계

자동 가능:

- briefing 정렬과 중복 묶음 품질
- 사용자 선호 설명 길이·기본 view
- 질문 순서와 기존 자료 후보 추천
- draft 표현과 근거 누락 감지
- sensor threshold 변경 **제안**

자동 불가:

- canonical 영업 방침 변경
- 직원 권리·급여·근무 제약 완화
- 동의 목적·보존기간 변경
- approval role/cap 확대
- A1/A2 무승인 승격
- 법적 자격·안전 책임 확정

### 11.3 memory 승격

soft memory proposal은 사용자 승인 또는 별도 정책 promotion을 거쳐 canonical setting 후보가 될 수
있다. memory delete/export/consent withdrawal은 기존 API와 RLS를 재사용한다. 삭제된 memory를 model
context cache나 eval dataset에서 재사용하지 않도록 subject authority tombstone을 확인한다.

## 12. 보안·프라이버시·권한

### 12.1 최소 권한

- owner: tenant 정책 activate·매장 전체 briefing
- hq_admin: tenant membership과 명시된 policy scope 안의 본사 briefing/운영; activate 권한은 제품 결정으로 고정
- store_manager: 허용 매장 case·A1 approval
- staff: 본인 task·본인 attendance·요청받은 증빙
- auditor: 허용 scope read-only; mutation·approval 0
- scoped_specialist: JWT role 추가가 아니라 만료·목적·case·필드가 고정된 access grant/review token으로
  공유된 package만 조회/서명; maker와 checker 분리
- platform service principal: tenant별 UUID subject와 credential rotation/revocation을 가지며 scheduler가
  server-side에서만 사용; requester와 human approver는 항상 다르고 R3+ effect는 HITL 의무

현재 kernel role(`tenant`, `store_mgr`, `staff`, `agent`, `platform`)과 제품 JWT role
(`owner`, `hq_admin`, `store_manager`, `staff`, `auditor`)의 변환표는 composition/auth adapter 한 곳에서
동결한다. `tenant_admin`/`specialist`를 새 JWT role처럼 암묵적으로 사용하지 않는다. tenant-wide/null-store
automation, UUID service requester, store membership, specialist expiry를 negative RBAC/E2E로 검증한다.

점주라고 해서 다른 매장의 직원 개인정보 원본을 기본 노출하지 않는다. 본사 view는 aggregate-first,
필요한 예외에만 drill-down한다.

### 12.2 데이터 분류

| 데이터 | 기본 등급 | 처리 |
|---|---|---|
| 공개 공고·날씨 | public | source citation과 freshness |
| 운영 체크·재고·매출 집계 | internal/confidential | tenant/store scope, 목적 제한 |
| 고객 문의·연락처 | confidential/restricted | consent/legal basis, redaction, short retention |
| 직원 출퇴근·급여·노무 | restricted | subject access, strict purpose, expert/human boundary |
| 사진·위치 | confidential/restricted | magic-byte/vision sanitization, consent, object ACL |

`PrivacyDecision`이 없는 model request는 block한다. prompt·tool output·MCP result는 policy를 바꾸지 못한다.

### 12.3 RLS와 object storage

- 모든 manager table은 `(tenant_id, id)` 복합 키와 FORCE RLS
- store scope는 membership으로 제한
- case→canonical ref가 cross-tenant를 가리키지 못하게 composite FK 또는 application+DB guard
- object는 tenant/store/purpose prefix와 signed short-lived URL
- service role의 global ingest와 tenant product read를 분리

## 13. Observability와 eval contract

### 13.1 trajectory

각 run에 다음 span/attributes를 남긴다.

```text
event intake → case correlate → sense → freshness gate → decision mode
→ model/inner/deep-agent(optional) → tool policy → approval(optional)
→ outbox/receipt(optional) → completion predicate → projection
```

필수 dimension:

- feature_id, primary/contributing capability, case_type, risk tier, approval contract(A0~A2)
- source mode와 freshness bucket
- decision mode
- model/tool/turn/cost/latency budget
- approval requested/edited/rejected/expired
- external outcome, recovery path
- delivery evidence level, data source mode, effect capability

PII와 raw message body는 trace attribute에 넣지 않는다.

### 13.2 offline eval

- deterministic rule golden tests
- typed decision schema/evidence/refusal set
- briefing relevance·dedupe·priority dataset
- draft helpfulness와 policy violation dataset
- incident runbook safety set
- adversarial prompt/tool output injection set

LangSmith trace가 자동으로 golden dataset이 되지 않는다. 실패 trace는 redaction과 사람 검토 후 별도
dataset case로 승격한다. [LangSmith evaluation](https://docs.langchain.com/langsmith/evaluation)과
[dataset 관리](https://docs.langchain.com/langsmith/manage-datasets)의 offline/online 분리를 따른다.

### 13.3 online eval

- case false-positive/reopen/takeover
- stale-data action attempt 0
- approval payload drift 0
- unapproved R3/R4 effect 0
- duplicate vendor effect 0 for idempotent providers; unsupported provider auto-dispatch 0
- delivery/data/effect evidence overclaim 0
- 사용자 decision time, monitoring touches, reminders avoided

quality가 낮아지면 model/agent route를 no-op 또는 deterministic proposal-only로 강등한다.

## 14. 공통 구현 단계

### Phase A — 계약 RED

추가할 대표 테스트:

- `test/unit/domain/test_manager_case.py`
- `test/unit/domain/test_manager_completion_contract.py`
- `test/unit/application/test_case_correlation.py`
- `test/security/test_manager_case_tenant_isolation.py`
- `test/security/test_manager_risk_routing.py`
- `test/unit/domain/test_capability_catalog.py`
- `test/security/test_unknown_capability_fail_closed.py`
- `test/unit/domain/test_delegation_policy_compiler.py`
- `test/unit/application/test_manager_authority_matrix.py`
- `test/unit/api/test_agent_decision_v2_contract.py`

검증:

- invalid transition, false completion, cross-tenant ref, model-selected risk, stale external action이 실패
- domain/application import boundary 유지

### Phase B — persistence GREEN

계획 migration:

- 착수 시 main의 실제 최신 migration 번호를 확인하고 **그 다음 additive 번호**부터 사용한다. 이 draft는
  번호를 선점하지 않는다.
- `manager_cases`, `manager_case_events`, `manager_case_links`
- `delegation_policy_versions`
- `PolicySnapshot` v2 delegation hash/revocation epoch와 v1 호환 migration
- `briefing_snapshots` 또는 재생성 가능한 materialized projection
- `approved_action_steps` — 한 approval/한 outbox aggregate saga를 채택한 action에만
- approval/outbox/step의 immutable `execute_before`, expiry claim index와 terminal state
- FORCE RLS, composite FK, append-only trigger, CAS version, dedupe unique index

테스트:

- `test/integration/test_manager_case_pg.py`
- `test/security/test_manager_case_rls.py`
- `test/integration/test_delegation_policy_pg.py`

### Phase C — runtime integration GREEN

- manifest-driven sensor/handler/projector registry
- graph state에는 ref-only case_id/event_id
- decision mode route와 completion hook
- approval/outbox 기존 atomicity 유지
- approval+RESUMING+outbox+aggregate-step journal 단일 transaction
- cancel/takeover/retry
- automation event→trusted service identity→frozen run exactly once
- canonical capability catalog를 API/run/sensor/model-purpose/readiness가 공통 사용
- outbox authorized dispatcher 외 connector/direct-effect seam 배선 금지 architecture guard

테스트:

- `test/integration/test_manager_capability_graph.py`
- `test/integration/test_manager_case_approval_outbox_pg.py`
- `test/integration/test_manager_case_crash_recovery_pg.py`
- `test/integration/test_aggregate_saga_crash_windows_pg.py`
- `test/integration/test_approval_expiry_terminalizes_run_pg.py`
- `test/integration/test_approved_outbox_execution_expiry_pg.py`
- `test/integration/test_aggregate_step_expiry_race_pg.py`
- `test/security/test_dispatch_revoked_membership.py`
- `test/security/test_direct_effect_wiring_guard.py`
- `test/security/test_product_kernel_role_mapping.py`
- `test/integration/test_automation_to_graph_run_pg.py`
- `test/integration/test_outbox_cancel_race_pg.py`
- 기존 `test/integration/test_runtime_state_machine.py` 회귀

### Phase D — projection/API GREEN

- run/approval/outbox/receipt를 case timeline에 투영
- briefing priority와 digest grouping
- stop/takeover API는 runtime authority service 호출
- OpenAPI schema 동결

테스트:

- `test/integration/test_manager_api_pg.py`
- `test/security/test_manager_api_rbac.py`
- `test/integration/test_briefing_projection_pg.py`

### Phase E — eval/canary GREEN

- feature별 golden dataset과 online evaluator
- no-act shadow에서 projection/priority 비교
- tenant deterministic canary
- false positive/override/reopen safety gate

### Phase F — hosted rollout

- migration role, RLS, checkpointer, scheduler, worker, trace sink 검증
- 외부 connector가 없는 기능은 `effect_capability=PROPOSAL_ONLY`로 출시
- 실제 connector도 개별 feature flag와 hosted receipt smoke를 통과한 매장만
  `effect_capability=EXTERNAL_EFFECT`, `delivery_evidence_level=HOSTED_VERIFIED+`로 표시

## 15. 공통 Definition of Done

- [ ] 한 source event가 retry돼도 case와 effect가 중복 생성되지 않는다.
- [ ] case 완료는 기능별 completion contract가 코드로 강제한다.
- [ ] 모든 run은 frozen identity/policy/artifact로 replay 가능하다.
- [ ] deterministic 판단을 모델이 덮지 못한다.
- [ ] inner agent는 R0/R1 read와 typed proposal 밖으로 나가지 못한다.
- [ ] MON-03 외 Deep Agents 확대는 별도 ADR 없이는 불가능하다.
- [ ] R3/R4는 immutable preview·approval·single-use resume·linked outbox를 통과한다.
- [ ] outcome unknown에서 자동 재실행하지 않는다.
- [ ] 사용자는 stop/takeover/revise와 실제 실행 상태를 확인할 수 있다.
- [ ] soft memory가 canonical policy/state를 자동 변경하지 않는다.
- [ ] delivery/data/effect 세 축과 기능별 receipt 없이 외부 완료를 주장하지 않는다.
- [ ] trace/eval에 raw PII·secret·unredacted payload가 없다.
