# PLAN_40B — 제품 표면·데이터·API 통합 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — 실행 소유권은 PLAN_23 및 기능별 owning PLAN에 이관 |
| 상위 문서 | `PLAN_40_agentic_manager_implementation_index.md` |
| 런타임 계약 | `PLAN_40A_shared_runtime_architecture.md` |
| 범위 | 점주 web, 직원 Expo/mobile web, FastAPI, Next BFF, PostgreSQL read model, 알림·접근성 |

## 1. 제품 표면의 목표

현재 웹은 `web/lib/surfaces.ts`의 정적 정의를 `web/app/[surface]/page.tsx`와
`web/components/SurfaceClient.tsx`가 공통 렌더링한다. 실제 API 연결은 approvals, dashboard, stores,
consents, inquiries 중심이고, 다수 CTA는 `/api/actions`의 비실행 proposal을 저장한다.

PLAN_40의 목표는 10개 페이지를 추가하는 것이 아니라 다음 세 가지 사용자 surface를 완성하는 것이다.

1. **오늘**: 정상은 접고 지금 필요한 결정·진행 중 업무·완료 요약만 보여준다.
2. **업무 상세**: 왜 이 일이 생겼고 Agent가 무엇을 했으며 무엇이 남았는지 보여준다.
3. **운영 방침**: 반복 승인을 줄이는 A0 범위·브리핑·에스컬레이션 정책을 versioned diff로 관리한다.

기존 `/schedule`, `/labor`, `/margin`, `/grants`, `/reviews`, `/campaigns`, `/orders` 등은 삭제하지 않고
상세 surface로 발전시킨다. 사용자가 먼저 만나는 홈은 `/owner`와 `/hq`의 briefing이고, 모든 중요한
결정은 `/approvals` 한 곳에서 처리한다.

## 2. 정보 구조

### 2.1 점주 IA

```text
오늘
  ├─ 지금 결정할 것
  ├─ Agent가 진행 중인 것
  ├─ 오늘 정상 처리 요약
  └─ 매장별 상태

운영
  ├─ 오픈·마감
  ├─ 근무표·결원
  ├─ 출퇴근·급여 준비
  ├─ 정산·마진
  └─ 재고·발주안

성장·행정
  ├─ 지원사업 dossier
  ├─ 고객 문의·불만
  └─ 한산 시간 캠페인

사건
  └─ 진행 중 Incident / 과거 타임라인

관리
  ├─ 위임 방침
  ├─ 연결 상태·데이터 신선도
  ├─ 승인·실행 기록
  └─ 개인정보·동의·memory
```

### 2.2 역할별 기본 view

| 역할 | 첫 화면 | 기본 가시성 | 허용 action |
|---|---|---|---|
| owner | tenant 전체 오늘 briefing | 본인 tenant, aggregate-first | A1/A2 승인, tenant 정책 activate, takeover |
| hq_admin | HQ briefing | membership이 허용한 전체 매장, 권한·연결·비용 | 명시된 tenant/store 운영; policy activate는 별도 권한 |
| store_manager | 선택 매장 briefing | 소속 매장 | 매장 A1 승인, 담당자 지정, correction 검토 |
| staff | 오늘 할 일 | 본인 task·본인 attendance·요청 증빙 | 완료·사진·사실 응답·이의제기 |
| auditor | 감사 view | 허용 tenant/store의 redacted 기록 | read-only |
| scoped_specialist | 공유된 review package | 만료·목적·case·필드가 고정된 access grant | 검토·서명·보완 요청; 일반 JWT 역할 아님 |

### 2.3 하루 단위 통합 경험과 구현 이벤트

#### 출근 전

- hosted scheduler가 F02 오픈 세션, F03 당일 결원, F06 deadline, connector freshness를 감지한다.
- F01은 `오늘 결정할 것`만 최대 3개 보여준다.
- 오픈 준비가 정상이고 결원이 없으면 “3개 매장 준비 이상 없음” 한 줄이며 개별 push가 없다.
- 직원에게 보낼 업무/결원 문의가 있으면 내부 task 준비와 외부 메시지 preview를 분리한다.

#### 영업 중

- F02 task, F04 clock, F08 고객 사건, F09 incident event가 case를 갱신한다.
- 정상 완료는 화면 badge만 갱신하고 점주를 호출하지 않는다.
- 긴급 예외 card에는 Agent가 이미 확인한 사실, 아직 모르는 것, 지금 필요한 한 가지 결정을 둔다.
- F10 한산 후보는 데이터가 충분하고 사용자가 볼 필요가 있을 때만 proposal로 나타나며, 단순 매출
  변동마다 알림을 만들지 않는다.

#### 마감 시

- F02 마감 evidence, F04 출퇴근 exception, F05 sales/margin, F07 inventory snapshot을 같은 business
  date로 정렬한다.
- 정상 매장은 자동으로 briefing의 완료 summary에 접힌다.
- 마감 누락과 재고 부족이 같은 원인이라도 domain case는 보존하고 F01에서만 관련 item으로 묶는다.
- 아직 데이터가 도착하지 않은 채널은 “정산 완료”가 아니라 `데이터 대기`로 남는다.

#### 주간 운영 점검

- F03 다음 주 schedule cycle, F06 지원사업, F05/F07 trend, F08 반복 불만, F10 관찰 결과를 주간
  briefing으로 묶는다.
