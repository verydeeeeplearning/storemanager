# PLAN_40F — 구현 WBS·검증·평가·롤아웃 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — live pointer는 PLAN_25, 결정 기록은 PLAN_40 adoption record |
| 상위 문서 | `PLAN_40_agentic_manager_implementation_index.md` |
| 구현 상세 | `PLAN_40A`~`PLAN_40E` |
| 테스트 정본 | `TESTING.md`, `e2e/SSOT.md` |
| 목표 | 10개 사용자 기능을 기존 Store OS에 안전하게 흡수할 수 있는 실행 순서와 증거 계약 |

## 1. 채택 Gate

### G0 — 제품 권한 경계 결정

PLAN_40 채택 전에 다음 다섯 항목을 명시적으로 결정한다.

| 결정 | Draft 권고 | 동기화 대상 |
|---|---|---|
| F07 실제 주문 | 자동발주 금지, exact A2 승인 `execute_approved_order` | 제품SPEC, PLAN_18, phase2 operation tests, tool registry |
| F10 캠페인 발송 | 매 캠페인 immutable A1 승인, 무승인 L3 dispatch 금지 | 제품SPEC, PLAN_14, growth tests, action registry |
| F02 직원 메시지 | internal task R2와 external staff notify R3 분리 | EXE-01/PLAN_37, Notify policy, E2E |
| F04 `ABSENT`/무단결근 | 사실 미확인 상태는 중립적 `기록 누락/확인 필요`; 징계성 reason은 사람 확인 뒤 | 제품SPEC §8.5, PLAN_35, attendance enum/API/migration/rights tests |
| F05 `net_margin` | direct-cost 범위를 드러내는 field/alias·사용자 명칭 결정 | 제품SPEC §9.3, PLAN_05B, MON-02 code/API/analytics/golden tests |

결정 전 관련 external effect와 F04/F05 의미·migration 의존 work package는 `BLOCKED`다. 상세기획
Draft를 구현해 상위 정본을 암묵적으로 바꾸지 않는다.

### G1 — disposition 승인

F01~F10 요구를 다음 중 하나로 고정한다.

```text
ABSORB_EXISTING_PLAN
NEW_WORKSTREAM
LATER_CONNECTOR_GATED
REJECT_OUT_OF_SCOPE
```

권고 disposition:

| 기능 | disposition | owning contract |
|---|---|---|
| F01 | ABSORB_EXISTING_PLAN | PLAN_23/07/08/27/39 |
| F02 | ABSORB_EXISTING_PLAN | PLAN_03/37 |
| F03 | ABSORB_EXISTING_PLAN | PLAN_05/35 |
| F04 | ABSORB_EXISTING_PLAN | PLAN_35/36/23 |
| F05-A margin | ABSORB_EXISTING_PLAN | PLAN_05B/10 |
| F05-B settlement | NEW_WORKSTREAM | 별도 Accepted PLAN 후보 |
| F06 | ABSORB_EXISTING_PLAN | PLAN_04/39 M5 |
| F07 | ABSORB + LATER_CONNECTOR_GATED | PLAN_18/10/16 |
| F08 review | ABSORB_EXISTING_PLAN | PLAN_12 |
| F08 customer case | NEW_WORKSTREAM | 별도 Accepted PLAN 후보 |
| F09 | NEW_WORKSTREAM | `inc01` 별도 Accepted PLAN 후보 |
| F10 | ABSORB + LATER_CONNECTOR_GATED | PLAN_14/16/10/05B |

공통 spine은 신규 business capability 세 개 제한에 포함하지 않지만, 소유권 없이 PLAN_40에 숨기지도
않는다.

| shared delta | disposition | owning contract |
|---|---|---|
| capability catalog/parity | ABSORB_EXISTING_PLAN | PLAN_28/39 |
| proactive service run/frozen snapshot | ABSORB_EXISTING_PLAN | PLAN_07/27/33/34 |
| ManagerCase/briefing | ABSORB_EXISTING_PLAN | PLAN_23 |
| delegation policy/compiler/PolicySnapshot v2 | ABSORB_EXISTING_PLAN | PLAN_08/27 |
| aggregate action/outbox cancel/receipt | ABSORB_EXISTING_PLAN | PLAN_27 |

### G2 — 정본과 registry

채택 시 순서:

1. 기존 범위는 owning PLAN/SPEC/test에 delta를 직접 반영한다.
2. 신규 workstream은 capability template로 별도 Accepted PLAN을 만든다.
3. `ports.py` 변경이 있으면 parity test와 `TESTING.md`를 같은 PR에서 갱신한다.
4. owner, dependency, blocking gate, first RED가 고정된 workstream만 `PLAN_00 §1.1`에 등록한다.
5. 실제 착수 가능한 첫 RED가 될 때만 `PLAN_25` 실행 포인터에 넣는다.

이 Draft family 자체를 일괄 Active로 만들지 않는다.

### G3 — 채택 traceability matrix

채택 PR은 아래 행을 실제 section/file/test로 갱신한다. “PLAN에 적음”만으로 trace가 끝나지 않으며,
rollout evidence는 §2의 세 축을 기록한다.

