# 구현 계획 — PLAN_33 EDD × Loop Engineering 합성 오버레이

| 항목 | 내용 |
|---|---|
| 문서 | PLAN_33 EDD(Evaluation Driven Development) × Loop Engineering 합성 오버레이 |
| doc_status | Proposed Overlay |
| implementation_status | In Progress (P0 계약 표면 착수) |
| 작성일 | 2026-06-24 |
| 입력 | `docs/심층 리서치 Agent 개발 방법론에서 Evaluation Driven Development.md`(EDD 5계층·offline/online·flywheel) + Loop Engineering Playbook(정지 3중·maker≠checker·6요소) + LangSmith 공식문서 라이브 검증 |
| 상세 반영맵 | `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md` (10개 문서 change-set 전문) |
| 성격 | PLAN_11/27/29/06을 **대체하지 않는** thin overlay. 평가를 다층 불변식으로 **배치**하고, 단일 Evaluation Contract SSOT·정지/Automations/환류 **계약+센서**만 소유한다 |

> **Verdict.** EDD와 Loop Engineering은 이미 레포에 분산 존재한다(`grader.py` confidence 게이트, `budget.py` 정지, `subagent.py` maker/checker, `ports.py` eval 계약 6종, `ObservabilityEnvelope`, PLAN_11 flywheel 설계, kernel `interrupt/resume`). PLAN_33은 이것들을 **하나의 다층 불변식 체계로 합성**하고 5개 갭을 닫는 thin overlay다. 메커니즘(임계값·상태머신·sink·readiness)은 owning PLAN에 위임한다.

---

## 0. 관통 원칙 & 소유권 위임

### 0.1 3 관통원칙 (문서 전체에 적용)

1. **외부 강제(External Enforcement)** — 종료·안전은 런타임이 코드로 강제한다(프롬프트 아님). SPEC §5.1.
2. **평가 = 다층 불변식** — 단일 게이트가 아니라 L0~L3 중첩. 한 번 통과한 변경도 매 스텝·매 런에서 계속 검증.
3. **자율도 ∝ 결정론** — 안쪽 루프(L0/L1)일수록 결정론 Code Gate 필수, 바깥(L2/L3)일수록 LLM-judge/HITL 허용.

### 0.2 소유권 위임표 (침범 방지 기준)

| 영역 | 소유 | PLAN_33의 역할 |
|---|---|---|
| eval 임계값·judge calibration·promotion/canary/rollback·golden flywheel **메커니즘** | PLAN_11 | flywheel **바인딩**·게이트 배치만 |
| 런타임 상태머신·정지 강제 **배선**·budget ledger | PLAN_27 | 무진전 정지 사유 **계약 추가**만 |
| LangSmith/OTel **sink 운영**·redaction/retention·Run Rule/Alert REST | PLAN_29 | online eval·trace→dataset **운영 위임**, join key만 |
| readiness gate·상시 게이트 | PLAN_06 | L2/L3 게이트를 readiness에 **편입 위임** |
| 계약 권위 | SPEC / `ports.py` | 신규 VO/Protocol을 `ports.py`에 materialize |
| 테스트 경로·마커 | TESTING.md | RED 경로·마커 등재 위임 |

---

## 1. Success Criteria

- [ ] 4중 중첩 평가 루프(L0 스텝/L1 런/L2 릴리스/L3 프로덕션)가 단일 `EvaluationContract`로 선언된다(배치 SSOT).
- [ ] 게이트 3종(Code/LLM-Judge/HITL)이 typed enum(`GateType`·`EnforcementMode`)으로 고정되고, L0/L1 결정론 의무가 코드 센서로 강제된다.
- [ ] LLM-Judge 게이트는 rubric 점수가 아니라 **카테고리별 go/no-go(bool) + 사유(reason) 누적**(`JudgeVerdict`)으로 산출된다.
- [ ] HITL은 비가역·고위험에만 배치되고, promotion 승급으로 **점진 제거**된다(최소화).
- [ ] 정지 3중의 빠진 축인 **무진전/오실레이션 감지**(`detect_no_progress` + `NO_PROGRESS`/`STALLED`)가 외부 강제된다.
- [ ] **Automations**(스케줄/이벤트/goal 트리거) + 트리아지 인박스 계약이 존재한다.
- [ ] **실패→golden dataset 환류**(improver/inward-promotion, `FeedbackFlywheelEntry`)가 "traces are not automatically datasets" 불변식과 함께 계약화된다.
- [ ] LangSmith는 main agent tracing **SINK 전용**으로 배선되고(게이트 결정은 로컬 코드), 공식 검증 API만 사용한다.

