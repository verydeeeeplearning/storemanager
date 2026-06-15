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

---

## 1. Architecture Decisions
| Layer | Components |
|---|---|
| Domain | `DataClass`·`Sensitivity`·`AutonomyLevel`·`Guardrail` VO, 승급 규칙 |
| Application | `PromoteAutonomy`·`EnforceGuardrail`·`RedactTrace` 유스케이스 |
| Infrastructure | LangSmith redaction/self-host/purging, kill-switch 저장소, cost 계측, telemetry sink, 테스트 스위트 |

**결정 완료 (2026-06-14)**:
- **C6 확정 (PII/Trace 등급)**: 4계층 trace(production telemetry / redacted / debug / eval) + **redaction default-on** + **per-tenant trace opt-out**(confidential 테넌트 self-host/off) + Data Classification Matrix를 단일 진실원으로. confidential 이상 데이터는 LLM 원본 전송·trace 저장 금지(요약/마스킹만).
- **C4 확정 (비용 모델)**: §5 cost 산식 채택. 가격 구조 = **"본사 기본료 + 지점당 단가"** 투명화, **MRR을 동일 산식에서 도출**(40개점 모순 해소). ⚠️ **실제 가격 포인트(금액)는 창업자 sign-off 필요** — 본 문서는 산식·구조 확정, 숫자는 GTM 결정.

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
| Readiness | RLS·HITL·driver·injection·privacy·observability 통합(§18) |

## 4. Implementation Phases

### Phase 1: Data Classification & Privacy Matrix (C6)
#### RED
- [ ] `test/security/test_pii_policy.py`: 직원사진·근태·POS·리뷰·trace별 LLM전송/trace저장 가부 강제
#### GREEN
- [ ] `docs/spec/data-classification.md`(데이터별 정보주체·민감도·목적·법적근거·보유기간·파기·LLM가부·trace가부·processor) — 진단 S4
- [ ] `src/application/privacy/policy.py`(전송·저장 게이트), 직원 모니터링 정책(고지·목적제한·이의제기·퇴직자 파기 — 진단 N10)
#### Quality Gate
- [ ] PII 정책 테스트 통과, 동의/약관 초안(`korean-privacy-terms` 활용) 연계

### Phase 2: LLM Safety & Trace Redaction (S7)
#### RED
- [ ] `test/security/test_trace_redaction.py`: production trace에 PII 미포함(마스킹), 테넌트별 trace off, retention 적용
- [ ] `test/security/test_prompt_injection.py`: OKF/리뷰/POS메모/tool결과의 "권한무시·타테넌트조회·commit" 시도 무력화(회귀 스위트)
#### GREEN
- [ ] `src/infrastructure/observability/trace.py`: 4계층(telemetry/redacted/debug/eval) + LangSmith redaction·self-host·purging
- [ ] injection 방어: 구조적(권한 세션바인딩·저신뢰 격리) 1차, 스캔은 보조(진단 §D-5)
#### Quality Gate
- [ ] redaction·injection 회귀 통과, 전수 trace NFR(§17) → 4계층으로 대체

### Phase 3: Autonomy Guardrails by Action (S8)
#### RED
- [ ] `test/unit/test_guardrails.py`: 행동별 최대 자율성, 금액 cap, 야간 발송 금지, rate limit, kill switch(테넌트/capability/driver), shadow mode
#### GREEN
- [ ] `src/application/autonomy/guardrails.py`(SPEC §8.3 + 진단 §6.2 N13 결합)
#### Quality Gate
- [ ] guardrail 단위 통과, kill switch 동작 확인

### Phase 4: Eval → Promotion 루프
#### RED
- [ ] `test/integration/test_promotion.py`: capability eval(채택률·승인률·롤백·무수정률) → `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`(Tier 0 L4 거부), 테넌트별 격리
#### GREEN
- [ ] `src/application/autonomy/promotion.py`(LangSmith eval 연계), 승급 임계 **통계 하한(Wilson)** 보수화(진단 §E-5)
#### Quality Gate
- [ ] 승급 루프·Tier 0 L4 거부·테넌트 격리 통과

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
#### Quality Gate (출시 게이트)
- [ ] cross-tenant 0·자동제출 0·권한상승 0·idempotency·PII 미유출·HITL resume 전부 그린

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