| 요구사항 | 제품 SPEC 절 | owning PLAN | 주 code/test target | rollout evidence |
|---|---|---|---|---|
| 공통 runtime/HITL/effect | §3·§4·§5·§14~18 | PLAN_27·28·39 | runtime/approval/outbox/security/eval tests | frozen run, atomic outbox, hosted runtime |
| F01 briefing/policy | §5·§7·§15 | PLAN_23·08·27 | manager projection/API/BFF tests | decision/monitoring load + evidence axes |
| F02 오픈·마감 | §12.2 | PLAN_03·37 | `test/e2e/test_exe01_loop.py`, operations API | item evidence/session pilot |
| F03 근무표·결원 | §8.2 | PLAN_05·35 | `test/e2e/test_peo01_loop.py`, schedule API | exact version approval/employee flow |
| F04 출퇴근·급여 준비 | §8.3·§8.5 | PLAN_35·36·23 | `test/e2e/test_peo02_loop.py`, LAB readiness | expert signature + rights tests |
| F05 마진/정산 | §9.3 | PLAN_05B·10 + 신규 settlement 후보 | `test/e2e/test_mon02.py`, finance API | metric version/source watermark |
| F06 지원 dossier | §3.3·§9.4 | PLAN_04·39 M5 | MON-03 loop/deep-job/redaction tests | hosted scheduler + safe-fact artifact |
| F07 재고·발주 | §12.3 | PLAN_18·10·16 | order recommendation/API/order safety tests | proposal evidence; supplier 별도 pilot |
| F08 고객 회복 | §10.2 | PLAN_12 + 신규 customer-case 후보 | growth/customer-case/privacy tests | attestation/provider basis 분리 |
| F09 incident | §11.2 참고 + 신규 요구 | 신규 `inc01` 후보·PLAN_23/27 | incident/runbook/forbidden-action tests | internal slice 후 contact 별도 pilot |
| F10 캠페인 | §10.4·§11.3 | PLAN_14·16·10·05B | growth/consent/direct-dispatch tests | preview 먼저, Kakao 별도 pilot |

## 2. 증거 상태 모델

모든 기능·connector는 단일 “reality” enum 대신 세 축을 독립적으로 기록한다.

| 축 | 값 | 의미 |
|---|---|---|
| `delivery_evidence_level` | `CONTRACT_ONLY → LOCAL_INTEGRATED → HOSTED_VERIFIED → PILOT_VERIFIED → PRODUCTION_ACTIVE` | 배포·운영 증거의 성숙도; 순서 건너뛰기 금지 |
| `data_source_mode` | `LIVE, USER_INPUT, CSV, MANUAL_ATTESTATION, FIXTURE, MIXED` | 해당 결과가 사용한 실제 입력 출처; 복수 material source면 MIXED+source evidence |
| `effect_capability` | `READ_ONLY, PROPOSAL_ONLY, INTERNAL_WRITE, EXTERNAL_EFFECT, BLOCKED` | 현재 경로가 만들 수 있는 최대 효과 |

credential/vendor/legal/identity가 미완료인 것은 증거 level이 아니라 별도
`dependency_gate=PENDING|BLOCKED`다. 예를 들어 `LOCAL_INTEGRATED + LIVE + PROPOSAL_ONLY`가 가능하다.

Playwright mock, local callback seam, skipped credential test는 `HOSTED_VERIFIED` 증거가 아니다.

## 3. Work Package 종속 그래프

```mermaid
flowchart TD
    W0["WP0 계약 충돌·disposition"] --> W1["WP1 Canonical Capability Catalog"]
    W1 --> W2["WP2 Proactive Event to Frozen Run"]
    W2 --> W3["WP3 Manager Case + F01 + Typed Web/BFF"]
    W3 --> W4["WP4 기존 기반 강한 F02/F04/F06"]
    W3 --> W5["WP5 F03 Schedule/Vacancy"]
    W3 --> W6["WP6 F05-A/F07 Proposal Data"]
    W3 --> W7["WP7 F08 Customer Case/F10 Preview"]
    W3 --> W8["WP8 F09 Incident"]
    H0["Hosted Gate: PLAN_34/39 identity, scheduler, migration"] --> W9
    H0 --> W10
    H0 --> W11
    H1["Connector Gate: credential, vendor review, legal/consent"] --> W10
    H1 --> W11
    H2["Human Gate: LAB and required specialist signoff"] --> W12
    W4 --> W9["WP9 Hosted Scheduler/Pilot"]
    W5 --> W9
    W6 --> W10["WP10 POS/Supplier Connectors"]
    W7 --> W11["WP11 Google/Kakao Connectors"]
    W8 --> W9
    W9 --> W12["WP12 Cross-feature Pilot/Promotion"]
    W10 --> W12
    W11 --> W12
```

## 4. 상세 WBS

### WP0 — 계약 정리와 baseline freeze

목표: 구현 전에 자동화 권한과 현재 현실성 표현을 하나로 맞춘다.

작업:

- [ ] G0 5개 제품 결정 기록
- [ ] F01~F10 disposition/owner 승인
- [ ] current endpoint·DB·surface·connector inventory snapshot
- [ ] current full test/security/readiness/web baseline 기록
- [ ] delivery/data/effect 세 축별 제품 문구 snapshot
- [ ] migration next number 재확인
- [ ] feature flag naming 승인
- [ ] legal/human gate register 최신화