---

## 2. Architecture — 4중 루프 × 3종 게이트 배치 매트릭스

| loop_level | 트리거 | 필수 게이트 | maker≠checker | 결정론 | 위임처 |
|---|---|---|---|---|---|
| **L0 스텝** | 매 plan→execute→verify | Code(스키마/타입/단위·side-effect 0) | n/a | **필수** | PLAN_27(상태머신) |
| **L1 런** | 트리거→done 트라젝토리 | Code + (선택)LLM-judge | **필수** | 권장 | PLAN_27(정지)·§5 P2 |
| **L2 릴리스** | PR/배포 | offline eval + CI 품질게이트 | 필수 | 혼합 | PLAN_11(threshold)·PLAN_06 |
| **L3 프로덕션** | 라이브 트래픽 | online eval + trace + HITL 체크포인트 | 필수 | judge/HITL 허용 | PLAN_29(sink)·PLAN_11(promotion) |

### 게이트 배치 결정표 (자율도∝결정론)

| loop | code | llm_judge | hitl |
|---|---|---|---|
| L0 | 필수 | 금지 | 금지 |
| L1 | 필수 | 허용(품질) | 금지(정지만) |
| L2 | 필수 | 허용 | R3/R4 배포 승인만 |
| L3 | 필수 | 권장 | 비가역만, 승급 시 제거 |

### 단일 Evaluation Contract SSOT — 3층 분리

| 층 | 무엇 | 위치(권위) |
|---|---|---|
| 필드 권위 | eval 계약 dataclass 형상 | `src/domain/interfaces/ports.py` |
| 임계·calibration·promotion 값 | judge threshold, 승급 임계 | PLAN_11 §8 |
| 배치 SSOT | capability × loop_level의 gate_kind | **PLAN_33 §3 P0** (`EvaluationContract`, 참조 바인딩만) |

> 단일 문서 SSOT는 채택하지 않는다(필드를 PLAN_33이 새로 정의하면 PLAN_11 §8 Field SSOT와 충돌). `EvaluationContract`는 `*_ref`만 보유한다.

---

## 3. 결정 사항 (착수 기준 — Q1/Q2/Q7 확정)

- **Q1 (TerminationReason)** → **2종 채택**: `NO_PROGRESS`("무진전" — N스텝 연속 진전 없음) + `STALLED`("오실레이션" — 동일 state/action 반복). `ports.py`가 vocabulary 단일 권위. EDD 관측상 두 실패 시그니처를 별도 flywheel 라벨로 구분하는 이점 > enum 비대 비용. (반영맵 §4.1 PORTS-EDD-01 기준안.)
- **Q2 (중복 계약)** → **`ports.py` 권위로 병합**: `JudgeVerdict`는 run 결박 보존(`{verdict, category, reason, evaluator_version, run_id, trace_id}`), `EvaluationContract`/`EvalLayerSpec` 중첩 구조 채택(`EvalContractBinding` 흡수), `TriggerSpec`/`Automation`/`AutomationInbox` 채택(`AutomationTrigger`/`TriageItem` 흡수), `FeedbackFlywheelEntry`는 3단계 게이트 플래그 + `promotion_status` 병합.
- **Q7 (Automations 소유)** → 계약은 `ports.py` Phase 1, **구현 워크스트림은 PLAN_07(Phase 2)**. MVP=schedule/event, goal 트리거=Phase 2 fail-closed.

