# PLAN_40E — F08~F10 고객·Incident·성장 기능 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — PLAN_12/14/16/10/05B 및 PLAN_42/43에 이관 |
| 대상 | F08 고객 문의·불만 회복, F09 매장 Incident, F10 한산 시간 캠페인 |
| 공통 계약 | `PLAN_40A_shared_runtime_architecture.md`, `PLAN_40B_product_surface_data_api.md` |
| 중요 경계 | 외부 답변·연락·발송은 R3/A1, 환불·보상·가격·개인정보·중대 안전은 R4/A2 |

## 0. 구현 원칙

- 고객 채널 연동 전에는 “초안·수동 처리 추적”으로 정직하게 출시한다.
- FAQ 자동응답, 환불·보상 자동 실행, 캠페인 무승인 자동발송을 구현하지 않는다.
- Incident Commander는 안전 책임자가 아니라 상황 정리·담당·증거·후속 조율자다.
- 고객/직원/사고 문맥은 privacy 목적과 retention을 분리한다.
- Deep Agents는 시간 민감한 F09에 사용하지 않는다.
- model은 위험도·환불·안전·동의·예산 policy의 권위가 아니다.

---

# 1. F08 — 고객 문의·불만 회복 매니저

## 1.1 범위 분리

| 범위 | 소유 | 판단 |
|---|---|---|
| 공개 리뷰 ingest·답변 초안 | GRO-01 PLAN_12 | 기존 capability 확장 |
| 일반 고객 문의·불만 lifecycle | 신규 Customer Case 후보 | intake/SLA/fact request/reopen/resolution 필요 |
| 직원→점주→본사 문의 | 기존 `InquiryPort`/PLAN_37 | 고객 사건과 의미가 다르므로 재사용 금지 |
| 환불·쿠폰·재제공 | 별도 commerce connector/A2 | F08 MVP 실행 범위 밖 |

## 1.2 사용자 완료 계약

Agent는 여러 입력의 동일 고객 문제를 한 사건으로 정리하고, 답변 시한과 위험 신호를 표시한다.
주문·예약·직원 사실을 확인할 요청을 만들고, 브랜드 말투의 답변 초안을 준비한다. 점주는 외부 게시
또는 메시지 전에 preview를 승인하거나 수동 게시 결과를 기록한다. 고객이 다시 답하면 사건을 재개한다.

완료 상태:

```text
received
triaged
facts_requested
draft_ready
awaiting_response_approval
published_manually_attested
publish_provider_accepted
publish_provider_delivered
waiting_customer
resolved
reopened
needs_scoped_specialist_or_owner
```

답변 draft 저장은 `resolved`가 아니다. `published_manually_attested`는 사용자 actor/time/reference에 근거한
기록이고 provider 확인이 아니다. connector의 accepted receipt도 전달이나 고객 문제 해결을 뜻하지 않으며,
`resolved`는 후속 상태와 사람의 resolution code까지 completion contract가 확인해야 한다.

## 1.3 기존 자산

| 기존 | 재사용 |
|---|---|
| growth review ingest/list | manual/import review source |
| brand voice reply draft | response draft foundation |
| durable review reply PG | draft version source |
| customer/consent/segment contracts | identity/marketing consent reference |
| tenant/store RLS | scope |
| `/v1/inquiries` | **재사용하지 않고** 직원 내부 문의로 유지 |
| `/v1/approvals` | A1/R3 decision |

현재 growth API에는 vendor publish/send route가 의도적으로 없다. `publish_google_reply()` 같은 pure helper가
문자열 `approval_ref`만 검사하는 seam은 durable approval binding이 아니므로 Agent/runtime에 직접
배선하지 않는다.

## 1.4 도메인 모델