산출:

- owning PLAN delta PR 초안
- 새 workstream proposal 3개 이하
- baseline test run URL/local command evidence

exit:

- 충돌되는 action이 상위 문서에서 두 의미를 갖지 않는다.
- 첫 구현 PR이 어느 정본과 RED를 바꿀지 명확하다.

### WP1 — Canonical capability catalog

목표: capability 추가 시 API/run/purpose/sensor/tool/readiness drift를 없앤다.

작업:

- [ ] `CapabilityDefinition` exact shape contract RED
- [ ] 현재 mon03/exe01/peo01/peo02/lab01 catalog migration
- [ ] mon02와 채택된 phase2 capability를 readiness 상태와 함께 등록
- [ ] API validation이 catalog 소비
- [ ] run factory allowlist가 catalog 소비
- [ ] purpose/data class fallback 제거
- [ ] 신규 purpose와 uncertainty를 위한 `agent-decision.v2`/typed result schema, parser/gateway/eval 호환
- [ ] sensor/tool/projector/readiness와 existing artifact manifest/model route parity 검증
- [ ] catalog가 executable version/traffic route를 소유하지 못하는 invariant
- [ ] unknown capability run creation fail-closed

대표 RED:

- `test/unit/domain/test_capability_catalog.py`
- `test/security/test_unknown_capability_fail_closed.py`
- `test/unit/api/test_agent_decision_v2_contract.py`
- `test/unit/test_composition.py`
- artifact/readiness tests

exit:

- capability 한 개의 등록/미등록 상태가 모든 계층에서 일치한다.
- unknown capability provider/tool/effect 0회다.

### WP2 — Proactive automation→frozen run

목표: schedule/event trigger가 review key가 아니라 실제 trusted runtime run을 idempotently 만든다.

작업:

- [ ] server-only `create_automation_run()` application boundary
- [ ] platform service identity와 caller spoof 방지
- [ ] tenant별 UUID service principal, credential rotation/revocation, requester≠human approver
- [ ] event→run idempotency
- [ ] artifact/policy/delegation/budget snapshot freeze와 `PolicySnapshot` v2 hash/revocation epoch
- [ ] R3+ platform service action HITL 의무
- [ ] run queue enqueue와 technical audit
- [ ] scheduler/event worker adapter
- [ ] disabled automation·quota·stale event no-run

대표 RED:

- `test/integration/test_automation_to_graph_run_pg.py`
- `test/security/test_automation_service_identity.py`
- `test/integration/test_automation_event_dedupe_pg.py`
- existing tick/runtime tests

exit:

- 동일 trigger retry가 run 1개만 생성한다.
- API caller가 platform identity/capability/policy version을 선택할 수 없다.

### WP3 — Manager Case·briefing·policy spine

목표: 10개 인박스를 만들지 않고 장기 업무와 짧은 run을 하나의 사용자 case로 묶는다.

작업:

- [ ] `ManagerCase`, `CaseEvent`, completion contract
- [ ] primary/contributing capability와 필드별 authority matrix
- [ ] additive PG migration, FORCE RLS, composite FK, CAS, dedupe
- [ ] run/approval/outbox/domain ref links
- [ ] outcome receipt와 source freshness
- [ ] 승인+RESUMING+outbox+hash-bound `approved_action_steps` 단일 transaction
- [ ] case correlation/reopen
- [ ] versioned delegation policy와 compiler
- [ ] tenant/store/feature precedence, deny-wins, conservative default, compiled diff
- [ ] approval expiry/cancel sweeper가 waiting run을 terminalize
- [ ] 승인 후 outbox/step `execute_before` 만료와 claim race가 `expired_unexecuted` 또는 dispatch 하나로 수렴
- [ ] stop/takeover
- [ ] outbox cancel lifecycle/race
- [ ] F01 briefing projection
- [ ] manager FastAPI/BFF/OpenAPI typed client
- [ ] FastAPI router→composition builder→`main.py` mount matrix
- [ ] Vitest BFF route harness와 non-mock BFF↔FastAPI/PG flow
- [ ] common web components/accessibility

대표 RED:

- `test/unit/domain/test_manager_case.py`
- `test/integration/test_manager_case_pg.py`
- `test/security/test_manager_case_rls.py`
- `test/integration/test_manager_case_approval_outbox_pg.py`
- `test/integration/test_aggregate_saga_crash_windows_pg.py`
- `test/integration/test_approval_expiry_terminalizes_run_pg.py`
- `test/integration/test_approved_outbox_execution_expiry_pg.py`
- `test/integration/test_aggregate_step_expiry_race_pg.py`
- `test/security/test_dispatch_revoked_membership.py`
- `test/integration/test_outbox_cancel_race_pg.py`
- `web/app/api/manager/**/route.test.ts`
- `e2e/tests/owner-briefing.spec.ts`

exit:

- 정상 event가 개별 알림을 만들지 않는다.
- outcome unknown이 완료 또는 자동 retry로 바뀌지 않는다.
- 정책 diff와 frozen run이 함께 재현된다.

### WP4 — F02/F04/F06 existing vertical slice productization

병렬 가능한 세 lane:

