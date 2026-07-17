# PLAN_40D — F05~F07 돈·행정·재고 기능 채택 원본

| 항목 | 내용 |
|---|---|
| `doc_status` | Applied source |
| `adoption_state` | Adopted 2026-07-14 — PLAN_05B/10/04/39/18/16 및 PLAN_41에 이관 |
| 대상 | F05 일일 정산·마진, F06 지원사업 dossier, F07 재고·발주 |
| 공통 계약 | `PLAN_40A_shared_runtime_architecture.md`, `PLAN_40B_product_surface_data_api.md` |
| 중요 경계 | 계산·초안은 A0/R0~R2, 결제·제출·실주문은 A2/R4 |

## 0. 구현 원칙

- 숫자는 모델이 계산하지 않는다. 결정론 계산과 source provenance가 정본이다.
- 데이터가 일부일 때 지표 이름을 과장하지 않는다.
- F05의 현재 MVP는 “상품 direct-cost margin guard”이지 완전한 일일 정산/영업이익이 아니다.
- F06은 자격 확정·자동 제출이 아니라 공식 공고 감시·근거·dossier 준비다.
- F07은 실주문 connector 전까지 발주 추천·발주서 준비·수동 결과 추적이다.
- 외부 effect가 없는 기능도 source freshness와 input completeness가 낮으면 자동 판단을 멈춘다.

---

# 1. F05 — 일일 정산·마진 가드

## 1.1 범위를 두 workstream으로 분리한다

사용자는 “오늘 실제로 얼마 남았는지”를 원하지만 현재 Store OS가 신뢰할 수 있는 범위는 제한적이다.
따라서 F05를 다음처럼 나눈다.

| Workstream | 의미 | 현재 상태 |
|---|---|---|
| F05-A Product Margin Guard | 판매가 - 직접 원재료비, recipe·sales 입력 범위의 상품 마진 | MON-02 domain/PG loop 존재; live product/runtime surface 부족 |
| F05-B Settlement Reconciliation | POS·카드·배달·계좌·환불·수수료의 일일 대사 | 신규 도메인 후보; connector 결정 전 Draft |

F05-A만으로 `일일 정산 완료`, `순이익`, `영업이익`, `입금 대사 완료`라고 표시하지 않는다.

### 1.1.1 `net_margin` 호환 계약 Gate

현재 SPEC·PLAN_05B·코드는 `net_margin`을 사용하지만 이 기능이 실제 계산하는 값은 확인된 recipe/direct
cost를 차감한 상품 기여 마진에 가깝다. 채택 전 contract PR에서 다음 중 하나를 고정한다.

1. canonical 필드를 `direct_cost_margin`/`contribution_margin_before_overhead`로 migration하고
   `net_margin`은 versioned deprecated alias로 읽기만 지원하거나,
2. DB/API 호환 때문에 `net_margin`을 유지하되 `metric_definition_version`, `included_costs[]`,
   `excluded_costs[]`를 필수로 하고 사용자 노출명을 `상품 마진(입력 원가 기준)`으로 제한한다.

어느 쪽이든 silent rename은 금지한다. historical row backfill, OpenAPI, web copy, formula golden test,
analytics metric migration을 같은 PR에서 바꾸고 완전한 순마진·영업이익으로 집계하지 않는다.

## 1.2 사용자 완료 계약

### F05-A MVP

- 메뉴별 판매량과 recipe 원가로 direct-cost margin을 계산한다.
- 입력 누락·원가 상승·마진 저하·비정상 판매량만 보여준다.
- 큰 변동의 가능한 원인을 evidence와 함께 설명한다.
- 가격·프로모션·발주 변경은 proposal로만 만든다.

### F05-B 향후

- 매출 채널별 expected settlement와 실제 입금을 매칭한다.
- 미입금·수수료 차이·중복·환불 timing을 exception case로 만든다.
- 결과가 불명확하면 자동 분개·송금·신고하지 않고 확인 package를 만든다.

## 1.3 기존 자산

| 기존 | 재사용 |
|---|---|
| `register_recipe.py` | 메뉴–원재료와 단위원가 |
| `ingest_sales.py` | sales input와 source metadata |
| `compute_margin.py` | deterministic margin |
| `alert_loss.py`, `emit_margin_signal.py` | loss/margin signal |
| `suggest_parking_reserve.py` | reserve 참고 계산 |
| MON-02 PG migration/API loop | persistence foundation |
| POS signed webhook/normalization | 향후 live sales input |
| dashboard store metrics | F01 projection input |