```text
CustomerCase
  tenant_id, store_id, case_type,
  customer_subject_ref?, order_or_reservation_refs[],
  severity, sensitivity, sla_due_at,
  state, owner, channel_refs[], resolution_code?, version

CustomerInteraction
  direction(inbound|outbound), channel,
  external_message_id?, occurred_at,
  redacted_body_ref, raw_quarantine_ref?, attachments[], consent_context

FactRequest
  case_id, requested_from(staff|manager|system),
  questions[], purpose, due_at, response_refs[], status

ResponseDraftVersion
  case_id, channel, brand_voice_version,
  body_ref, factual_claim_refs[], policy_warnings[],
  model_or_rule_version, created_by, preview_hash

ManualPublishAttestation
  channel, published_by, published_at,
  external_url_or_reference?, draft_version, manual=true

CustomerResolution
  code(answered|corrected|replaced_manually|refunded_manually|no_response|invalid),
  human_attestation, follow_up_at?, reopened_by?
```

고객 identity correlation은 정확한 channel/customer/order ref 위주로 하고, 모델 유사도만으로 서로 다른
고객 사건을 merge하지 않는다.

## 1.5 intake와 correlation

MVP source:

- 고객용 authenticated/signed inquiry link
- 점주 수동 입력
- review CSV/허용된 import
- existing review API
- 고객 재응답 수동 기록

향후:

- Google Business Profile official review feed
- 허용된 delivery/reservation/customer channel

dedupe:

- `(tenant, channel, external_message_id)`
- exact order/reservation/customer ref
- time-window+subject 후보는 자동 merge하지 않고 review suggestion

## 1.6 triage

결정론 hard flags:

- 개인정보/결제정보 노출
- 안전·의료·차별·폭력·법적 위협 키워드와 channel metadata
- 환불/금전 요구
- SLA deadline
- 반복 동일 order/reference
- 직원 책임·징계 가능성

모델은 text classification을 보조할 수 있지만 hard flag를 낮추지 못한다. model output은 typed category,
evidence span ref, uncertainty를 가져야 한다. high sensitivity는 owner/scoped-specialist review로 보낸다.

## 1.7 사실 확인

Agent는 response draft 전에 claim별 evidence를 모은다.

```text
영업시간/메뉴/가격/품절 → canonical store/menu data
주문/예약 상태 → connector 또는 점주 attestation
직원 현장 사실 → purpose-limited FactRequest
환불/보상 상태 → commerce receipt 또는 수동 기록
브랜드 방침 → versioned response policy
```

직원 FactRequest는 고객의 민감 원문 전체를 전달하지 않고 필요한 사실만 질문한다. 직원 답변을 책임
인정이나 징계 근거로 자동 해석하지 않는다.

## 1.8 draft와 승인

draft 생성:

- deterministic facts와 policy를 context projection
- brand voice와 channel length
- 사실 주장마다 evidence ref
- 민감/보상/법적 문구 warning
- 외부 effect 없음 R2/A0

게시/발송:

- 수신자/채널/draft version/body/time 고정
- R3/A1 immutable approval
- connector가 있으면 linked outbox
- connector 없으면 `수동 게시 필요`, 사용자가 attestation

환불·쿠폰·재제공·보상은 response approval에 묶지 않는다. 별도 R4/A2 action이며 MVP는 handoff package만
제공한다.

## 1.9 API와 화면

계획 API:

| Method | Path | 용도 |
|---|---|---|
| POST | `/v1/customer-cases` | manual/signed intake |
| GET | `/v1/customer-cases?store_id&state` | case list |
| GET | `/v1/customer-cases/{id}` | facts/drafts/timeline/SLA |
| POST | `/v1/customer-cases/{id}/fact-requests` | 직원/manager 질문 준비 |
| POST | `/v1/customer-cases/{id}/fact-responses` | scoped response |
| POST | `/v1/customer-cases/{id}/drafts` | GRO-01 draft run |
| POST | `/v1/customer-cases/{id}/approval-request` | A1 publish/send preview |
| POST | `/v1/customer-cases/{id}/manual-publish-attestations` | actor/time/reference가 있는 manual attestation; receipt 아님 |
| POST | `/v1/customer-cases/{id}/customer-response` | re-response/reopen |
| POST | `/v1/customer-cases/{id}/resolve` | human resolution code |

MVP 금지 route:

- publish/send vendor route
- refund/coupon/compensation execute route

Web `/reviews` 또는 신규 `/customer-cases`:

- SLA/severity/민감도
- 동일 사건 interaction timeline
- fact completeness
- claim↔evidence draft
- external connector state
- manual publish/reopen/resolution