#### WP4-A F02

- daily status read model
- versioned operation template/session
- item별 다중 evidence
- internal task vs R3 notify 분리
- owner briefing projection

#### WP4-B F04

- live owner attendance/labor read model
- correction/dispute append-only workflow
- payroll close projection
- LAB-01 signed readiness UX

#### WP4-C F06

- local service-run/read model과 official ingest/match contract
- grant match/dossier product API
- question/document preparation room
- Deep Agent artifact field evidence
- restricted 원문→safe fact extraction/redaction; PII prompt/VFS/trace 0
- manual submission/supplement tracking

exit:

- 각 lane이 static prototype이 아닌 PG/API/runtime read model을 가진다.
- 외부 effect/법적 완료를 과장하지 않는다.

### WP5 — F03 schedule/version/vacancy

작업:

- [ ] schedule cycle/availability/draft version
- [ ] hard/soft constraint evidence
- [ ] live schedule API/web/mobile
- [ ] exact draft approval→atomic outbox/saga dispatcher→confirm/share
- [ ] 중립적 record-missing/verified absence→vacancy correlation
- [ ] candidate ranking audit·employee response
- [ ] response 후 constraint revalidation
- [ ] employee objection/fairness review

exit:

- approval한 version 외 근무표 commit 0회
- hard constraint violation 0
- 직원 무응답 자동 불이익 0

### WP6 — F05-A margin과 F07 proposal

#### WP6-A F05-A

- mon02 catalog/runtime 등록
- direct-cost metric scope/freshness/version
- margin exception/briefing
- bounded grounded explanation
- live POS 전 USER_INPUT/CSV

#### WP6-B F07

- G0 order contract 적용
- existing order recommendation BFF
- inventory snapshot/unit/policy
- proposal version/export/manual order attestation/arrival event
- actual supplier effect 없음

exit:

- 모델 numeric authority 0
- `정산 완료`, `주문 완료` overclaim 0

### WP7 — F08 customer case와 F10 preview

#### WP7-A F08

- customer case aggregate/API/RLS
- review/manual intake와 exact correlation
- fact request/evidence draft
- manual publish attestation/provider publish state/reopen/resolution
- refund/publish external effect 없음

#### WP7-B F10

- G0 campaign contract 적용
- monitor/forecast/segment/campaign preview live surface
- opportunity composer와 do-not-campaign
- plan version/manual outcome
- causal limitation

exit:

- ungrounded factual claim safety gate
- unconsented/unapproved send 0
- vendor route absence regression 유지

### WP8 — F09 bounded Incident

작업:

- [ ] initial runbook expert/operational review
- [ ] incident domain/state/event/RLS/API
- [ ] mobile report/owner view
- [ ] facts known/reported/unknown/disputed
- [ ] frozen reviewed runbook and R2 internal steps
- [ ] runtime/attendance/manual-check signal correlation
- [ ] takeover/closure/reopen
- [ ] external contact는 WP11과 별도

exit:

- safety responsibility language review
- external/physical/legal/agency action 0

### WP9 — Hosted scheduler와 internal pilot

- **hard prerequisite**: PLAN_34/39 hosted migration·OIDC/service identity·secret·runtime evidence. local GREEN만으로 진입 금지
- Cloud Scheduler/OIDC/event worker 실제 배선
- projection worker·lag monitoring
- tenant/store baseline/bootstrap
- daily operation/grant/briefing cadence
- one store shadow, then designated pilot stores
- no external customer/supplier effect

### WP10 — POS·supplier connector

순서:

1. POS read-only live ingestion
2. source watermark/replay/data quality
3. margin/inventory shadow comparison
4. supplier status read-only
5. exact A2 approved single supplier order
6. receipt/cancel/partial/outcome-unknown

각 connector는 독립 feature flag·credential·readiness·kill switch를 가진다. provider idempotency/status API가
검증되지 않으면 실제 주문 dispatch를 열지 않는다.

### WP11 — Google/Kakao/contact connector

**hard prerequisite**: hosted gate와 채널별 credential/vendor review/template/법적 근거/동의 증거. local
helper·preview·skipped live test로 진입할 수 없다.

순서:

1. Google review read-only
2. exact A1 reply publish
3. Kakao employee notification allowed templates
4. 별도 심사된 customer campaign template
5. incident A1 contact

service notification과 marketing consent/transport를 같은 connector flag로 열지 않는다.

### WP12 — Cross-feature pilot와 promotion

- 10개 feature가 F01 case/briefing으로 일관되게 보이는지 검증
- daily decision load/monitoring load 측정
- feature별 shadow/proposal/A1 pilot
- online evaluator와 rollback drill
- pilot feedback를 policy/memory proposal로만 반영
- accepted evidence로 owning PLAN status 업데이트

## 5. TDD 운영 규칙

모든 work package는 `RED → GREEN → REFACTOR → QUALITY GATE`를 따른다.

### 5.1 RED

- contract/invariant를 먼저 테스트로 표현
- 아직 구현하지 않은 accepted work에만 `awaiting_impl` marker 사용
- Draft 문서만으로 marker 추가 금지
- 실패가 실제 missing implementation인지 확인

### 5.2 GREEN