주의: 현재 active capability catalog/purpose/sensor map에는 MON-02가 완전히 들어가 있지 않다. 코드를
새 Agent로 복제하지 않고 PLAN_40A의 canonical capability catalog에 `mon02`를 정확한 purpose,
data class, sensor, handler, artifact manifest와 함께 등록해야 한다.

## 1.4 지표 명명 계약

| 계산 | UI 이름 | 포함 | 제외 |
|---|---|---|---|
| sales - direct ingredient cost | 상품 직접원가 마진 | 판매, recipe 원재료 | 인건비, 임대료, 카드/배달 수수료, 세금 |
| expected - observed channel amount | 정산 차이 후보 | 연결된 채널의 범위 | 미연동 현금/채널 |
| contribution after known campaign cost | 관찰 기여마진 | 명시된 비용·할인 | 인과적 증분효과 확정 |

API와 DB 필드도 `operating_profit` 같은 과장된 이름을 사용하지 않는다.

## 1.5 F05-A 데이터 모델

```text
RecipeVersion
  menu_item_id, ingredients[], yield, effective_from,
  source, version, created_by

IngredientCostVersion
  ingredient_id, unit, unit_cost, currency,
  effective_from, source_ref, confidence

SalesBatch
  store_id, business_date, source_mode,
  source_watermark, rows[], completeness, ingested_at

MarginSnapshot
  store_id, business_date, recipe_watermark, sales_watermark,
  menu_lines[], total_sales, total_direct_cost,
  direct_cost_margin, exclusions[], confidence, ruleset_version

MarginException
  type(cost_jump|negative_margin|missing_recipe|sales_anomaly|stale_input),
  subject_ref, observed_value, baseline, evidence_refs, state
```

recipe와 원가 version을 business date에 맞춰 계산한다. 최신값 하나로 과거 margin을 덮어쓰지 않는다.

## 1.6 F05-B 데이터 모델 후보

connector 확정 전 schema를 구현하지 않고 계약만 둔다.

```text
SettlementSourceAccount
  provider, account/store binding, timezone, fee policy ref

ExpectedSettlement
  source transaction refs, gross, fees, refunds,
  expected_net, expected_date, calculation_rule_ref

ObservedSettlement
  bank/provider receipt ref, amount, observed_at,
  external_reference, source_watermark

SettlementMatch
  expected_refs[], observed_refs[], match_type,
  amount_delta, date_delta, confidence, status

SettlementException
  missing|short|duplicate|fee_mismatch|refund_timing|unknown
```

match confidence가 낮으면 모델이 자동 연결하지 않는다. deterministic exact/reference/date/amount rules와
사람 검토를 사용한다.

## 1.7 감지와 판단

### F05-A

1. sales batch 마감 또는 user CSV upload
2. completeness·freshness·duplicate check
3. recipe/cost version hydration
4. deterministic margin 계산
5. baseline 비교와 exception 생성
6. normal line 접기
7. optional typed model/inner agent가 admitted evidence로 원인 설명 초안
8. F01에 중요한 exception만 projection

설명 Agent가 할 수 있는 것:

- `원재료 A 단가가 12% 올라 직접원가 마진이 하락했어요`
- missing recipe와 unusual discount fact를 관련 후보로 정리

할 수 없는 것:

- 누락 가격을 추정해 계산
- price change를 확정
- 세무·회계 판단
- 송금·결제·계좌 이동

### F05-B

1. source별 closing watermark 확인
2. expected settlement deterministic 생성
3. observed receipt 정규화
4. exact→bounded heuristic 순으로 match
5. low-confidence match는 review
6. discrepancy case와 evidence package
7. unresolved를 다음 영업일 재확인

## 1.8 API와 화면

계획 API:

| Method | Path | 상태 |
|---|---|---|
| GET | `/v1/finance/margins?store_id&date` | F05-A |
| POST | `/v1/finance/sales-imports` | 수기/CSV, signed upload |
| GET | `/v1/finance/margin-exceptions` | F05-A exception |
| POST | `/v1/finance/recipes/{menu_id}/versions` | canonical input; manager role |
| GET | `/v1/finance/daily-close?store_id&date` | F05-A 요약, B가 없으면 exclusions 명시 |
| GET | `/v1/finance/settlements/...` | F05-B connector 채택 후 |