- 정책 변경 후보와 soft-memory 제안은 실행 결과와 분리해 보여준다.
- 사용자는 “이번 주 Agent가 대신 확인한 것”, “내가 결정한 것”, “다음 주 바뀌는 방침”만 검토한다.

구현상 하루 경험은 하나의 장시간 Agent run이 아니다. 각 scheduled/domain/receipt event가 짧은 frozen
run을 만들고, `ManagerCase`와 briefing projection이 시간대별 사용자 경험으로 합성한다.

## 3. 공통 사용자 경험

### 3.1 Briefing 화면

상단은 숫자 대시보드가 아니라 사용자 책임 순서로 구성한다.

1. `지금 결정할 것` — urgent/critical은 모두 노출하고, 그 외는 최대 3개 우선 노출 후 접기
2. `Agent가 진행 중` — 기다리는 이유와 다음 확인 시각
3. `문제 없이 끝남` — 건수와 중요 결과만 한 줄 요약
4. `데이터 연결 상태` — stale/미연동이 결론에 영향을 줄 때만 경고

각 item은 다음 정보를 5초 안에 읽을 수 있어야 한다.

- 무슨 일인가
- 왜 지금 보나
- Agent가 이미 무엇을 했나
- 내가 결정할 것은 무엇인가
- 아무것도 하지 않으면 안전하게 어떻게 되나

### 3.2 Decision card

```text
[긴급도] [매장] [업무]
제목
영향: 직원 3명 / 예상 비용 18,000원 / 오늘 17:00 전
Agent가 한 일: 사실 확인 4/4, 후보 2명 확인
권고: A안
근거 보기

[승인] [수정] [보류]
미응답 시: 외부 발송 없이 내일 09:00 다시 알려드림
```

버튼은 action의 실제 의미를 쓴다. `확인` 대신 `근무표 1회 공유 승인`, `답변 5건 게시 승인`,
`발주서 내보내기`처럼 범위를 명시한다.

### 3.3 Progress card

- 현재 단계
- 마지막 성공 단계와 시각
- 기다리는 대상: 시스템/직원/점주/외부 서비스
- 다음 자동 확인 시각
- `중단`, `직접 처리`, `계획 보기`

진행률 percent는 전체 step 수가 안정적일 때만 쓴다. 장기 dossier처럼 step이 동적으로 생기면
`자료 수집 중`, `근거 검증 중`, `초안 구성 중` 같은 phase만 보여준다.

### 3.4 Evidence drawer

공통 컴포넌트로 제공한다.

- 관측값과 source mode
- 관측/갱신 시각과 stale 여부
- 사용한 규칙·방침 version
- 모델/agent가 사용된 경우 그 역할: “설명 초안”, “분류 보조”
- 공식 출처/citation
- 포함되지 않은 데이터와 측정 한계
- audit timeline 링크

모델의 숨은 추론을 보여주지 않는다.

### 3.5 Execution status

외부 effect 상태는 다음 canonical vocabulary만 사용한다. approval/outbox/worker/provider/completion 상태를
FastAPI projection이 매핑하며 BFF와 Web은 코드값을 재해석하지 않는다.

| 코드 | 사용자 표현 |
|---|---|
| `not_executed` | 아직 외부 작업을 하지 않았어요 |
| `approval_required` | 승인 전이라 실행하지 않았어요 |
| `approved_queued` | 승인을 기록했고 전송 준비 중이에요 |
| `ready_for_dispatch` | 승인된 범위로 전송 대기 중이에요 |
| `dispatched_unconfirmed` | 전송을 요청했고 결과를 확인 중이에요 |
| `provider_accepted` | 상대 시스템이 요청을 접수했어요. 전달·업무완료는 아직 아니에요 |
| `provider_delivered` | 상대 시스템이 전달을 확인했어요 |
| `business_completed` | 기능별 완료 조건과 요구 receipt를 모두 확인했어요 |
| `manual_attested` | 사용자가 직접 처리했다고 기록했어요. 외부 시스템 확인은 아니에요 |
| `outcome_unknown` | 요청 결과를 확인하지 못했어요. 자동 재실행을 멈췄어요 |
| `failed_retryable` | 아직 완료되지 않았고 정책에 따른 재시도가 예정됐어요 |
| `failed_takeover` | 자동 복구를 멈췄어요. 직접 처리하거나 명시적으로 다시 시도해야 해요 |
| `expired_unexecuted` | 승인한 실행 기한이 지나 외부 작업을 하지 않았어요 |
| `cancel_requested` | 취소를 요청했어요 |
| `cancel_confirmed` | 취소 확인을 받았어요 |

`preview_ready → not_executed`, `awaiting_approval → approval_required`가 승인 projection의 유일한
pre-execution 매핑이다. legacy `queued`는 server가 durable runtime evidence로만 변환한다.
approval+RESUMING+outbox는 생성됐지만 single-use nonce 소비와 resume 완료 전이면 `approved_queued`,
nonce 소비와 resume가 완료돼 outbox가 dispatch 가능하면 `ready_for_dispatch`, worker가 effect attempt를
시작했으면 `dispatched_unconfirmed`다. legacy `failed`는 retry journal을 근거로 `failed_retryable` 또는
`failed_takeover`로 변환한다. 근거가 없으면 성공/재시도를 추정하지 않고 `outcome_unknown`이다.
`retry_state: NONE | SCHEDULED | EXHAUSTED | MANUAL_REQUIRED`와
`execution_next_check_at?`도 함께 반환한다.