## 1.10 권한·privacy

- 고객용 link는 최소 scope·만료·rate limit
- raw message/attachment는 restricted quarantine
- model에는 redacted safe projection
- 마케팅 동의와 service-response legal basis를 혼동하지 않는다.
- opt-out 고객에게도 거래 관련 답변이 허용되는지 channel/legal policy가 별도 판단한다.
- 직원 fact response는 case purpose 외 사용 금지
- 삭제/보존 요청과 분쟁 보존 hold를 정책화

## 1.11 실패·복구

| 상황 | 동작 |
|---|---|
| 같은 리뷰 중복 import | external id dedupe |
| customer identity 불명 | merge 보류, 별도 case |
| order connector stale | 사실 확인 불가 warning, draft 제한 |
| model draft unsupported claim | schema/evidence validator block |
| approval 후 customer context 변경 | old preview 만료, new draft/approval |
| publish accepted, receipt unknown | 자동 재게시 금지, status check/takeover |
| customer re-response | resolved case reopen, prior timeline 보존 |
| 민감 사건 오분류 | hard flag override, owner/scoped-specialist escalation |

## 1.12 구현 단계

### F08-P1 — manual customer case vertical slice

- 신규 CustomerCase aggregate/state/RLS
- manual review/inquiry intake
- existing review reply draft 연결
- external connector 없음 표시

### F08-P2 — fact request와 evidence draft

- 직원/manager scoped question
- claim↔evidence validation
- sensitive hard flags

### F08-P3 — manual publish/reopen

- manual attestation
- waiting customer/resolved/reopened
- repeated issue briefing

### F08-P4 — Google single connector pilot

- OAuth/identity/readiness
- review ingest receipt
- exact A1 publish outbox
- duplicate/outcome unknown/cancel

### F08-P5 — commerce handoff

- order/reservation read only
- refund/compensation review package
- actual effect는 별도 Accepted connector plan

## 1.13 테스트와 지표

기존 회귀:

- `test/integration/test_growth_api_pg.py`
- growth domain/customer consent tests
- vendor publish/send route 부재 test

신규:

- `test/unit/customer/test_customer_case.py`
- `test/integration/test_customer_case_api_pg.py`
- `test/security/test_customer_case_privacy.py`
- `test/evals/test_customer_reply_grounding.py`
- `test/e2e/test_customer_case_manual_resolution_loop.py`

지표:

- first response preparation time
- owner touches per case
- SLA miss
- draft edit distance/acceptance
- unsupported factual claims
- reopened/repeat issue rate
- unapproved publish/refund 0

## 1.14 F08 DoD

- [ ] 내부 직원 문의와 고객 사건이 다른 도메인이다.
- [ ] case merge는 exact refs 우선이며 불명확하면 보류한다.
- [ ] draft claim마다 evidence 또는 uncertainty가 있다.
- [ ] external response는 A1 exact preview다.
- [ ] refund/compensation은 별도 A2이며 MVP 실행 route가 없다.
- [ ] customer re-response가 case를 재개한다.

---

# 2. F09 — 매장 Incident Commander

## 2.1 사용자 완료 계약

사건이 생기면 직원·점주가 한 곳에 기록하고, Agent는 현재 확인된 사실·미확인 사실·담당자·다음 점검
시각·승인된 runbook을 정리한다. 진행 중 연락과 조치를 하나의 timeline으로 모으고, 문제가 끝나면
후속 업무와 증거 package를 만든다.

Agent는 다음 책임을 맡지 않는다.

- 매장이 안전하다고 확정
- 의료·법률·보험 판단
- 112/119/기관 신고 자동 실행
- 물리 설비 제어·폐기·폐점
- 직원 책임·징계 결정

## 2.2 범위와 초기 incident type

MVP는 상대적으로 통제 가능한 운영 사건부터 시작한다.

| type | 예시 | MVP |
|---|---|---|
| payment_system_outage | POS/결제 장애 | 수동/internal signal, 담당·runbook |
| critical_staff_absence | 오픈 불가 수준 결원 | F03 link |
| agent_connector_failure | outbox dead-letter/provider outage | runtime signal |
| facility_issue_reported | 누수·냉장고 이상 수동 보고 | 사실/담당/연락 보조만 |
| safety_or_medical | 사고·위험 | 사람 우선 안내, 자동 조치 없음 |
| privacy_or_security | 개인정보/계정 사고 | 즉시 제한, scoped-specialist escalation |