`DailyCloseDTO` 필수:

```text
source_mode
as_of / freshness
included_sources[] / excluded_sources[]
metric_scope
margin_snapshot
settlement_status: unavailable | partial | reconciled | exceptions
exceptions[]
forbidden_claims[]
```

실제 응답은 PLAN_40B `FeatureEnvelopeDTO<DailyCloseDTO>`다. primary는 MON-02 canonical catalog ID이며
실제로 사용한 POS/settlement 등 등록 capability만 contributor로 기록한다. LIVE POS와 CSV·수기 recipe가
섞이면 `data_source_mode=MIXED`, `source_evidence[]`의 개별 watermark, primary와 모든 material required
contributing path 중 가장 낮은 `delivery_evidence_level`을 server가 반환한다. Web은 badge를 합성하거나
LIVE로 승격하지 않는다.

Web `/margin`:

- 상단에 `상품 직접원가 마진` scope badge
- 오늘 source freshness와 제외 데이터
- 큰 exception만 펼침
- 원인 evidence와 사용자가 고칠 입력
- proposal-only action: recipe 수정, 가격 검토, 폐기 확인

## 1.9 위험·승인

| action | risk/approval contract | 경계 |
|---|---|---|
| sales/recipe read, margin calc | R0~R1/A0 | audit·scope |
| snapshot/draft 저장 | R2/A0 | idempotent internal write |
| 가격·프로모션 변경 | R3~R4/A1~A2 | 별도 owning capability와 approval |
| 결제·송금·계좌 이동·세무 신고 | R4/A2 | F05에서 실행하지 않음 |

## 1.10 실패·복구

| 실패 | 동작 |
|---|---|
| POS stale | old snapshot 완료 처리 금지, USER_INPUT/CSV 제안 |
| recipe missing | 해당 menu line 제외와 missing task |
| unit mismatch | 계산 block, normalization correction |
| late refund | prior close new version, old snapshot superseded |
| duplicate sales batch | source/event id dedupe |
| settlement outcome unknown | 자동 입금/분개 판단 금지, review case |

## 1.11 구현 단계

### F05-P1 — MON-02 active catalog + read API

- canonical catalog에 mon02 등록, unknown fallback 제거
- existing deterministic loop를 margin API에 연결
- `/margin` static surface를 live PG read model로 교체
- source mode/freshness/exclusion label

### F05-P2 — exception case와 briefing

- margin exception aggregate
- baseline/version evidence
- F01 high-impact projection
- no-op/normal summary

### F05-P3 — bounded explanation

- typed single decision 우선
- 필요한 경우 R0/R1 inner agent
- exact evidence subset와 hallucination eval
- 계산 결과 변경 권한 0

### F05-P4 — live POS

- PLAN_10 connector, signature, watermark, replay
- user-input과 live source reconciliation
- hosted credential/evidence gate

### F05-P5 — Settlement discovery/contract

- provider inventory와 legal/accounting review
- golden settlement statements
- 별도 Accepted workstream 심사
- connector 없이는 구현/출시 claim 금지

## 1.12 테스트와 지표

기존 회귀:

- margin input/report/domain tests
- `test/e2e/test_mon02.py`
- POS webhook security/integration

신규:

- `test/unit/mon/test_margin_versioning.py`
- `test/integration/test_margin_api_pg.py`
- `test/integration/test_margin_case_projection_pg.py`
- `test/security/test_finance_data_scope.py`
- `test/evals/test_margin_explanation_grounding.py`

지표:

- owner manual calculation time
- missing/stale input resolution time
- exception precision
- explanation citation coverage
- direct-cost margin overclaim 0
- model numeric divergence 0

## 1.13 F05 DoD

- [ ] metric name과 포함/제외 범위가 명시된다.
- [ ] recipe/cost/sales watermark로 재현 가능하다.
- [ ] stale/missing input에서 계산 범위를 축소하거나 block한다.
- [ ] 모델은 설명만 하고 숫자를 바꾸지 못한다.
- [ ] 정산 connector 전에는 상품 margin guard로만 출시한다.
- [ ] 결제·송금·신고 effect가 없다.

---