## 4. Web 구현 구조

### 4.1 현재 구조에서의 전환

`SurfaceClient.tsx`에 기능별 조건문을 계속 추가하지 않는다. 다음 구조로 점진 분리한다.

```text
web/
  app/
    owner/page.tsx
    approvals/page.tsx
    cases/[caseId]/page.tsx
    policies/page.tsx
    [surface]/page.tsx              # 기존 상세 surface 호환
    api/manager/...                 # Next BFF
  components/manager/
    BriefingBoard.tsx
    BriefingItem.tsx
    DecisionCard.tsx
    ProgressCard.tsx
    EvidenceDrawer.tsx
    ExecutionStatus.tsx
    Timeline.tsx
    PolicyBadge.tsx
    DeliveryEvidenceBadge.tsx
    DataSourceBadge.tsx
    EffectCapabilityBadge.tsx
    StoreScopeSelector.tsx
  features/
    f01-briefing/
    f02-daily-ops/
    ...
    f10-campaign/
  lib/api/
    contracts.ts                    # generated DTO re-export
    client.ts
    errors.ts
```

기존 `surfaces.ts`는 navigation/empty-state metadata로 축소한다. metrics와 sample action이 실제 값처럼
보이는 정적 fixture는 production bundle에서 제거하고 fixture는
`data_source_mode=FIXTURE`, `effect_capability=READ_ONLY` badge를 강제한다. 현재
`web/app/[surface]/page.tsx`의 고정 날짜·`김사장`·`성수 F&B` header도 함께 제거해 날짜는 briefing
`as_of`, 사용자와 매장은 인증 identity/membership에서 읽는다. 남아 있는 고정 header가 있으면 전체
surface를 prototype으로 표시한다.

### 4.2 FeatureSurfaceAdapter

각 기능 모듈은 다음 interface를 구현한다.

```ts
type FeatureSurfaceAdapter = {
  featureId: FeatureId;
  loadSummary(scope: StoreScope, signal: AbortSignal): Promise<FeatureEnvelope<FeatureSummary>>;
  loadDetail(ref: string, signal: AbortSignal): Promise<FeatureEnvelope<FeatureDetail>>;
  clientSupportedActionKinds: readonly FeatureActionKind[];
};
```

3축, primary/contributing capability, available action은 adapter의 정적 속성이 아니다. 같은 기능도
매장별 connector credential·hosted smoke·동의·feature flag에 따라 값이 달라지므로 FastAPI가
scope/item별 `FeatureEnvelopeDTO`로 계산하고 adapter는 그대로 전달한다. 여러 material source를 섞으면
`data_source_mode=MIXED`와 `source_evidence[]`를 함께 반환한다. delivery level은 primary와 모든 material
required contributing path 중 가장 낮은 검증 수준으로, effect capability는 현재 actor·store·policy에서
실제 허용되는 범위를 넘지 않게 보수적으로 집계한다.

실행 action은 generic adapter가 임의 URL을 만들지 않는다. 렌더링 가능한 action kind는 generated OpenAPI
contract, server `available_actions`, client component 지원 목록의 교집합이다. 정적
`clientSupportedActionKinds`는 UI가 그릴 수 있는 종류만 뜻하며 권한이나 실행 가능성을 뜻하지 않는다.

### 4.3 Server component와 client state

- 첫 briefing fetch는 server component에서 인증 context와 함께 수행한다.
- 승인·중단·수정 같은 mutation만 client component에서 수행한다.
- POST 후 optimistic “완료”를 표시하지 않는다. `accepted` response와 최신 read model을 재조회한다.
- cache key는 tenant/store/feature/policy version을 포함한다.
- approval payload와 case version은 `If-Match` 또는 request body의 expected version/hash로 CAS한다.

### 4.4 Typed API contract

FastAPI OpenAPI에서 TypeScript type/client를 생성하고 CI에서 drift를 검사한다. 현재
`SurfaceClient.tsx` 내부의 `ProposalItem`, `DashboardOverview` 등 수기 type은 점진적으로 generated
contract로 대체한다.

권고 script 이름:

```text
pnpm api:generate
pnpm api:check
```

generated 파일을 사람이 직접 수정하지 않는다.

## 5. FastAPI namespace

기존 domain API는 유지한다. 사용자 “디지털 매니저” 조합 surface에는 신규 `/v1/manager` namespace를
사용한다. 이는 source-of-truth domain API를 복제하는 command API가 아니라 projection과 orchestration
control API다.

### 5.1 Read API

| Method | Path | 목적 |
|---|---|---|
| GET | `/v1/manager/briefings/today` | 역할·매장 범위의 오늘 briefing |
| GET | `/v1/manager/cases` | 상태·기능·매장·기간별 case 목록 |
| GET | `/v1/manager/cases/{case_id}` | detail, plan, evidence, timeline, linked refs |
| GET | `/v1/manager/cases/{case_id}/events` | cursor pagination timeline |
| GET | `/v1/manager/policies` | effective delegation policy 요약 |
| GET | `/v1/manager/policies/{feature_id}/versions` | version·diff 이력 |
| GET | `/v1/manager/connections` | connector freshness와 delivery/data/effect evidence |
| GET | `/v1/manager/action-receipts/{receipt_id}` | redacted normalized external receipt |

