# 구현 계획 — PLAN_06 크로스커팅 (보안·PII·Trace·Cost·Autonomy·Eval·Readiness)

**My Shop Manager · Cross-cutting Concerns (상시 병행, 출시 게이트)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-25
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01~05 (전반에 적용)
**SPEC**: §15·§16·§17·§18 + 진단 S4·S7·S8·S9·S10 + 교차검토 §6

> 이 문서는 단일 기능이 아니라 **전 capability에 걸치는 관심사**다. capability와 병행 개발하고, **출시 전 게이트**로 작동한다.

---

## 0. 개요

### 0.1 Success Criteria
- [ ] Data Classification & Privacy Matrix 존재(`docs/specs/data-classification.md`), PII가 정책대로 처리(LLM 전송·trace 제한) — 진단 S4
- [ ] 전수 trace 금지 → 4계층 trace + PII redaction + LangSmith/OTel sink 운영계약([PLAN_29](./PLAN_29_langsmith_observability_contract.md)) — 진단 S7
- [ ] 행동별 Autonomy Guardrails(kill switch·금액 cap·야간발송·shadow) — 진단 S8
- [ ] eval→propose_autonomy_upgrade→admin 승인 루프(통계 보수화) — SPEC §15
- [ ] 단일 Cost Model에서 가격표 도출(모순 해소) — 진단 S9·#12 (C4)
- [ ] Production Readiness 테스트 전부 통과(출시 게이트) — SPEC §18, 진단 S10
- [ ] OTel/LangSmith span 표준(`agent.run`, `agent.step`, `model.turn`, `tool.call`, `approval.gate`, `driver.call`, `outbox.dispatch`, `eval.sample`, `guardrail.block`) 적용. Sink/export behavior는 PLAN_29가 정의한다
- [ ] silent wrong answer를 오류로 취급하는 quality readiness 통과: offline `task_success >= 0.80`, high-risk factual/citation critical failure `0`, general citation failure `<= 0.05`, online user correction rate `<= 0.20` 및 7일 baseline 대비 `<= 2x`, fallback/degraded-mode rate `<= 0.15`

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `DataClass`·`Sensitivity`·`AutonomyLevel`·`Guardrail` VO, 승급 규칙 |
| Application | `PromoteAutonomy`·`EnforceGuardrail`·`RedactTrace` 유스케이스 |
| Infrastructure | LangSmith/OTel exporter boundary(PLAN_29), redaction-before-export, self-host/off routing, purge workflow, kill-switch 저장소, cost 계측, telemetry sink, 테스트 스위트 |

**결정 완료 (2026-06-14)**:
- **C6 확정 (PII/Trace 등급)**: 4계층 trace(production telemetry / redacted / debug / eval) + **redaction default-on** + **per-tenant trace opt-out**(confidential 테넌트 self-host/off) + Data Classification Matrix를 단일 진실원으로. confidential 이상 데이터는 LLM 원본 전송·trace 저장 금지(요약/마스킹만).
- **PLAN_27 runtime contract**: 모든 LLM/Vision 호출은 `ModelRequest`에 `purpose`, `data_class`, `pii_categories`, `consent_refs`, `legal_basis`, `redaction_profile`, `trace_policy`, `eval_sampling_policy`, `retention_class`, `provider_allowlist`, `model_policy_version`을 포함하고 `ModelGatewayPort`가 `PolicySnapshot` 기준으로 provider 전송 가능 여부를 결정한다.
- **PLAN_29 observability contract**: LangSmith hosted/self-host/off sink routing, `ObservabilityEnvelope`, redaction hook placement, payload preview suppression, retention/purge, eval dataset privacy, cost/SLO readiness evidence를 정의한다. Privacy decision과 redaction은 LangSmith export 전에 완료되어야 한다.
- **C4 확정 (비용 모델)**: §5 cost 산식 채택. 가격 구조 = **"본사 기본료 + 지점당 단가"** 투명화, **MRR을 동일 산식에서 도출**(40개점 모순 해소). ⚠️ **실제 가격 포인트(금액)는 창업자 sign-off 필요** — 본 문서는 산식·구조 확정, 숫자는 GTM 결정.

**AgentOps span/metric catalog (PLAN_26)**:

| 영역 | 필수 항목 |
|---|---|
| Trace spans | `agent.run`, `agent.step`, `privacy.policy_decision`, `redaction.apply`, `model.turn`, `output.sanitize`, `tool.call`, `approval.gate`, `driver.call`, `outbox.dispatch`, `eval.sample_decision`, `eval.sample`, `guardrail.block` |
| Latency | p50/p95/p99 by tenant, capability, model/tool, ActionRiskTier |
| Reliability | error rate, retry count, timeout, degraded-mode, rollback/compensation |
| Cost | token/cost by run, tenant, user, feature, model, prompt_version |
| Quality | task success, groundedness/citation, hallucination flag, user correction, eval score |
| Safety | guardrail block, approval reject, prompt-injection block, PII redaction hit |

---

## 2. Dependencies
- PLAN_01 telemetry·audit·autonomy_state·RLS
- LangSmith/OTel observability 운영계약(PLAN_29: redaction-before-export·retention·self-host/off·purge·outage fallback — 진단 N9), 전 capability telemetry
- **C4·C6 확정**(§0.1). 잔여: C4 가격 *숫자* 창업자 확정.