---

## 4. Phases

> 빌드 순서(반영맵 §7): `ports.py`(+pyproject 마커) → SPEC → TESTING → PLAN_33 → (PLAN_27/29/11/06/01 병렬) → PLAN_00 등재. 단일 PR 동기화: `ports.py` ↔ `test_runtime_contracts.py` ↔ TESTING.md.

### Phase P0 — 단일 Evaluation Contract SSOT (계약 표면)
**Goal**: 4중 루프 배치를 단일 계약으로 선언. **Status**: In Progress.

- **RED/sentinel** (`test/unit/domain/test_runtime_contracts.py`, non-awaiting GREEN):
  `GateType`·`EnforcementMode`·`JudgeVerdict`·`EvalLayerSpec`·`EvaluationContract`·`FeedbackFlywheelEntry`·`TriggerKind`·`TriggerSpec`·`Automation`·`AutomationInbox`의 exact-field/enum parity + `TerminationReason` exact-value에 `no_progress`/`stalled` 추가.
- **GREEN**: `ports.py`에 위 계약 materialize(`EvalLoopLevel` Literal 포함). `EvaluationContract`는 `EvalRubricRegistry`·`HoldoutDatasetRef.sha_ref`를 `*_ref`로 참조만.
- **Gate**: `pytest -m "not awaiting_impl"` GREEN, ruff/mypy clean, PLAN_11 §8 필드 SSOT 충돌 0.

### Phase P1 — 게이트 3종 배치규칙
**Goal**: '모든 EDD 게이트가 결정론적이지 않다'를 코드로 고정.

- LLM-Judge = 카테고리별 go/no-go + 사유(`JudgeVerdict`). 검증 API: openevals `create_llm_as_judge(continuous=False, use_reasoning=True)` → `EvaluatorResult{key, score:bool, comment}`, 또는 자작 `model.with_structured_output(Grade{reasoning, is_correct})`. **카테고리당 별도 `feedback_key`**(openevals `choices=list[float]` 제약). maker≠checker = judge 별도 child run(`t.trace_feedback()`).
- HITL 최소화 = 비가역(R3/R4)에만. eval 신뢰도↑→promotion(PLAN_11)→해당 카테고리 HITL을 `gate_kind='hitl'→'llm_judge'`로 강등 제안(propose-only).
- **RED**: `test/security/test_gate_placement.py`(`security, awaiting_impl('PLAN_33 P1')`) — ① L0/L1 binding `gate_kind='code'` 아니면 거부 ② JudgeVerdict는 bool(연속값 거부) ③ judge run_id≠maker run_id ④ HITL은 R3/R4만.
- **Gate**: `pytest -m security` 인벤토리 등재, PLAN_11 threshold 침범 0.

### Phase P2 — 무진전/오실레이션 정지 (정지 3중의 빠진 축)
**Goal**: `budget.py`는 turn/step/token/cost/wall-clock(예산축)만 강제 → 무진전·오실레이션 축 보완.

- **신규 순수 도메인**(`src/domain/services/progress.py`, budget.py와 동일 레이어·무의존): `ProgressSignal{state_fingerprint, step_index}` + `detect_no_progress(history, *, max_repeats=3, oscillation_window=4) -> TerminationReason | None`. fingerprint는 state/decision(raw text 아님 — LangSmith replay 재실행 검증).
- **RED/GREEN**: `test/unit/domain/test_progress.py`(non-awaiting 순수 도메인) — 동일 fingerprint 반복→NO_PROGRESS, A-B-A-B→STALLED, 진전 있으면 None.
- **위임**: 상태머신 CAS 전이는 PLAN_27 §4.2(`test/integration/test_runtime_state_machine.py`에 케이스 추가 제안). PLAN_33은 사유 계약 + 순수 판정만.

### Phase P3 — Automations 트리거 + 트리아지 인박스
**Goal**: 갭④ — 스케줄/이벤트/goal 트리거 + 트리아지 인박스 계약(현재 없음).