### 5.2 Control API

| Method | Path | 목적 | authority |
|---|---|---|---|
| POST | `/v1/manager/cases/{case_id}/acknowledge` | 읽음/확인 상태 | R2 internal write |
| POST | `/v1/manager/cases/{case_id}/assign` | 내부 담당자 지정 | role·store scope |
| POST | `/v1/manager/cases/{case_id}/stop` | pending step 중단 | runtime control service |
| POST | `/v1/manager/cases/{case_id}/take-over` | Agent 자동 진행 중지 | runtime control service |
| POST | `/v1/manager/cases/{case_id}/reopen` | 해결 case 재개 | completion contract |
| POST | `/v1/manager/cases/{case_id}/manual-result` | 수동 외부 처리 결과 기록 | attestation; receipt와 구분 |
| POST | `/v1/manager/policies/{feature_id}/versions` | 정책 새 version 제안 | owner/hq_admin/store_manager의 명시 scope |
| POST | `/v1/manager/policies/{feature_id}/activate` | effective version 전환 | owner 또는 명시적으로 위임된 hq_admin; strong CAS + audit |

승인은 기존 `/v1/approvals/{approval_id}/decision`을 사용한다. manager API가 별도 승인 저장소를 만들지
않는다. 신규 case API는 approval_id와 preview hash를 링크해 기존 flow로 이동시킨다.

정책 UI는 tenant 기본값을 모든 매장에 복사해 보여주지 않는다. `상속 중`, `이 매장 override`,
`이 기능 override`, `hard deny`를 구분하고 compiled effective value와 출처를 함께 보여준다. 같은 범위를
중복 설정하는 대신 안전한 기본 policy pack을 제공하며 사용자가 바꾼 override만 편집 대상으로 노출한다.

### 5.3 기존 API 재사용

| 기존 API | PLAN_40 사용 |
|---|---|
| `/v1/dashboard/overview` | F01 초기 summary input; manager projection 완성 후 호환 유지 |
| `/v1/approvals` | 단일 결정함의 권위 source |
| `/v1/automations` | 감지 rule registry·enable/disable |
| `/v1/automation-inbox` | 기존 review item을 manager case에 투영 |
| `/v1/control/tenant-policy` | budget/tool/model/connector 정책 source |
| `/v1/agent-runs/{run_id}` | technical run detail; 제품 case detail에서 redacted 링크 |
| `/v1/deep-agent-jobs/{job_id}` | F06 dossier progress/cancel |
| `/v1/attendance*`, `/v1/staff-tasks*`, `/v1/labor/payslips*` | F02/F04 domain source |
| `/v1/ops/*` | F05/F07/F10 source read model |
| review/customer/campaign growth API | F08/F10 domain source |

### 5.4 금지 endpoint

connector와 정책이 준비되기 전에는 다음 endpoint를 만들지 않는다.

- generic `/v1/manager/execute`
- `/v1/orders/{id}/auto-submit`
- `/v1/growth/reviews/{id}/auto-publish`
- `/v1/customer-cases/{id}/refund`
- `/v1/growth/campaigns/{id}/auto-dispatch`
- `/v1/grants/{id}/submit`
- `/v1/incidents/{id}/call-emergency-service`

향후 effect endpoint가 생겨도 route handler는 직접 adapter를 호출하지 않고 runtime run/approval 생성만
요청한다.

## 6. 공통 DTO

### 6.0 FeatureEnvelopeDTO

모든 기능 summary/detail item은 다음 server-owned envelope를 사용한다. F01 briefing item도 같은 필드를
평탄화해 포함한다.

```text
data
primary_capability_id
contributing_capability_refs[]
delivery_evidence_level
data_source_mode: LIVE | USER_INPUT | CSV | MANUAL_ATTESTATION | FIXTURE | MIXED
source_evidence[]: source_ref, source_mode, observed_at, watermark, freshness
effect_capability
available_actions[]
projection_as_of
```

`primary_capability_id`는 이 item의 완료 계약을 소유하는 canonical catalog ID다. contributor는 근거나
계산을 공급한 등록 capability만 담고 일반 library/component 이름은 넣지 않는다. production 응답은
`FIXTURE`, fixture가 섞인 `MIXED`, client 추론으로 만든 3축을 거부한다.

### 6.1 BriefingDTO

```json
{
  "as_of": "2026-07-14T08:00:00+09:00",
  "tenant_id": "...",
  "store_scope": ["..."],
  "source_freshness": "fresh",
  "decision_items": [],
  "in_progress_items": [],
  "normal_summary": {},
  "connection_warnings": [],
  "next_refresh_at": "..."
}
```

### 6.2 BriefingItemDTO

```text
id, case_id, feature_id, primary_capability_id, contributing_capability_refs, store,
severity, user_attention, state, title, one_line_impact,
agent_work_summary, next_user_action?, due_at?, next_check_at?,
confidence, freshness, delivery_evidence_level, data_source_mode, effect_capability,
execution_status, status_basis, last_receipt_at?,
retry_state, execution_next_check_at?,
cancel_outcome?,
evidence_count, approval_id?, case_version, updated_at
```

### 6.3 NextUserActionDTO