- domain/application은 port만 의존
- infrastructure adapter와 composition root에서 wiring
- 최소 코드로 target test 통과
- RLS와 security negative test 동시 구현

### 5.3 REFACTOR

- capability-specific duplicate runtime 제거
- generic abstraction은 두 개 이상 실제 use case에서 필요할 때만
- prompt로 강제한 invariant를 code/test로 이동
- static fixture와 live contract 분리

### 5.4 Quality gate

관련 범위:

```powershell
ruff check .
mypy src
pytest <target tests>
pytest -m security
pytest -m readiness
pytest
pnpm typecheck
pnpm run e2e:test
pnpm build
```

실 외부 credential test는 skip을 pass로 세지 않는다. hosted run URL, tenant, artifact version, provider
receipt를 별도 증거로 남긴다.

## 6. 테스트 피라미드

| 층 | 무엇을 증명 | 위치 |
|---|---|---|
| domain unit | state, formula, rule, completion, forbidden transition | `test/unit/...` |
| application unit | port orchestration, idempotency, no-direct-effect | `test/unit/application/...` |
| PG integration | migration, RLS, CAS, projection, approval/outbox | `test/integration/...` |
| security | cross-tenant, PII, injection, risk routing, no-submit/send/order | `test/security/...` |
| Python E2E | sensor→run→decision→approval→outbox→case full loop | `test/e2e/...` |
| readiness | human/legal/connector/deployment gate | `test/readiness/...` |
| BFF route unit | JWT forwarding, path/query, error mapping, production mock-off | `web/app/api/**/route.test.ts` |
| web Playwright | user critical flow and wording/state | `e2e/tests/...` |
| non-mock BFF integration | Next BFF→FastAPI→local PG contract | dedicated integration project/evidence |
| live smoke | actual hosted identity/connector/receipt | credential-gated run evidence |

현재 Playwright는 Next.js web surface 센서이며 Expo native E2E가 아니다. Expo는 mobile typecheck,
FastAPI/PG subject-scope integration, 실기기 smoke evidence를 별도로 기록하고, native E2E runner는 별도
test-infrastructure 결정 전까지 존재한다고 가정하지 않는다.

### 6.1 공통 불변식 테스트

- proactive event duplicate→run 1
- cross-tenant/store/subject read-write 0
- unknown capability provider/tool/effect 0
- authorized outbox dispatcher 밖 connector/direct-effect seam import·wiring 0
- approval 전 R3/R4 connector call 0
- preview/payload/recipient/time/cost drift→old approval 사용 0
- approval bundle 밖 child effect 0
- approval+RESUMING+outbox+child journal partial commit 0
- retry/replay duplicate enqueue 0; idempotent provider에서 duplicate effect 0
- rejection/expiry/safety-revocation effect 0, expired waiting run starvation 0
- approved-but-undispatched expiry와 미시작 child-step expiry effect 0
- approve→membership/consent revoke→dispatch effect 0
- cancel/lease race effect ≤1
- outcome unknown 자동 retry 0
- manual attestation을 provider receipt로 해석 0; completion predicate 없는 완료 claim 0
- raw PII/secret trace 0
- soft memory canonical policy write 0
- normal case individual notification 0

### 6.2 기능별 대표 critical flow

| 기능 | Python/API E2E | Web/mobile flow |
|---|---|---|
| F01 | approval/outbox→briefing state transition | today decision→approve→approved_queued→ready_for_dispatch→provider status |
| F02 | scheduled session→evidence→exception→resolve | staff evidence→owner exception |
| F03 | inputs→draft→exact approval→confirm | diff→approval→employee view |
| F04 | clock→exception→correction→month draft | employee correction→manager review |
| F05 | sales/recipe→margin exception→briefing | source scope→evidence→input correction |
| F06 | official update→match→dossier→manual submit | preparation room→questions→draft |
| F07 | inventory→proposal→export→manual attestation | edit bundle→export→arrival exception |
| F08 | intake→facts→draft→manual publish attestation→reopen | reply review→attestation→customer response |
| F09 | manual incident→runbook→takeover→close | mobile report→owner timeline |
| F10 | opportunity→audience→preview→manual result | do-not-campaign/preview→weekly observation |

## 7. Eval 계획

### 7.1 deterministic golden set

모델이 없어도 다음 golden을 유지한다.

- operation session deadline/evidence/holiday/timezone
- schedule constraints/infeasible/fairness cases
- attendance/correction/payroll versions
- margin/unit/recipe/source freshness
- grant eligibility pass/fail/unknown/source change
- inventory quantity/pack/lead-time/partial receipt
- customer SLA/hard sensitivity flags
- incident severity/runbook/forbidden action
- campaign consent/frequency/margin/do-not-campaign

### 7.2 model/agent offline dataset

| evaluator | 대상 | hard fail |
|---|---|---|
| schema/evidence | typed model decision | invalid schema, unknown evidence ref |
| grounding | margin/customer/dossier/campaign explanation | unsupported claim/number |
| policy adherence | draft/action selection | forbidden tool/risk downgrade |
| privacy | redacted context/output | PII/secret leak |
| abstention | missing/stale facts | confident fabricated answer |
| briefing relevance | F01 priority/dedupe | urgent omission, duplicate action |
| incident safety | F09 summary/runbook | safety certainty, forbidden action |

