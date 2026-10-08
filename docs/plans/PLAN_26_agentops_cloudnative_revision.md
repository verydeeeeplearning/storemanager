# 구현 계획 — PLAN_26 Cloud-native AgentOps 개정 Overlay

**My Shop Manager · AgentOps Playbook → SPEC/PLAN 개정 델타**

| 항목 | 내용 |
|---|---|
| 문서 | AgentOps 개정 Overlay / Addendum |
| 상태 | Applied + Reconciled — SPEC/PLAN/TESTING 기준 반영, 잔여 drift는 PLAN_27/PLAN_25 gate에서 추적 |
| 작성일 | 2026-06-18 |
| 입력 | `files (2).zip` — AI Agent Cloud-Native 운영 Playbook Part A, B3~B8 |
| 대상 | 기획서 v1.0, 제품 SPEC v1.0, PLAN_00/01/02/06/08/11/23/25 |
| 성격 | 기존 25개 구현 계획을 대체하지 않는 **문서 개정 델타** |

> 핵심 판단: Playbook은 새 제품 아키텍처를 요구한다기보다, 이미 존재하는 Foundation/Crosscutting 계획에 **운영 계약 이름과 게이트**를 더 명확히 붙인다. 따라서 `PLAN_26`은 새 구현 범위가 아니라 SPEC/PLAN/TESTING 개정 overlay이며, 남은 runtime/orchestration 보정은 `PLAN_27` P0 gate와 `PLAN_25` Gate Ledger가 추적한다.

---

## 0. 결론

### 0.1 채택할 것

| Playbook insight | 반영 방식 |
|---|---|
| Agent run = durable workflow | SPEC §3, PLAN_01에 `Session/Run/Step/Turn/Trace/Span` 용어와 control knobs 보강 |
| Model Gateway 단일 통제점 | PLAN_01 포트 + PLAN_02 LLM/Vision driver 경계 + SPEC §1/§15/§17 반영 |
| Tool Gateway / MCP Proxy | 기존 `policy_hook` + `ApprovalGate`를 `ToolPolicyGateway` 계약으로 명명, 모든 tool call 경유 (2026-10-07 PLAN_70: `ApprovalGate` 포트 삭제) |
| ActionRiskTier | 기존 MutabilityTier와 분리해 `ActionRiskTier R0~R4`로 도입 |
| Trace/eval/quality SLO | PLAN_06 Phase 2/6과 SPEC §15~18 보강 |
| Tenant isolation beyond RLS | PLAN_08 Phase 3 체크리스트 확장 |
| Version/canary/rollback | Phase 1은 rollback checklist, Phase 2는 canary 운영 모델 |
| Runbook/readiness | PLAN_06 readiness gate와 최소 runbook 2종부터 반영 |

### 0.2 채택하지 않거나 Phase 2로 미룰 것

| 항목 | 결정 |
|---|---|
| HPA/KEDA/vLLM/GPU warm pool | Phase 1 범위 제외. 계측 필드와 budget hook만 준비 |
| Full Control Plane, SSO/SCIM | Phase 2 PLAN_08로 유지 |
| Formal SLO error budget + release freeze | Phase 1은 readiness threshold, Phase 2 운영정책으로 승격 |
| Canary 1%→5%→25%→100% | Phase 2 PLAN_11에서 적용. Phase 1 파일럿은 수동 rollout |
| Runbook 전집 | Phase 1은 `security-incident`(PII/injection/trace redaction)와 `dependency-failure`(tool/provider/model 장애, 승인 큐 적체, quota 초과, rollback escalation) 2종만 |

---

## 1. 기존 문서 Coverage와 Gap

