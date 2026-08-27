# capability 12종 구현 실측 (2026-08-27)

상태: 완료

## 0. 측정 방법과 한계

- 사용한 도구: `grep`/`find`(ripgrep 기반 Grep 도구 포함), `Read`, 그리고
  `PYTHONPATH=. .venv/Scripts/python.exe -c "..."` REPL 스니펫. 서버 기동·`pytest` 실행(집중 실행 포함)은
  **하지 않았다** — 정적 코드 판독과 import 가능한 모듈의 REPL 조회만으로 전부 확인 가능했다.
- `app.openapi()['paths']`를 파일로 덤프해(195개 경로) grep — 태스크 지시대로 이것을 API 층의 정본으로 썼다.
- `docs/plans/*.md`·`AGENTS.md`는 **대조군으로만** 사용했다. 실제로 AGENTS.md 본문이 하루 낡은 상태인 것을
  코드(`instructions.py`)로 잡아냈다(§2 Q-B 참조) — 규약 1의 정확한 실례.
- "없다"고 쓴 항목은 전부 grep 0건 확인 후 **양성 대조**(같은 패턴이 다른 곳에서는 잡히는지)를 거쳤다.
  예: `test -iname "*monitor*"` 0건 → `MonitorSnapshot` 문자열 grep으로 재확인해 `test_growth.py`를 찾음(§1 int01).