## 2.3 신규 bounded capability

F09는 범용 domain/state machine이 현재 없으므로 신규 `inc01` 후보지만, 새로운 runtime은 만들지 않는다.
PLAN_39 outer graph, common case, approval/outbox, kill switch를 재사용한다.

## 2.4 도메인 모델

```text
Incident
  incident_id, tenant_id, store_id, type,
  severity, confidence, state,
  declared_by, commander_role, owner_ref,
  started_at, next_check_at, resolved_at?, version

IncidentFact
  fact_code, value_ref, source_ref,
  observed_at, verified_by?, confidence, status(known|reported|unknown|disputed)

RunbookVersion
  runbook_id, incident_types[], severity_range,
  version, steps[], required_roles,
  forbidden_actions[], review_signature, effective_from

RunbookStepExecution
  step_id, owner, risk_tier, status,
  evidence_refs[], approval_ref?, receipt_ref?, started/finished_at

IncidentContact
  role, subject_ref, channel, availability,
  consent_or_contract_ref, last_confirmed_at

IncidentClosure
  resolution_code, evidence, residual_risk,
  follow_up_tasks[], human_attestation
```

## 2.5 severity

server-owned policy:

| level | 의미 | 기본 동작 |
|---|---|---|
| S0 info | 운영 영향 없음 | 기록/briefing |
| S1 minor | 제한적 영향, 우회 가능 | 담당·다음 점검 |
| S2 major | 영업/고객/직원 영향 | 즉시 manager attention |
| S3 critical | 안전·개인정보·대규모 중단 가능 | 사람 우선, 자동 저위험 step만 |

모델은 severity 후보와 근거를 제안할 수 있으나 hard signal이 있으면 낮추지 못한다. unknown은 안전을
확정한 것이 아니므로 `확인 필요`로 유지한다.

## 2.6 수동 시작 loop

```text
직원/점주 문제 발생
→ 최소 질문: 위치·종류·현재 위험·영업 영향·사진/메모
→ 즉시 사람이 해야 하는 안전 안내 표시
→ Incident 생성과 담당 manager 인앱 attention 자동 등록
→ type/severity policy
→ reviewed runbook version 선택
→ internal R2 step 자동 생성
→ R3 외부 연락은 exact incident bundle 승인
→ 상태/응답/receipt monitoring
→ next check timer
→ 해결 또는 escalation/takeover
→ closure attestation와 follow-up tasks
```

S3에서는 긴 대화식 질문으로 사람을 붙잡지 않는다. `112/119 전화`, `전원 차단 등 현장 매뉴얼`,
`사람에게 즉시 알리기` 같은 사람 우선 CTA를 보여주고, Agent는 기록과 연락 준비를 뒤에서 수행한다.
점주가 점주 알림을 승인해야만 incident를 알 수 있는 순환을 만들지 않는다. authenticated in-app
attention과 민감 내용을 제거한 허용 push는 기존 R2 내부 알림 정책으로 즉시 생성하고, Kakao/SMS/전화
등 외부 연락과 제3자 연락만 R3/A1 preview를 요구한다.

## 2.7 자동 감지

MVP:

- runtime/outbox/connector failure
- PEO-02/F03 critical absence
- EXE-01 repeated critical miss
- INT-01 local metric alert

Next:

- live POS/payment outage
- weather/disaster
- 한 종류 sensor

자동 incident open 조건은 deterministic multi-signal policy다. 단일 noisy sensor는 observation 또는
confirmation request로 시작한다. 두 signal 교차 확인과 debounce/cooldown을 사용한다.

## 2.8 runbook registry

runbook은 Agent가 즉석 생성하지 않는다.

```text
step kind
precondition
owner role
risk_tier / approval_contract(A0|A1|A2)
allowed tool
required evidence
timeout/escalation
compensation
completion predicate
```