- `TriggerKind`·`TriggerSpec`(`policy_snapshot_ref` carry로 replay 일관)·`Automation`(`max_action_risk_tier`로 R3+ HITL 의무)·`AutomationInbox` Protocol. online eval 부착은 LangSmith Run Rule(`POST /api/v1/runs/rules`, **REST/Terraform만** — Python client 없음, PLAN_29 배선).
- **RED**: `test/unit/domain/test_automation_contracts.py`(sentinel) + `test/security/test_triage_routing.py`(`security, awaiting_impl`) — R3/R4 자동 commit 거부(자동제출금지 T3), cron identity `auth_type='platform_service_account'`, low-eval→human_review.
- **위임**: cron 실행·이벤트버스·인박스 UI = infrastructure/PLAN_07. 자동제출금지 = 기존 `test/security`.

### Phase P4 — 실패→golden dataset 환류 플라이휠 바인딩 (improver)
**Goal**: 갭②③ — eval 활성화 + inward-promotion(L3실패→L2데이터셋→L1검사→L0스텝).

- `FeedbackFlywheelEntry`(merged: `source_run_id, target_dataset_ref, inputs_ref, outputs_ref, correction_ref, sme_approved, redaction_applied, assertion_eval_passed, promotion_status`). 파이프라인: `create_feedback(correction=)` → Run Rule `add_to_dataset_prefer_correction` → SME 교정 → **명시적** `list_runs(error=False)→create_dataset→create_example(s)` → 다음 L2 `evaluate(as_of=고정tag)`. **"traces are not automatically datasets"** 3단계 게이트(sme_approved·redaction_applied·assertion_eval_passed) 코드 강제.
- **RED**: `test/harness/test_inward_promotion_invariant.py`(always-green 센서) — 3단계 미통과 trace의 dataset 편입 거부.
- **위임**: candidate→promoted 승급 임계·동작 = PLAN_11(golden flywheel). list_runs/create_example 배선 = PLAN_29.

---

## 5. RED 인벤토리 (TESTING.md 편입)