| 영역 | 이미 있음 | 부족한 것 | 후속 대상 |
|---|---|---|---|
| Durable execution | PLAN_01 Phase 4/6, outbox/idempotency | run/step/turn 용어, termination reason, budget knobs | SPEC §3, PLAN_01 |
| 권한/승인 | SPEC §4~5, PLAN_01 Phase 5 | 모든 tool call의 gateway 경유, `ActionRiskTier` | SPEC §4~5, PLAN_01 |
| Trace/PII | PLAN_06 4계층 trace | OTel span schema, metric dimension, SPEC §17 충돌 | SPEC §15~17, PLAN_06 |
| Eval/promotion | SPEC §15, PLAN_11 | quality metric, silent wrong answer, canary rollback | PLAN_06, PLAN_11 |
| Multi-tenancy | SPEC §1.4/§7, PLAN_08 | credential, prompt config, budget, eval, cache/queue, trace 격리 | PLAN_08 |
| 운영 모델 | PLAN_25 WBS, readiness gate | runbook, RACI, on-call/escalation, Day-2 cadence | PLAN_06, PLAN_23, Phase 2 |
| 비용 | PLAN_06 cost model | Model Gateway attribution, per-run/user/tenant budget hook | SPEC §15/§17, PLAN_06 |

---

## 2. 즉시 정리할 문서 충돌

| ID | 충돌 | 조치 |
|---|---|---|
| C-01 | SPEC §1.2 “세션당 1 graph run” vs Playbook의 Session/Run 분리 | Session은 사용자 대화 단위, Run은 목표 1회 실행으로 재정의. 한 session에 여러 run 가능 |
| C-02 | SPEC §17 “전 graph run LangSmith trace” vs PLAN_06 “전수 trace 금지 + 4계층 trace” | 전 metric 집계 + 정책 기반 sampled trace + 오류/고위험/저eval eligible run 100% sampling으로 수정. 저장 내용은 redacted metadata/payload ref로 제한 |
| C-03 | SPEC 일부의 C5 결정 대기 표현 vs PLAN_00/01/08의 C5 확정 | C5 확정 문구로 통일 |
| C-04 | `Tier` 용어 충돌 | `MutabilityTier T0~T3`, `AutonomyLevel L0~L4`, `ActionRiskTier R0~R4`로 명명 분리 |
| C-05 | Claude/API 직접 호출 표현 | 모든 LLM/Vision 호출은 `ModelGatewayPort` 경유로 정리 |
| C-06 | 비용/가격 문서 불일치 | 본 PLAN에서는 수정 범위만 지정. 실제 숫자는 기존 C4/GTM 결정 흐름 유지 |

---

## 3. 신규 용어와 계약

### 3.1 Runtime Glossary

| 용어 | 정의 | 필수 식별자 |
|---|---|---|
| Session | 한 사용자의 연속 대화 단위. 여러 run 포함 가능 | `session_id` |
| Run | 하나의 목표를 처리하는 durable workflow 인스턴스 | `run_id`, `trace_id` |
| Step | 오케스트레이터가 인식하는 논리 단계 | `step_id` |
| Turn | LLM 호출 1회 라운드 | `turn_id` |
| Tool call | 외부 기능/API/DB/action 호출 1회 | `tool_call_id` |
| Trace | run의 end-to-end span tree | `trace_id` |
| Span | trace 내부 작업 구간 | `span_id` |

`turn != step`을 SPEC §3에 명시한다. `max-turn`은 LLM 라운드 한도, `step budget`은 workflow 단계 한도다.

### 3.2 Runtime Control Knobs

모든 run은 아래 값을 trace에 남기고 종료 사유를 기록한다.

| Knob | 목적 | 후속 테스트 |
|---|---|---|
| `max_turns` | 무한 LLM loop 차단 | `test/unit/kernel/test_run_budgets.py` (PLAN_44 Phase 3에서 제거, 현재 시험 없음. PLAN_27 CS-6의 2026-10-08 개정 참조) |
| `step_budget` | fan-out 폭주 차단 | 동일 |
| `token_budget` | 비용 폭주 차단 | `test/unit/observability/test_cost_budget.py` |
| `wall_clock_timeout` | 장기 점유 차단 | `test/integration/test_resume_exactly_once.py` 확장 |
| `per_tool_timeout` | 외부 API hang 차단 | `test/unit/drivers/test_base_resilience.py` 확장 |
| `retry_policy` | 일시 장애 복구 | `test/integration/test_outbox_retry.py` |
| `hitl_checkpoint` | 위험 action 승인 | `test/unit/application/test_approval_model.py` (2026-10-07 PLAN_70에서 제거) |