# 2. F06 — 지원사업·행정 dossier 매니저

## 2.1 사용자 완료 계약

Agent는 공식 공고를 매일 확인해 매장과 관련 있는 후보만 남기고, 추천 근거·마감·누락 사실을 정리한다.
사용자가 준비를 시작하면 기존 자료를 찾고 부족한 질문을 한 번에 모아 신청 초안과 제출 체크리스트를
만든다. 최종 사실 진술과 외부 제출은 사용자가 직접 검토한다.

완료 상태를 분리한다.

```text
matched_candidate
facts_needed
dossier_researching
draft_ready
ready_for_user_submission
submitted_manually
supplement_requested
result_recorded
```

`draft_ready`를 `submitted`로 표현하지 않는다.

## 2.2 기존 자산

| 기존 | 재사용 |
|---|---|
| Bizinfo/data.go.kr driver | 공식 공고 ingest |
| grants catalog PG | normalized catalog |
| deterministic match | 업종·지역·매출·직원 수·deadline |
| stale/confidence gate | draft 차단 |
| `match_and_draft.py` | application draft seam |
| deadline notify candidate | D-7/D-3 |
| MON-03 Deep Agents lifecycle | async bounded dossier |
| OKF/citations/VFS | approved source/artifact |
| `/v1/deep-agent-jobs/{id}` | progress/cancel |

공백은 hosted cron, 직원 수 hydration, preparation room, 문서 질문, submission attestation/reference tracking이다.

## 2.3 도메인 모델 확장

```text
GrantOpportunityVersion
  source_id, source_version, fetched_at, deadline,
  eligibility_facts, required_documents, source_refs, stale_after

GrantMatch
  tenant/store/profile_watermark,
  matched_rules[], failed_rules[], unknown_rules[],
  likelihood_label, confidence, generated_at

DossierCase
  opportunity_version, goal, deadline,
  state, missing_facts[], document_candidates[],
  questions[], deep_agent_job_ref?, draft_versions[], submission_ref?

DossierArtifact
  artifact_type, schema_version, content_ref,
  field_evidence_map, citations[], unresolved_conflicts[],
  generated_by, policy_snapshot_ref

SubmissionAttestation
  submitted_by, submitted_at, portal,
  receipt_or_reference, attachment_refs, manual=true
```

## 2.4 proactive 감지

1. 로컬 service-run에서는 인증된 internal/manual trigger가, hosted gate 이후에는 scheduler가 official
   ingest event 생성
2. global catalog update와 tenant match event 분리
3. platform service identity로 frozen MON-03 run 생성
4. tenant profile facts hydrate
5. deterministic match: pass/fail/unknown
6. expired/stale/confidence-low 제외
7. 새로운 relevant candidate만 case 생성
8. D-7/D-3 attention은 기존 case를 갱신하고 중복 알림 금지

tenant별 match run에서 raw global catalog 전체를 model context에 넣지 않는다. deterministic filter 후 safe
facts와 official citations만 전달한다.

## 2.5 dossier loop

```text
사용자 준비 시작
→ opportunity version freeze
→ 필수 사실/문서 checklist 계산
→ tenant profile·approved document index에서 후보 조회
→ purpose/consent/retention gate
→ restricted 원문을 별도 deterministic extraction/redaction boundary에서 safe fact refs로 변환
→ 부족한 사실을 질문 bundle로 요청
→ 응답 반영
→ MON-03 async Deep Agent job
→ official/approved source 조사와 citation
→ typed dossier artifact 생성
→ deterministic schema/field-evidence 검증
→ 사용자 검토용 draft/version diff
→ ready_for_user_submission
→ 사용자가 직접 제출 후 receipt 기록
→ 보완/결과 event monitoring
```

## 2.6 Deep Agents 설계

parent manifest가 고정할 것:

- opportunity version과 deadline
- goal과 artifact schema
- allowed official domains/source refs
- tenant document purpose/scope
- max children/depth/turns/tools/time/token/cost
- read-only tool list
- citation requirement
- cancellation deadline

child 역할 예:

- official notice requirements extractor
- tenant evidence organizer
- draft field mapper

각 child는 격리 VFS를 사용하며 final artifact만 parent proposal로 올린다. write/notify/submit tool은 없다.
conflicting source가 있으면 임의 선택하지 않고 conflict를 artifact에 남긴다.

