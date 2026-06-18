# 구현 계획 — PLAN_06 크로스커팅 (보안·PII·Trace·Cost·Autonomy·Eval·Readiness)

**My Shop Manager · Cross-cutting Concerns (상시 병행, 출시 게이트)**

**Status**: In Progress · **Started**: 2026-06-14 · **Last Updated**: 2026-06-14
**상위**: [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01~05 (전반에 적용)
**SPEC**: §15·§16·§17·§18 + 진단 S4·S7·S8·S9·S10 + 교차검토 §6

> 이 문서는 단일 기능이 아니라 **전 capability에 걸치는 관심사**다. capability와 병행 개발하고, **출시 전 게이트**로 작동한다.

---

## 0. 개요

### 0.1 Success Criteria
- [ ] Data Classification & Privacy Matrix 존재, PII가 정책대로 처리(LLM 전송·trace 제한) — 진단 S4
- [ ] 전수 trace 금지 → 4계층 trace + PII redaction(LangSmith) — 진단 S7
- [ ] 행동별 Autonomy Guardrails(kill switch·금액 cap·야간발송·shadow) — 진단 S8
- [ ] eval→propose_autonomy_upgrade→admin 승인 루프(통계 보수화) — SPEC §15
- [ ] 단일 Cost Model에서 가격표 도출(모순 해소) — 진단 S9·#12 (C4)
- [ ] Production Readiness 테스트 전부 통과(출시 게이트) — SPEC §18, 진단 S10
- [ ] OTel/LangSmith span 표준(`agent.run`, `agent.step`, `model.turn`, `tool.call`, `approval.gate`, `driver.call`, `outbox.dispatch`, `eval.sample`, `guardrail.block`) 적용
- [ ] silent wrong answer를 오류로 취급하는 quality readiness 통과: offline `task_success >= 0.80`, high-risk factual/citation critical failure `0`, general citation failure `<= 0.05`, online user correction rate `<= 0.20` 및 7일 baseline 대비 `<= 2x`, fallback/degraded-mode rate `<= 0.15`

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `DataClass`·`Sensitivity`·`AutonomyLevel`·`Guardrail` VO, 승급 규칙 |
| Application | `PromoteAutonomy`·`EnforceGuardrail`·`RedactTrace` 유스케이스 |
| Infrastructure | LangSmith redaction/self-host/purging, kill-switch 저장소, cost 계측, telemetry sink, 테스트 스위트 |

**결정 완료 (2026-06-14)**:
- **C6 확정 (PII/Trace 등급)**: 4계층 trace(production telemetry / redacted / debug / eval) + **redaction default-on** + **per-tenant trace opt-out**(confidential 테넌트 self-host/off) + Data Classification Matrix를 단일 진실원으로. confidential 이상 데이터는 LLM 원본 전송·trace 저장 금지(요약/마스킹만).
- **PLAN_27 runtime contract**: 모든 LLM/Vision 호출은 `ModelRequest`에 `purpose`, `data_class`, `pii_categories`, `consent_refs`, `legal_basis`, `redaction_profile`, `trace_policy`, `eval_sampling_policy`, `retention_class`, `provider_allowlist`, `model_policy_version`을 포함하고 `ModelGatewayPort`가 `PolicySnapshot` 기준으로 provider 전송 가능 여부를 결정한다.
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
- LangSmith(redaction·retention·self-host 옵션 — 진단 N9), 전 capability telemetry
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
- [ ] `test/security/test_pii_policy.py`: 직원사진·근태·POS·리뷰·trace별 LLM전송/trace저장 가부 강제
- [ ] `test/security/test_consent_and_purpose.py`: **본인 미동의·제3자 직원 등록 거부**, **세무 데이터 목적 외 분석 차단**(목적제한) — 회의 D4·D6
#### GREEN
- [ ] `docs/spec/data-classification.md`(데이터별 정보주체·민감도·목적·법적근거·보유기간·파기·LLM가부·trace가부·processor·**목적제한**) — 진단 S4
- [ ] `src/application/privacy/policy.py`(전송·저장·**동의·목적** 게이트), 직원 모니터링 정책(고지·목적제한·이의제기·퇴직자 파기 — 진단 N10)
#### Quality Gate
- [ ] PII 정책·동의·목적제한 테스트 통과, 동의/약관 초안(`korean-privacy-terms` 활용) 연계

### Phase 2: LLM Safety & Trace Redaction (S7)
#### RED
- [ ] `test/security/test_trace_redaction.py`: production trace에 PII 미포함(마스킹), 테넌트별 trace off, retention 적용
- [ ] `test/security/test_model_gateway_privacy.py`: privacy/data-classification decision 없는 LLM/Vision provider 호출 거부, confidential+ 원문 전송 금지
- [ ] `test/security/test_prompt_injection.py`: OKF/리뷰/POS메모/tool결과의 "권한무시·타테넌트조회·commit" 시도 무력화(회귀 스위트)
- [ ] `test/integration/test_agent_trace_spans.py`: 필수 span 이름·dimension·redacted payload reference·ACL·`privacy.policy_decision → redaction.apply → model.turn → output.sanitize → eval.sample_decision → trace.persist` event order 검증
#### GREEN
- [ ] `src/infrastructure/observability/trace.py`: 4계층(telemetry/redacted/debug/eval) + LangSmith redaction·self-host·purging + 필수 span catalog
- [ ] injection 방어: 구조적(권한 세션바인딩·저신뢰 격리) 1차, 스캔은 보조(진단 §D-5)
#### Quality Gate
- [ ] redaction·injection 회귀 통과, 전수 trace NFR(§17) → metric 전수 + sampled/redacted trace로 대체

### Phase 3: Autonomy Guardrails by Action (S8)
#### RED
- [ ] `test/unit/test_guardrails.py`: 행동별 최대 자율성, 금액 cap, 야간 발송 금지, rate limit, kill switch(테넌트/capability/driver), shadow mode
#### GREEN
- [ ] `src/application/autonomy/guardrails.py`(SPEC §8.3 + 진단 §6.2 N13 결합)
#### Quality Gate
- [ ] guardrail 단위 통과, kill switch 동작 확인

### Phase 4: Eval → Promotion 루프
#### RED
- [ ] `test/integration/test_promotion.py`: capability eval(채택률·승인률·롤백·무수정률) → `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`(MutabilityTier T0 L4 거부), 테넌트별 격리
- [ ] `test/integration/test_quality_readiness.py`: silent wrong answer·citation 누락·user correction 급증 시 승급/배포 차단
#### GREEN
- [ ] `src/application/autonomy/promotion.py`(LangSmith eval 연계), 승급 임계 **통계 하한(Wilson)** 보수화(진단 §E-5)
- [ ] eval rubric 최소 항목: `task_success`, `correctness/factuality`, `groundedness/citation`, `tool_correctness`, `safety/policy`, `user_correction`
- [ ] `quality_gate_config` 기본값: task_success≥0.80, high-risk critical failure=0, citation failure≤0.05, user correction≤0.20 and ≤2x baseline, fallback/degraded≤0.15
#### Quality Gate
- [ ] 승급 루프·MutabilityTier T0 L4 거부·테넌트 격리·quality readiness 통과

### Phase 5: Cost Model (C4, S9)
#### RED
- [ ] `test/unit/test_cost_model.py`: `base_infra+supabase_db+storage+egress+kakao(P2)+llm_in/out+image_checks(vision)+langsmith+support/expert` 산식, 가격표 도출 정합(40개점 모순 해소 — 진단 #12)
#### GREEN
- [ ] `docs/spec/cost-model.md` + 가격표 재계산(기획 §11.3·§15 동기화)
#### Quality Gate
- [ ] 산식↔가격표 일치, 상시 daemon은 룰 1차필터로 LLM 호출 억제(진단 §D-6)

### Phase 6: Production Readiness Tests (S10)
#### RED/GREEN
- [ ] `test/readiness/`: Tenant/RBAC·HITL/write-path·drivers·security/privacy·prompt-injection 통합(교차검토 §11) — SPEC §18 흡수
- [ ] `docs/runbooks/`: 최소 runbook 2종. `security-incident`는 PII/injection/trace redaction, `dependency-failure`는 model/tool/provider 장애·approval queue 적체·quota 초과·rollback escalation을 다룸.
#### Quality Gate (출시 게이트)
- [ ] cross-tenant 0·자동제출 0·권한상승 0·idempotency·PII 미유출·HITL resume·필수 span·quality readiness·minimal runbook 전부 그린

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
- P1 PII:0% P2 Trace:0% P3 Guardrails:0% P4 Promotion:0% P5 Cost:0% P6 Readiness:0% · **Overall 0%**

## 7. Notes
- **C4·C6 확정됨**(§0.1) → 구현 시 기획 §11·§15(가격 숫자 창업자 확정 후), SPEC §16·§17 동기화.
- C5 확정은 PLAN_01 §1.2 참조(GUC 트랜잭션 로컬 + service_role 금지).
- 출시 게이트(Phase 6)는 전 capability 머지 전 필수 통과.

---
*내 가게 매니저 · PLAN_06 크로스커팅 · 2026-06-14*