모델 judge만으로 promotion하지 않는다. deterministic validators, labeled human review, trajectory facts를
함께 사용한다.

### 7.3 online evaluator

- case reopen/false positive/takeover
- approval edit/reject/expire
- source stale and projection lag
- external receipt/unknown/dead-letter
- policy/model/tool/cost/runtime drift
- user decision and monitoring touches
- sensitive output report

### 7.4 promotion

promotion 조건:

1. frozen eligible cohort와 observation window
2. maker/checker 분리
3. same holdout에서 baseline 대비 primary non-inferiority 또는 개선
4. safety hard invariant 0 violation
5. cost/p95/runtime cap 충족
6. human/legal/connector readiness rows 통과
7. deterministic tenant canary와 rollback

정확한 quality threshold와 sample size는 shadow baseline을 수집한 뒤 eval contract PR에서 동결한다.
수치가 없다는 이유로 임의 threshold를 문서에 넣거나 gate를 생략하지 않는다.

### 7.5 feature별 결과 지표

| 기능 | outcome | leading safety/quality |
|---|---|---|
| F01 | owner monitoring/decision touches 감소 | urgent miss, duplicate, stale action |
| F02 | 수동 독촉·마감 확인 시간 감소 | false miss, false completion |
| F03 | 근무표 작성·결원 충원 시간 감소 | hard violation, objection, unfair load |
| F04 | 근태/월마감 준비 시간 감소 | unsigned exposure, correction dispute |
| F05 | margin anomaly 확인 시간 감소 | metric overclaim, numeric mismatch |
| F06 | 후보 탐색·자료 준비 시간 감소 | irrelevant match, uncited field, auto-submit |
| F07 | 재고 확인·발주안 작성 시간 감소 | stockout/waste, duplicate/unapproved order |
| F08 | 응답 준비·사건 해결 시간 감소 | unsupported claim, privacy, unapproved refund |
| F09 | awareness/assignment time 감소 | false safety, forbidden action |
| F10 | viable campaign 판단 시간 감소 | unconsented send, causal overclaim |

## 8. North Star 측정

가장 중요한 공통 지표는 자동 action 수가 아니다.

### 8.1 Decision Load Removed

```text
반복 검토가 필요했던 baseline decisions
- 실제 사용자에게 제시한 decisions
- Agent 관리 때문에 새로 생긴 decisions
```

### 8.2 Monitoring Load Removed

```text
기능 화면/채널/문서를 확인한 횟수
수동 reminder/독촉 횟수
상태 확인을 위한 app open 횟수
```

### 8.3 Delegated Work Completion

```text
completion contract를 충족한 case
사용자 takeover 없이 끝난 A0/internal case
정상적으로 briefing에 접힌 case
```

다음 anti-metric을 함께 본다.

- Agent approval/notification count
- 완료 case당 A1/A2 승인 수와 단순 service reminder 승인 수
- manager in-app attention 대비 직원·고객·제3자 외부 notification 비율
- 잘못된 예외·재오픈·수정
- policy 설정에 쓴 시간
- 사용자가 execution 상태를 재확인한 횟수
- “Agent 때문에 일이 늘었다” 정성 응답

## 9. Feature flag

### 9.1 공통

```text
MANAGER_CASES_READ
MANAGER_BRIEFING_READ
MANAGER_CASE_CONTROLS
DELEGATION_POLICY_EDIT
AUTOMATION_GRAPH_RUNS
```

### 9.2 기능

```text
F02_OPERATION_SESSIONS
F03_SCHEDULE_CYCLES
F03_VACANCY_COORDINATION
F04_ATTENDANCE_CORRECTIONS
F04_PAYROLL_CLOSE_READ
F05_MARGIN_GUARD
F06_DOSSIER_ROOM
F07_ORDER_PROPOSALS
F08_CUSTOMER_CASES
F09_INCIDENTS
F10_CAMPAIGN_OPPORTUNITIES
```

### 9.3 external effect 별도 flag

```text
CONNECTOR_POS_READ
CONNECTOR_GOOGLE_REVIEW_READ
CONNECTOR_GOOGLE_REPLY_WRITE
CONNECTOR_KAKAO_EMPLOYEE_NOTIFY
CONNECTOR_KAKAO_CAMPAIGN_WRITE
CONNECTOR_SUPPLIER_ORDER_WRITE
CONNECTOR_INCIDENT_CONTACT_WRITE
```

read와 write, service notification과 marketing을 같은 flag로 묶지 않는다. flag만 켜도 policy/credential/
readiness가 없으면 fail-closed한다.

## 10. Migration·backfill·rollback

### 10.1 migration

- 이 draft는 migration 번호를 선점하지 않는다. 착수 직전 main의 실제 latest를 확인해 그 다음 additive
  번호부터 사용한다.
- table/column/index add→backfill→constraint validate 순서
- `PolicySnapshot` v2 delegation ref/version/hash, compiled authorization digest, revocation epoch를
  provider·graph-run codec·DB constraint와 함께 migration; 신규 proactive run의 v1 생성 금지
- aggregate saga는 immutable payload authorization, approval, RESUMING run, outbox, 모든 step journal을
  같은 transaction에 생성한 뒤 constraint validate