현재 MON-03 Deep Agent admission은 confidential/restricted 원문과 PII fact를 허용하지 않는다. 따라서
직원명부·계좌·주민번호·세무 원문을 Deep Agent prompt/VFS/tool result에 넣지 않는다. 별도
purpose-limited `DossierSafeFactExtractor`가 허용 필드만 deterministic schema로 추출·redact하고
`safe_fact_ref`, source hash, consent/purpose/retention을 남긴 뒤 public/internal 등급 ref만 job에 전달한다.
추출이 불확실하거나 원문이 필요한 필드는 사람 검토 목록으로 남기며 모델이 보충하지 않는다.

## 2.7 문서·질문 관리

- 문서 후보를 자동 첨부하지 않고 사용 목적과 freshness를 보여준다.
- 주민번호·계좌·직원 개인정보 등 restricted 문서는 field-level redaction/consent가 필요하다.
- 같은 문서를 다른 지원사업에 재사용할 때 목적과 보존 정책을 다시 검사한다.
- 질문은 field별로 근거가 필요한 이유를 표시한다.
- 모델이 tenant 사실을 추정해 채우지 않는다.

## 2.8 API와 화면

계획 API:

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/grants/matches?store_id&status` | match list |
| GET | `/v1/grants/opportunities/{id}` | official facts/version/citations |
| POST | `/v1/grants/{id}/dossiers` | preparation run 시작 |
| GET | `/v1/grants/dossiers/{id}` | state/checklist/questions/artifacts |
| POST | `/v1/grants/dossiers/{id}/answers` | 묶음 사실 응답 |
| POST | `/v1/grants/dossiers/{id}/documents/{ref}/select` | 문서 후보 명시 선택 |
| POST | `/v1/grants/dossiers/{id}/cancel` | deep job/case cancel |
| POST | `/v1/grants/dossiers/{id}/manual-submission` | 사용자 제출 attestation/접수번호 기록; provider receipt와 구분 |
| POST | `/v1/grants/dossiers/{id}/supplements` | 보완 요청 수동 기록 |

제출 endpoint는 만들지 않는다.

Web `/grants`:

- 추천 후보, 왜 맞는지/모르는지
- deadline과 source freshness
- 준비실 checklist
- 질문 bundle
- dossier phase와 cancel
- field↔evidence mapping
- `effect_capability=PROPOSAL_ONLY`와 `외부 제출 안 됨` execution 문구

match, dossier, artifact 응답은 모두 PLAN_40B `FeatureEnvelopeDTO`를 사용하고 primary는 MON-03 canonical
catalog ID다. safe-fact extractor나 Deep Agent child는 독립 capability로 등록되지 않은 한 contributor로
표시하지 않는다. local service-run은 `delivery_evidence_level=LOCAL_INTEGRATED`, hosted smoke 전 scheduler
경로를 `HOSTED_VERIFIED`로 승격하지 않으며 3축은 FastAPI가 case/item별로 반환한다.

## 2.9 위험·승인

| action | risk/approval contract | 경계 |
|---|---|---|
| official catalog read/match | R0/A0 | platform source audit |
| tenant doc lookup | R1/A0 | purpose/consent/ACL |
| draft/artifact 저장 | R2/A0 | proposal-only |
| deadline external message | R3/A1 | immutable recipient/message/time |
| 개인정보 포함 packet 공유 | R4/A2 | explicit scope/recipient/human review |
| portal submit/contract | R4/A2 | 현재 금지, 사용자 직접 수행 |

## 2.10 실패·복구

| 실패 | 동작 |
|---|---|
| source stale/outage | old notice에 stale badge, 새 draft 차단 |
| notice changed | version diff, dossier stale, affected field 재검토 |
| deep job timeout | partial artifact와 missing list, 재개/취소 선택 |
| citation missing | artifact validation fail, 사용자 노출 금지 |
| document ACL/consent fail | candidate 제외, 새 자료 요청 |
| deadline passed | 제출 CTA 제거, archive/후속 의무만 |
| user submitted but no receipt | manual attestation 상태, confirmed로 표시하지 않음 |
| supplement received | case reopen, original artifact/version 보존 |

## 2.11 구현 단계

### F06-P1a — local service-run/read model

- automation→platform service frozen run
- local deterministic trigger, watermark, source freshness
- employee count/profile hydration
- match list read API

### F06-P2 — preparation room

- checklist, missing facts, document candidate refs
- question bundle and answers
- purpose/consent/retention

### F06-P3 — Deep Agent artifact extension

- field evidence map, conflict, partial result
- progress/cancel UI
- schema/citation eval
- restricted 원문/PII가 prompt·VFS·trace에 0건임을 검증

### F06-P4 — draft version/review

- diff, human edits, source change invalidation
- approval document box link
- no-submit contract test

### F06-P5 — manual submission/outcome

- submission attestation/reference; 후속 기관 결과가 연동되면 provider receipt 별도
- supplement/result state
- deadline/obligation follow-up

### F06-P6 — hosted scheduler rollout

- P1a~P5 local preparation/review flow 이후 진행하며 local vertical slice의 선행조건이 아니다.
- PLAN_34/39 hosted identity·scheduler·secret·migration evidence 선행
- official cron/event dedupe와 hosted watermark smoke
- credential/live source failure alert와 rollback

## 2.12 테스트와 지표

기존 회귀:

- grant driver/match/draft/deadline tests
- `test/e2e/test_mon03_loop.py`
- `test/e2e/test_mon03_deep_agent_job.py`
- `test/integration/test_deep_agent_jobs_pg.py`
- `test/security/test_no_auto_submit.py`

신규:

- `test/integration/test_grant_match_api_pg.py`
- `test/integration/test_dossier_case_pg.py`
- `test/security/test_dossier_document_purpose.py`
- `test/security/test_dossier_safe_fact_extraction.py`
- `test/evals/test_dossier_field_citations.py`
- `test/e2e/test_grant_preparation_room_loop.py`

지표:

- irrelevant candidate rate
- candidate 발견→사용자 판단 시간
- reused documents / new questions
- question count per dossier
- field citation coverage
- source change invalidation precision
- manual submission completion
- auto-submit attempt 0

## 2.13 F06 DoD

- [ ] proactive run이 official event당 정확히 1개 생성된다.
- [ ] pass/fail/unknown eligibility가 구분된다.
- [ ] stale/confidence-low에서 draft를 차단한다.
- [ ] Deep Agent는 read-only artifact proposal만 만든다.
- [ ] restricted 원문·PII는 Deep Agent prompt/VFS/trace에 들어가지 않는다.
- [ ] field별 citation과 unresolved conflict가 있다.
- [ ] 외부 submit tool/route가 없다.

---

# 3. F07 — 재고·발주 코디네이터

## 3.1 채택 전 제품 결정

최신 상세기획은 실제 주문을 A2/R4로 고정하고 자동발주를 금지한다. 반면 기존 제품SPEC과 PLAN_18,
`execute_auto_order()` seam에는 L4/auto-order 표현이 남아 있다. PLAN_40 채택 전 다음 중 하나를 정본에
결정해야 한다.

1. 자동발주를 제거하고 `execute_approved_order`로 재정의 — 본 Draft 권고
2. 별도의 법률·금전·운영 계약으로 일부 자동발주를 허용 — 본 Draft 범위 밖

결정 전에는 `execute_auto_order()`를 Agent runtime/tool registry/API에 배선하지 않는다.

## 3.2 사용자 완료 계약

### MVP

- 수기/CSV 현재고와 판매 속도로 예상 소진일을 계산한다.
- 공급사·포장 단위·리드타임·최소주문량을 반영해 추천 수량을 만든다.
- 여러 품목을 공급사별 발주안으로 묶는다.
- 점주가 수량을 수정·보류하고 발주서를 복사/내보낸다.
- 실제 주문 결과와 입고를 점주가 기록한다.

완료 표현은 `발주안 채택`, `발주서 준비`, `수동 주문 결과 기록`이다. supplier receipt 전에는
`주문 완료`가 아니다.

### connector 이후

- exact order preview를 A2 승인
- approval-linked outbox가 supplier API 실행
- 접수/배송/부분입고/취소 receipt monitoring
- 주문 결과로 lead time을 보정하되 policy change는 proposal

## 3.3 기존 자산

| 기존 | 재사용 |
|---|---|
| `recommend_order()` | deterministic quantity calculation |
| `/v1/ops/order-recommendations` | local proposal-only PG/API |
| `inventory_items` | baseline inventory schema |
| POS webhook/forecast | 향후 consumption input |
| order recommendation prototype | `/orders` surface |
| runtime approval/outbox | future supplier effect |

현재 없는 것:

- operating inventory pipeline
- supplier order executor/status/receipt
- live POS credentials/data
- approved runtime order tool

## 3.4 도메인 모델

```text
InventorySnapshot
  store_id, observed_at, source_mode, source_watermark,
  item_lines(item_id, quantity, unit, confidence), completeness