```text
kind: APPROVE | CHOOSE | PROVIDE_FACTS | REVIEW | TAKEOVER | NONE
label
choices[]
required_role
risk_tier
approval_contract: A0 | A1 | A2
preview_hash?
expires_at?
inaction_behavior
```

### 6.4 CaseDetailDTO

```text
summary
goal
state and state_reason
plan_steps
canonical_facts
evidence
policy_snapshot_summary
approvals
execution_receipts
execution_status
retry_state: NONE | SCHEDULED | EXHAUSTED | MANUAL_REQUIRED
execution_next_check_at?
cancel_outcome?: NONE | REQUESTED | CONFIRMED | NOT_CANCELLABLE_ALREADY_EXECUTED | UNKNOWN
status_basis: INTERNAL_STATE | APPROVAL | OUTBOX | PROVIDER_RECEIPT | MANUAL_ATTESTATION | COMPLETION_PREDICATE
last_receipt_at?
timeline_cursor
available_actions
privacy_notice?
completion_status
forbidden_claims / limitations
```

### 6.5 FreshnessDTO

```text
source_mode: LIVE | USER_INPUT | CSV | MANUAL_ATTESTATION | FIXTURE | MIXED
observed_at
watermark
stale_after
is_stale
missing_fields[]
completeness_ratio
```

`FIXTURE`는 production API가 반환하지 않는다. `FIXTURE`가 포함된 `MIXED`도 동일하다. E2E mock에서만
허용하며 항상 화면 badge가 있어야 한다.

`execution_status`, `status_basis`, `last_receipt_at`은 FastAPI의 server projection이 approval/outbox/receipt와
completion contract를 읽어 계산한다. BFF/Web은 이를 자체 추론하지 않는다. manual attestation과 provider
receipt는 동일 basis나 같은 완료 문구를 쓰지 않는다.

## 7. HTTP 동시성·오류 계약

### 7.1 mutation request

모든 case mutation은 다음을 포함한다.

```text
expected_case_version
idempotency_key
actor_intent
client_observed_at
```

### 7.2 상태 코드

| 상태 | 의미 |
|---|---|
| 200/201 | internal mutation 저장됨; external effect 완료 의미 아님 |
| 202 | run/outbox 작업 접수, monitoring 필요 |
| 400 | schema/semantic invalid |
| 401 | identity 없음/검증 실패 |
| 403 | role/store/purpose 불충족 |
| 404 | scope 안에서 존재하지 않음 |
| 409 | case/approval/policy CAS conflict |
| 410 | preview/approval 만료 |
| 422 | completion/risk/policy invariant 위반 |
| 424 | required connector/source 미준비 |
| 429 | tenant/tool/model quota |
| 503 | dependency unavailable; retry hint 포함 |

오류 body는 `code`, safe `message`, `retryable`, `next_safe_action`, `trace_ref`를 가진다. raw vendor error와
secret을 노출하지 않는다.

## 8. PostgreSQL 계획

### 8.1 신규 table 후보

| table | 역할 | 권위 여부 |
|---|---|---|
| `manager_cases` | 현재 case snapshot | 담당·다음점검·사용자 목표는 canonical coordination; 기술 상태는 derived |
| `manager_case_events` | append-only event | coordination command는 canonical, 기술 lifecycle event는 source-ref projection |
| `manager_case_links` | run/approval/outbox/domain/receipt ref | link only |
| `delegation_policy_versions` | user-facing versioned policy input | canonical user setting; compile 후 runtime snapshot |
| `briefing_snapshots` | 빠른 user read | rebuildable projection |
| `external_action_receipts` | normalized receipt | external outcome evidence |
| `manual_action_attestations` | 사용자가 직접 처리했다고 남긴 actor/time/evidence | provider receipt가 아닌 canonical attestation |
| `source_freshness` | connector/store/source watermark | operational source |
| `approved_action_steps` | 승인 tx에서 outbox와 함께 생성된 hash-bound child step/receipt | execution journal; authority는 approval+outbox+immutable payload |

기존 `graph_runs`, `approval_requests`, `outbox`, `driver_calls`, `automation_registry`, `automation_inbox`,
`tenant_policies`, `autonomy_state`를 대체하거나 복사하지 않는다.

### 8.2 index

- `manager_cases(tenant_id, store_id, user_attention, lifecycle, due_at)` partial open index
- `(tenant_id, source_fingerprint)` open-case uniqueness policy
- `manager_case_events(tenant_id, case_id, occurred_at, event_id)`
- `manager_case_links(tenant_id, ref_kind, ref_id)`
- `briefing_snapshots(tenant_id, subject_actor_id, scope_hash, as_of desc)`
- `source_freshness(tenant_id, store_id, source_kind)`

### 8.3 RLS

- FORCE RLS on all tenant tables
- current GUC tenant scope 재사용
- store membership과 role 조건을 product service에서 검사하고 DB tenant boundary를 별도로 강제
- global catalog ref는 read-only allowlist를 통해서만 링크
- scoped specialist는 `shared_review_packages` 또는 만료·목적 제한 case access grant가 있는 행만 조회

### 8.4 projection consistency

projection은 at-least-once event를 idempotently 처리한다. `projection_watermark`와 event id unique를
사용한다. projection lag가 SLA를 넘으면 briefing은 `updating`과 as-of 시각을 보여주며 오래된 item에
대한 mutation을 막는다.

## 9. Next BFF