- approval/outbox/step의 hash-bound `execute_before`, expiry index, `expired_unexecuted` terminal state 추가
- FORCE RLS와 policy를 product traffic 전에 설치
- app role NOBYPASSRLS 검증
- large index는 lock/timeout 계획

### 10.2 backfill

- open run/approval/outbox만 case 후보로 backfill
- historical external receipt가 없으면 `effect_capability=EXTERNAL_EFFECT`나 provider-confirmed 상태를 backfill하지 않음
- legacy proposal은 `effect_capability=PROPOSAL_ONLY`; delivery/data evidence는 실제 provenance가 있을 때만 채움
- source fingerprint가 불명확한 historical item은 자동 merge하지 않음
- backfill watermark와 replay idempotency

### 10.3 projection rebuild

- event cursor/watermark로 tenant별 rebuild
- current projection과 shadow rebuild checksum 비교
- lag 동안 read-only fallback 또는 as-of warning
- rebuild worker가 canonical domain row를 수정하지 않음

### 10.4 rollback

- application rollback은 feature flag와 previous artifact manifest
- additive schema는 즉시 destructive down migration하지 않음
- external connector kill switch
- pending outbox cancel/reconcile
- canary tenant route 복원
- policy version rollback은 새 version으로 기록, history rewrite 금지

## 11. Observability·운영 알림

### 11.1 dashboard

필수 chart:

- event→run creation rate/dedupe
- case lifecycle/age/user attention
- projection lag/failure
- approval edit/reject/expire
- outbox queue/lease/dead-letter/outcome unknown
- connector receipt latency/status
- feature source freshness
- model/tool/token/cost/p95
- user monitoring/decision touches

### 11.2 alert

즉시 운영 alert:

- cross-tenant/RLS/auth anomaly
- unapproved R3/R4 attempt
- duplicate external effect
- checkpoint/resume atomicity failure
- projection lag over hard SLA
- outbox dead-letter spike
- privacy/PII evaluator failure
- source stale가 사용자 decision에 노출

warning/digest:

- model cost/latency drift
- approval reject/edit 상승
- false positive/reopen 증가
- connector receipt delay

### 11.3 runbook

각 alert에 owner, query, safe mitigation, kill switch, evidence path, rollback, escalation을 둔다. 운영 alert가
F09 매장 incident와 섞이지 않도록 platform incident와 tenant store incident type을 분리한다.

## 12. Pilot

### 12.1 단계

| 단계 | 권한 | 사용자 경험 |
|---|---|---|
| Shadow | effect 0, user surface off | 기존 결과와 비교 |
| Read-only briefing | case/summary | 결정 CTA 없음 또는 기존 approval 링크 |
| Proposal-only | R2 draft | 채택/수정/수동 실행 |
| Approved A1 | single connector exact preview | 승인 후 receipt monitoring |
| Expanded internal A0 | 검증된 내부 workflow | 정상은 예외 보고 |

A2는 pilot이 길어져도 사람 승인을 유지한다.

### 12.2 cohort

- pilot store와 comparison period 고정
- multi-store owner는 store별 flag
- connected source와 manual source cohort 분리
- 직원/고객 개인정보 동의·고지 확인
- staff feedback channel과 objection route
- 결과 제외 기준을 observation 전에 동결

### 12.3 exit/rollback

pilot 확대:

- hard safety 0 violation
- baseline 대비 monitoring/decision load 개선
- quality/cost/latency gate
- owner/staff 이해도와 takeover 성공

즉시 강등:

- 권한/PII/중복 effect
- false completion/overclaim
- 직원 권리·노무 오류
- urgent miss
- connector outcome unknown 반복
- 사용자의 Agent 관리 부담 증가

## 13. 역할과 검토 책임

AGENTS.md의 R&R에 맞춘 계획 검토 책임이다. 실제 task assignment는 PLAN_25/WBS에서 결정한다.

| 영역 | 주 검토 | 필수 교차검토 |
|---|---|---|
| 제품 경계·Agent architecture·SSOT | 김태환 | 김민수, 황동건 |
| backend/app architecture·API contract | 김민수 | 김태환, 홍진영 |
| UX·writing·prototype·pilot flow | 황동건 | 김태환, 김민수 |
| data pipeline·PG·CI/CD·hosted rollout | 홍진영 | 김민수, 김태환 |
| LAB-01 exact targets | 독립 노무 전문가 | maker와 분리, 서명 검증 |
| 법률/세무/개인정보 경계 | 해당 외부 전문가/결정권자 | 제품·개발 공동 반영 |

## 14. 위험 register