InventoryPolicy
  item_id, target_days, safety_stock,
  lead_time, pack_size, min_order_qty,
  preferred_supplier, substitutes[], version

ConsumptionEstimate
  item_id, daily_rate, window, source_refs,
  event_adjustments, confidence

OrderProposalVersion
  supplier_id, item_lines[], expected_cost,
  policy_version, inventory_watermark, demand_watermark,
  warnings[], delivery_evidence_level, data_source_mode, effect_capability, status

ManualOrderAttestation
  proposal_version, ordered_at, reference,
  edited_lines, expected_arrival, manual=true

SupplierOrderExecution
  future only: approval_ref, outbox_ref,
  provider_order_id, receipts[], state
```

unit conversion은 server-owned catalog가 없으면 block한다. 모델이 `box`, `kg`, `ea`를 임의 변환하지
않는다.

## 3.5 계산

기본 deterministic inputs:

```text
projected_need = target_period_demand + safety_stock - usable_on_hand - confirmed_inbound
recommended_qty = round_up_to_pack_and_min_order(projected_need)
```

추가 guard:

- negative/expired/unknown inventory 제외
- lead-time horizon
- business calendar와 행사 adjustment
- BOM 기반 ingredient consumption
- supplier min/max/cost threshold
- budget cap는 recommendation warning이며 실제 결제 권한이 아님

결과에는 각 line의 formula inputs와 rounding reason을 포함한다.

## 3.6 감지와 전체 loop

### MVP

```text
daily cutoff 또는 manual inventory input
→ freshness/completeness/unit validation
→ consumption estimate
→ stockout/overstock horizon
→ deterministic order proposal
→ normal item 숨김
→ supplier별 bundle
→ 점주 수정/채택
→ 발주서 export
→ 수동 주문 reference 입력
→ expected arrival monitor
→ 입고/불일치 기록
→ F01 exception/normal summary
```

### future connector

```text
exact proposal freeze
→ A2 approval
→ single approved order job outbox
→ supplier accepted receipt
→ shipping/partial receipt event
→ inventory update와 discrepancy
→ cancel/return은 별도 A2 action
```

## 3.7 데이터 신뢰도 gate

| 조건 | 결과 |
|---|---|
| 현재고 fresh + consumption sufficient | normal proposal |
| 현재고 user-input | `수기 기준` label, proposal-only |
| sales stale | demand confidence 낮춤, 주문 실행 금지 |
| unit/pack missing | 해당 line block |
| supplier price stale | cost unknown warning |
| inbound status unknown | 중복 주문 위험, 사람 확인 |

## 3.8 API와 화면

MVP는 기존 API를 우선 연결한다.

| Method | Path | 용도 |
|---|---|---|
| GET | `/v1/ops/order-recommendations?store_id` | existing proposal list |
| POST | `/v1/ops/order-recommendations` | existing deterministic create |
| POST | `/v1/inventory/snapshots` | 수기/CSV current stock |
| GET | `/v1/inventory/status?store_id` | 소진일/신뢰도/예외 |
| POST | `/v1/order-proposals/{id}/versions` | 수정 version |
| POST | `/v1/order-proposals/{id}/export` | document artifact |
| POST | `/v1/order-proposals/{id}/manual-order-attestations` | 수동 주문 결과 attestation; provider receipt 아님 |
| POST | `/v1/order-proposals/{id}/arrival-events` | 수동 입고/불일치 event; actor/time/evidence 표시 |

실 supplier 주문 endpoint는 connector·contract adoption 후 runtime approval request만 만든다. handler가
`execute_auto_order()`를 직접 호출하지 않는다.

Web `/orders`:

- source freshness와 현재고 입력
- 소진 임박/과잉만 상단
- supplier별 발주 bundle
- line별 추천 근거·수정
- `외부 주문 미실행`
- export/manual reference/입고 결과

## 3.9 위험·승인

| action | risk/approval contract | 경계 |
|---|---|---|
| inventory read/calc | R0~R1/A0 | scope/audit |
| proposal/version/export | R2/A0 | external effect 없음 |
| supplier message without order | R3/A1 | exact content/recipient |
| actual order/cancel/return/payment/contract | R4/A2 | separate explicit approval, no standing auto |

## 3.10 실패·복구

| 상황 | 동작 |
|---|---|
| duplicate input | source watermark/idempotency dedupe |
| provider receipt delayed | `provider_accepted`와 `provider_delivered/business_completed` 분리, 자동 재주문 금지 |
| outcome unknown | supplier status reconcile 후 takeover |
| partial fill | remaining qty exception, 자동 추가 주문 금지 |
| price changed after approval | payload drift, old approval invalid |
| cancel requested after accepted | cancel receipt 전 주문 취소 단정 금지 |
| unit correction | new proposal version, old export superseded |

## 3.11 구현 단계

### F07-P0 — 정본 conflict 해소

- SPEC/PLAN_18/action registry/test의 auto-order 의미 결정
- conservative 채택 시 `execute_auto_order`를 non-agent legacy seam으로 격리 또는 rename
- no-direct-bind security test

### F07-P1 — existing API 실표면

- `/orders` BFF를 `/v1/ops/order-recommendations`에 연결
- effect capability/delivery evidence/data source/freshness 표시
- actual order CTA 없음

### F07-P2 — inventory input/status

- 수기/CSV snapshot, unit validation, consumption evidence
- source watermark와 stock exception

### F07-P3 — version/export/manual tracking

- line edit→new proposal version
- export artifact
- manual order attestation/arrival event case

### F07-P4 — live POS/inventory

- signed connector, replay, BOM consumption
- shadow recommendation과 manual comparison

### F07-P5 — single supplier pilot

- 별도 connector contract/readiness
- exact A2 preview→outbox→receipt
- kill switch, cancel, outcome unknown, canary
- production evidence 전 `effect_capability=EXTERNAL_EFFECT`·`delivery_evidence_level=PRODUCTION_ACTIVE` 금지

## 3.12 테스트와 지표

기존 회귀:

- `test/unit/phase2/test_operations.py`
- `test/integration/test_internal_operations_api_pg.py`
- POS webhook tests

신규:

- `test/unit/operations/test_inventory_policy.py`
- `test/integration/test_inventory_snapshot_pg.py`
- `test/integration/test_order_proposal_version_pg.py`
- `test/security/test_auto_order_not_runtime_bound.py`
- `test/e2e/test_order_proposal_manual_loop.py`
- future `test/e2e/test_approved_supplier_order_loop.py`

지표:

- stockout/overstock exception precision
- manual input→proposal time
- owner line edits
- recommended vs ordered quantity delta
- waste/stockout trend
- duplicate order 0
- unapproved supplier call 0
- outcome unknown auto-retry 0

## 3.13 F07 DoD

- [ ] source freshness·unit·pack·lead time이 line별로 검증된다.
- [ ] 추천 formula와 rounding reason을 볼 수 있다.
- [ ] MVP는 proposal/export/manual tracking만 제공한다.
- [ ] `execute_auto_order()`가 Agent 경로에 직접 배선되지 않는다.
- [ ] 실주문은 exact A2 approval과 receipt 없이는 완료되지 않는다.
- [ ] partial/unknown outcome에서 자동 중복 주문하지 않는다.

---

# 4. F05~F07 종속 순서

```text
canonical capability catalog
  ├─ mon02 active → F05-A margin
  └─ mon03 proactive run → F06 dossier

POS connector ──feeds──> F05 margin/settlement and F07 consumption
F05 direct cost ──guards──> F07 expected purchase impact
F07 inventory ──feeds──> F10 campaign feasibility
```

권고 순서:

1. F06 proactive service-run과 preparation room — 기존 기반이 가장 강함
2. F05-A mon02 catalog/read surface — 계산 기반 존재
3. F07-P0 정본 conflict와 P1 existing proposal surface
4. F05/F07 수기·CSV input quality
5. POS connector shadow
6. Settlement 신규 workstream 심사
7. Supplier connector 별도 pilot

각 단계에서 `delivery_evidence_level`, `data_source_mode`, `effect_capability`을 독립적으로 기록한다.