권고 route:

```text
web/app/api/manager/briefing/route.ts
web/app/api/manager/cases/route.ts
web/app/api/manager/cases/[caseId]/route.ts
web/app/api/manager/cases/[caseId]/control/route.ts
web/app/api/manager/policies/route.ts
web/app/api/manager/connections/route.ts
```

BFF 책임:

- Supabase session/JWT를 FastAPI bearer로 전달
- store scope query를 whitelist
- timeout과 abort 전달
- safe error normalization
- `cache: no-store` for decisions/case state
- test-only E2E mock 분기

BFF 비책임:

- risk/role/policy 판단
- approval payload 생성 또는 hash 변경
- tenant/store authorization
- external connector 호출
- server response를 “완료”로 재해석

`E2E_MOCK`은 production에서 fail-closed로 비활성이고 `/api/test/*`도 prod에서 404를 유지한다.

### 9.1 기능별 BFF·adapter·DTO 매핑

| 기능 | Next BFF 계획 | upstream | feature module / 주 DTO |
|---|---|---|---|
| F01 | `web/app/api/manager/briefing`, `cases`, `policies` | `/v1/manager/*`, 기존 `/v1/approvals` | `features/f01-briefing`, `BriefingDTO`, `CaseDetailDTO` |
| F02 | `web/app/api/operations/daily-status`, `sessions` | 신규 `/v1/operations/daily-status`, 기존 staff-task/attendance | `features/f02-daily-ops`, `DailyOperationStatusDTO` |
| F03 | `web/app/api/schedules`, `vacancies` | 신규 `/v1/schedules*`, `/v1/vacancies*` | `features/f03-schedule`, `ScheduleDraftDTO`, `VacancyDTO` |
| F04 | `web/app/api/labor/close`, `attendance-corrections` | 기존 `/v1/attendance*`, `/v1/labor/payslips`; 신규 close/correction | `features/f04-labor`, `PayrollCloseDTO` |
| F05 | `web/app/api/finance/margins`, `daily-close` | 신규 `/v1/finance/*` over existing MON-02 data | `features/f05-margin`, `DailyCloseDTO`, `MarginLineDTO` |
| F06 | `web/app/api/grants/matches`, `dossiers` | 신규 `/v1/grants/*`, 기존 `/v1/deep-agent-jobs/*` | `features/f06-grants`, `GrantMatchDTO`, `DossierStatusDTO` |
| F07 | `web/app/api/orders` | 기존 `/v1/ops/order-recommendations`; 신규 inventory/manual tracking | `features/f07-orders`, `OrderRecommendationDTO` |
| F08 | `web/app/api/customer-cases`, `growth/reviews` | 신규 `/v1/customer-cases*`, 기존 `/v1/growth/reviews*` | `features/f08-customer`, `CustomerCaseDTO` |
| F09 | `web/app/api/incidents` | 신규 `/v1/incidents*` | `features/f09-incidents`, `IncidentDTO`, `RunbookStepDTO` |
| F10 | `web/app/api/growth/campaign-opportunities`, `campaigns` | 신규/기존 `/v1/growth/*` | `features/f10-campaign`, `CampaignOpportunityDTO`, `CampaignPlanDTO` |

각 BFF route는 generated DTO를 그대로 전달하고 제품 문구용 최소 projection만 수행한다. upstream이 아직
없는 기능은 generic `/api/actions`로 대체하지 않는다. feature flag가 꺼져 있으면 `준비 중` 또는
proposal-only state를 반환하고, fixture를 live response처럼 합성하지 않는다.

### 9.2 FastAPI router·composition·mount 소유권

`src/infrastructure/api/main.py`의 명시적 `include_router()`까지 끝나야 endpoint가 존재한다. 신규 route는
다음 소유권 표를 따르고, application service는 port에만 의존한다.

| 기능 | FastAPI router | application service | composition/main 배선 | 최소 비-mock test |
|---|---|---|---|---|
| F01 | 신규 `api/manager.py` | `application/manager/*` facade | `build_manager_service()` + `create_manager_router()` include | manager API PG/RBAC/projection |
| F02 | 기존 `api/operations.py` 확장 | `daily_operation_service.py` | `build_operations_service()` DTO 확장 + 기존 router include | daily-status/session API PG |
| F03 | 신규 `api/schedules.py` | schedule/version/vacancy services | `build_schedule_service()` + router include | draft/version/CAS/approval API |
| F04 | 기존 `api/operations.py` + 신규 `api/workforce.py` | attendance close/correction facade | `build_workforce_service()` + router include | subject scope/payroll-close API |
| F05 | 신규 `api/finance.py` | margin projection + settlement candidate | `build_finance_service()` + router include | input provenance/margin API |
| F06 | 신규 `api/grants.py`, 기존 `api/deep_agent_jobs.py` | MON-03 preparation facade | `build_grant_service()` + router include | dossier refs/RBAC/redaction API |
| F07 | 기존 `api/internal_operations.py` 확장 | inventory/order proposal service | 기존 builder/router include | proposal/manual-attestation API |
| F08 | 기존 `api/growth.py` + 신규 `api/customer_cases.py` | review draft + customer case service | 두 builder/router include | publish basis/reopen/RBAC API |
| F09 | 신규 `api/incidents.py` | bounded incident service | `build_incident_service()` + router include | state/runbook/takeover API |
| F10 | 기존 `api/growth.py` 확장 | campaign opportunity/preview service | 기존 builder/router include | preview/consent/frequency-cap API |