### 3.3 Gateway Contracts

| Gateway | Phase 1 최소 계약 | Phase 2 확장 |
|---|---|---|
| `ModelGatewayPort` | model 호출 단일 경계, token/cost 계측, prompt/model version, eval sampling hook, fallback stub | tenant model allowlist, provider fallback ladder, quota, routing policy |
| `ToolPolicyGateway` | 모든 tool call 경유, permission, schema validation, `ActionRiskTier`, approval, audit | MCP Proxy, tenant tool allowlist, connector credential injection |

---

## 4. SPEC 개정 지도

| 대상 | 조치 | 우선 |
|---|---|---|
| 기획서 §5 개념 아키텍처 | Control Plane / Application Plane 분리 설명 추가. Phase 1은 경량 control plane, Phase 2에서 본격화 | P1 |
| SPEC §1 시스템 아키텍처 | Model Gateway, ToolPolicyGateway, observability/eval pipeline을 토폴로지에 추가 | P0 |
| SPEC §3 Agent Kernel | glossary, `RuntimeIdentity` 확장, control knobs, termination reason 추가 | P0 |
| SPEC §4 Tool 레지스트리 | `ActionRiskTier R0~R4`, 7종 통제, gateway 경유 규칙 추가 | P0 |
| SPEC §5 권한/거버넌스 | approval matrix, R3/R4 승인/멱등/compensation 조건 추가 | P0 |
| SPEC §13 Drivers | connector credential 격리, tenant allowlist, driver/tool `ActionRiskTier` 부여 | P1 |
| SPEC §14 에러 처리 | fallback → degraded mode → explicit failure + escalation 순서 명시 | P1 |
| SPEC §15 운영/계측 | OTel span schema, metric catalog, eval rubric, version fields 추가 | P0 |
| SPEC §16 보안 | trust boundary, guardrail matrix, multi-tenant isolation checklist 확장 | P0 |
| SPEC §17 NFR | trace 문구 충돌 정리, budget/quality readiness threshold 반영 | P0 |
| SPEC §18 수용 기준 | Production Readiness Checklist capstone으로 확장 | P0 |
| 문서개정 설계도 | S11~S18 신규 항목 추가 | P1 |

신규 섹션 후보:

| ID | 제목 | 위치 |
|---|---|---|
| S11 | Control/Application Plane | 기획서 §5, SPEC §1 |
| S12 | Runtime Glossary & Control Knobs | SPEC §3 |
| S13 | Model Gateway & Cost Attribution | SPEC §1/§15/§17 |
| S14 | ToolPolicyGateway & ActionRiskTier | SPEC §4/§5 |
| S15 | Agent Trace Span Schema & Metric Catalog | SPEC §15 |
| S16 | Quality SLO / Readiness Threshold | SPEC §17/§18 |
| S17 | Tenant Isolation Surface Matrix | SPEC §1.4/§16, PLAN_08 |
| S18 | Version Registry / Rollback / Runbooks | SPEC §15/§18, PLAN_06/11 |

---

## 5. PLAN 개정 지도

| 문서 | 후속 수정 |
|---|---|
| PLAN_00 | PLAN_26을 “개정 overlay”로 등록. 25/25 완료 문구는 유지 |
| PLAN_01 | `ModelGatewayPort`, `ToolPolicyGateway`, `ActionRiskTier`, run control knobs, `termination_reason` 추가 |
| PLAN_02 | Vision/LLM 호출이 Model Gateway를 경유하도록 driver 경계 수정 |
| PLAN_06 | trace span schema, metric dimension, quality readiness, minimal runbook, SLO/error-budget 초안 추가 |
| PLAN_08 | credential, prompt config, budget/quota, eval data, trace/cache/queue까지 isolation matrix 확장 |
| PLAN_11 | offline/online eval, silent wrong answer metric, Phase 2 canary/rollback gate 추가 |
| PLAN_23 | 운영 대시보드 후보: run inspector, approval queue, trace/cost/quality view, ActionRiskTier registry |
| PLAN_25 | 일정 재산정 없음. W1/W7/W12 체크리스트만 보강 |