| 테스트 | 마커 | Phase | 상태 |
|---|---|---|---|
| `test/unit/domain/test_runtime_contracts.py::test_edd_loop_synthesis_contracts_match_plan_33` | (none, GREEN sentinel) | P0 | ✅ GREEN |
| `test/unit/domain/test_gate_placement.py` | (none, GREEN) | P1 | ✅ GREEN (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `test/unit/domain/test_progress.py` | (none, GREEN) | P2 | ✅ GREEN (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `test/unit/domain/test_automation.py` | (none, GREEN) | P3 | ✅ GREEN |
| `test/harness/test_inward_promotion_invariant.py` | (always-green 센서) | P4 | ✅ GREEN (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `test/security/test_gate_placement_runtime.py` | security, awaiting_impl | P1→PLAN_27 | ✅ GREEN (2026-10-08 확인: security 표시 시험 2개, awaiting_impl 아님) |
| `test/security/test_triage_routing.py` | security, awaiting_impl | P3→PLAN_07 | 🔴 RED |
| `test/integration/test_runtime_state_machine.py::test_no_progress_detection_terminates_run` | integration, awaiting_impl | P2→PLAN_27 | 🔴 RED |
| `test/evals/{capability,regression,golden}/` | cheap_grader·llm_judge·capability·regression | P1/P4(PLAN_11) | 마커 등록됨, 미생성 |

도메인 서비스(순수, ports+stdlib만): `src/domain/services/{gate_placement,progress,automation,flywheel}.py`.

> **2026-10-08 PLAN_70 개정.** 위 네 파일 중 gate_placement.py, progress.py, flywheel.py는 PLAN_70 Phase 2에서 삭제했습니다. 현재 남은 파일은 automation.py뿐입니다.

---

## 6. Risk / Rollback

| Risk | P | I | Mitigation |
|---|---|---|---|
| PLAN_11/27/29 메커니즘 중복 소유 | 중 | 높음 | §0.2 위임표 + 각 계약 `*_ref`/플래그만 보유(메커니즘 미보유) |
| 계약 형상 미확정으로 잦은 변경 | 중 | 중 | 단일 PR 동기화(ports↔sentinel↔TESTING), 동작 테스트는 awaiting_impl 유지 |
| judge 게이밍(go/no-go 무성의) | 중 | 중 | maker≠checker + reason 누적 + PLAN_11 calibration(disagreement) |
| HITL 과배치로 리소스 폭증 | 중 | 중 | 비가역만 + promotion 강등으로 점진 제거(양방향) |
| LangSmith API 버전 변동 | 중 | 중 | 착수 시 context7/공식docs 라이브 재검증(반영맵 §5·§8 Q14) |

**Rollback**: 각 Phase 계약은 additive — 제거 시 `ports.py` 신규 심볼 + sentinel 단언 + TESTING 항목을 한 PR로 되돌린다(`grader.py`/`budget.py` 기존 로직 미수정).

---

## 7. Progress

> **2026-10-07 PLAN_70 개정.** 아래 P0~P4 중 소비자가 없던 코드를 삭제했다. 계약 타입 `GateType`, `EnforcementMode`, `EvalLayerSpec`, `EvalLoopLevel`, `EvaluationContract`, `AutomationInbox`(P0, P1, P3), 순수 도메인 함수 `gate_placement.validate_gate_placement`(P1), `progress.detect_no_progress`와 `ProgressSignal`(P2), `flywheel.is_promotable`, `assert_promotion_consistency`(P4)와 그 시험 `test_gate_placement.py`, `test_progress.py`, `test_inward_promotion_invariant.py`가 해당한다. 남는 것은 `JudgeVerdict`, `FeedbackFlywheelEntry`, `TriggerKind`, `TriggerSpec`, `Automation`, `TerminationReason.NO_PROGRESS`·`STALLED`, `automation.validate_automation`·`decide_triage_route`다. 따라서 아래 P1, P2, P4의 'GREEN'은 삭제된 코드에 대한 기록이며 현재 코드의 상태가 아니다.

- **P0** 계약 표면 ✅ GREEN (ports.py 10계약 + TerminationReason 2종 + sentinel)
- **P1** 게이트 배치규칙 ✅ GREEN (`gate_placement.validate_gate_placement`) · 런타임 강제 🔴 RED→PLAN_27 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **P2** 무진전/오실레이션 ✅ GREEN (`progress.detect_no_progress`) · CAS 전이 🔴 RED→PLAN_27 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- **P3** Automations/트리아지 ✅ GREEN (`automation.validate_automation`·`decide_triage_route`) · 인박스 런타임 🔴 RED→PLAN_07
- **P4** 환류 불변식 ✅ GREEN (`flywheel.is_promotable`·always-green 센서) · 승급 메커니즘 → PLAN_11 (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)
- Overall: PLAN_33 소유분(계약·센서·배치규칙) **GREEN 완료**, 런타임 메커니즘은 owning PLAN 위임 추적(RED). 게이트: ruff/mypy/pytest not-awaiting/security 전부 통과.

## 8. Notes & 미결정 (반영맵 §8)

- **Q3** JudgeVerdict ↔ JudgeCalibrationReport 경계: `judge_disagreement_threshold`를 bool 불일치율(judge vs SME)로 재정의(PLAN_11 §7).
- **Q4** 필수 카테고리 집합 SSOT: 게이트 차단 카테고리를 `EvalRubricRegistry` 필드로 둘지 별도 정책 레코드로 둘지.
- **Q5** `loop_level` 어휘(`L0_step`~`L3_production`)를 SPEC §15/§18에 정식 정의할지.
- **Q11** progress fingerprint 구체 필드(run_state_projection 부분집합) = PLAN_01 P4 Kernel 착수 시 확정.
- **Q12/Q13** deterministic replay용 seed/temperature 핀·reversibility 판정 소스 = PLAN_27.

---
*PLAN_33 EDD×Loop 합성 오버레이 · 2026-06-24 · 상세 change-set은 `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md`*