각 행의 완료 조건은 router import, composition builder, `main.py` mount, OpenAPI snapshot, PG integration,
RBAC negative test가 모두 GREEN인 것이다. import만 된 router나 BFF만 있는 route는 완료가 아니다.

### 9.3 BFF 검증 harness와 fail-closed 계약

현재 `web/package.json`에는 unit/route test runner가 없다. WP3의 선결 test-infrastructure 작업으로
Vitest 기반 Node route test를 추가하고 `test:unit` script를 동결한다. React component state matrix는 기존
Playwright harness가 담당하고, BFF route test는 다음을 담당한다.

- 실제 Supabase session이 없으면 upstream 호출 0, 401
- 검증된 bearer만 FastAPI에 전달하고 tenant/role header를 client 입력에서 만들지 않음
- store/feature/query allowlist와 URL encoding
- timeout/AbortSignal 전달, 401/403/409/410/424/429/503 safe normalization
- upstream `execution_status/status_basis` byte-equivalent 전달, BFF의 완료 재해석 0
- `NODE_ENV=production` 또는 production build에서 `E2E_MOCK`/`/api/test/*`가 무조건 404
- upstream path snapshot으로 `/v1/growth/*` 등 prefix drift 차단

추가로 한 개의 non-mock critical flow를 local FastAPI+PG와 Next BFF 사이에서 실행한다. Playwright mock
GREEN, BFF route unit GREEN, FastAPI PG GREEN, non-mock BFF integration GREEN은 서로 다른 증거로 기록하며
하나가 다른 하나를 대체하지 않는다.

## 10. 직원 Expo/mobile web

### 10.1 재사용

현재 `mobile/app/index.tsx`의 staff task, clock-in/out, consent API 호출을 유지한다.

### 10.2 신규 화면

- 오늘 할 일: 오픈·마감 item, 확인 요청, 증빙 요청
- 내 출퇴근: 원본 기록과 correction/dispute
- 응답 요청: 결원 가능 여부, 고객 사건 사실 확인
- 문제 발생: F09 incident 수동 생성

### 10.3 직원 권리 UX

- Agent 제안을 점주의 확정 지시처럼 표시하지 않는다.
- 근무 변경·출퇴근 정정·사실 확인은 각각 목적과 사용처를 표시한다.
- 이의제기와 거절 경로를 action 옆에 둔다.
- 위치·사진 수집 전 동의 상태와 보존 범위를 확인한다.
- 다른 직원의 근태·급여·응답을 노출하지 않는다.

### 10.4 offline

- task/clock/photo action은 client idempotency key로 queue
- queue DB에는 metadata와 보호된 file handle만 저장하고 raw 사진·위치·메모를 일반 AsyncStorage/log에 넣지 않음
- binary는 OS 보호 storage/file protection과 app-private encryption을 사용; secure storage 불가 시 offline 사진 queue 비활성
- 기기 시각과 server 수신 시각을 모두 저장
- offline 제출은 `pending_sync`; 성공 확정처럼 표시하지 않음
- 동일 action 재전송은 server dedupe
- conflict는 자동 덮어쓰지 않고 사용자에게 원본/서버 상태 비교
- item별 TTL과 최대 retry/용량을 server policy로 받고 만료 시 crypto-delete/purge
- 업로드 receipt 확인 직후 local binary 삭제, 실패 terminal 뒤에도 retention 만료 시 삭제
- logout, 계정 전환, 매장 membership 회수, 동의 철회 시 해당 subject/purpose queue와 cache를 즉시 purge
- crash 후 orphan file sweep와 삭제 감사는 payload가 아닌 opaque ref/hash만 기록

현재 Expo package에는 native E2E test runner가 없다. 따라서 web Playwright 결과를 Expo 검증으로
간주하지 않는다. 초기 gate는 mobile TypeScript typecheck, backend API/subject-scope integration test,
실기기 수동 smoke checklist를 분리해 기록한다. Maestro/Detox 등 native harness 도입은 tool·CI·artifact
비용을 검토한 별도 Accepted test-infrastructure 작업으로 결정한다.

실기기 smoke에는 offline 생성→재시작→동기화→삭제, logout purge, consent-withdrawal purge, TTL purge,
secure-storage unavailable fail-closed, 다른 계정 재로그인 시 이전 payload 0건을 포함한다.

## 11. 알림과 briefing delivery

### 11.1 priority

| 등급 | delivery |
|---|---|
| normal/info | 다음 briefing에만 포함 |
| attention | briefing + 앱 badge, 사용자 설정에 따라 digest |
| urgent | manager in-app attention과 최소정보 transactional push는 A0/R2 정책; 사람·고객·제3자 채널은 A1 적용 |
| critical | 사람 우선 안내와 fallback 연락; Agent의 안전 판단 대체 금지 |

### 11.2 notification payload

알림 본문에는 민감 상세를 넣지 않는다. `매장`, `업무`, `왜 지금`, `앱에서 확인`만 제공하고 인증 후
detail에서 보여준다.

### 11.3 Kakao