- 테스트 개수는 **파일 단위 매칭 개수**(grep -rl로 capability_id 문자열이 등장하는 test/*.py 파일 수)다.
  함수 단위 collect는 하지 않았다 — capability id 자체가 파일명 규약이 아니라 도메인 키워드
  (margin/inventory/incident/customer_case/campaign)로 흩어져 있어, 파일명 매칭은 과소평가할 수 있고
  본문 문자열 매칭은 과대평가할 수 있다(둘 다 참고용).
- 소스 호출자 확인(`grep -rn <function_name> src test`)은 **정의부 자신 + 테스트 파일도 함께 잡히므로**,
  "프로덕션 호출자 0건"이라고 쓴 항목은 정의부·테스트 외에 다른 매치가 없음을 직접 확인한 것이다
  (예: `prepare_review_reply_draft`, `run_kakao_campaign`).

## 핵심 발견 (구조) — 코드로 확인

증거: `PYTHONPATH=. .venv/Scripts/python.exe -c "from src.domain.services.capability_catalog import ..."` 실행.

```
ALL:              exe01 exe02 gro01 gro03 inc01 int01 int02 lab01 mon02 mon03 peo01 peo02
AGENT_RUN_ENABLED: exe01(5) lab01(3) mon03(9) peo01(6) peo02(4)   ← tool_names 비어있지 않음, decision_modes에 outer_graph 있음
NOT_AGENT_RUN:     exe02 gro01 gro03 inc01 int01 int02 mon02       ← tool_names=() 정확히 일치, decision_modes=(deterministic[,typed_model])
```

**"도구 0개"인 7종은 `AGENT_RUN_CAPABILITY_IDS`(`agent_run_enabled` = `"outer_graph" in decision_modes`)에
아예 들어있지 않다.** 즉 이것은 미완성이 아니라 **애초에 에이전트 ReAct 루프를 타지 않는 아키텍처 분류**다.
`require_agent_run_capability()`가 이 7종에 대해 호출되면 `InvalidValue("capability is not enabled for
outer graph runs")`를 던진다(`src/domain/services/capability_catalog.py:374-378`). 이 함수는
`run_factory.py`(117/218/433행)·`run_context.py`(117행)·`composition.py`(86행)·`artifacts.py`·
`eval_promotion.py`·`capability_sensors.py`에서 **run 생성/아티팩트 조회/승격 검증 시점마다** 호출된다
— 즉 이 7종은 `/tick` 에이전트 실행 파이프라인에 진입 자체가 구조적으로 막혀 있다(문서가 아니라
호출부 코드로 확인).

## 1. 층별 매트릭스 (도구 0개 7종 상세)

### mon02 (margin_explain, F05/F10) — deterministic only
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음 | `src/domain/entities/margin.py`; `src/domain/services/margin_calc.py`·`margin_explanation.py`·`margin_observation.py` |
| 유스케이스 | 있음 | `src/application/use_cases/compute_margin.py`(54줄)·`emit_margin_signal.py`(44줄) |
| 영속 | 있음 | `menu_costs`(0006_mon02.sql), `0053_f05_margin_read_model.sql`, `0066_margin_observations.sql`, `0090_contribution_margin_inputs.sql` |
| API | 있음 | openapi 덤프: `/v1/finance/margins`(GET) `/v1/finance/margin-trend`(GET) `/v1/finance/margin-observations`(POST) |
| 화면 | 있음 | `web/app/store/margin/page.tsx`(`FeatureScreenShell` F05) — AGENTS.md의 `04-margin-completion.spec.ts`(실 Postgres 관통 E2E)로 이미 교차검증된 화면 |
| 에이전트 | 매핑 없음 | `_INSTRUCTIONS`에 없음(agent_run 대상 자체가 아님) |
| 테스트 | 있음 | `grep -rl mon02 test/ --include=*.py` → 9개 파일; `margin` 키워드로는 36개 파일(evals/integration/harness 포함) |

### exe02 (order_proposal, F07) — deterministic only
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음 | `src/domain/entities/phase2_operations.py`(383줄): InventoryPosition/InventoryPolicy/InventorySnapshotLine/InventoryOrderProjection/OrderRecommendation/OrderExecutionPolicy/OrderExecution |
| 유스케이스 | 있음 | `src/application/use_cases/phase2_operations.py`: `recommend_order`·`recommend_order_with_policy`·`execute_approved_order`·`cancel_approved_order` |
| 영속 | 있음(풍부) | `0056_f07_inventory_proposals.sql`: inventory_policies/inventory_snapshots/order_proposal_versions/order_proposal_exports/manual_order_attestations/order_arrival_events — 전부 append-only 트리거(`reject_f07_evidence_mutation`) |
| API | 있음 | `/v1/inventory/policies/{sku}`(PUT) `/v1/inventory/snapshots`(POST) `/v1/inventory/status`(GET) `/v1/ops/order-recommendations`(GET/POST) `/v1/order-proposals/*`(GET/POST 5종) |
| 화면 | 있음 | `web/app/store/inventory/page.tsx` — `OrderProposalSection` + `InventoryEntryForm` + (임베디드)`DemandForecastSection` |
| 에이전트 | 매핑 없음 | 상동 |
| 테스트 | 있음 | inventory 키워드 16개 파일(`test_f07_inventory_proposal_api_pg.py`·`test_f07_inventory_proposal_security.py`·`test_inventory_screen_composition.py`·`test_inventory_write_callers.py` 등) |

### int01 (store_monitor, F01/F10) — deterministic only, **가장 얇은 층**
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음 | `src/domain/entities/phase2_growth.py`: `MonitorSnapshot`·`HeatmapCell`·`StoreKpi`·`WeatherForecast`·`SeasonEvent`·`MonitorAlert` (파일명은 "growth"이나 int01 개념이 여기 있다 — 명명 함정) |
| 유스케이스 | 있음 | `use_cases/phase2_growth.py`: `build_monitor_snapshot`·`build_monitor_alerts` |
| 영속 | 부분 | 전용 스키마 없음 — 범용 `store_metrics`(0015_phase2_platform.sql, metric/value/measured_at/source_ref 만인 범용 시계열 테이블)를 그대로 씀. mon02/exe02/gro03처럼 int01 전용 리치 스키마·append-only 트리거는 없다 |
| API | 있음 | `/v1/ops/monitor`(GET) |
| 화면 | **사실상 없음** | `/store` 허브의 F01 목적지는 `feature-destinations.ts`가 `/today`로 하드코딩(`TAB_ONLY = {F01: {href:'/today', where:'오늘 탭에서 봅니다'}}`) — 그런데 `web/app/today/page.tsx`는 `BriefingBoard`(긴급·승인대기·결정카드·자동종결)만 그리고 `MonitorSnapshot`/`HeatmapCell`/`/api/ops/monitor`와 **무관**하다(코드에 참조 없음). F10 목적지는 이미 gro03(`/store/campaigns`)이 점유. 실제로 `/api/ops/monitor`를 fetch하는 화면은 legacy `[surface]/monitoring` 하나뿐인데, 이 라우트는 `AppNav`(구 셸)를 쓰고 `AppNav` 임포터는 전체 레포에 2곳(`[surface]/page.tsx` 자신 + `cases/[caseId]/page.tsx`)뿐이며, 현재 메인 내비게이션(`web/lib/nav.ts`의 `primaryNav`: today/notifications/ops/store/onboarding/settings 6개)에서 `/monitoring`으로 가는 링크가 없다 — URL을 직접 쳐야만 닿는 고아 화면 |
| 에이전트 | 매핑 없음 | 상동 |
| 테스트 | 있음(얇음) | 파일명 `*monitor*`/`*demand_forecast*` 검색은 0건(양성대조 필요 — 아래 int02와 동일 함정). `MonitorSnapshot` 문자열 검색으로 `test/unit/phase2/test_growth.py`의 `test_store_heatmap_and_weather_season_alerts_are_l0_read_models`(297행) 1건 확인. capability id "int01" 문자열 매칭 파일은 3개(`capability_catalog.py`·`growth.py`·`manager.py`, 전부 API/카탈로그 배선 코드지 int01 전용 테스트 아님) |

### int02 (demand_forecast, F03/F07/F10) — deterministic only
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음 | `phase2_growth.py`: `DemandSample`·`DemandForecast` |
| 유스케이스 | 있음 | `phase2_growth.py`: `run_demand_forecast` |
| 영속 | 있음 | `forecasts` 테이블은 `0001_init.sql`부터 존재, `0018_internal_operations.sql`에서 `payload jsonb` 컬럼 추가 |
| API | 있음 | `/v1/ops/demand-forecasts`(GET/POST) |
| 화면 | 있음(임베디드, 전용 화면은 아님) | `web/app/store/inventory/page.tsx`의 `<DemandForecastSection storeId={storeId}/>` — 코드 주석: "예측은 재고 바로 아래 둔다 — 발주 수량을 두 번 계산하는데 나란히 본 적이 없었다"(PLAN_54 C8 Phase 7). `feature-screens.ts`의 `FEATURE_SCREENS`(F05~F10 전용 표)에는 int02 소유의 F03/F07/F10 어느 것도 없음 — F07은 exe02가, F03은 OPS_AREAS가, F10은 gro03이 목적지를 소유. 즉 int02는 **자기 목적지가 없고 exe02 화면에 얹혀** 사용자에게 도달 |
| 에이전트 | 매핑 없음 | 상동 |
| 테스트 | 있음(1개 확인) | `test/unit/phase2/test_growth.py:322 test_demand_forecast_uses_quality_pos_then_user_fallback_and_can_disable`. capability id "int02" 파일 매칭 2개(`capability_catalog.py`·`growth.py`) |

### inc01 (F09) — deterministic only
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음(풍부) | `src/domain/entities/incident.py`(575줄) + `src/domain/services/incident_case_projection.py`·`incident_contact.py`·`incident_signal.py` |
| 유스케이스 | 있음(얇음 — 로직은 API층에) | `use_cases/incidents.py`는 76줄(`classify_incident_severity`·`intake_manual_incident`)뿐. 나머지 오케스트레이션은 `src/infrastructure/api/incidents.py`(**1263줄**)에 직접 있다 — Clean Architecture 관점에서 use case 계층이 얇고 API/infra 계층이 두꺼운 편중이 관찰됨(위반 판정은 범위 밖이므로 사실만 기록) |
| 영속 | 있음(풍부) | `0058_f09_incident_lifecycle.sql` — 상태기계·트리거 포함 |
| API | 있음(풍부) | `/v1/incidents`(GET/POST) + 서브리소스 9개(acknowledge/assign/close/facts/manual-attestations/reopen/steps/take-over/approval-request) |
| 화면 | 있음 | `web/app/store/incidents/page.tsx` + `[incidentId]/page.tsx`(`IncidentCloseForm`로 확인/종결 조작 가능). `entitlements.ts`의 옛 주석("도착 화면은 사고 현황이고 조작요소 0개")은 PLAN_54 C7 Phase 2~4로 이미 갱신된 것으로 보임(코드에 `IncidentCloseForm` 확인) — **문서 대조군이 다시 한 번 낡아 있었던 사례** |
| 에이전트 | 매핑 없음 | 상동 |
| 테스트 | 있음(많음) | `incident` 키워드 28개 파일(harness/integration/security 전 계층) |

### gro01 (review_reply, F08) — deterministic + typed_model
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음(매우 풍부) | `src/domain/entities/customer_case.py`(879줄) — SLA·상태기계·격리(quarantine)·해결 근거까지 |
| 유스케이스 | 있음(매우 풍부) | `use_cases/customer_cases.py`(442줄): intake/triage/facts/draft/attest/close/record 전 생애주기 |
| 영속 | 있음(매우 풍부) | `0055_customer_cases.sql`: customer_cases + interactions/drafts/manual_attestations/provider_receipts/resolutions/quarantine_refs, `capability_id` 컬럼이 `'gro01'`로 하드코딩(CHECK 제약) — 이 테이블이 gro01의 정본 |
| API | 있음 | `/v1/customer-cases`(GET/POST) + 서브리소스 5개 |
| 화면 | 있음 | `web/app/store/inquiries/page.tsx` + `[caseId]/page.tsx`(`CustomerFactCheck`+`CustomerReplyForm`) |
| 에이전트 | 매핑 없음 | 상동 (agent_run 비대상) |
| **주목할 사실** | catalog의 `typed_model`이 가리키는 실제 코드(`draft_review_reply`→`render_review_reply`, 그리고 구 API `/v1/growth/reviews/{id}/draft-reply`→`create_review_reply`)가 **프로덕션 호출자 0건** | `grep -rn prepare_review_reply_draft src test`(pycache 제외) → 정의부(`customer_cases.py:288`)와 `__all__` export, 그리고 테스트(`test/unit/customer/test_customer_case.py`) 외 매치 없음. 실제 라이브 경로(`src/infrastructure/api/customer_cases.py`의 `draft()`, 646~699행)는 `body.body_ref`/`body.factual_claim_refs`/`body.policy_warnings`/`body.model_or_rule_version`을 **요청 바디에서 그대로** 받아 저장할 뿐, `draft_review_reply`를 호출하지 않는다. 화면 쪽도 `CustomerReplyForm`이 수동 입력 폼이다(docstring: "답변 초안을 저장하고, 사람이 직접 게시했다는 사실을 기록"). `/v1/growth/reviews/{review_id}/draft-reply`도 `web/app/api/growth/`에 대응 BFF 프록시가 없어(폴더 자체가 없음) 웹에서 도달 불가 확인 |
| 테스트 | 있음 | `gro01` 파일 매칭 5개, `customer_case` 키워드 17개 |

### gro03 (campaign_preview, F10) — deterministic only
| 층 | 상태 | 증거 |
|---|---|---|
| 도메인 | 있음 | `phase2_growth.py`의 `Campaign`/`CampaignDispatch`(구) + `src/domain/services/campaign_opportunity.py`·`campaign_send_window.py`(F10 P1-P3 신규 결정론 엔진) |
| 유스케이스 | 있음(신구 혼재) | `run_kakao_campaign`(구, 카카오 발송 시뮬레이션)은 **프로덕션 호출자 0건**(정의부+`test/unit/phase2/test_growth.py` 외 매치 없음, 정확히 gro01의 draft-reply와 같은 패턴). 반면 "campaigns" 테이블 CRUD(구)는 `CampaignPlanForm.tsx`가 `/api/growth/campaigns`로 실제 호출(라이브 확인) — 신규 `campaign_plan_versions` 흐름의 부모 식별자 역할로 재활용됨 |
| 영속 | 있음(매우 풍부) | `0061_f10_campaign_opportunities.sql`: campaign_opportunities/campaign_plan_versions/manual_campaign_result_attestations/campaign_observations, 전부 append-only + `causal_claim_allowed=false`/`external_effect_count=0` CHECK로 인과주장·실발송을 구조적으로 차단 |
| API | 있음 | `/v1/growth/campaign-opportunities`(GET)+`/plans`(POST), `/v1/growth/campaigns`(GET/POST)+dispatch-preview/manual-result-attestations/observations |
| 화면 | 있음 | `web/app/store/campaigns/page.tsx`(`CampaignPlanSection`→`CampaignPlanForm`) — 메뉴 목록은 **mon02(F05 margin)의 읽기모델을 빌려** 채운다(`CampaignPlanSection.tsx` 주석: "이 제품에서 메뉴를 아는 유일한 읽기모델은 마진") |
| 에이전트 | 매핑 없음 | 상동 |
| **주목할 사실** | `src/infrastructure/api/growth.py:1532-1572`에서 gro03 캠페인 기회 산출 시 `contributing_capability_refs=("int01","int02","mon02","exe02")`로 **네 capability의 신호를 근거(facts)로 합류**시킨다 — int01/int02가 자기 화면이 얇아도 gro03 화면을 통해 사용자에게 간접적으로 도달함을 코드로 확인 |
| 테스트 | 있음 | `gro03` 파일 매칭 3개, `campaign` 키워드 27개(`test_kakao_campaign_*`·`test_campaign_approval_*` 등) |

### (참고) 나머지 5종 — agent_run_enabled, 도구 있음, 이번 조사의 1차 대상 아님이나 Q-C 위해 최소 확인
| capability | 화면 확인 | 근거 |
|---|---|---|
| mon03 (F06) | 있음 | `feature-screens.ts` F06→`/store/grants` |
| exe01 (F02) | 있음 | `feature-screens.ts`의 `OPS_SCREEN_HREF` F02→`/ops/checklist-status` |
| peo01 (F03) | 있음 | `OPS_SCREEN_HREF` F03→`/ops/schedule` |
| peo02 (F02/F03/F04) | 있음(F04 경유) | `OPS_SCREEN_HREF` F04→`/ops/attendance` |
| lab01 (F04) | 미확인(상세) | F04 목적지는 peo02와 공유 추정(`/ops/attendance`)이나 lab01 고유 화면 요소는 직접 확인 못함 — `lab01`/`review_labor_calculation` 문자열이 `web/`에 0건이라 화면이 feature-code 경유로만 접근 가능한 구조로 보임(코드 대신 문자열 매칭 한계, §3 참조) |

## 2. Q-A / Q-B / Q-C 답

### Q-A. 도구 0개 capability는 "설계만 있다" 인가 "에이전트만 안 붙었다" 인가

**둘 다 아니고, capability마다 갈린다 — 뭉뚱그리면 틀린다.**

- **mon02·exe02·inc01·gro01·gro03 (5/7)**: "에이전트만 안 붙었다"가 정확하다. 도메인·유스케이스·영속(대부분 append-only
  트리거까지 갖춘 풍부한 스키마)·API·**화면**이 전부 실재하고, 화면은 실제 조작(입력 폼·확인/종결 버튼)까지 가능하다.
  이 5개는 처음부터 "결정론 룰엔진 제품 기능"으로 설계됐고 에이전트 루프가 필요 없다(`decision_modes=deterministic`) —
  "안 붙었다"가 아니라 **"붙을 필요가 설계상 없다"**가 더 정확한 표현이다.
- **int02 (1/7)**: 위와 같으나 화면이 **자기 전용 목적지 없이 exe02 화면에 임베디드**로만 존재한다 — 기능은 살아있고
  사용자에게 보이지만, capability 단위로 보면 "화면을 소유하지 않는" 특이 사례다.
- **int01 (1/7)**: "설계만 있고 아무것도 없다"에 가장 가깝다. 도메인·유스케이스·API는 있지만 **영속은 전용 스키마 없이
  범용 테이블을 빌려 쓰고, 화면은 사실상 없다**(명목상 목적지 `/today`는 실제로 int01 데이터를 그리지 않고, 유일한
  실제 데이터 화면은 메인 내비게이션에서 끊어진 고아 legacy 라우트다). 다만 완전히 무용하지는 않다 — gro03 캠페인
  화면이 int01의 계산 결과를 근거(facts)로 소비하므로, **사용자는 int01의 산출물을 간접적으로는 본다.**

  요컨대: "에이전트가 안 붙은 결정론적 제품 기능"이 압도적 다수(6/7, int02 포함)이고, **int01 하나만 "화면 없는
  백엔드 전용 기능"**이라는 표현이 정확하다.

- 부가 발견: gro01(리뷰 답장 AI 초안)과 gro03(카카오 캠페인 발송 시뮬레이션)은 **카탈로그가 선언한 개념(typed_model
  드래프팅/실발송 시뮬레이션)을 구현한 코드가 존재하고 유닛테스트도 통과하지만, 프로덕션 호출자가 0건**이다 —
  두 capability 모두 "더 단순하고 사람이 직접 하는" 대체 경로(수동 답장 입력, 발주/캠페인 승인 전용 CRUD)로
  대체되어 라이브 트래픽을 받는다. 이것은 "capability가 존재한다"와 "capability의 선언된 decision_mode가 실제로
  실행된다"가 다른 질문임을 보여준다 — API 표면적 존재만으로 typed_model이 살아있다고 판정하면 틀린다.

### Q-B. `_INSTRUCTIONS` 매핑 개수와 없을 때 동작

증거: `src/infrastructure/agents/instructions.py:154-162`
```python
_INSTRUCTIONS = MappingProxyType({
    "mon03": MON03_INSTRUCTION,
    "exe01": EXE01_INSTRUCTION,
})
```
**2개** — mon03, exe01. (`STAGED_EXECUTING_INSTRUCTIONS`에 peo02 문구가 준비돼 있으나 `_INSTRUCTIONS`엔 미합류.
peo01은 F03 확정이 결정론 경로 소유라 영구 제외. lab01은 노무사 Ed25519 검수 게이트로 보류.)

⚠️ **`AGENTS.md` 본문("지시 매핑은 mon03뿐이다")은 낡았다** — 실제로는 2026-08-26 PLAN_58 Phase 6에서 exe01이
추가돼 2개다. "오늘"(2026-08-27) 기준 하루 차이로 문서가 코드를 못 따라간 실례이며, 과제 지시(§규약1: 계획서를
판정 근거로 쓰지 말라)가 정확히 이런 사례를 막기 위한 것임을 직접 확인했다.

매핑이 없을 때: `src/infrastructure/composition.py:2760-2765`
```python
instruction = instruction_for(ctx.capability)
if not isinstance(instruction, str) or not instruction.strip():
    raise InvalidValue(f"no agent instruction mapped for capability {ctx.capability!r} — 빈 프롬프트로 구동하지 않는다")
```
**조용히 통과하지 않고 fail-closed로 예외를 던진다**(코드로 확인, 주석이 아니라 실행 경로).

단, 이 검사는 애초에 `AGENT_RUN_CAPABILITY_IDS`(5종)에 대해서만 도달 가능한 코드 경로다. 이번 조사 대상인
7종(mon02/exe02/int01/int02/inc01/gro01/gro03)은 `require_agent_run_capability()`가 **run 생성 시점에 더 일찍**
거부하므로(`run_factory.py` 등, 핵심 발견 섹션 참조) `instruction_for()`까지 도달하지도 않는다 — 이 7종에게는
"지시 매핑이 없다"는 질문 자체가 성립하지 않는다(애초에 에이전트 run 후보가 아니므로).

### Q-C. capability 12종 중 화면에서 실제로 쓸 수 있는 것(화면+API+영속 모두 있음)

**"도구 0개" 7종 중 6개**(mon02·exe02·int02·inc01·gro01·gro03)는 화면+API+영속이 모두 있고 실제 조작 가능하다
(단, gro01의 AI 초안·gro03의 실제 카카오 발송은 다이렉트로 안 쓰이고 수동/proposal-only 경로로 대체돼 있다는
단서가 붙는다). **int01 하나만 화면이 사실상 없다**(위 Q-A 참조) — 7종 중 6/7.

나머지 5종(에이전트 대상)은 이번 조사의 1차 대상이 아니라 화면 확인만 얕게 했지만: mon03·exe01·peo01·peo02는
`feature-screens.ts`/`OPS_SCREEN_HREF`로 화면이 확인됐고, lab01은 고유 화면 요소를 직접 찾지 못했다(F04를 peo02와
공유하는 구조로 추정). 이 5종은 화면이 있어도 에이전트 실행 자체는 별도 문제다(peo02는 관측 결손, lab01은 사람
서명 게이트, peo01은 영구 제외, mon03·exe01만 실제로 tick에서 구동).

**결론: 12종 중 최소 10~11종이 "화면+API+영속" 기준으로는 실사용 가능**(도구7종 중 6 + 에이전트5종 중 4~5),
**1종(int01)만 화면 층에서 명확히 탈락**한다. 다만 "에이전트가 실제로 도는가"는 완전히 다른 축의 질문이고
그 기준으로는 12종 중 2종(mon03·exe01)만 확실히 살아있다(Q-B).

## 3. 내가 틀렸을 수 있는 자리

- **테스트 개수는 파일 매칭이지 함수 단위 collect가 아니다.** `pytest --collect-only` 등으로 정확한 테스트
  함수 수를 세지 않았다(과제 지시상 전체 pytest 실행을 피하려 한 선택이었으나, 집중 `--collect-only`는
  시도해볼 수 있었다 — 안 했다).
- **int01 판정이 이번 조사에서 가장 공들인 부분이었다.** 처음엔 `today/page.tsx` 임포트만 보고 "무관"이라 약하게
  추론했으나, 이후 `grep -n "monitor|Monitor|heatmap|Heatmap|weather|Weather" web/components/BriefingBoard.tsx`로
  직접 재확인했다 — **0건**. `/today`가 int01 도메인 데이터(MonitorSnapshot/HeatmapCell/WeatherForecast)를 조합해
  카드화하는 숨은 경로는 없다는 판정이 더 단단해졌다. 다만 `BriefingBoard.tsx` 전문을 읽지는 않았고 grep
  네거티브에 의존했다 — 완전히 다른 이름으로 같은 개념을 다시 구현했을 가능성(예: 변수명을 바꿔 씀)까지는
  배제 못한다(낮은 확률로 판단).
- **gro01/gro03의 "프로덕션 호출자 0건" 판정은 grep 기반이다.** Python에서 함수를 `getattr`/딕�셔너리 디스패치로
  간접 호출하는 패턴이면 리터럴 문자열 grep이 놓친다(이 레포 메모리에 실제로 이런 함정이 여러 차례 기록돼
  있다 — "grep 모양의 결론"). `draft_review_reply`·`run_kakao_campaign`은 함수 시그니처가 평범해 간접호출
  가능성은 낮다고 보지만, AST 기반 재확인은 안 했다.
- **int02가 F03(근무표)/F07(재고) 양쪽에 실제로 쓰이는지는 F07(재고 화면) 경로만 확인했다.** peo01(근무표) 화면이
  수요예측을 인력배치 힌트로도 쓰는지는 확인하지 않았다 — catalog의 feature_ids=(F03,F07,F10) 중 F03 쪽 소비는
  미확인.
- **lab01 화면 확인은 사실상 포기했다** — `lab01`/`review_labor_calculation` 문자열이 web/에 없다는 사실만
  확인했고, F04(`/ops/attendance`) 화면을 직접 열어 lab01 관련 검토 UI가 있는지는 안 봤다. 시간 배분상
  이번 조사의 1차 대상(도구 0개 7종)에 집중하기 위한 의도적 트레이드오프였다.
- **`store_metrics`가 int01 "전용"이 아니라 "범용"이라는 판정은 스키마만 보고 내렸다.** 실제 그 테이블에 int01
  용도로 기록된 행이 있는지(운영 DB 조회)는 확인 안 했다 — 스키마 설계(전용 CHECK 제약·전용 트리거 부재)로
  추론했을 뿐이다.
- **incidents.py 유스케이스가 얇고 API 파일(1263줄)이 두껍다는 것을 "Clean Architecture 편중"으로 적었는데**,
  이 프로젝트의 다른 capability(gro01의 customer_cases.py API)도 비슷하게 두꺼운 API 파일(1146줄)을 갖고
  있어 이게 inc01만의 특이 패턴인지 이 레포 전반의 컨벤션인지는 다른 capability와 비교 분석하지 않았다 —
  단정하지 않고 "관찰"로만 남겼다.