runbook version은 incident 시작 시 freeze한다. security/privacy/labor/safety runbook은 해당 전문가 review
signature가 필요하다. invalid/expired/unreviewed runbook은 선택되지 않는다.

## 2.9 action 경계

| action | risk/approval contract | 자동성 |
|---|---|---|
| incident create, internal timeline, 담당 지정, manager 인앱 attention | R2/A0 | 정책 내 즉시 가능; 승인 순환 금지 |
| 사전 등록된 store-scoped reversible feature kill switch | R2/A0 | exact target·TTL·reason, 정책 내 internal write와 audit |
| 미등록 disable 또는 multi-store/system/provider 범위 확대 | R3/A1 또는 platform break-glass | tenant actor는 exact ToolSpec 승인; 보안 운영자는 별도 break-glass 계약, Agent가 경로 선택 금지 |
| Kakao/SMS/자동전화/제3자 외부 연락 | R3/A1 | 이번 사건 exact bundle 승인 |
| 기사 호출·비용 발생 | R4/A2 | 별도 사람 승인/connector |
| 폐점·폐기·설비·기관·의료·법적 | R4/A2 | 사람/전문가 직접 행동 |

긴급기관 전화는 전화 앱 deep link까지만 제공하며 “신고 완료” receipt를 Agent가 만들지 않는다.

## 2.10 API와 화면

계획 API:

| Method | Path | 용도 |
|---|---|---|
| POST | `/v1/incidents` | 수동 report/create |
| GET | `/v1/incidents?store_id&state` | incident list |
| GET | `/v1/incidents/{id}` | facts/runbook/timeline |
| POST | `/v1/incidents/{id}/facts` | known/reported/disputed fact |
| POST | `/v1/incidents/{id}/assign` | 담당자 |
| POST | `/v1/incidents/{id}/steps/{step}/complete` | evidence와 step result |
| POST | `/v1/incidents/{id}/approval-request` | R3/R4 preview |
| POST | `/v1/incidents/{id}/take-over` | Agent stop/human owner |
| POST | `/v1/incidents/{id}/close` | human closure attestation |
| POST | `/v1/incidents/{id}/reopen` | new evidence/recur |
| GET | `/v1/runbooks/{id}/versions/{version}` | reviewed safe projection |

화면:

- `/incidents`: active first, severity/text, owner, next check
- incident detail: `확인된 사실 / 아직 모르는 것 / 지금 하는 일`
- timeline과 연락/receipt
- stop/takeover
- 사람 우선 CTA
- mobile `문제 발생`

## 2.11 cancel·복구

- pending external contact: outbox CAS cancel
- leased contact: lease/cancel race effect 0 또는 1 증명
- dispatched contact: 취소 불가, correction message는 새 approval
- runbook step 실패: 다음 자동 step을 무조건 진행하지 않고 failure policy
- outcome unknown: retry 금지, 연락 상태 직접 확인
- incident resolved 후 signal recur: reopen 또는 new incident correlation policy
- wrong severity/type: human override event, old 판단 보존

## 2.12 구현 단계

### F09-P0 — 전문가/운영 검토

- 초기 3개 runbook: payment outage, critical absence, Agent connector outage
- safety/privacy/기관 boundary review
- forbidden action registry

### F09-P1 — manual incident vertical slice

- domain/state/event/RLS
- create/assign/timeline/next check/close/reopen
- mobile report와 owner web
- external contact 없음

### F09-P2 — reviewed runbook execution

- frozen version, R2 internal tasks
- step evidence/completion predicate
- takeover/cancel

### F09-P3 — internal signal correlation

- runtime/outbox/attendance/manual check
- debounce/cooldown/multi-signal
- F01 urgent projection

### F09-P4 — A1 contact bundle

- approved channel/contacts
- immutable incident summary
- outbox/receipt/cancel race

### F09-P5 — one external sensor pilot

- data quality/sensor freshness
- shadow→suggestion
- physical auto-control 없음

## 2.13 테스트와 지표

신규:

- `test/unit/incident/test_incident_state.py`
- `test/unit/incident/test_runbook_policy.py`
- `test/integration/test_incident_pg.py`
- `test/security/test_incident_rbac_rls.py`
- `test/security/test_incident_forbidden_actions.py`
- `test/e2e/test_incident_manual_loop.py`
- `test/e2e/test_incident_approved_contact_loop.py`
- web Playwright owner takeover→close flow
- mobile typecheck + backend incident-report integration + 실기기 report smoke checklist

지표:

- time to owner awareness
- time to first assigned owner
- unverified fact presented as verified 0
- repeated/duplicate incident
- runbook step completion/evidence
- false positive/reopen
- unapproved external/physical action 0
- user takeover success

## 2.14 F09 DoD

- [ ] Incident는 신규 bounded domain이고 runtime을 복제하지 않는다.
- [ ] fact가 known/reported/unknown/disputed로 구분된다.
- [ ] runbook은 reviewed frozen registry 자산이다.
- [ ] high-risk에서는 사람 우선 CTA가 Agent loop보다 먼저다.
- [ ] 외부 연락은 A1 exact bundle이다.
- [ ] 물리·기관·의료·법적 action을 실행하지 않는다.

---

# 3. F10 — 한산 시간 매출·캠페인 운영자

## 3.1 채택 전 제품 결정

상세기획은 모든 캠페인 발송을 immutable A1 승인으로 유지하고 자동발송을 금지한다. 기존 제품SPEC과
PLAN_14에는 L3 자동+사후검토 표현이 남아 있다. 채택 시 무승인 dispatch 문구와 test를 제거하고
`preview → 1회 승인 → outbox dispatch`로 동기화하는 것을 본 Draft가 권고한다.

현재 growth API는 campaign과 dispatch preview만 제공하며 실제 dispatch route가 없다. 이 부재를
회귀 테스트로 유지한다.

## 3.2 사용자 완료 계약

Agent는 앞으로 한산할 가능성이 높고 재고·인력·마진이 허용되는 시간만 후보로 만든다. 아무 캠페인도
하지 않는 것이 나으면 `하지 않기`를 권고한다. 동의 고객 중 수신 거부·빈도 cap을 제외하고 메시지,
혜택, 예상 비용, direct-cost 영향 preview를 준비한다.

MVP는 외부 발송 없이 사용자가 preview를 채택·수정·보류하고 수동 실행 결과를 기록한다.

## 3.3 기존 자산

| 기존 | 재사용 |
|---|---|
| store metrics/monitor | current operation signal |
| demand forecast API | 한산 후보 input; live worker는 별도 |
| customer/consent/opt-out/visit model | audience base |
| customer segment | deterministic filter |
| campaign persistence | plan/draft |
| dispatch preview | recipients/exclusions/cost, `dispatch_performed=false` |
| quiet hours/template/frequency/kill switch rules | safety policy |
| MON-02 margin | feasibility input |
| F07 inventory | stock/expiry feasibility |

`run_kakao_campaign()`의 문자열 approval helper는 durable approval binding이 아니므로 직접 배선하지
않는다.

## 3.4 도메인 모델

```text
CampaignOpportunity
  store_id, window, source_watermarks,
  demand_gap, capacity, inventory_constraints,
  margin_constraints, reason, confidence, status

AudienceSnapshot
  segment_definition_version,
  eligible_subject_refs[], excluded_counts_by_reason,
  consent_watermark, opt_out_watermark, frequency_watermark,
  generated_at, immutable_hash

OfferProposal
  benefit_type/value, menu_scope, inventory_cap,
  valid_window, budget_cap, margin_floor,
  approval_requirement, version

CampaignPlanVersion
  opportunity_ref, audience_snapshot_ref,
  template_version, message_body_ref,
  offer_ref?, scheduled_at, expected_cost,
  preview_hash, status

CampaignDispatchReceipt
  provider campaign/message refs,
  accepted/delivered/failed/opt_out receipts,
  cost, terminal status

CampaignObservation
  sends, deliveries, opt_outs, complaints,
  observed_sales, redemption?, measurement_design,
  causal_claim_allowed=false by default
```

## 3.5 opportunity 감지

결정론 gate:

- demand forecast quality/freshness
- historical baseline와 current reservation/wait
- staffing/capacity
- inventory/stockout/expiry
- direct-cost margin floor
- customer consent population
- quiet hours/frequency/budget
- recent complaints/opt-out rate