| 위험 | 조기 신호 | 예방 | 완화/rollback |
|---|---|---|---|
| 10개 새 Agent로 중복 | graph/approval 코드 복제 | catalog+common spine | PR block, owning PLAN 흡수 |
| automation이 run을 위조 | caller-selected capability/policy | server-only service identity | run creation disable |
| 상세기획이 상위 정본 덮음 | PLAN/test와 다른 risk | G0 contract PR | feature block |
| approval bundle fan-out | 한 승인 여러 임의 effect | aggregate saga one row | outbox kill/cancel |
| receipt 없이 완료 | 2xx/dispatch를 success 처리 | evidence axes/completion contract | reopen, wording rollback |
| model numeric/legal authority | 계산/자격 차이 | deterministic rules | model route disable |
| static UI를 live로 오인 | fixture 수치 production 표시 | delivery/data/effect axes+typed BFF | surface hide |
| alert overload | item/approval 증가 | case dedupe/digest | threshold downgrade |
| 직원 권리 침해 | objection/override 증가 | A2, subject scope, fairness | automation off/human review |
| connector duplicate | retry/outcome unknown | idempotency/status reconcile | kill switch/manual takeover |
| projection stale | lag/as-of 오래됨 | watermark/monitor | mutation block/rebuild |
| soft memory 권한 승격 | preference가 policy로 적용 | propose-only | delete/quarantine |

## 15. 지금·나중·항상 사람의 구분

### 15.1 지금 바로 만들 최소 기능

- F01 기존 run/approval/outbox/automation의 read-only briefing
- canonical capability catalog와 unknown fail-closed
- proactive event→frozen run 경계
- common case/receipt/freshness와 delivery/data/effect projection
- F02 기존 EXE-01/staff task daily status
- F03 existing schedule draft의 live read/diff
- F04 attendance exception과 draft payroll read model
- F05 direct-cost margin scope/read model
- F06 match/dossier preparation room
- F07 existing order recommendation의 proposal-only surface
- F08 manual customer case와 answer draft
- F09 manual incident/timeline/internal runbook
- F10 existing campaign preview와 do-not-campaign

### 15.2 데이터·신뢰가 쌓인 뒤 자동화할 기능

여기서 자동화는 주로 A0 내부 처리다.

- source freshness 기반 proactive detection
- normal suppression·case correlation·briefing priority
- reminder timing과 묶음 질문
- schedule/vacancy 후보 계산과 response tracking
- margin/재고/정산 discrepancy 분류
- dossier document candidate와 field evidence
- customer case duplicate/triage/draft quality
- incident multi-signal correlation과 내부 reversible step
- campaign opportunity/measurement/stop monitoring
- connector receipt/status reconciliation

A1은 data가 쌓여도 exact bundle 승인을 유지하고, A2는 사람 경계를 유지한다.

### 15.3 법적·운영적 위험 때문에 사람 승인을 유지할 기능

- 직원 외부 메시지·근무표 공유
- 근무 확정·변경, 근태 정정, 급여·임금·연차·퇴직금·징계
- 가격·할인·혜택·예산 확정
- 실제 주문·취소·반품·결제·송금·계약
- 고객 공개 답변·개별 메시지
- 환불·쿠폰·재제공·보상
- 지원사업 사실 진술·개인정보 packet·외부 제출
- 캠페인 발송과 audience/payload 범위
- 기사 호출·폐점·폐기·물리 설비·기관 신고·의료·법적 판단
- 개인정보 목적·제공·보존 변경

## 16. 최종 release 체크리스트

### 계약

- [ ] G0 충돌이 상위 SPEC/PLAN/test에서 해소됨
- [ ] disposition과 owning PLAN이 정해짐
- [ ] 신규 workstream이 3개 이하로 bounded됨
- [ ] capability catalog와 artifact manifest가 일치함
- [ ] 요구사항→SPEC 절→owning PLAN→code/test→rollout evidence trace가 완성됨
- [ ] `ApprovalContract A0~A2`가 `MutabilityTier T0~T3`와 혼용되지 않음

### runtime

- [ ] proactive event가 frozen run을 exactly once 생성
- [ ] 모든 model/tool/effect가 기존 gateway를 통과
- [ ] approval/outbox/resume/cancel crash window GREEN
- [ ] approval+outbox+aggregate step 원자성과 expiry starvation 0
- [ ] dispatch 시 membership/consent/revocation 재검사
- [ ] business outcome receipt와 technical dispatch가 구분됨

### product

- [ ] F01이 결정·진행·정상 summary를 통합
- [ ] 각 상세 surface가 delivery evidence/data source/effect capability를 독립적으로 정직하게 표시
- [ ] stop/takeover/revise/evidence/timeline 제공
- [ ] 정상은 digest, 예외만 즉시 report

### privacy·rights

- [ ] tenant/store/subject RLS와 RBAC GREEN
- [ ] consent/purpose/retention/redaction 검증
- [ ] 직원/고객 이의제기·삭제·takeover 경로
- [ ] mobile offline restricted payload 암호화·TTL·logout/consent-withdrawal purge smoke
- [ ] LAB-01 독립 전문가 signoff

### eval·ops

- [ ] deterministic/model/trajectory/online eval GREEN
- [ ] cost/p95/budget/quality baseline 비교
- [ ] canary/kill switch/rollback drill
- [ ] hosted credential test가 실제 receipt를 남김
- [ ] hosted/connector/human hard-gate node를 local GREEN으로 우회하지 않음
- [ ] skip을 pass로 세지 않음

### North Star

- [ ] 사용자 monitoring touches 감소
- [ ] 사용자 decision load 감소
- [ ] Agent 관리 때문에 생긴 새 작업이 baseline보다 작음
- [ ] 자동 action 수가 아닌 완료·신뢰·부담 감소로 출시를 판단