파일럿 허용 범위는 기존 정본대로 근무·출퇴근·업무지시 알림이다. customer marketing, 고객 응답,
incident 연락은 템플릿·동의·비용·운영 gate 없이는 열지 않는다. Kakao는 R3/A1이며 preview 승인과
receipt가 필요하다.

## 12. UX writing과 현실성 표현

### 12.1 사용해야 하는 문구

- `초안이 준비됐어요`
- `외부 주문은 아직 하지 않았어요`
- `수동 게시 완료로 기록했어요`
- `입력된 데이터 범위에서 계산했어요`
- `결과를 확인하지 못해 자동 재시도를 멈췄어요`
- `급여 확정이 아닌 검토용 참고자료예요`
- `지원 가능성 후보이며 최종 자격 판단이 아니에요`

### 12.2 금지 문구

receipt/contract 없이는 다음을 쓰지 않는다.

- `발송 완료`
- `게시 완료`
- `발주 완료`
- `환불 완료`
- `신청 완료`
- `급여 확정`
- `자격 있음/없음 확정`
- `안전 이상 없음`

### 12.3 confidence

숫자 confidence만 단독 표시하지 않는다. 사용자에게는 다음 중 하나로 설명한다.

- `필수 자료를 모두 확인함`
- `POS가 6시간째 갱신되지 않아 확인 필요`
- `직원 수 정보가 없어 자격 판단 보류`
- `수기 입력 기준이며 카드 정산 데이터 미포함`

## 13. 접근성·반응형·성능

### 13.1 접근성

- severity를 색상만으로 전달하지 않는다.
- 모든 status badge에 텍스트 label과 screen-reader description 제공
- approval dialog는 focus trap, Esc 동작, destructive action 재확인
- timeline과 diff는 keyboard navigation 가능
- 사진 증빙에는 item label과 대체 설명
- 최소 WCAG AA 대비와 44px touch target

### 13.2 반응형

- 모바일 첫 화면은 decision item 1개와 다음 action을 우선
- detail evidence는 bottom sheet/drawer
- HQ 다점포 표는 mobile에서 store card로 변환
- 중요 action은 sticky footer이되 receipt 상태를 가리지 않음

### 13.3 성능 예산

- briefing API p95 목표와 projection lag는 `PLAN_40F`에서 측정값으로 동결
- 첫 payload는 summary와 cursor만; evidence/timeline lazy load
- polling은 case `next_check_at`과 ETag를 사용하고 고정 1초 polling 금지
- WebSocket/SSE는 운영 필요가 증명된 뒤 도입; 초기에는 conditional fetch

## 14. 제품 surface 구현 단계

### Phase B1 — contract와 component RED/GREEN

1. FastAPI DTO schema와 OpenAPI snapshot RED
2. generated TS contract pipeline
3. `DeliveryEvidenceBadge`, `DataSourceBadge`, `EffectCapabilityBadge`, `Freshness`, `ExecutionStatus`, `EvidenceDrawer`
4. 기존 Playwright mock harness에서 공통 component 상태 matrix와 accessible role/name 검증
5. Vitest BFF route harness와 production mock fail-closed test

대표 테스트:

- `test/unit/api/test_manager_contracts.py`
- `e2e/tests/manager-components.spec.ts`
- `web/app/api/manager/**/route.test.ts`
- `pnpm --dir web typecheck`
- `pnpm --dir web test:unit`
- OpenAPI drift test

### Phase B2 — F01 read-only briefing

1. 기존 dashboard/approval/automation/outbox를 projection
2. `/owner`, `/hq`에서 실데이터 summary
3. 결정 click은 기존 approval API
4. 실행 결과는 재조회로 갱신

Playwright:

- decision priority
- 한 approval 후 progress로 이동
- normal summary 접힘
- stale source warning
- cross-store RBAC

### Phase B3 — case detail/control

- timeline/evidence/plan
- stop/takeover/reopen/manual result
- CAS conflict UX
- technical run detail은 별도 권한 drawer

### Phase B4 — feature adapters

F02~F10을 feature 문서의 순서대로 실제 API에 연결한다. backend가 없는 surface는 fixture를 production
copy로 남기지 않고 `준비 중` 또는 proposal-only 경계를 보여준다.

### Phase B5 — mobile task/response

- 직원 task/attendance 재사용
- evidence, absence response, fact request, incident report
- consent/subject access/security tests

## 15. 제품/API Definition of Done

- [ ] `/owner`에서 사용자가 결정·진행·정상 요약을 한 화면에서 이해한다.
- [ ] `/approvals`가 product proposal과 runtime approval을 구분해 실제 실행 범위를 표시한다.
- [ ] 모든 mutation은 expected version/hash와 idempotency key를 가진다.
- [ ] BFF는 policy·RBAC·risk를 판단하지 않는다.
- [ ] static prototype과 live read model을 같은 시각 언어로 속이지 않는다.
- [ ] server projection의 execution status를 BFF가 재해석하지 않는다.
- [ ] manual attestation을 provider receipt처럼 보이지 않고, external receipt/completion predicate 없이 완료 문구를 쓰지 않는다.
- [ ] 직원은 본인 데이터와 명시적 요청만 본다.
- [ ] E2E mock, BFF route unit, FastAPI/PG, non-mock BFF integration pass를 별도 증거로 기록한다.
- [ ] screen-reader, keyboard, color-independent status를 검증한다.
- [ ] 정상 상태는 개별 알림이 아니라 briefing으로 접힌다.