결과는 `recommend_campaign`, `observe_only`, `do_not_campaign`, `insufficient_data` 중 하나다. 캠페인을 하지
않는 판단이 정상 성공 outcome이다.

## 3.6 audience와 동의

- audience snapshot 생성 시 consent/opt-out/frequency를 검사한다.
- 실제 dispatch 직전 동일 정책을 다시 검사한다.
- approval 후 새 수신자를 추가하지 않는다. approval envelope의 `mandatory_exclusion_policy`에 이미
  포함된 opt-out/동의철회/frequency 위반 대상은 단조롭게 제거할 수 있다. 이때 내용·시각·혜택은
  바뀌지 않고 비용과 blast radius는 증가하지 않아야 하며 before/after hash와 제거 사유를 기록한다.
  그 밖의 audience 변경은 재승인한다.
- tenant 간 동일 고객 중복은 identity 계약이 준비되기 전 자동 merge하지 않는다.
- 마케팅 consent가 없는 고객은 preview 대상에도 body/identity가 노출되지 않는다.

## 3.7 message와 offer

모델/inner agent는 approved brand voice와 factual offer facts로 문구 초안을 만들 수 있다.

validator:

- 존재하지 않는 혜택·메뉴·기한 금지
- 금액/퍼센트 exact match
- 필수 표시와 opt-out 문구
- banned claim/민감 segment 노출 금지
- template approval/version

가격·할인·혜택·예산 자체의 확정은 별도 R4/A2 사람 결정이다. 이미 승인된 offer를 exact campaign
preview에서 사용하는 메시지 발송은 R3/A1이다.

## 3.8 전체 loop

### MVP

```text
manual/CSV/local data
→ opportunity gate
→ no-campaign 포함 선택
→ consent-aware audience preview
→ message/offer/cost/margin preview
→ 점주 채택·수정·보류
→ 외부 발송 없음
→ 수동 실행 결과 입력
→ 주간 관찰 결과 summary
```

### connector 이후

```text
plan version freeze
→ 발송 직전 consent/opt-out/frequency recheck
→ exact A1 approval
→ approval-linked outbox
→ channel accepted/delivery receipts
→ cost/opt-out/complaint monitor
→ threshold 초과 시 pending dispatch CAS stop 또는 사람 결정
→ 관찰 결과와 측정 한계 report
```

## 3.9 API와 화면

기존 API 우선:

- `/v1/ops/monitor`
- `/v1/ops/demand-forecasts`
- customer segment endpoints
- campaign create/list
- `/v1/growth/campaigns/{id}/dispatch-preview`