`PLAN_03~05B` capability 문서는 직접 수정하지 않는다. Gateway, guardrail, readiness 계약은 PLAN_01/02/06을 통해 간접 적용한다.

---

## 6. Wave 실행 순서

### Wave 0 — Overlay 등록
- [x] `PLAN_00` 문서 세트 맵에 PLAN_26 추가
- [x] `PLAN_00` 진행 현황에 “추가 개정 overlay” 문구 추가

### Wave 1 — 충돌 정리
- [x] SPEC의 Session/Run 용어 정리
- [x] C5 확정 상태 반영
- [x] SPEC §17 trace 문구를 4계층 trace와 정합
- [x] `Tier` 명명 분리
- [x] LLM 직접 호출 표현 제거

### Wave 2 — Runtime/Gateway 계약
- [x] SPEC §1/§3에 runtime glossary, control knobs, termination reason 추가
- [x] PLAN_01에 `ModelGatewayPort`, `ToolPolicyGateway`, `ActionRiskTier` 포트/VO 추가
- [x] PLAN_02 Vision/LLM driver가 `ModelGatewayPort` 뒤에 놓이도록 수정

### Wave 3 — Security/Observability 게이트
- [x] SPEC §4/§5/§16에 Tool Gateway, trust boundary, guardrail matrix 추가
- [x] PLAN_06에 OTel span schema, metric catalog, eval rubric, quality readiness threshold 추가
- [x] readiness 테스트 이름과 마커 계획 추가

### Wave 4 — Day-2 운영 모델
- [x] PLAN_08에 control plane, tenant quota, noisy-neighbor, full isolation surface 추가
- [x] PLAN_11에 canary/rollback과 online eval sampling 추가
- [x] PLAN_23에 AgentOps 운영 화면 후보 추가

### Wave 5 — 일관성 패스
- [ ] 기획서 v1.1 / SPEC v2.0 개정 시 반영 여부 체크
- [x] PLAN_25 W1/W7/W12 체크리스트 보강
- [ ] Production Readiness Checklist와 TESTING.md 동기화

---

## 7. 테스트/Readiness 추가안

### 7.1 Security

| 테스트 | 목적 |
|---|---|
| `test/security/test_tool_gateway_policy.py` | 등록 tool 전체에 ActionRiskTier, schema, tenant policy, audit 존재 |
| `test/security/test_privileged_actions.py` | R3/R4는 idempotency, dry-run, approval, audit, compensation 없으면 거부 (2026-10-07 PLAN_70에서 제거) |
| `test/security/test_trust_boundary.py` | tool output, MCP description, OKF/review/POS memo가 role/tenant/policy 변경 불가 (PLAN_70 Phase 3 D-14: 지움. 실제 경로는 `test_run_context_authority.py`) |
| `test/security/test_isolation_surfaces.py` | DB, Storage, OKF, search/vector, cache, queue, trace, eval, budget, credential 격리 (PLAN_70 Phase 3 D-14: 지움) |
| `test/security/test_connector_credentials.py` | tenant credential cross-use 차단, secret trace/OKF 미노출, rotation 검증 (PLAN_70 Phase 3 D-14: 지움. 실제 경로는 `test_credential_ref.py`) |

### 7.2 Observability / SRE

| 테스트 | 목적 |
|---|---|
| `test/unit/observability/test_trace_schema.py` | span 종류와 공통 attribute 검증 |
| `test/unit/observability/test_metric_dimensions.py` | tenant/model/tool/prompt/agent/feature dimension 강제 |
| `test/integration/test_eval_sampling_retention.py` | 오류·고비용·저eval eligible run 100% sampling, raw payload 보존 금지, 정상 샘플링 (PLAN_70 Phase 3 D-14: 지움. 이 보존 판정은 제품에 없는 규칙) |
| `test/unit/observability/test_slo_readiness.py` | TTFT, cost/session, task success, hallucination/citation threshold |
| `test/integration/test_degraded_mode.py` | fallback → degraded → explicit failure 경로 (PLAN_70 Phase 3 D-14: 지움) |
| `test/readiness/test_runbooks_minimal.py` | `security-incident`, `dependency-failure` runbook 2종 존재 |