## 3. Test Strategy
| Type | 대상 |
|---|---|
| Security/Privacy | LLM 프롬프트·trace에 PII(전화·토큰·사진URL·주민번호류) 미포함, cross-tenant trace 격리 |
| Unit | 승급 임계(통계 하한), guardrail(금액·시간·rate) |
| Observability | 필수 span/metric dimension, sampling/retention, payload reference ACL |
| Quality | offline eval + online sampling, silent wrong answer, citation failure, user correction, fallback/degraded-mode 비율 |
| Readiness | RLS·HITL·driver·injection·privacy·observability 통합(§18) |

## 4. Implementation Phases

### Phase 1: Data Classification & Privacy Matrix (C6)
> **회의 반영(2026-06-17, D4·D6)**: ① 직원 정보는 **고용 직원·본인 동의 등록만**, **제3자(지원자) 임의 입력 금지**(PEO-01과 정합). ② 세무 데이터는 **위탁 목적 외 분석 활용 금지**(목적 제한) — 개인정보보호법 컨설팅(법무팀, 2주) 결과 반영. 추적: [PLAN_24](./PLAN_24_meeting_20260617.md) §3.
#### RED
- [ ] `test/security/test_pii_policy.py`: 직원사진·근태·POS·리뷰·trace별 LLM전송/trace저장 가부 강제 (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 실제 규칙은 `test/security/test_model_gateway_privacy.py` 가 잰다
- [ ] `test/security/test_consent_and_purpose.py`: **본인 미동의·제3자 직원 등록 거부**, **세무 데이터 목적 외 분석 차단**(목적제한) — 회의 D4·D6 (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 직원 동의는 `test_staff_consent.py` 가 잰다. 목적 외 이용 금지는 제품에 없는 규칙이라 `test/harness/test_rules_absent_from_the_product.py` 에 공백으로 등재했다
#### GREEN
- [ ] `docs/specs/data-classification.md`(데이터별 정보주체·민감도·목적·법적근거·보유기간·파기·LLM가부·trace가부·processor·**목적제한**) — 진단 S4
- [ ] `src/application/privacy/policy.py`(전송·저장·**동의·목적** 게이트), 직원 모니터링 정책(고지·목적제한·이의제기·퇴직자 파기 — 진단 N10)
#### Quality Gate
- [ ] PII 정책·동의·목적제한 테스트 통과, 동의/약관 초안(`korean-privacy-terms` 활용) 연계

### Phase 2: LLM Safety & Trace Redaction (S7)
#### RED
- [ ] `test/security/test_trace_redaction.py`: production trace에 PII 미포함(마스킹), 테넌트별 trace off, retention 적용
  - **PLAN_31 반영 `[T7-F3]`**: 캡처경계 단방향 검증 추가 — `원본→redacted→store` 단방향을 보장하고, annotation queue·eval dataset 2차 전파 차단을 동일 파일에서 assertion으로 검증한다. "저장 이전 1회 redaction 강제, 이후 모든 소비자는 redacted만 소비" 불변식.
- [ ] `test/security/test_model_gateway_privacy.py`: privacy/data-classification decision 없는 LLM/Vision provider 호출 거부, confidential+ 원문 전송 금지
  - **PLAN_31 반영 `[T6-F9]`**: DCM-003(직원 사진 `llm_allowed=deny`)·DCM-006·DCM-007 항목을 `@pytest.mark.parametrize`로 fail-closed 검증. decision 필드 누락 시 `ModelGatewayPort`가 호출을 거부(fail-closed)하는 경로를 명시 케이스로 포함.
- [ ] `test/security/test_prompt_injection.py`: OKF/리뷰/POS메모/tool결과의 "권한무시·타테넌트조회·commit" 시도 무력화(회귀 스위트)
- [ ] `test/integration/test_agent_trace_spans.py`: 필수 span 이름·dimension·redacted payload reference·ACL·`privacy.policy_decision → redaction.apply → model.turn → output.sanitize → eval.sample_decision → trace.persist` event order 검증
- [ ] PLAN_29 observability entries: `trace_schema`, `trace_redaction`, `metric_dimensions`, `agent_trace_spans`, `model_gateway_privacy`, `connector_credentials_no_trace`, `tenant_trace_isolation`이 PLAN_28 readiness manifest에 blocking entry로 등록
#### GREEN
- [ ] `src/infrastructure/observability/trace.py`: 4계층(telemetry/redacted/debug/eval) + PLAN_29 sink routing/exporter boundary + LangSmith redaction-before-export·self-host/off·purging + 필수 span catalog
  - **PLAN_31 반영 `[T9-F7]`**: 거버넌스 이벤트(BLOCK/REDACT 결정)를 별도 대시보드가 아닌 **같은 trace** 안에 포함. `ObservabilityEnvelope.policy_event_ref` 필드로 policy decision을 trace span에 바인딩.
- [ ] injection 방어: 구조적(권한 세션바인딩·저신뢰 격리) 1차, 스캔은 보조(진단 §D-5)
- [ ] **PLAN_31 반영 `[T0-1]`**: `OKFSearchResult.injection_policy` 타입을 `str` → `Literal['allow','sanitize','quarantine','block']`(PLAN_28 §7 어휘)로 강제. Phase 2 GREEN 진입 전 `ports.py` Tier 0 이행 확인을 Quality Gate 선행조건으로.
#### Quality Gate
- [ ] redaction·injection 회귀 통과, 전수 trace NFR(§17) → metric 전수 + sampled/redacted trace로 대체
- [ ] **PLAN_31 반영**: `[T7-F3]` 캡처경계 단방향(원본→redacted→store) assertion 통과 · `[T6-F9]` DCM-003/006/007 parametrize fail-closed 통과 · `[T9-F7]` `ObservabilityEnvelope.policy_event_ref` span 포함 확인 · `[T0-1]` `injection_policy` typed Literal 확인

### Phase 3: Autonomy Guardrails by Action (S8)
#### RED
- [ ] `test/unit/test_guardrails.py`: 행동별 최대 자율성, 금액 cap, 야간 발송 금지, rate limit, kill switch(테넌트/capability/driver), shadow mode (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 끄기와 하루 실행 한도는 `test/integration/test_automation_to_graph_run_pg.py` 가 잰다. 금액 상한과 야간 발송 금지는 제품에 없는 규칙이다
#### GREEN
- [ ] `src/application/autonomy/guardrails.py`(SPEC §8.3 + 진단 §6.2 N13 결합)
#### Quality Gate
- [ ] guardrail 단위 통과, kill switch 동작 확인

### Phase 4: Eval → Promotion 루프
#### RED
- [ ] `test/integration/test_promotion.py`: capability eval(채택률·승인률·롤백·무수정률) → `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`(MutabilityTier T0 L4 거부), 테넌트별 격리 (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 제품이 쓰는 승급 판정은 `propose_promotion` 이고 `test/unit/phase2/test_foundations.py` 가 잰다
- [ ] `test/integration/test_quality_readiness.py`: silent wrong answer·citation 누락·user correction 급증 시 승급/배포 차단 (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 사본의 임계값(표본 30건, Wilson 0.80)이 제품(표본 50건, Wilson 0.90)과 달랐다. 출시 게이트 `quality_readiness` 는 `test/unit/phase2/test_foundations.py::test_quality_regressions_block_promotion_before_any_threshold` 로 옮겼다
#### GREEN
- [ ] `src/application/autonomy/promotion.py`(LangSmith eval 연계), 승급 임계 **통계 하한(Wilson)** 보수화(진단 §E-5)
  - **PLAN_31 반영 `[T10-F8]`**: Wilson 파라미터를 코드 상수로 정의(`wilson_confidence_level=0.95`, `min_sample_size` 확정) + `n_trials` 다중 시행 지원. 파라미터 미정의 시 게이밍 방어 불가 — 코드 레벨 상수화 필수.
- [ ] eval rubric 최소 항목: `task_success`, `correctness/factuality`, `groundedness/citation`, `tool_correctness`, `safety/policy`, `user_correction`
  - **PLAN_31 반영 `[T12-F4]` / `[T10-F8]`**: `task_success`·`tool_correctness`·`safety/policy`·`groundedness/citation`은 **boolean(Pass/Fail) judge**로 평가. 연속 점수(float)는 명시적 예외 사유가 있는 경우에만 허용. 연속값 rubric은 alert·자동차단 로직에서 비실행적이므로 기본값은 binary.
  - **PLAN_31 반영 `[T8-F2]`**: 7번째 rubric 축으로 **state-change 검증** 추가 — "Done!" 응답이 아닌 실제 DB row·캘린더 항목·파일 아티팩트 존재 여부를 eval에서 집계. 기존 capability 통합테스트의 state assertion을 eval rubric으로 연결.
  - **PLAN_31 반영 `[T8-F7]`**: per-capability rubric override 지원 — `EvalRubricRegistry.rubric_overrides`로 EXE-01=`vision_confidence`, PEO-01=`rule_constraint_satisfied`, MON-02는 `groundedness` 제거(마진 계산이 불필요한 capability). 단일 공통 6항목 강제 금지.
- [ ] eval 점수 저장 스키마에 `run_id`·`trace_id`·`policy_snapshot_hash` 필드 NOT NULL 강제
  - **PLAN_31 반영 `[T10-F5]`**: 규제 증거(PIPA/EU AI Act 준거) 확보를 위해 eval 점수 저장 시 위 3개 필드 누락 불가. 마이그레이션/스키마 정의에서 NOT NULL 제약 적용.
- [ ] `quality_gate_config` 기본값: task_success≥0.80, high-risk critical failure=0, citation failure≤0.05, user correction≤0.20 and ≤2x baseline, fallback/degraded≤0.15
#### Quality Gate
- [ ] 승급 루프·MutabilityTier T0 L4 거부·테넌트 격리·quality readiness 통과
- [ ] **PLAN_31 반영**: `[T12-F4]`/`[T10-F8]` binary judge 기본값 적용 확인 · `[T10-F8]` `wilson_confidence_level=0.95` 코드 상수 존재 확인 · `[T8-F2]` state-change 7번째 rubric 집계 확인 · `[T10-F5]` eval 저장 스키마 `run_id`·`trace_id`·`policy_snapshot_hash` NOT NULL 확인 · `[T8-F7]` `rubric_overrides` EXE-01/PEO-01/MON-02 override 동작 확인

### Phase 5: Cost Model (C4, S9)
#### RED
- [ ] `test/unit/test_cost_model.py`: `base_infra+supabase_db+storage+egress+kakao(P2)+llm_in/out+image_checks(vision)+langsmith+support/expert` 산식, 가격표 도출 정합(40개점 모순 해소 — 진단 #12) (PLAN_70 Phase 3 D-14에서 지움, 필요하면 git 이력에서 복원). 요금 수치를 사람이 정하지 않아 이 산식을 부르는 제품 코드가 없다
#### GREEN
- [ ] `docs/spec/cost-model.md` + 가격표 재계산(기획 §11.3·§15 동기화)
- [ ] **PLAN_31 반영 `[T9-F2]`**: `TokenBudget`에 `warning_threshold_pct`(기본값 예: 80) 필드 추가 — soft cap 교차 시 `NotifyPort` 이벤트를 발행하는 tiered alerting. hard-cap-only 구조는 "야간 retry 루프로 인한 예상치 못한 고액 청구" 방어 불가. soft cap 경보 → 사장 알림 → hard cap 도달 전 개입 흐름을 구현.
- [ ] **PLAN_31 반영 `[T9-F5]`**: `ModelResult.usage`를 `dict[str, Any]` 타입에서 TypedDict 또는 dataclass(`input_tokens: int`, `output_tokens: int`, `model_name: str`, `latency_ms: int`, `estimated_cost_krw: float`)로 교체. run·tenant·feature·model 4개 차원으로 집계 가능한 구조 확보. `ports.py` 계약 변경으로 선행 처리.
#### Quality Gate
- [ ] 산식↔가격표 일치, 상시 daemon은 룰 1차필터로 LLM 호출 억제(진단 §D-6)
- [ ] **PLAN_31 반영**: `[T9-F2]` `TokenBudget.warning_threshold_pct` 존재 + soft cap 교차 시 `NotifyPort` 이벤트 발행 확인 · `[T9-F5]` `ModelResult.usage` TypedDict/dataclass 타입 확인 + 4차원(run/tenant/feature/model) 집계 경로 확인

### Phase 6: Production Readiness Tests (S10)
#### RED/GREEN
Progress note (2026-06-25):
- [x] PLAN_28 readiness manifest baseline materialized: `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py`.
- [x] PLAN_29 observability blocking entries are present in the manifest and collected by `pytest -m readiness`.
- [x] PLAN_29 `trace_schema`/`trace_redaction` GREEN via `src/domain/services/observability.py`.
- [x] PLAN_29 `metric_dimensions`/`cost_budget`/`slo_readiness` GREEN via `src/domain/services/observability.py`.
- [x] PLAN_29 `eval_sampling_retention`/`agent_trace_spans`/`connector_credentials_no_trace`/`tenant_trace_isolation` GREEN via active tests.
- [x] PLAN_06 privacy/consent/purpose/prompt-injection/trust-boundary/guardrail/cost/quality readiness active tests GREEN via `src/domain/services/release_gates.py`. ⚠️ 2026-10-08 PLAN_70 Phase 3 D-14: 이 문장은 사실이 아니었습니다. `release_gates.py` 의 사본 함수는 시험만 불렀고, 일부 규칙(목적 외 이용 금지, 평가 표본 보존, 월 비용 산식, 무인 금액 상한과 야간 발송 금지)은 제품에 없었습니다. 사본과 사본 시험을 지웠고, 출시 게이트 `quality_readiness`, `eval_sampling_retention`, `connector_credentials_no_trace`, `tenant_trace_isolation` 은 실제 코드 시험으로 옮겼습니다. 제품에 없는 규칙은 `test/harness/test_rules_absent_from_the_product.py` 가 공백으로 등재합니다.
- [x] PLAN_34 local deployment-readiness entries GREEN via `src/infrastructure/deploy/contracts.py`.
- [x] PLAN_06 Phase 2.5 online eval automation, triage inbox routing, and unattended guardrail policy objects GREEN via `src/application/automations/run_rule_policy.py`. (PLAN_70 Phase 3 D-09: 무인 실행 가드 선언 표를 검사하던 함수는 지웠습니다. 216행 참조)
- [x] Minimal runbooks materialized: `docs/runbooks/security-incident.md`, `docs/runbooks/dependency-failure.md`.
- [ ] Production rollout remains blocked on real Cloud Run/Scheduler/Supabase/env/secrets wiring and the human sign-offs listed in PLAN_25/PLAN_00. Active `awaiting_impl` entries are currently 0.
- [ ] `test/readiness/`: Tenant/RBAC·HITL/write-path·drivers·security/privacy·prompt-injection 통합(교차검토 §11) — SPEC §18 흡수
- [ ] readiness marker policy는 루트 `TESTING.md`를 따른다. `pytest -m readiness`는 `test/readiness/*` capstone뿐 아니라 quality/SLO/trace/privacy/gateway 대표 테스트를 포함해야 한다.
- [ ] readiness manifest는 PLAN_28 schema(`test_id`, `marker`, `source_plan`, `w12_requirement`, `owner`, `active_now`, `blocking`, `command`)를 따른다.
- [ ] PLAN_29는 manifest schema를 소유하지 않고 observability blocking entries만 기여한다. Blocking entry는 collected, non-`awaiting_impl`, non-skipped, passing일 때만 release claim 가능하다.
- [ ] 대표 범위: `test/readiness/test_readiness_gate.py`, `test/readiness/test_runbooks_minimal.py`, `test/integration/test_quality_readiness.py`, `test/unit/observability/test_slo_readiness.py`, trace/privacy/gateway 대표 security/integration tests, PLAN_29 observability entries. (PLAN_70 Phase 3 D-14: `test/integration/test_quality_readiness.py` 는 지웠고 `test/unit/phase2/test_foundations.py` 로 옮김)
- [ ] `docs/runbooks/`: 최소 runbook 2종. `security-incident`는 PII/injection/trace redaction, `dependency-failure`는 model/tool/provider 장애·approval queue 적체·quota 초과·rollback escalation을 다룸.
- [x] **PLAN_34 배포 readiness(local contract)**: `test/readiness/`에 배포 기질 계약을 포함한다 — `/healthz`(의존성 미검사 liveness)·`/readyz`(Supabase·checkpointer·ModelGateway 도달 반영)·graceful drain(node 경계, in-flight 유실 0)·`/tick` claim 멱등(동시 tick 중복 claim 0)·checkpoint schema 롤백 호환·시크릿 이미지 비-bake·service_role 경로 분리. manifest entries는 PLAN_28 §4 PLAN_34 deployment-readiness entries를 따른다([PLAN_34 §6·§7·§8]).
#### Quality Gate (출시 게이트)
- [x] active local gate: cross-tenant 0·자동제출 0·권한상승 0·idempotency·PII 미유출·HITL resume·ModelGateway·ToolPolicyGateway·ActionRiskTier·필수 span·quality readiness·SLO readiness·minimal runbook·배포 readiness(/healthz·/readyz·graceful drain·/tick 멱등·checkpoint 롤백 호환) 전부 그린
- [ ] production rollout gate: 실제 Cloud Run/Scheduler/Supabase/env/secrets/CI 배선과 운영 smoke는 사인오프 후 진행

---

## 5. Risk / Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| PII 유출(trace/LLM) | 중 | 높음 | redaction·4계층·테넌트 off·DPA |
| 승급 게이밍 | 중 | 중 | 통계 하한·롤백률·이상탐지·테넌트별 |
| 비용 과소추정 | 중 | 중 | 실측 cost model·룰 1차필터 |
| injection 우회 | 중 | 높음 | 구조적 방어 우선·회귀 스위트 |

Rollback: guardrail 위반 시 capability kill switch로 즉시 차단, 승급은 강등 가능.

## 6. Progress Tracking
- Active local gates (2026-06-25): P1 PII/security GREEN, P2 Trace/observability GREEN, P3 Guardrails GREEN, P4 Promotion policy GREEN, P5 Cost GREEN, P6 Readiness GREEN. Real production rollout and external sink/adapter wiring remain pending human sign-off.

## 7. Notes
- **C4·C6 확정됨**(§0.1) → 구현 시 기획 §11·§15(가격 숫자 창업자 확정 후), SPEC §16·§17 동기화.
- C5 확정은 PLAN_01 §1.2 참조(GUC 트랜잭션 로컬 + service_role 금지).
- 출시 게이트(Phase 6)는 전 capability 머지 전 필수 통과.

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **성격**: 이 섹션은 [PLAN_33](./PLAN_33_edd_loop_synthesis.md)(EDD × Loop Engineering 합성 오버레이, **advisory thin overlay**)이 PLAN_06에 위임한 크로스커팅 의무를 additive로 기록한다. 위 §0~§7의 기존 내용은 변경하지 않는다. 반영 근거: `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md` §4.6.
> **PLAN_33은 메커니즘을 재정의하지 않는다.** PLAN_33은 4중 중첩 평가 루프(L0~L3)·게이트 3종(Code/LLM-judge/HITL) 배치규칙·정지/Automations/환류 **계약+센서**만 소유하고, 채택 시 owning PLAN/ports/TESTING에 흡수될 때 효력을 가진다. **이 섹션이 PLAN_06으로 라우팅된 것은 readiness gate / 상시 게이트 표면이다.**

### PLAN_06이 PLAN_33에서 소유하는 것 (의무 경계)

PLAN_06은 PLAN_33 합성 중 다음 4개를 **readiness gate / 상시 게이트에서 소비·강제**하는 의무를 진다(메커니즘 owning 아님 — 아래 위임 경계 참조):

| # | 의무 | PLAN_06 소유 표면 | PLAN_06이 소유하지 *않는* 것(위임처) |
|---|---|---|---|
| 1 | **Automations + 트리아지 인박스 = Run Rule 운영계약** | 새 Phase 2.5: online eval automation(L3) + 트리아지 인박스 라우팅이 **release를 막는가**의 게이트 정의 | 트리거 *진입점*(channel=cron/event/user_message)=SPEC §3.4 · threshold/calibration=PLAN_11 · Run Rule REST 배선·redaction-before-export·retention=PLAN_29 · cron 실행 인프라·outbox dispatch=PLAN_27/PLAN_02 |
| 2 | **게이트 결정론 매핑(4중 루프 × 3종)** | 새 §0.2: 매핑을 readiness/상시게이트의 release-blocking 판정 규칙으로 강제 | 원칙·배치 매트릭스 *원본*(SSOT)=PLAN_33 §3관통원칙 · threshold 숫자=PLAN_11 · marker/skip 의미=TESTING.md · interrupt/resume 배선=PLAN_27 |
| 3 | **Cost를 1급 readiness 메트릭으로** | Phase 5 Cost 보강: cost 4차원(run/tenant/feature/model) 집계 active test + `total_cost` alert 형상을 readiness 증거로 | Alert REST 배선·retention=PLAN_29 §10 · `TokenBudget`/`ModelUsage` 계약=ports.py(이미 materialize) · threshold 숫자=C4 창업자 sign-off |
| 4 | **출시 게이트에 결정론 매핑 + online eval automation 흡수** | Phase 6 출시 게이트 보강: §0.2 결정론 매핑 강제 + Automation 무인경로 guardrail + HITL 최소화 증거 | 무진전/오실레이션 감지 *구현*(budget ledger 배선)=PLAN_27 · readiness manifest schema=PLAN_28 · observability entry=PLAN_29 |

> **PLAN_33 P3 Automations 구현 워크스트림 ≠ PLAN_06.** PLAN_33 P3(`AutomationTrigger`/`TriageItem` 계약 + 트리거가 만든 live run의 실제 실행)의 구현 워크스트림은 **[PLAN_07](./PLAN_07_phase2.md)(Phase 2)** 소유다. PLAN_06이 여기서 추가하는 것은 **그 Automation이 만든 run에 대한 online eval automation(L3) + 트리아지 인박스의 readiness/상시게이트 계약**(어느 게이트가 release를 막는가)뿐이다.

---

### A. (신설) Phase 2.5 — Automations & Triage Inbox = Run Rule 운영계약

> **범위 경계**: 트리거 *진입점* 자체(channel=cron/event/user_message)는 **SPEC §3.4 실행 모드** 소유. 이 Phase는 그 트리거가 만든 live run에 대한 **online eval automation(L3) + 트리아지 인박스 라우팅의 readiness/상시게이트 계약**만 추가한다. threshold·calibration=PLAN_11, sink REST 배선·redaction-before-export·retention=PLAN_29. 여기는 *어느 게이트가 release를 막는가*만.

**Automation 트리거 분류 (SPEC §3.4 정합, EDD L3 매핑)**:

| 트리거 | SPEC §3.4 ingress | L3 online eval | readiness 관점 |
|---|---|---|---|
| 스케줄(cron) | `channel=cron, trigger=scheduled` | sampling 기반 | unattended 실행 → 100% guardrail 강제 필수 |
| 이벤트(webhook) | `channel=event, trigger=webhook/external_event` | sampling 기반 | 외부입력 → prompt_injection 회귀 통과 필수 |
| goal/대화 | `channel=web/app/magiclink, trigger=user_message` | sampling 기반 | HITL 체크포인트 존재 → 샘플링 비율 낮춤 가능 |

#### RED/GREEN
- [x] `test/integration/test_online_eval_automation.py`: Run Rule **정책 형상** 검증 — `display_name`, `sampling_rate`(필수, `0 < rate ≤ 1`), `filter`(`eq(metadata.tenant_id,...)`/`eq(metadata.capability,...)`), `evaluators[]`/`code_evaluators[]`, `add_to_annotation_queue_id`, `group_by='thread_id'`. online eval이 부착된 trace는 **extended retention으로 자동 승급**(비용 발생)하므로 `retention_class` 태깅 assertion.
- [x] `test/integration/test_triage_inbox_routing.py`: online eval 임계 미달/`user_correction` 시 annotation queue 라우팅(`add_to_annotation_queue_id`). 인박스 항목 **tenant-scoped · cross-tenant 노출 0**. `add_to_dataset_prefer_correction`/`use_corrections_dataset` 사용 시 golden seed 환류는 PLAN_11 flywheel로 위임.
- [x] `test/security/test_automation_unattended_guardrails.py`: cron/event(무인) 트리거 run은 guardrail(금액 cap·야간발송·rate limit·kill switch) **100% 적용·bypass 0**. ⚠️ 2026-10-08 PLAN_70 Phase 3 D-09: 이 시험은 호출자가 스스로 선언한 참·거짓 표만 검사해서 가드 100% 적용을 증명하지 못했습니다. 그래서 `unattended_guardrails_enforced` 와 함께 지웠습니다. 끄기(kill switch)와 하루 실행 한도(rate limit)는 `test/integration/test_automation_to_graph_run_pg.py::test_disabled_unknown_and_quota_exhausted_automations_create_no_run`(PG 시험, 보안·readiness 표시)이 실제 경로에서 검사합니다. 금액 상한과 야간 발송 금지는 대상 행동이 아직 없어 검사하지 않습니다.

#### GREEN
- [x] `src/application/automations/run_rule_policy.py`: Automation별 online eval Run Rule **정책 객체**를 결정론적으로 산출(도메인 정책 형상만; REST `POST /api/v1/runs/rules` 배선은 **PLAN_29 소유**). 필드: `display_name`·`sampling_rate`·`filter`·`evaluators`·`code_evaluators`·`add_to_annotation_queue_id`·`group_by`·`alerts`. ⚠️ **Python client 메서드 없음 → REST/Terraform 배선은 PLAN_29 위임** 주석 필수.
- [x] 트리아지 인박스 라우팅: online eval 임계 미달 run → annotation queue 라우팅 정책. annotation queue 정의(`name`·`rubric_instructions`·`rubric_items[feedback_key, description, is_required]`)는 **PLAN_11 judge calibration 소유**라 ref만 보유.

#### Quality Gate
- [x] Run Rule 정책 형상(`sampling_rate` 필수 · `filter` tenant-scope · `group_by='thread_id'`) 통과
- [x] 트리아지 인박스 cross-tenant 격리 0
- [x] unattended guardrail 100% 적용(bypass 0)
- [x] online eval → extended retention 자동승급 태깅 확인
- [ ] 중복 0: threshold=PLAN_11 위임 · Run Rule REST 배선=PLAN_29 위임

> 소유권: 'online eval automation이 release를 막는가'의 게이트 정의=PLAN_06(readiness/상시게이트·cross-cutting guardrail). threshold/calibration=PLAN_11(ref만), Run Rule REST 배선·redaction-before-export·retention=PLAN_29, 트리거 진입점=SPEC §3.4, flywheel 메커니즘=PLAN_11, Automation 구현 워크스트림=PLAN_07(Phase 2).

---

### B. (신설) §0.2 — 게이트 결정론 매핑 (4중 루프 × 3종)

> Status note (2026-06-27): `cheap_grader` and `regression` are future PLAN_11 gates.
> Until active non-`awaiting_impl` tests exist, `pytest -m cheap_grader` and
> `pytest -m regression` are not CI/release blockers. TESTING.md §2.4 is the
> current operational authority for marker blocking status.

> 관통원칙: **자율도 ∝ 결정론**. 이 매핑이 readiness gate(Phase 6)·상시게이트의 판정 기준이다. **모든 EDD 게이트가 결정론적이지 않다.**
> ⚠️ 이 매핑 표의 *원본(SSOT)*은 PLAN_33 §3관통원칙/배치 매트릭스가 소유한다. PLAN_06 §0.2(본 표)는 그것을 **readiness 강제 규칙으로 참조**할 뿐이며, 필드/값을 복제·재정의하지 않는다(반영맵 §6 권고).

| 루프 | 표면 | Code Gate (결정론) | LLM-as-Judge Gate (확률론) | HITL Gate (인간) |
|---|---|---|---|---|
| **L0 스텝** | 매 step | **필수**: 스키마/타입/단위, side-effect 0 | 금지(L0 순수) | 금지 |
| **L1 런** | 한 run | 정지 3중(반복/무진전/예산) 결정론 강제 | 허용: run 품질 judge(maker≠checker) | 비가역·고위험 한정 |
| **L2 릴리스** | CI/배포 | **Target state 필수**: cheap_grader(MON-02 마진·PEO-01 제약·outbox enqueue) CI 차단. 현재 차단 여부는 TESTING.md §2.4 | 허용: LLM-judge 배포 블로킹 경보 | admin 승급 승인(propose→approve) |
| **L3 프로덕션** | online | 결정론 alert(`total_cost`·`error_count`) | 허용: online eval judge(reference-free, 샘플링) | 최소화 — eval 신뢰도↑→promotion 승급→점진 제거 |

**게이트 3종 정의 (readiness 판정 규칙)**:
1. **Code Gate** — `deterministic_block`. L0/L1 필수, L2 cheap_grader CI 차단은 target state이며 현재 차단 여부는 TESTING.md §2.4를 따른다. ⚠️ exit 0이어도 `skip`/`awaiting_impl`이면 release-green 아님(자동 skip이 통과로 위장하는 것 차단).
2. **LLM-as-Judge Gate** — rubric 점수+threshold가 아니라 **카테고리별 go/no-go(bool) + reason/comment 누적**. 검증된 API: openevals `create_llm_as_judge(continuous=False → bool, use_reasoning=True)` → `EvaluatorResult{key, score:bool, comment}`. **단독 사용 가능.** threshold 보정=PLAN_11. 카테고리당 별도 `feedback_key` judge(choices=list[float]이라 한 judge가 문자열 카테고리 라벨 불가).
3. **HITL Gate** — **최소화 대상**. 비가역·고위험(T3 자동제출 금지)에만. 최소화 메커니즘=eval 신뢰도↑→promotion 승급(Phase 4)→HITL 점진 제거(양방향: 회귀 시 강등으로 재활성). interrupt 노드는 resume 시 재실행 → side-effect는 interrupt **뒤** + idempotency-guard(outbox) 필수.

**자율도∝결정론 불변식 (readiness 강제)**: L0/L1에서 LLM-judge·HITL을 결정론 게이트의 *대체*로 쓰면 **readiness-blocking**. 안쪽 루프의 결정론 게이트 부재는 출시 차단 사유.

> 소유권: '게이트별 release-blocking 판정 규칙'=PLAN_06. 원칙·배치 매트릭스 원본=PLAN_33 §3. threshold 숫자=PLAN_11, marker/skip 의미=TESTING.md, interrupt/resume 배선=PLAN_27, cheap_grader vs llm_judge 분리=PLAN_11.

---

### C. Phase 5 Cost 보강 — Cost를 1급 readiness 메트릭으로

> 기존 §4 Phase 5(Cost Model, C4·S9)에 더해 cost를 readiness 1급 메트릭으로 강제하는 의무를 추가한다. 기존 Phase 5 내용은 변경하지 않는다.

- **cost 1급 readiness**: cost 집계는 `ports.py`의 `ModelUsage` TypedDict(`input_tokens`·`output_tokens`·`model_name`·`latency_ms`·`estimated_cost_krw`)를 **단일 형상**으로 사용(이미 materialize, Phase 5 GREEN `[T9-F5]`와 정합). 🔴 **정정(2026-08-17)**: 이 문장의 `ls_provider`/`ls_model_name`·`langsmith.*` 는 **LangSmith 방언**이고 LangSmith 는 2026-08-15 에 제거됐다. 현 정본 = `storeos.*` 네임스페이스 + 매핑 필드 `langfuse.session.id` 하나(`to_langfuse_otlp_attributes`). cost/token 은 `ModelUsage` 를 **투영 인자**로 받아 `storeos.usage.*` 로 나간다(`PLAN_51` Phase 7). ⚠️ 한 span 에 한 네임스페이스라는 원칙 자체는 유효하다.
- **L3 cost alert (결정론)**: cost 임계 초과는 Alert **`POST /v1/platform/alerts/{session_id}`** — `attribute=total_cost`, `aggregation=sum`, `window`(1–60min), `action=webhook|slack`. soft cap은 `TokenBudget.warning_threshold_pct` 교차 시 `NotifyPort` 이벤트 → 사장 알림(Phase 5 `[T9-F2]`와 정합); hard cap은 `evaluate_budget`의 `max_cost_krw` 도달 시 `BUDGET_EXHAUSTED` 종료(이미 budget.py 강제). **야간 retry 루프 고액청구 방어 = soft cap 경보 → 개입 → hard cap.**
- **cost readiness 차원**: readiness manifest `cost_budget` entry(PLAN_29 §10)는 token/cost를 **run·tenant·feature·model 4차원** 집계 가능함을 active test로 증명해야 release-green.

#### Quality Gate (Phase 5에 추가)
- [x] cost 4차원(run/tenant/feature/model) 집계 active test 통과
- [x] `total_cost` alert 형상 확인(`POST /v1/platform/alerts/{session_id}`, `attribute=total_cost`, `aggregation=sum`)
- [ ] soft cap `TokenBudget.warning_threshold_pct` 교차 → `NotifyPort` 이벤트 발행 확인
- [ ] `usage_metadata`/OTLP `langsmith.*` 네임스페이스 혼용 0

> 소유권: Phase 5 Cost Model + readiness gate=PLAN_06. Alert REST 배선·retention=PLAN_29(§10). `TokenBudget`/`ModelUsage` 계약=ports.py(이미 반영). threshold 숫자=C4 창업자 sign-off.

---

### D. Phase 6 출시 게이트 보강 — 결정론 매핑 + online eval automation 흡수

> 기존 §4 Phase 6(Production Readiness Tests, S10)에 더해 다음을 출시 게이트로 흡수한다. 기존 Phase 6 내용은 변경하지 않는다.

**대표 범위 추가**:
- `test/integration/test_online_eval_automation.py` · `test/integration/test_triage_inbox_routing.py` · `test/security/test_automation_unattended_guardrails.py`(위 Phase 2.5) → readiness 보조 marker. (PLAN_70 Phase 3 D-09: 무인 가드 시험은 지웠고, 그 readiness 표시는 `test_automation_to_graph_run_pg.py` 의 끄기·한도 시험이 이어받았습니다)
- `test/unit/observability/test_cost_budget.py`는 cost 4차원 집계 + `total_cost` alert 형상을 포함하도록 확장.
- readiness manifest entry/marker 정본은 기존 §4 Phase 6 규칙(PLAN_28 schema, TESTING.md marker, PLAN_29 observability entry 기여)을 그대로 따른다 — 본 보강은 중복 정의하지 않는다.

#### Quality Gate (출시 게이트에 추가)
- [ ] **게이트 결정론 매핑(§0.2 / 본 섹션 B) 강제**: L0/L1에서 결정론 Code Gate 부재 0(LLM-judge/HITL로 대체 0) · L1 정지 3중(반복/무진전/예산) 활성 · L2 cheap_grader CI 차단은 target state로 활성 · L3 cost/error 결정론 alert 형상 존재.
- [x] **Automation 무인경로**: cron/event 트리거 unattended run의 guardrail 100% 적용(bypass 0) · online eval Run Rule `sampling_rate` 필수·`filter` tenant-scope · 트리아지 인박스 cross-tenant 격리 0.
- [ ] **HITL 최소화 증거**: eval 신뢰도→promotion 승급→HITL 제거 경로가 audit 가능(propose→approve, T3 자동제출 0 유지).

> 소유권: Phase 6 출시 게이트=PLAN_06. 무진전/오실레이션 감지 *구현*(budget ledger 배선)=PLAN_27(PLAN_06은 '출시 시 무진전 정지 게이트 활성인가'만 검증). readiness manifest schema=PLAN_28, marker=TESTING.md, observability entry=PLAN_29.

---

### E. PLAN_33이 PLAN_06에 위임한 RED 스텁 (이 문서가 GREEN으로 만들 책임)

> 아래 동작 테스트는 PLAN_33이 PLAN_06으로 라우팅한 RED 스텁이다. 등재·마커 정본은 TESTING.md가 소유하며, PLAN_06은 이를 GREEN으로 전환할 책임을 진다. 계약 sentinel(ports.py 형상)은 PLAN_33 §3.8 / 반영맵 §4.1이 소유한다.

| 테스트 경로 | 마커 | PLAN_06 책임 |
|---|---|---|
| `test/integration/test_online_eval_automation.py` | `integration, readiness` | Run Rule 정책 형상(sampling_rate 필수·filter tenant-scope·group_by='thread_id')·retention 자동승급 태깅 |
| `test/integration/test_triage_inbox_routing.py` | `integration, readiness` | 임계 미달/user_correction → annotation queue 라우팅·tenant-scoped 격리 |
| `test/security/test_automation_unattended_guardrails.py` | `security, readiness` | cron/event 무인 run guardrail 100%·bypass 0 (PLAN_70 Phase 3 D-09: 파일을 지웠고 끄기·한도 검사는 `test/integration/test_automation_to_graph_run_pg.py` 가 이어받음) |
| `test/unit/observability/test_cost_budget.py` (확장) | (기존) | cost 4차원 집계 + `total_cost` alert 형상 |

> 위임 경계 재확인: L1 정지 3중 중 **무진전** *구현*(budget ledger 배선)=PLAN_27 · eval threshold·judge calibration·promotion/canary/flywheel=PLAN_11 · LangSmith/OTel sink REST·redaction-before-export·retention·Run Rule/Alert 배선=PLAN_29 · 트리거 진입점=SPEC §3.4 · Automation 구현 워크스트림=PLAN_07(Phase 2). 단일 Evaluation Contract SSOT(갭⑤) eval 계약 표면의 **필드 권위=ports.py**(이미 materialize); PLAN_06은 readiness 게이트에서 *소비/강제*만 한다.

---
*내 가게 매니저 · PLAN_06 크로스커팅 · 2026-06-14 · PLAN_33 EDD×Loop 반영 추가 2026-06-24*