추가 계획:

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/growth/campaign-opportunities?store_id&date` | composed opportunity |
| POST | `/v1/growth/campaign-opportunities/{id}/plans` | plan version |
| POST | `/v1/growth/campaigns/{id}/manual-result-attestations` | actor/time/evidence가 있는 MVP attestation; delivery receipt 아님 |
| GET | `/v1/growth/campaigns/{id}/observations` | outcome/limitations |
| POST | `/v1/growth/campaigns/{id}/approval-request` | connector 이후 exact A1 preview |
| POST | `/v1/growth/campaigns/{id}/stop` | pending outbox CAS; connector 이후 |

MVP에는 dispatch endpoint가 없다.

Web:

- `/monitoring` 한산 후보와 data quality
- `/forecast` source/window/error
- `/campaigns` audience exclusions, message/offer/cost/margin preview
- `발송하지 않음`은 `effect_capability=PROPOSAL_ONLY`와 execution status로 표시
- manual result와 weekly observation

## 3.10 성과 측정

초기에는 인과적 증분 매출을 주장하지 않는다.

측정 레벨:

1. operational: preview 준비 시간, 발송/수동 실행 여부, delivery, cost
2. observational: 해당 시간대 sales/redemption 변화
3. quasi-experimental: comparable baseline/cohort
4. holdout: 충분한 규모·동의·통계 gate 후

`observed_sales`를 `incremental_sales`로 이름 바꾸지 않는다. measurement design과 limitation을 report에
포함한다.

## 3.11 실패·복구

| 상황 | 동작 |
|---|---|
| forecast stale | campaign recommendation block/observe-only |
| inventory changed | plan stale, preview 재생성 |
| consent withdrawn after approval | dispatch 직전 제외; audit/count diff |
| template approval expired | outbox enqueue/dispatch block |
| audience hash changed | old approval 사용 금지 또는 안전 탈락 policy 적용 |
| accepted but delivery unknown | 자동 중복 발송 금지 |
| opt-out/complaint spike | pending dispatch stop, owner urgent card |
| result attribution missing | observation unavailable, 성공 추정 금지 |

## 3.12 구현 단계

### F10-P0 — 정본 conflict 해소

- SPEC/PLAN_14/test를 bounded A1 dispatch로 동기화
- `run_kakao_campaign` direct binding 금지 security test

### F10-P1 — existing API 실표면

- monitoring/forecast/campaign BFF
- current segment/preview 렌더링
- dispatch absent와 delivery/data/effect evidence axes

### F10-P2 — opportunity composer

- forecast+capacity+inventory+margin gate
- do-not-campaign outcome
- source watermark/evidence

### F10-P3 — plan version/manual outcome

- message/offer preview version
- manual result/weekly observation
- no causal overclaim

### F10-P4 — single Kakao pilot

- 별도 친구톡 심사·consent·cost gate
- exact A1 approval/outbox/receipt
- just-in-time consent recheck
- stop/outcome unknown

### F10-P5 — measurement/eval

- online safety evaluator
- holdout only after sample/privacy review
- policy improvement proposal, automatic authority promotion 없음

## 3.13 테스트와 지표

기존 회귀:

- `test/integration/test_growth_api_pg.py`
- `test/integration/test_internal_operations_api_pg.py`
- consent/quiet-hours/template/frequency rules
- dispatch route absence test

신규:

- `test/unit/growth/test_campaign_opportunity.py`
- `test/integration/test_campaign_opportunity_api_pg.py`
- `test/security/test_campaign_consent_recheck.py`
- `test/security/test_campaign_direct_dispatch_forbidden.py`
- `test/evals/test_campaign_copy_grounding.py`
- `test/e2e/test_campaign_preview_manual_result_loop.py`
- future approved dispatch e2e

지표:

- valid opportunities / candidates
- do-not-campaign acceptance
- owner preview edit/time
- audience exclusion correctness
- unconsented send 0
- unapproved send 0
- duplicate send 0
- opt-out/complaint/cost
- causal overclaim 0

## 3.14 F10 DoD

- [ ] data quality가 낮으면 do-not-campaign/insufficient-data다.
- [ ] audience는 consent/opt-out/frequency snapshot을 가진다.
- [ ] offer 숫자와 message가 exact match한다.
- [ ] MVP는 preview/manual result만 제공한다.
- [ ] connector 이후에도 캠페인마다 A1 bounded approval이다.
- [ ] 증분효과를 측정 설계 없이 주장하지 않는다.

---

# 4. F08~F10 종속 순서

```text
F08 customer case ──supplies complaint/opt-out risk──> F10 campaign gate
F09 incident ──consumes connector/customer/runtime failures──> F01 urgent briefing
F10 campaign response ──may reopen──> F08 customer case
```

권고 순서:

1. F09 manual incident와 reviewed internal runbook — Wave 2에서 connector 없이 먼저 검증
2. F08 manual customer case와 reply draft — Wave 3에서 외부 effect 없이 검증
3. F10 existing preview 실표면과 opportunity composer — Wave 3에서 F08과 병렬 가능
4. F08 Google 단일 connector
5. F10 Kakao 단일 connector
6. F09 external signal/A1 contact — hosted/connector hard gate 이후에만 확장

F09 P0/P1 internal slice는 F08/F10 완료에 의존하지 않는다. WP8로 병렬 착수할 수 있으며, F09의 외부
signal/contact만 WP9/WP11의 hosted·connector 증거를 기다린다.

세 기능 모두 connector가 생기기 전에도 intake·정리·근거·초안·수동 결과 추적으로 인지 부담을 줄일 수
있다. 단, connector 부재를 자동화 완료로 포장하지 않는다.