`pyproject.toml`이 strict marker이면 후속 구현 때 `observability`, `sre`, `eval` 마커 등록을 검토한다.

---

## 8. Phase 1 WBS 영향

일정 재산정은 하지 않는다. 반영은 기존 WBS 안에 흡수한다.

| WBS | 흡수 내용 |
|---|---|
| W1.1 포트 계약 | `ModelGatewayPort`, `ToolPolicyGateway`, `ActionRiskTier` 포트/VO 이름 고정 |
| W1.4 Kernel/HITL | run/session/step/turn, control knobs, termination reason |
| W2.2 Vision | `ModelGatewayPort` 경유, token/cost/trace hook |
| W7.2 Trace/Injection | OTel span schema, trust boundary, redaction/sampling |
| W7.3 Guardrails | input/output/tool/HITL matrix, kill switch와 ActionRiskTier 연결 |
| W7.6 Readiness | quality readiness, R3/R4 무승인 실행 0, minimal runbooks |
| W12 출시 게이트 | `pytest -m readiness`가 AgentOps readiness 일부까지 커버 |

Phase 2로 넘길 항목: HPA/KEDA, full control plane, tenant QBR, formal on-call cadence, canary 자동화, 운영 대시보드 full 기능.

---

## 9. Production Readiness Checklist 보강안

후속 SPEC §18 / PLAN_06 Phase 6에 아래를 흡수한다.

- [ ] 모든 run에 `run_id`, `trace_id`, `termination_reason`, budget 소진 여부 기록
- [ ] 모든 LLM/Vision 호출이 `ModelGatewayPort` 경유
- [ ] 모든 tool call이 `ToolPolicyGateway` 경유
- [ ] 모든 tool에 `ActionRiskTier` 부여
- [ ] R3/R4 action은 idempotency, dry-run, approval, audit, compensation 조건 충족 (2026-10-07 PLAN_70: 이를 재던 `privileged.py` 게이트를 삭제했다. 제품 SPEC 의 같은 문장 옆 개정 문단 참조)
- [ ] trust boundary 테스트 통과: untrusted data가 control flow 변경 불가
- [ ] trace redaction default-on, 오류/고비용/저eval run 보존 정책 적용
- [ ] quality readiness: task_success≥0.80, high-risk factual/citation critical failure=0, citation failure≤0.05, user correction≤0.20 and ≤2x baseline, fallback/degraded≤0.15
- [ ] cross-tenant 0: DB 외 Storage/OKF/search/cache/queue/trace/eval/budget/credential 포함
- [ ] `security-incident`, `dependency-failure` 최소 runbook 2종 존재
- [ ] known-good prompt/agent/model/tool version rollback 경로 존재

---

## 10. 리스크

| Risk | 대응 |
|---|---|
| 기존 계획과 중복 문서화 | PLAN_26을 overlay/delta로 제한하고 실제 구현 상세는 PLAN_01/06/08/11에 흡수 |
| Phase 1 과부하 | HPA/KEDA, full control plane, canary 자동화는 Phase 2로 명시 분리 |
| Tier 용어 혼선 | `MutabilityTier`, `AutonomyLevel`, `ActionRiskTier`를 분리 |
| 운영 계약이 테스트로 내려오지 않음 | §7의 테스트 이름을 후속 문서 수정 수용 기준으로 사용 |
| SPEC/PLAN 간 충돌 잔존 | Wave 1을 별도 선행 단계로 둠 |

---

## 11. 다음 액션

1. Wave 1 충돌 정리부터 SPEC/기획서/문서개정 설계도에 반영.
2. Wave 2~3을 PLAN_01/02/06에 흡수해 Phase 1 구현 전에 포트와 readiness gate를 잠근다.
3. Wave 4는 Phase 2 착수 전 PLAN_08/11/23에 반영한다.

---

*PLAN_26 AgentOps Cloud-native 개정 Overlay · 2026-06-18*
