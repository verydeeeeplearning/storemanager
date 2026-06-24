# EDD × Loop Engineering — PLAN/SPEC 반영 맵 (2026-06-24)

> 본 문서는 워크플로우 산출물(10개 대상 문서별 change-set + 교차검증)을 **하나의 정밀 반영 맵**으로 조립한 것이다.
> 입력: `tasks/waxa0d06k.output` (`result.drafts` 10개 + `result.critique`).
> ⚠️ **데이터 주의**: 워크플로우의 `critique` 필드는 캡처 시점에 `"완료."` 한 줄로만 기록되어 구조화된 교차검증 본문이 보존되지 않았다(critique agent는 298초·8 tool calls·181K 토큰을 돌았으나 resultPreview도 `"완료."`). 따라서 **§6 교차검증은 각 draft의 `ownership_note`·검증된 LangSmith API 규칙·프롬프트 설계결정으로부터 재구성**한 것이며, 누락된 critique 원문은 §6 서두에 명시한다. drafts 10개의 `content`는 손실 없이 보존했다.

---

## 0. 이 문서의 목적과 사용법

### 0.1 무엇을 — 왜 — 어떻게

- **무엇을**: "내 가게 매니저(Store OS)" 레포에 **EDD(Evaluation Driven Development) × Loop Engineering** 합성 파이프라인을 적용하기 위해, 기존 PLAN/SPEC/ports.py/TESTING 문서에 **무엇을 어떻게 반영할지**를 문서별로 정리한 "반영 맵"이다. 신설 문서 **PLAN_33**(thin overlay)을 정점으로, 5개 갭을 각 소유 PLAN으로 라우팅한다.
- **왜**: 평가(eval)와 정지(termination)는 현재 레포에 분산 존재한다(grader.py confidence 게이트, budget.py 정지, subagent.py maker/checker, ports.py eval 6종, ObservabilityEnvelope, PLAN_11 flywheel 설계). 이를 **하나의 다층 불변식 체계**로 합성하고 5개 갭을 닫아야 EDD가 "프롬프트 권고"가 아니라 "코드/테스트 강제"가 된다(SPEC §5.1 외부강제).
- **어떻게**: 메커니즘은 재정의하지 않고 **owning PLAN에 위임**한다. PLAN_33은 배치규칙·정지/Automations/환류 **계약+센서**만 소유한다.

### 0.2 반영 순서 요약 (상세는 §7)

1. **ports.py** (계약 표면 먼저 — 신규 7계약 + TerminationReason 확장) → 2. **SPEC** (행동계약 최상위) → 3. **TESTING.md** (RED 인벤토리·마커) → 4. **PLAN_33 신설** → 5. **PLAN_27 / PLAN_29 / PLAN_11 / PLAN_06** (메커니즘 owning PLAN) → 6. **PLAN_00** (레지스트리 등재). 단일 PR 동기화 규약(HARNESS_PROTOCOL §5): ports.py ↔ test_runtime_contracts.py ↔ TESTING.md는 항상 한 PR.

---

## 1. 핵심 설계 결정 요약

### 1.1 4중 중첩 평가 루프 (L0~L3)

| 루프 | 단위 | 트리거 | 주 게이트 | side-effect | 결정론 |
|---|---|---|---|---|---|
| **L0 스텝** | plan→execute→verify 1회 | 매 스텝 | Code Gate(스키마/타입/단위테스트, side-effect 0) | 0 (순수) | **필수** |
| **L1 런** | 트리거→done 트라젝토리 | run 종료 | Code Gate + (선택)LLM-judge · 정지 3중 | run-scoped | 권장(정지=결정론) |
| **L2 릴리스** | PR/배포 | merge/deploy 전 | offline eval + CI 품질게이트 + promotion | 배포 | 혼합 |
| **L3 프로덕션** | 라이브 트래픽 | 운영 중 상시 | online eval + trace + HITL 체크포인트 + 실패→환류 | 라이브 | judge/HITL 허용 |

### 1.2 게이트 3종

- **Code Gate (결정론, `deterministic_block`)**: 스키마/타입/단위·side-effect 0·idempotency. L0/L1 필수, L2 cheap_grader CI 차단. LLM-judge로 대체 불가.
- **LLM-as-Judge Gate (확률론, 단독 사용 가능)**: **rubric 연속 점수+threshold가 아니라 카테고리별 go/no-go(bool) + LLM 분석 사유(reason/comment) 누적.** 이것이 합성의 핵심 설계 결정. 카테고리당 별도 `feedback_key` judge. 단독으로 차단력을 가진다.
- **HITL Gate (인간, 최소화 대상)**: 리소스 최대 → **비가역·고위험 side-effect(R3/R4)에만**. 최소화 메커니즘 = eval 신뢰도↑ → promotion 승급 → HITL 점진 제거(양방향: 회귀 시 강등으로 재활성).

### 1.3 3 관통원칙

1. **외부강제** — 종료/안전은 런타임이 강제하지 프롬프트가 아니다(SPEC §5.1).
2. **평가 = 다층 불변식** — 단일 게이트가 아니라 L0~L3 중첩.
3. **자율도 ∝ 결정론** — 안쪽(L0/L1)일수록 결정론 Code Gate 필수, 바깥(L2/L3)일수록 LLM-judge/HITL 허용.

### 1.4 5개 갭

| # | 갭 | 소유(메커니즘) | PLAN_33 역할 |
|---|---|---|---|
| ① | 무진전/오실레이션 감지 (budget.py에 없음) | PLAN_27 (budget ledger·정지 배선) | 정지 사유 계약 + 순수 도메인 감지 함수(progress.py) |
| ② | eval 동작 (현재 RED 스텁) | PLAN_11 + PLAN_01 (kernel L0) | L0 순수성·게이트 배치 센서 |
| ③ | 실패→데이터셋 환류 플라이휠 | PLAN_11 (golden flywheel) + PLAN_29 (sink) | 환류 계약 바인딩 + 3단계 게이트 불변식 |
| ④ | Automations (스케줄/이벤트/goal) + 트리아지 인박스 | PLAN_27/PLAN_02 (cron/outbox) + PLAN_29 (Run Rule) | 트리거/인박스 계약 + 라우팅 불변식 |
| ⑤ | 단일 Evaluation Contract SSOT | ports.py (필드 권위) + PLAN_11 (필드 SSOT §8) | 배치 SSOT(loop_level×gate_kind 태깅) |

### 1.5 LangSmith = main agent tracing tool (SINK 전용)

LangSmith는 trace **sink**다(런타임 강제 주체 아님). 공식문서 라이브 검증된 API만 사용한다(§5 정정표). 핵심 불변식: **"traces are not automatically datasets"** — trace→dataset은 명시적 변환만.

---

## 2. 단일 Evaluation Contract SSOT — 최종 위치 결정

> **결정**: SSOT는 **단일 문서가 아니라 3층 분리**로 둔다(중복 제거·소유권 충돌 회피).

| 층 | 무엇 | 위치(권위) |
|---|---|---|
| **필드 권위 (Field SSOT)** | eval 계약 6종(`EvaluatorVersion`·`HoldoutDatasetRef`·`JudgeCalibrationReport`·`EvalBacktestRun`·`PromotionProposal`·`EvalRubricRegistry`) + 신규 7계약의 **dataclass 형상** | **`src/domain/interfaces/ports.py`** (이미 6종 GREEN) — 필드 정의는 PLAN_11 §8과 동기화 |
| **임계·calibration·promotion 값** | judge threshold, disagreement, 승급 임계 | **PLAN_11 §8** (Field SSOT 의미) |
| **배치 SSOT (Placement)** | capability × loop_level(L0~L3)에서 어떤 gate_kind가 도는가 | **PLAN_33 §1 Phase P0** (`EvalContractBinding`/`EvaluationContract`) — 참조 바인딩만 보유 |

**근거**: 필드를 PLAN_33이 새로 정의하면 PLAN_11 §8 Field SSOT와 충돌한다. 따라서 PLAN_33의 `EvaluationContract`/`EvalContractBinding`은 `*_ref`(EvalRubricRegistry.capability, HoldoutDatasetRef.sha_ref 등)만 보유하고, 필드 권위는 ports.py, 값 권위는 PLAN_11에 남긴다. SPEC §16.3.1이 게이트 분류·산출형식의 **행동계약 최상위**를 소유한다(문서충돌위계 1순위). 통합 인덱스가 필요하면 PLAN_33이 상호참조 인덱스로 묶되 필드/값을 복제하지 않는다.

---

## 3. 신설: PLAN_33 골격

> **doc_role**: EDD×Loop Engineering 합성 오버레이 — 4중 중첩 평가 루프(L0~L3)와 3종 게이트(Code/LLM-judge/HITL)의 **배치규칙**, 단일 Evaluation Contract SSOT, 무진전/오실레이션 정지 계약, Automations/트리아지 인박스 계약, 실패→데이터셋 환류 플라이휠 **바인딩**만 소유한다. eval 임계값·judge calibration·promotion/canary(PLAN_11), 상태머신·정지 강제 배선·budget ledger(PLAN_27), LangSmith/OTel sink·redaction·Run Rule/Alert REST(PLAN_29), readiness gate(PLAN_06), 계약 권위(SPEC/ports.py), 테스트 경로·마커(TESTING.md)는 재정의하지 않고 위임표로 가리킨다. advisory가 아니라 thin overlay(채택 시 대상 PLAN/ports/TESTING에 흡수될 때 효력).

### 3.0 변경점 표

| id | location | 유형 | 제목 |
|---|---|---|---|
| P33-00-header | §0 상태와 판정 | new_contract | §0 문서 메타·판정·소유권 위임 |
| P33-P0-eval-contract-ssot | §1 Phase P0 | new_contract | Phase P0 — 단일 Evaluation Contract SSOT |
| P33-P1-gate-placement | §2 Phase P1 | add_section | Phase P1 — 게이트 3종 배치규칙 + judge go/no-go(bool) |
| P33-P2-no-progress | §3 Phase P2 | new_contract | Phase P2 — 무진전/오실레이션 정지 계약 |
| P33-P3-automations | §4 Phase P3 | new_contract | Phase P3 — Automations 트리거 + 트리아지 인박스 |
| P33-P4-flywheel-binding | §5 Phase P4 | new_contract | Phase P4 — 실패→golden dataset 환류 플라이휠 |
| P33-risk-rollback | §6 리스크·롤백 | add_section | §6 리스크 평가·Phase별 롤백 |
| P33-00-registry | PLAN_00 §1.1/1.2/4/8 | registry_update | PLAN_00 레지스트리 등재(§4.9 참조) |
| P33-testing-mapping | §7 테스트 매핑 | add_red_stub | §7 RED 인벤토리 + TESTING.md 매핑 위임 |

### 3.1 P33-00-header — §0 문서 메타·판정·소유권 위임

**헤더 표(PLAN_29 §0 양식):**

| 항목 | 내용 |
|---|---|
| 문서 | PLAN_33 EDD×Loop Engineering 합성 오버레이 |
| 상태 | Proposed Overlay / Execution Not Started — PLAN_11 capability eval 착수의 설계 선결(thin overlay) |
| 작성일 | 2026-06-24 |
| 입력 | `docs/심층 리서치 Agent 개발 방법론에서 Evaluation Driven Development.md`(EDD 5계층·offline/online·flywheel) + Loop Engineering(정지 3중·maker≠checker) + LangSmith 공식문서 라이브 검증 |
| 성격 | PLAN_11/27/29/06을 **대체하지 않는** 합성 overlay. 평가를 다층 불변식으로 **배치**하고, 단일 Evaluation Contract SSOT·정지/Automations/환류 **계약+센서**만 소유한다. 메커니즘(threshold·상태머신·sink·readiness)은 owning PLAN에 위임 |

**Verdict:** EDD와 Loop Engineering은 이미 레포에 분산 존재한다(grader.py confidence 게이트, budget.py 정지, subagent.py maker/checker, ports.py eval 6종, ObservabilityEnvelope, PLAN_11 flywheel 설계). PLAN_33은 이것들을 **하나의 다층 불변식 체계로 합성**하고 5개 갭(무진전 감지·eval 동작·환류·Automations·Evaluation Contract SSOT)을 닫는 thin overlay다.

**3 관통원칙(본 문서 전체에 적용):** ①외부강제 — 종료/안전은 런타임이 강제하지 프롬프트가 아니다(SPEC §5.1). ②평가=다층 불변식 — 단일 게이트가 아니라 L0~L3 중첩. ③자율도∝결정론 — 안쪽 루프(L0/L1)일수록 결정론 Code Gate 필수, 바깥(L2/L3)일수록 LLM-judge/HITL 허용.

**소유권 위임표(이 표가 침범 방지의 기준):**

| 영역 | 소유 PLAN | PLAN_33의 역할 |
|---|---|---|
| eval 임계값·judge calibration·promotion/canary/rollback·golden flywheel 메커니즘 | PLAN_11 | flywheel **바인딩**·게이트 배치만 |
| 런타임 상태머신·정지 강제 배선·budget ledger | PLAN_27 | 무진전 정지 사유의 **계약 추가**만(배선은 PLAN_27) |
| LangSmith/OTel sink·redaction/retention·Run Rule/Alert REST | PLAN_29 | online eval·trace→dataset **운영 위임**, 계약 join key만 |
| readiness gate·상시 게이트 | PLAN_06 | L2 게이트를 readiness에 **편입 위임** |
| 계약 권위 | SPEC/ports.py | 신규 VO/Protocol을 ports.py에 materialize |
| 테스트 경로·마커 | TESTING.md | RED 경로·마커 등재 위임 |

> 소유권: 어떤 PLAN의 소유 섹션도 수정하지 않음. 위임표는 PLAN_33이 무엇을 소유'하지 않는지'를 명시하는 자기제약 장치. PLAN_00 §1.2 권위표와 정합(PLAN_33은 advisory가 아닌 thin overlay, 채택 시 흡수).

### 3.2 P33-P0-eval-contract-ssot — Phase P0 단일 Evaluation Contract SSOT

**목표:** eval 계약이 PLAN_11/28/29/06에 흩어져 '어느 루프에서 어떤 게이트가 도는가'가 단일 표면에 없다. PLAN_33이 **배치 SSOT**를 소유한다(필드 SSOT는 PLAN_11 §8 유지 — 침범 아님).

**기존 자산 재사용(신규 발명 금지):** ports.py의 `EvaluatorVersion`·`HoldoutDatasetRef`·`JudgeCalibrationReport`·`EvalBacktestRun`·`PromotionProposal`·`EvalRubricRegistry`(6종, 이미 GREEN) + `ObservabilityEnvelope.eval_ref` + `ReviewJob`. PLAN_33은 이 위에 **루프 좌표(loop_level)와 게이트 종류(gate_kind)를 태깅하는 얇은 계약**만 추가한다.

**신규 계약 1종(ports.py, frozen dataclass) — `EvalContractBinding`:**
```python
@dataclass(frozen=True)
class EvalContractBinding:
    """capability×loop_level에서 도는 게이트 묶음 (PLAN_33 P0). 배치 SSOT.
    필드 정의(EvaluatorVersion 등)는 PLAN_11 §8 소유 — 여기는 참조 바인딩만."""
    capability: str            # exe01|mon03|peo01|mon02
    loop_level: Literal['L0','L1','L2','L3']
    gate_kind: Literal['code','llm_judge','hitl']
    eval_rubric_registry_ref: str   # EvalRubricRegistry.capability 참조
    deterministic_required: bool     # L0/L1=True 강제(자율도∝결정론)
    blocking: bool                   # True면 통과 못하면 진행 차단
```

**4중 루프 × 게이트 배치 매트릭스(이 표가 P0 산출물):**

| loop_level | 트리거 | 필수 게이트 | maker≠checker | 결정론 | 위임처 |
|---|---|---|---|---|---|
| L0 스텝 | 매 plan→execute→verify | Code Gate(스키마/타입/단위·side-effect 0) | n/a | **필수** | PLAN_27(상태머신) |
| L1 런 | 트리거→done 트라젝토리 | Code Gate + (선택)LLM-judge | **필수** | 권장 | PLAN_27(정지)·PLAN_33 §3 |
| L2 릴리스 | PR/배포 | offline eval + CI 품질게이트 | 필수 | 혼합 | PLAN_11(threshold)·PLAN_06(readiness) |
| L3 프로덕션 | 라이브 트래픽 | online eval + trace + HITL 체크포인트 | 필수 | judge/HITL 허용 | PLAN_29(sink/Run Rule)·PLAN_11(promotion) |

**RED→GREEN:**
- RED: `test/unit/domain/test_eval_contract_binding.py`(신규, non-awaiting 계약 sentinel) — `EvalContractBinding` exact-field + `loop_level`/`gate_kind`/`deterministic_required` Literal 검증 + L0/L1 binding은 `deterministic_required=True`·`gate_kind='code'` 불변식.
- GREEN: ports.py에 `EvalContractBinding` materialize + `test/unit/domain/test_runtime_contracts.py::test_runtime_contract_names_exist`에 이름 추가(기존 sentinel 패턴).

**게이트(P0→P1 진행 조건):** ports.py GREEN, `pytest -m "not awaiting_impl"` 전체 통과, mypy/ruff clean, PLAN_11 §8 필드 SSOT와 충돌 0(EvalContractBinding은 참조만 보유).

> 소유권: 필드 정의는 PLAN_11 §8이 소유(EvalContractBinding은 *참조*만). EvalRubricRegistry는 이미 ports.py에 존재 → 재정의 아님. PLAN_28 §2 EvalRubricRegistry 의미와 정합(배치 좌표만 추가). 침범 0.

### 3.3 P33-P1-gate-placement — Phase P1 게이트 3종 배치규칙

**목표:** '모든 EDD 게이트가 결정론적이지 않다.' 3종 게이트의 **언제/어디서/어떻게**를 규정한다. 메커니즘(threshold·calibration)은 PLAN_11, 강제 배선은 PLAN_27, sink는 PLAN_29.

**게이트 1 — Code Gate(결정론, deterministic_block):**
- L0/L1 필수. 스키마/타입/단위테스트·side-effect 0·idempotency.
- 기존 자산: budget.py(정지)·grader.py(confidence PASS/RETRY/ESCALATE는 코드 분기). MON-02 마진·PEO-01 근로기준법 제약 = code-based(`@pytest.mark.cheap_grader`, TESTING.md §2.4 소유).

**게이트 2 — LLM-as-Judge Gate(확률론, 단독 사용 가능):**
- **rubric 점수+threshold가 아니라 카테고리별 go/no-go(bool) + LLM 분석 사유(reason/comment) 누적.** 이것이 PLAN_33의 핵심 설계 결정.
- 검증된 LangSmith API: `openevals.create_llm_as_judge(prompt=, feedback_key=, continuous=False, use_reasoning=True)` → `EvaluatorResult{key, score: bool, comment: reason}`. 또는 자작 `model.with_structured_output(Grade{reasoning: str, is_correct: bool}, method='json_schema', strict=True)`.
- **카테고리당 별도 feedback_key judge**(openevals choices=list[float]이라 문자열 카테고리 불가). 카테고리 라벨 정의는 `client.create_feedback_config('key', feedback_config={'type':'categorical','categories':[{'value':1,'label':'Pass'},{'value':0,'label':'Fail'}]})`.
- maker≠checker: judge는 별도 child run(`from langsmith import testing as t; t.trace_feedback()`). subagent.py 격리 패턴과 정합.
- L1 품질/L2/L3. EXE-01 Vision·MON-03 초안(`@pytest.mark.llm_judge`, preview/prod 전용 — TESTING.md §2.4 소유).
- **신규 계약(ports.py) — `JudgeVerdict`:**
```python
@dataclass(frozen=True)
class JudgeVerdict:
    """LLM-judge 카테고리별 go/no-go (PLAN_33 P1). 연속 점수 아님."""
    feedback_key: str          # 카테고리당 1개 judge
    passed: bool               # go/no-go (LangSmith score: bool)
    reason: str                # use_reasoning=True comment 누적
    judge_version_ref: str     # EvaluatorVersion.version_id 참조(PLAN_11 소유)
    run_id: str                # ObservabilityEnvelope 결박(NOT NULL)
    trace_id: str
```

**게이트 3 — HITL Gate(인간, 최소화 대상):**
- 리소스 최대 → 비가역·고위험 side-effect에만(R3/R4). 기존 `ApprovalGate`(stage→approve/reject) + LangGraph `interrupt()`+`Command(resume=)` 재사용(PLAN_27 소유).
- **HITL 최소화 메커니즘 = eval 신뢰도↑→promotion 승급→HITL 점진 제거.** PLAN_11 promotion이 메커니즘 소유, PLAN_33은 '점진 제거 경로'를 게이트 배치로 명문화: L3 online eval 통과율이 promotion threshold 충족 시 해당 카테고리 HITL 체크포인트를 `EvalContractBinding.gate_kind='hitl'→'llm_judge'`로 강등 제안(propose-only, admin 승인).
- **interrupt 노드 불변식(검증됨):** interrupt 노드는 resume 시 재실행 → side-effect는 반드시 interrupt **뒤** + idempotency-guard(outbox). L0 순수 필수.

**배치 결정표(자율도∝결정론):**

| loop | code | llm_judge | hitl |
|---|---|---|---|
| L0 | 필수 | 금지 | 금지 |
| L1 | 필수 | 허용(품질) | 금지(정지만) |
| L2 | 필수 | 허용 | R3/R4 배포 승인만 |
| L3 | 필수 | 권장 | 비가역만, 승급 시 제거 |

**RED→GREEN:**
- RED: `test/security/test_gate_placement.py`(신규, `pytest.mark.security, awaiting_impl('PLAN_33 P1')`) — ① L0/L1 binding이 `gate_kind='code'`가 아니면 거부 ② JudgeVerdict가 `score: bool`(연속값 거부) ③ judge가 maker run과 다른 run_id(maker≠checker) ④ HITL은 R3/R4에만.
- RED: `test/unit/domain/test_judge_verdict.py`(non-awaiting sentinel) — `JudgeVerdict` exact-field + `passed: bool` 타입 + run_id/trace_id NOT NULL.
- GREEN: ports.py `JudgeVerdict` materialize.

**게이트:** `pytest -m "not awaiting_impl"` 통과, security RED 인벤토리 등재, PLAN_11 threshold 소유 침범 0(JudgeVerdict는 bool+reason만, 임계는 PLAN_11).

> 소유권: threshold·calibration=PLAN_11(JudgeVerdict는 judge_version_ref로 참조만). ApprovalGate/interrupt/resume=PLAN_27(재사용만). cheap_grader/llm_judge 마커=TESTING.md §2.4(이미 존재, 위임). create_feedback_config 등 LangSmith REST 운영=PLAN_29. 메커니즘 재정의 0, 배치규칙만 신규.

### 3.4 P33-P2-no-progress — Phase P2 무진전/오실레이션 정지 계약

**목표:** Loop Engineering 정지 3중 = 반복/무진전/예산. budget.py는 turn/step/token/cost/wall-clock(예산축)만 강제하고 **무진전·오실레이션 축이 없다**(grep 확인: budget.py에 no_progress/oscillation 부재). PLAN_33이 **정지 사유 계약 + 순수 도메인 감지 함수**를 추가한다. 상태머신 전이 배선은 PLAN_27 소유.

**TerminationReason 확장(ports.py, PLAN_27 §4.2 동기화 필요):** 현행 7종(COMPLETED/FAILED/TIMED_OUT/BUDGET_EXHAUSTED/CANCELLED/APPROVAL_REJECTED/VERSION_UNAVAILABLE)에 **`NO_PROGRESS = 'no_progress'`** 1종 추가. (오실레이션은 무진전의 특수 형태로 동일 사유에 흡수 — enum 비대 방지.)

> ⚠️ (크리틱 반영: enum 개수 충돌) PLAN_33 본 draft는 `NO_PROGRESS` **1종**(오실레이션 흡수)을 제안하나, PLAN_27(CS-1)·SPEC(SPEC-EDD-01)·ports.py(PORTS-EDD-01) draft는 `NO_PROGRESS`+`STALLED` **2종**을 제안한다. **이는 미해결 충돌이다(§8 Open Q1).** 채택 시 ports.py(단일 vocabulary 표면)·PLAN_27 §4.2 전이표·test_runtime_contracts.py exact-value 단언을 **한 PR로 동기화**해야 하며, 1종/2종 결정을 PLAN_27 정지 강제 설계자가 확정해야 한다. 본 반영 맵은 ports.py 권위를 따라 §4.1에 2종 안을 기록하되, 단일화 시 STALLED는 NO_PROGRESS의 detail로 흡수.

**신규 순수 도메인 함수(`src/domain/services/progress.py`, 신규 — budget.py와 동일 레이어·무의존):**
```python
@dataclass(frozen=True)
class ProgressSignal:
    state_fingerprint: str   # 결정 산출물(state/decision) 해시 — raw text 아님
    step_index: int

def detect_no_progress(
    history: tuple[ProgressSignal, ...], *,
    max_repeats: int = 3,         # 동일 fingerprint N회 → 무진전
    oscillation_window: int = 4,  # A-B-A-B 순환 감지 창
) -> TerminationReason | None:
    """동일 결정 fingerprint 반복(무진전) 또는 2-state 순환(오실레이션) 감지.
    raw text가 아니라 state/decision 카테고리 fingerprint로 비교(LangSmith 시간여행
    replay가 raw text 아닌 state 비교를 요구 — 라이브 검증)."""
```

**join key(검증됨):** fingerprint는 LangGraph `get_state_history`의 checkpoint state/decision에서 산출(replay는 캐시 아닌 재실행이므로 raw text 비교 금지). `ProgressSignal.step_index` ↔ ObservabilityEnvelope.event_seq.

**RED→GREEN:**
- RED: `test/unit/domain/test_progress.py`(non-awaiting 순수 도메인 — budget.py 테스트와 동급) — ① 동일 fingerprint 3회→NO_PROGRESS ② A-B-A-B→NO_PROGRESS ③ 진전 있으면 None ④ raw text 미사용(fingerprint 입력만).
- RED: `test/integration/test_runtime_state_machine.py`에 케이스 추가(PLAN_27 소유 파일 — **PLAN_33은 케이스 추가만 제안**, 배선 구현은 PLAN_27): `test_no_progress_terminates_run` — running 상태에서 detect_no_progress→TerminationReason.NO_PROGRESS로 CAS 전이.
- GREEN: `progress.py` + ports.py TerminationReason 확장.

**게이트:** progress.py 순수성(stdlib+ports만, clean-arch import-guard 통과), `pytest -m "not awaiting_impl"` 통과, PLAN_27 §4.2 전이표에 NO_PROGRESS 행 추가는 PLAN_27이 수행(PLAN_33은 사유 계약만).

> 소유권: 상태머신 전이 배선·budget ledger=PLAN_27(progress.py는 순수 판정만, CAS 전이는 PLAN_27). TerminationReason enum은 ports.py(PLAN_27 Task 0 canonical)에 추가하되 PLAN_27 §4.2와 동기화. budget.py 정지 로직은 수정하지 않고 progress.py 신규로 보완.

### 3.5 P33-P3-automations — Phase P3 Automations 트리거 + 트리아지 인박스

**목표:** 갭④ — 스케줄/이벤트/goal 트리거 + 트리아지 인박스가 현재 없다(grep: automation 도메인 부재). IO 문서 §3.2가 'User/Cron/Webhook' 트리거를 그리지만 **계약이 없다.** PLAN_33이 트리거 계약 + 트리아지 라우팅 계약을 추가한다. cron 실행 인프라·outbox dispatch는 PLAN_27/PLAN_02 소유.

**신규 계약(ports.py):**
```python
@dataclass(frozen=True)
class AutomationTrigger:
    """run을 깨우는 트리거 (PLAN_33 P3). 모든 트리거가 RuntimeIdentity로 귀결."""
    trigger_id: str
    kind: Literal['schedule', 'event', 'goal']  # cron / webhook / 목표기반
    capability: str
    identity: RuntimeIdentity         # auth_type=platform_service_account(cron) 정합
    policy_snapshot_ref: PolicySnapshotRef   # 비동기 경로 freeze(기존 패턴 재사용)
    schedule_spec: str | None         # kind='schedule'일 때 cron 표현
    event_filter: str | None          # kind='event'일 때 매칭 규칙
    goal_ref: str | None              # kind='goal'일 때 목표 참조

@dataclass(frozen=True)
class TriageItem:
    """트리아지 인박스 항목 (PLAN_33 P3). agent 산출물의 인간 라우팅."""
    item_id: str
    identity: RuntimeIdentity
    source_run_id: str
    route: Literal['auto_execute', 'await_approval', 'human_review', 'discard']
    risk_tier: ActionRiskTier         # R3/R4면 route≠auto_execute 강제
    eval_ref: str | None              # ObservabilityEnvelope.eval_ref 결박
    reason: str
```

**트리아지 라우팅 불변식(코드 강제):** `risk_tier ∈ {R3,R4}` → `route='auto_execute'` 금지(fail-closed). low-eval(JudgeVerdict.passed=False) → `route='human_review'`. 이것이 EDD '온라인 평가→인간 검토 라우팅'을 트리거 단계로 당김.

**Run Rule 위임(검증됨):** schedule/event 트리거 중 online eval 부착이 필요한 것은 LangSmith Run Rule(`POST /api/v1/runs/rules`: display_name, sampling_rate(필수), filter, evaluators[], add_to_annotation_queue_id, group_by='thread_id')로 운영 — **Python client 메서드 없음, REST/Terraform만**. 이 운영 배선은 PLAN_29 소유, PLAN_33은 AutomationTrigger→Run Rule join key만 규정.

**RED→GREEN:**
- RED: `test/unit/domain/test_automation_contracts.py`(non-awaiting sentinel) — `AutomationTrigger`·`TriageItem` exact-field + kind/route Literal + policy_snapshot_ref 타입.
- RED: `test/security/test_triage_routing.py`(`security, awaiting_impl('PLAN_33 P3')`) — ① R3/R4 + auto_execute 거부 ② cron 트리거 identity.auth_type='platform_service_account' ③ low-eval→human_review.
- GREEN: ports.py 2종 materialize.

**게이트:** `pytest -m "not awaiting_impl"`·`pytest -m security` 통과, PLAN_29 Run Rule 운영 침범 0(join key만), PLAN_27 cron/outbox 침범 0.

> 소유권: cron 실행·outbox dispatch=PLAN_27/PLAN_02. Run Rule/Alert REST 운영=PLAN_29(PLAN_33은 join key만). risk_tier 강제는 ToolPolicyGateway(PLAN_27)와 정합 — TriageItem은 라우팅 계약만 추가, R3/R4 gateway 결정은 PLAN_27 소유. auth_type은 ports.py 기존 필드 재사용.

### 3.6 P33-P4-flywheel-binding — Phase P4 실패→golden dataset 환류

**목표:** 갭③ — 실패→데이터셋 환류(EDD 핵심: '실패 탐지 채널=데이터셋 생성 채널'). PLAN_11 §100-104가 flywheel을 **설계**하지만 **계약 바인딩**이 없다. PLAN_33이 환류 계약을 추가한다. threshold·SME 승인 워크플로·promotion 메커니즘은 PLAN_11 소유, redaction/anonymization은 PLAN_29 소유.

**불변식(검증됨, 재확인):** 'traces are not automatically datasets' — trace→dataset은 자동 아님. LangSmith: `client.list_runs(error=False)` 명시 필터 → `client.create_dataset(dataset_name=)` → `client.create_examples(dataset_id, examples=[{inputs, outputs, metadata}])`. 3단계(annotation queue→SME 승인→redaction) 통과한 trace만 편입.

**신규 계약(ports.py) — `FlywheelCandidate`:**
```python
@dataclass(frozen=True)
class FlywheelCandidate:
    """실패/저eval trace의 golden dataset 편입 후보 (PLAN_33 P4). propose-only."""
    candidate_id: str
    source_trace_id: str           # ObservabilityEnvelope 결박
    source_run_id: str
    capability: str
    failure_signal: Literal['judge_fail', 'user_correction', 'no_progress', 'low_confidence']
    annotation_queue_ref: str | None   # SME 라우팅(PLAN_11 calibration 소유)
    sme_approved: bool                 # 3단계 게이트 1
    redaction_applied: bool            # 3단계 게이트 2(PLAN_29 redaction 소유)
    assertion_eval_passed: bool        # 3단계 게이트 3(PLAN_11 §104)
    holdout_dataset_ref: str | None    # 편입 대상 HoldoutDatasetRef(PLAN_11 소유)
```

**환류 불변식(코드 강제):** `holdout_dataset_ref` 채워지려면 `sme_approved ∧ redaction_applied ∧ assertion_eval_passed` 모두 True(3단계 게이트). 하나라도 False면 편입 거부 → 'traces are not automatically datasets' 코드화.

**inward-promotion(improver):** golden 편입된 케이스가 regression suite(`test/evals/regression/`, TESTING.md §2.4 소유)에서 일관 통과 시 PLAN_11 `promote_to_regression()` 호출. PLAN_33은 FlywheelCandidate→regression 바인딩만, 승급 결정은 PLAN_11.

**feedback 출처(검증됨):** `client.create_feedback(run_id, key, score, comment, correction)`(correction=golden seed), `feedback_source`=typed 객체(App/API/Model/AutoEval). 4출처(ToolDecision.DENY·ApprovalGate.reject·guardrail block·user_correction)는 PLAN_11 §95-98 소유 — PLAN_33은 failure_signal enum으로 분류만.

**RED→GREEN:**
- RED: `test/unit/domain/test_flywheel_candidate.py`(non-awaiting sentinel) — exact-field + failure_signal Literal + 3단계 게이트 불변식(미충족 시 holdout_dataset_ref=None).
- RED: `test/integration/test_flywheel_promotion.py`(`integration, awaiting_impl('PLAN_33 P4 / PLAN_11 flywheel')`) — ① 3단계 미통과 trace는 dataset 미편입 ② 편입 후 regression 일관통과→promote 제안.
- GREEN: ports.py `FlywheelCandidate` materialize.

**게이트:** `pytest -m "not awaiting_impl"` 통과, PLAN_11 promotion/PLAN_29 redaction 침범 0(바인딩+불변식만).

> 소유권: threshold·SME 워크플로·promote_to_regression·golden flywheel 메커니즘=PLAN_11(FlywheelCandidate는 게이트 플래그만 보유). redaction/anonymization=PLAN_29(redaction_applied 플래그만 참조). HoldoutDatasetRef·regression suite=PLAN_11/TESTING.md(참조만). PLAN_33은 환류 계약 바인딩+3단계 불변식만 신규, 메커니즘 0.

### 3.7 P33-risk-rollback — §6 리스크·롤백

**리스크 표(PLAN_11 §3 양식):**

| Risk | P | I | Mitigation |
|---|---|---|---|
| 소유권 침범(PLAN_11/27 메커니즘 재정의) | 중 | 높음 | §0 위임표 + 각 계약이 *_ref/플래그만 보유(메커니즘 미보유). 계약 sentinel test가 필드 누수 감지 |
| LLM-judge 단독 게이트 오신뢰 | 중 | 높음 | go/no-go bool+reason 누적·maker≠checker child run·judge_version_ref 핀. 연속값 거부 불변식 |
| 무진전 오탐(정상 재시도를 정지) | 중 | 중 | fingerprint=state/decision(raw text 아님)·max_repeats=3 보수값·RetryPolicy.retry_on transient만 |
| trace 자동 dataset 편입 오남용 | 중 | 높음 | 3단계 게이트(sme∧redaction∧assertion) 코드 불변식 |
| TerminationReason enum 비대 | 낮음 | 낮음 | 오실레이션을 NO_PROGRESS에 흡수(1종만 추가) — ⚠️ 2종 안과 충돌(§8 Q1) |
| ports.py 계약 표면 팽창 | 중 | 중 | 5 신규 계약 모두 frozen·참조 위주·exact-field sentinel. Sprint 0 §8 방식과 동일 |

**Phase별 롤백:**
- P0 실패: `EvalContractBinding`만 ports.py에서 제거(다른 계약 무영향, 독립).
- P1 실패: `JudgeVerdict` 제거 + test_gate_placement.py 마커 유지(RED 보존).
- P2 실패: `progress.py` 삭제 + TerminationReason.NO_PROGRESS 제거(budget.py 무수정이라 무영향).
- P3 실패: `AutomationTrigger`·`TriageItem` 제거(IO 문서 트리거는 설명용이라 무영향).
- P4 실패: `FlywheelCandidate` 제거(PLAN_11 flywheel 설계는 독립 유지).
- 각 Phase는 ports.py 계약 추가 + 신규 test 파일이므로 git revert 단위로 독립 롤백.

> 소유권: 리스크/롤백은 PLAN_33 자체 범위 — 타 문서 침범 0. budget.py 무수정 원칙을 롤백 안전성 근거로 명시.

### 3.8 P33-testing-mapping — §7 RED 인벤토리 + TESTING.md 매핑 위임

**PLAN_33 RED/sentinel 인벤토리(TESTING.md §3에 편입 위임 — 등재는 TESTING.md 소유):**

| Phase | 파일 | 마커 | status | activation_gate |
|---|---|---|---|---|
| P0 | `test/unit/domain/test_eval_contract_binding.py` | — (non-awaiting sentinel) | active_green 대상 | ports.py P0 GREEN |
| P1 | `test/unit/domain/test_judge_verdict.py` | — (sentinel) | active_green 대상 | ports.py P1 GREEN |
| P1 | `test/security/test_gate_placement.py` | `security, awaiting_impl('PLAN_33 P1')` | materialized_stub | PLAN_33 P1 착수 |
| P2 | `test/unit/domain/test_progress.py` | — (순수 도메인) | active_green 대상 | progress.py GREEN |
| P2 | (케이스 추가만) `test/integration/test_runtime_state_machine.py` | `integration, awaiting_impl` | **PLAN_27 소유 파일** | PLAN_27 배선 |
| P3 | `test/unit/domain/test_automation_contracts.py` | — (sentinel) | active_green 대상 | ports.py P3 GREEN |
| P3 | `test/security/test_triage_routing.py` | `security, awaiting_impl('PLAN_33 P3')` | materialized_stub | PLAN_33 P3 착수 |
| P4 | `test/unit/domain/test_flywheel_candidate.py` | — (sentinel) | active_green 대상 | ports.py P4 GREEN |
| P4 | `test/integration/test_flywheel_promotion.py` | `integration, awaiting_impl('PLAN_33 P4 / PLAN_11')` | materialized_stub | PLAN_11 flywheel 착수 |

**규칙:** 계약 sentinel(test_*_contract*.py)은 ports.py 변경 즉시 회귀를 잡으므로 **마커 없이 상시 GREEN**(test_runtime_contracts.py와 동일 운영). 동작 테스트만 `awaiting_impl` + 출처 인자.

**TESTING.md §3 신규 블록(PLAN_33 area→test 매핑) 등재는 TESTING.md가 소유** — PLAN_33은 위 표를 제공만 한다.

> 소유권: 테스트 경로·마커 정본=TESTING.md(PLAN_33은 매핑 표 제공, 등재는 TESTING.md 소유). test_runtime_state_machine.py는 PLAN_27 소유 파일 → PLAN_33은 케이스 추가만 제안. clean-arch import-guard(domain 순수성)는 progress.py에 적용 — test/harness 센서가 강제(기존).

---

## 4. 문서별 반영 변경점

### 4.1 ports.py

> **doc_role**: contract-first 단일 포트 표면 — capability·infrastructure가 의존할 typed 계약(엔티티·enum·Protocol)만 소유한다. 동작(threshold·enforcement·sink 운영)은 소유하지 않는다(PLAN_11/27/29 소유).

| id | location | 유형 | 제목 |
|---|---|---|---|
| PORTS-EDD-01 | §80 `TerminationReason` | modify | NO_PROGRESS·STALLED 추가 |
| PORTS-EDD-02 | §510 eval 블록 앞 | new_contract | GateType·EnforcementMode enum 신설 |
| PORTS-EDD-03 | §510 JudgeCalibrationReport 다음 | new_contract | JudgeVerdict 계약 신설 |
| PORTS-EDD-04 | §510 EvalRubricRegistry 다음 | new_contract | EvaluationContract 신설 (단일 Eval SSOT) |
| PORTS-EDD-05 | §520 HoldoutDatasetRef docstring | correction | sha_ref 의미 재정의 (as_of/tag) |
| PORTS-EDD-06 | Outbox 다음 / Clock 앞 | new_contract | Automation/TriggerSpec + AutomationInbox |
| PORTS-EDD-07 | §510 JudgeVerdict 다음 | new_contract | FeedbackFlywheelEntry 계약 신설 |
| PORTS-EDD-08 | 모듈 docstring | add_note | 단일 PR 동기화 규칙 명시 |

#### PORTS-EDD-01 — TerminationReason에 NO_PROGRESS·STALLED 추가

기존 7개 값 뒤에 2개를 추가한다. enum *값(vocabulary)*만 ports.py가 소유하고, 무진전/오실레이션 *감지 로직*과 정지 *강제 배선*은 PLAN_27·budget.py가 소유한다.

```python
class TerminationReason(StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    BUDGET_EXHAUSTED = "budget_exhausted"
    CANCELLED = "cancelled"
    APPROVAL_REJECTED = "approval_rejected"
    VERSION_UNAVAILABLE = "version_unavailable"
    # PLAN_33 (EDD×Loop) L1 정지 3중 중 무진전/오실레이션 축. 값(vocabulary)만 여기 소유 —
    # 감지 임계·배선은 PLAN_27(정지 강제)·budget.py가 소유한다.
    NO_PROGRESS = "no_progress"   # checker가 N스텝 연속 진전 없음 판정(maker≠checker)
    STALLED = "stalled"           # 동일 state/action 반복(oscillation) 감지
```

test_runtime_contracts.py의 `{reason.value for reason in ports.TerminationReason}` 집합 단언에 두 값을 함께 추가(단일 PR 동기화).

> ⚠️ (크리틱 반영: enum 1종/2종 충돌) PLAN_33 §3.4는 NO_PROGRESS 1종(오실레이션 흡수)을, ports.py·PLAN_27·SPEC draft는 2종을 제안한다. **ports.py가 단일 vocabulary 권위**이므로 본 반영 맵은 2종을 기준안으로 기록하되, 단일화 결정 시 STALLED는 detail/failure_subreason으로 흡수. 결정 주체=PLAN_27 정지 강제 설계자(§8 Q1).
> 소유권: enum 값 추가=ports.py 고유. 감지 임계·배선=PLAN_27. detection 로직·budget.py 함수 본문 미수정.

#### PORTS-EDD-02 — GateType·EnforcementMode enum 신설

Eval 계약 묶음 위에 게이트 분류 enum 2종을 신설한다. EDD 게이트 3종(Code/LLM-Judge/HITL)과 강제 모드 3종을 typed admission으로 고정한다.

```python
class GateType(StrEnum):
    """평가 게이트 분류 (PLAN_33 EDD). 모든 EDD 게이트가 결정론적이지 않다."""
    CODE = "code"            # 결정론. 스키마/타입/단위테스트. L0/L1 필수.
    LLM_JUDGE = "llm_judge"  # 확률론. 카테고리별 go/no_go + reason. 단독 사용 가능. L1품질/L2/L3.
    HITL = "hitl"            # 인간. 최소화 대상 — 비가역·고위험 side-effect에만.


class EnforcementMode(StrEnum):
    """게이트 강제 모드 (PLAN_33). 자율도∝결정론 — 안쪽일수록 DETERMINISTIC_BLOCK 의무."""
    DETERMINISTIC_BLOCK = "deterministic_block"  # 위반 시 코드가 차단(side-effect 0). L0/L1 필수.
    ADVISORY_ALERT = "advisory_alert"            # judge no_go 누적/online eval alert. L2/L3.
    HITL_APPROVAL = "hitl_approval"              # 사람 승인 게이트. 비가역·고위험만.
```

test_runtime_contracts.py에 `{g.value for g in ports.GateType} == {'code','llm_judge','hitl'}` 와 EnforcementMode 동등 단언을 추가(단일 PR 동기화). 마커 없이 상시 GREEN sentinel.

> 소유권: enum 정의=ports.py. 각 게이트의 임계값·calibration·promotion 동작=PLAN_11, 정지 강제 배선=PLAN_27, HITL approve/reject=기존 ApprovalGate(PLAN_01). enum만 추가, 동작 함수 없음.

#### PORTS-EDD-03 — JudgeVerdict 계약 신설

LLM-as-Judge 게이트의 단일 출력 형상을 frozen dataclass로 고정한다. openevals `create_llm_as_judge(continuous=False)`→bool score + comment(reason), 또는 자작 `model.with_structured_output(Grade{reasoning,is_correct})`. choices가 list[float]이라 문자열 카테고리 불가 → 카테고리당 별도 feedback_key judge이므로 verdict는 단일 카테고리에 대한 bool이다.

```python
@dataclass(frozen=True)
class JudgeVerdict:
    """LLM-as-Judge 단일 카테고리 판정 (PLAN_33 EDD L1/L2/L3).

    rubric 점수+threshold가 아니라 카테고리별 go/no_go(bool) + 사유 누적.
    LangSmith 매핑: feedback_key=category, score=verdict(bool), comment=reason.
    create_feedback(run_id, key=category, score=1|0, comment=reason)로 기록.
    feedback_source는 typed AutoEval 객체(scalar type 아님).
    """
    verdict: Literal["go", "no_go"]
    category: str          # feedback_key (카테고리당 1 judge — choices=list[float] 제약)
    reason: str            # judge 분석 사유 → LangSmith comment 누적
    evaluator_version: str # EvaluatorVersion.version_id 참조(재현성)
```

test_runtime_contracts.py: `is_dataclass(ports.JudgeVerdict)` + exact-field {verdict,category,reason,evaluator_version} + `get_args(get_type_hints(...)['verdict']) == {'go','no_go'}` 단언 추가. PLAN_11 §132-136의 6종 묶음과 별개 함수로 둔다.

> ⚠️ (크리틱 반영: JudgeVerdict 필드 형상 2안 충돌) PLAN_33 §3.3은 `JudgeVerdict{feedback_key, passed:bool, reason, judge_version_ref, run_id, trace_id}`를, ports.py draft는 `{verdict:Literal['go','no_go'], category, reason, evaluator_version}`를 제안한다. **두 안 모두 "go/no-go bool + reason 누적"의 핵심 결정과 일관**(passed:bool ↔ verdict:'go'/'no_go'는 동형)하나 필드명/run 결박이 다르다. 채택 시 단일화 필요 — run_id/trace_id 결박(P33안)은 sink 조인에 필수이므로 **병합 권고: `{verdict|passed:bool, category|feedback_key, reason, evaluator_version|judge_version_ref, run_id, trace_id}`**. ports.py가 권위(§8 Q).
> 소유권: verdict 형상=ports.py. disagreement_threshold·calibration=JudgeCalibrationReport+PLAN_11. create_feedback/Run Rule 운영 배선=PLAN_29.

#### PORTS-EDD-04 — EvaluationContract 신설 (단일 Eval SSOT)

capability별로 4중 평가 루프 각 층에 어떤 GateType·EnforcementMode가 의무인지를 선언하는 단일 계약을 신설한다. EvalRubricRegistry를 참조로 묶어 '단일 Evaluation Contract SSOT' 갭을 닫는다.

```python
EvalLoopLevel = Literal["L0_step", "L1_run", "L2_release", "L3_production"]


@dataclass(frozen=True)
class EvalLayerSpec:
    """한 평가 층(L0~L3)의 게이트 배치 (PLAN_33 EDD)."""
    level: EvalLoopLevel
    gate_type: GateType
    enforcement: EnforcementMode
    blocking: bool                 # CI/런타임 머지·진행 차단 여부 (L2 regression=True)
    judge_categories: tuple[str, ...] = ()  # LLM_JUDGE일 때 카테고리당 feedback_key


@dataclass(frozen=True)
class EvaluationContract:
    """capability×{L0/L1/L2/L3} 평가 선언 — 단일 Eval SSOT (PLAN_33).

    3 관통원칙 ②(평가=다층불변식)·③(자율도∝결정론)의 배치 규칙.
    불변식: L0/L1 layer는 gate_type=CODE + enforcement=DETERMINISTIC_BLOCK 1개 이상 의무
    (안쪽 결정론 필수). L2/L3는 LLM_JUDGE/HITL 허용. 이 불변식 *검증*은 PLAN_33 센서·PLAN_11이 소유.
    """
    capability: str
    rubric_registry_ref: str       # EvalRubricRegistry.capability 바인딩
    layers: tuple[EvalLayerSpec, ...]
    holdout_dataset_ref: str       # HoldoutDatasetRef.sha_ref (L2 offline eval data)
```

test_runtime_contracts.py: EvaluationContract·EvalLayerSpec is_dataclass + exact-field + `get_args(EvalLoopLevel) == {'L0_step','L1_run','L2_release','L3_production'}` 단언 추가. capability 4개의 인스턴스 *값*은 PLAN_33/PLAN_11이 채운다(여기선 형상만).

> ⚠️ (크리틱 반영: EvalContractBinding(P33) vs EvaluationContract(ports) 중복) PLAN_33 §3.2는 `EvalContractBinding`(capability×loop_level 1행), ports.py는 `EvaluationContract`(capability당 layers tuple) + `EvalLayerSpec`을 제안한다. **둘은 같은 배치 SSOT 목적의 normalize vs denormalize 차이**다. 권고: ports.py의 `EvaluationContract`/`EvalLayerSpec`(중첩 구조)을 채택하고 `EvalContractBinding`은 그 layer 1행의 별칭으로 흡수(중복 제거). `loop_level` Literal 어휘도 `L0_step`/`L1_run`/...로 통일.
> 소유권: 계약 형상=ports.py. layer 값·L0/L1 결정론 의무 검증 센서=PLAN_33+PLAN_11. holdout 내용·threshold·promotion=PLAN_11.

#### PORTS-EDD-05 — HoldoutDatasetRef.sha_ref 의미 재정의 (content-SHA → as_of/tag)

검증된 LangSmith offline eval API상 데이터셋 버전은 content-SHA가 아니라 `update_dataset_tag(as_of=, tag=)` + `list_examples(as_of=)`로 핀한다. docstring을 정정하되 *필드명 sha_ref는 유지*(test_runtime_contracts.py exact-field parity). 의미 주석만 교정.

```python
@dataclass(frozen=True)
class HoldoutDatasetRef:
    """홀드아웃 데이터셋 버전 참조 (PLAN_11 §134·§67, 의미 정정 PLAN_33).

    sha_ref는 LangSmith 데이터셋 버전 핀이다 — content-SHA가 아니라
    update_dataset_tag(as_of=, tag=)로 만든 tag 또는 as_of timestamp를 담는다.
    재현 eval은 list_examples(dataset_id, as_of=sha_ref) 또는 splits=list_examples(splits=[...]).
    tenant 스코프 필터는 filter='exists(metadata,\"tenant_id\")' (v0.1.83+).
    필드명 sha_ref는 계약 호환성 위해 유지(rename은 별도 동기화 PR).
    """
    sha_ref: str       # LangSmith dataset tag 또는 as_of timestamp (content-SHA 아님)
    capability: str
    tenant_scope: str
```

test 변경 없음(필드 동일). TESTING.md §2.4 golden dataset 경로 항목에 'sha_ref=as_of/tag, content-SHA 아님' 1줄 주석 추가(단일 PR 동기화).

> 소유권: 필드 docstring 정정=ports.py. update_dataset_tag/list_examples 호출 배선=PLAN_29(sink)·PLAN_11(eval 동작). 의미 주석만 변경, 시그니처/동작 미변경.

#### PORTS-EDD-06 — Automation/TriggerSpec + AutomationInbox Protocol

Automations(스케줄/이벤트/goal 트리거 + 트리아지 인박스) 갭을 닫는 계약을 신설한다.

```python
class TriggerKind(StrEnum):
    """Automation 트리거 종류 (PLAN_33 갭 ④)."""
    SCHEDULE = "schedule"  # cron/interval
    EVENT = "event"        # 도메인 이벤트(예: 마감 임박·신규 지원금)
    GOAL = "goal"          # 사장 선언 목표 기반 재평가


@dataclass(frozen=True)
class TriggerSpec:
    """Automation 발동 조건 (PLAN_33). identity로 tenant/policy 스코프 고정."""
    trigger_id: str
    kind: TriggerKind
    capability: str
    cron_expr: str | None        # SCHEDULE 전용
    event_name: str | None       # EVENT 전용(ObservabilityEnvelope.event_name vocabulary)
    goal_ref: str | None         # GOAL 전용
    policy_snapshot_ref: PolicySnapshotRef  # 발동 시 frozen policy로 run 시작(replay 일관)


@dataclass(frozen=True)
class Automation:
    """트리거→capability run 바인딩 + 자율도 (PLAN_33 갭 ④)."""
    automation_id: str
    identity: RuntimeIdentity
    trigger: TriggerSpec
    max_action_risk_tier: ActionRiskTier   # 자동 발동 run의 위험 상한(R3+는 HITL 의무)
    enabled: bool = True


@runtime_checkable
class AutomationInbox(Protocol):
    """트리아지 인박스 — 자동 발동 결과를 사장 검토 큐로 (PLAN_33 갭 ④).

    자동 제출 금지 불변식(T3) 준수: agent는 staging/인박스까지만, commit은 사람.
    run_id + tenant scope로 격리. 구현은 infrastructure(StateRepository backing).
    """
    def enqueue(self, *, automation_id: str, run_id: str, scope: TenantScope,
                summary_ref: str) -> None: ...
    def list_pending(self, scope: TenantScope) -> list[Row]: ...
```

test_runtime_contracts.py: TriggerKind/TriggerSpec/Automation is_dataclass + exact-field, `{k.value for k in ports.TriggerKind}=={'schedule','event','goal'}`, `runtime_checkable` AutomationInbox hasattr 단언 추가.

> ⚠️ (크리틱 반영: AutomationTrigger(P33) vs TriggerSpec/Automation(ports) 중복) PLAN_33 §3.5는 `AutomationTrigger`+`TriageItem`을, ports.py는 `TriggerSpec`+`Automation`+`AutomationInbox`를 제안한다. 권고: ports.py 3종이 더 정규화(트리거 조건 / 바인딩 / 인박스 분리)되어 있으므로 이를 채택하고, P33의 `AutomationTrigger`는 `TriggerSpec`+`Automation`으로, `TriageItem`은 `AutomationInbox`가 다루는 Row로 흡수. route Literal(P33의 auto_execute/await_approval/human_review/discard)·risk_tier fail-closed 불변식은 보존.
> 소유권: 계약 형상·Protocol=ports.py. 스케줄러 cron 실행·이벤트 버스·인박스 UI=infrastructure/Phase 2. 자동 제출 금지 enforcement=기존 test/security/test_no_auto_submit.py(PLAN_04). PolicySnapshotRef carry=PLAN_27 §4.5 freeze 패턴 재사용.

#### PORTS-EDD-07 — FeedbackFlywheelEntry 계약 신설

실패→데이터셋 환류(improver/inward-promotion)의 도메인 형상을 frozen dataclass로 고정한다. 'traces are not automatically datasets' → 명시적 list_runs(error=False)→create_dataset→create_example(s). golden seed는 create_feedback(correction=...)·Run Rule add_to_dataset_prefer_correction.

```python
@dataclass(frozen=True)
class FeedbackFlywheelEntry:
    """실패/교정 trace → holdout 데이터셋 환류 1건 (PLAN_33 갭 ③, L3→L2 inward-promotion).

    LangSmith 매핑: 명시적 list_runs→create_example(inputs,outputs,metadata).
    correction != None이면 golden seed(create_feedback(correction=)·
    Run Rule add_to_dataset_prefer_correction). traces are NOT automatically datasets —
    이 entry가 명시적 승격의 단위다.
    """
    source_run_id: str            # 환류 출처 trace(LangSmith run_id ↔ checkpoint join)
    target_dataset_ref: str       # HoldoutDatasetRef.sha_ref(=as_of/tag) 대상
    inputs_ref: str
    outputs_ref: str
    correction_ref: str | None    # 사람 교정값(golden seed). None이면 라벨 후보만
    promotion_status: Literal["candidate", "promoted", "rejected"]
```

test_runtime_contracts.py: is_dataclass + exact-field + `get_args(get_type_hints(...)['promotion_status'])=={'candidate','promoted','rejected'}` 단언 추가. 동작 테스트는 PLAN_11 착수까지 awaiting_impl 유지.

> ⚠️ (크리틱 반영: FeedbackFlywheelEntry(ports) vs FlywheelCandidate(P33) 중복) PLAN_33 §3.6은 `FlywheelCandidate`(3단계 게이트 플래그 sme_approved/redaction_applied/assertion_eval_passed 보유)를, ports.py는 `FeedbackFlywheelEntry`(promotion_status enum)를 제안한다. 권고: **병합** — 3단계 게이트 플래그(P33)는 환류 거부 불변식의 핵심이므로 보존하고, promotion_status enum(ports)을 상태 필드로 추가한 단일 계약으로 통합. 두 안 모두 'traces are not automatically datasets' 불변식과 일관.
> 소유권: 환류 형상=ports.py. list_runs→create_dataset→create_example 호출·correction 운영 배선=PLAN_29(sink). candidate→promoted 승급 임계·동작=PLAN_11(golden flywheel).

#### PORTS-EDD-08 — 단일 PR 동기화 규칙을 모듈 docstring에 명시

```
계약(신규/변경) = 단일 PR 동기화 (HARNESS_PROTOCOL §5):
  1. 이 파일(src/domain/interfaces/ports.py) — 계약 표면
  2. test/unit/domain/test_runtime_contracts.py — exact-field/enum parity sentinel
     (마커 없이 상시 GREEN; 계약 변경 시 즉시 회귀를 잡는다)
  3. TESTING.md — RED 인벤토리/마커 정책(해당 시)
포트를 바꾸면 세 곳을 같은 PR에서 갱신한다. PLAN_33(EDD×Loop) 합성 계약도 동일.
동작(threshold·enforcement·sink 호출)은 ports.py가 소유하지 않는다 — PLAN_11/27/29 참조.
```

> 소유권: 동기화 규칙 명시=ports.py(자신의 변경 프로토콜 선언). 규칙 원본 정본=HARNESS_PROTOCOL §5(참조·요약만). test sentinel 운영 규칙 정본=TESTING.md §0.1.

### 4.2 SPEC (제품SPEC)

> **doc_role**: SPEC은 행동/테스트 계약의 최상위(Store OS wins 1순위). EDD×Loop 합성에서 SPEC이 소유하는 것은 게이트 3종 분류·정지 차원·HITL 최소화 방향·4계층 평가루프 배치·실패 환류 방향·Automation 진입모드·trace span 형식·readiness 항목이라는 행동계약(무엇이·왜)이며, 임계 수치·배선·sink 운영·CI 마커(어떻게)는 PLAN_11/27/29/06·TESTING.md에 위임한다. 대상 파일: `docs/specs/내가게매니저_제품SPEC_v1.0.md`.

| id | location | 유형 | 제목 |
|---|---|---|---|
| SPEC-EDD-01 | §16.3.1 (신설) | add_section | 게이트 3종 분류 + "모든 게이트가 결정론 아님" |
| SPEC-EDD-02 | §3.0.3 (신설) | add_section | 정지 3중 강제: 예산·무진전·반복 |
| SPEC-EDD-03 | §15.2.1 (신설) | add_section | 실패→데이터셋 환류 + 4중 평가루프 |
| SPEC-EDD-04 | §5.5.3 (신설) | add_section | HITL 최소화 원칙 |
| SPEC-EDD-05 | §3.5 (신설) | add_section | Automations: 트리거 + 트리아지 인박스 |
| SPEC-EDD-06 | §18.1.1 | modify | Readiness 체크리스트 항목 추가 |
| SPEC-EDD-07 | §15.1.1 | modify | trace span schema에 게이트/judge/정지 attribute |
| SPEC-EDD-08 | §18.2 | add_note | 테스트 레이어 표 + PLAN_33 참조 |

#### SPEC-EDD-01 — §16.3.1 평가 게이트 3종 분류

평가(eval)는 단일 통과/실패 점수가 아니라 **세 종류의 게이트가 계층별로 배치된 다층 불변식**이다 (`MUST`). 게이트는 결정성 정도가 다르며, **모든 평가 게이트가 결정론적일 필요는 없다**. 결정성 요구는 안쪽(L0/L1)일수록 강하고 바깥(L2/L3)일수록 약하다(§5.1 외부강제·자율도∝결정론).

| 게이트 | 성질 | 산출 형식 | 단독 사용 | 필수 배치 |
|---|---|---|---|---|
| **Code Gate** | 결정론적 | pass/fail bool + `deterministic_block` 사유 | 가능 | L0/L1 필수 |
| **LLM-as-Judge Gate** | 확률론적 | **카테고리별 go/no-go (bool) + judge reason/comment** | **단독 사용 가능** | L1 품질·L2·L3 |
| **HITL Gate** | 인간 판단 | approve/reject + 사유 | 비가역·고위험 side-effect에만 | R3/R4(§5.5.1) |

**행동계약 (`MUST`):**
- Code Gate는 스키마 검증·타입·단위 테스트·결정론 강제·side-effect 0을 검사하며, L0 스텝과 L1 런 정지 판정의 필수 게이트다. Code Gate 실패는 `deterministic_block`으로 즉시 차단하고 LLM-Judge로 대체할 수 없다.
- LLM-as-Judge Gate는 **rubric 연속 점수 + 임계값(threshold) 비교가 아니라, 평가 카테고리별 go/no-go(bool) 판정과 그 사유(reason/comment)의 누적**으로 동작한다. judge 결과는 `score:bool` + `comment(reason)` 형태이며(검증된 LangSmith openevals `create_llm_as_judge(continuous=False)`→`EvaluatorResult{key, score:bool, comment}`), 문자열 카테고리는 카테고리당 별도 `feedback_key` judge로 분리한다.
- judge는 maker와 분리된 별도 평가 주체다(maker≠checker, §15.1.2 review job 격리 원칙과 일치). judge 결과 자체는 외부 side-effect를 강제하지 않으며, 승급/차단 행동은 §15.3 promotion 계약을 따른다.
- **"확률론적 게이트가 단독으로 차단/통과를 결정할 수 있다"**는 것이 행동계약이다. judge no-go는 quality readiness failure로 취급될 수 있고(§18.1.1), 결정론 게이트와 동등한 차단력을 가진다.

> 이 절은 게이트의 **분류·산출형식·배치 규칙**(SPEC 소유 행동계약)만 정의한다. 카테고리별 judge 임계·calibration·judge_disagreement 처리 메커니즘은 PLAN_11이, 정지 강제 배선은 PLAN_27이 소유한다.
> 소유권: SPEC=게이트 분류·산출형식·배치. 임계값·calibration=PLAN_11, 정지 배선·budget=PLAN_27, sink 운영=PLAN_29.

#### SPEC-EDD-02 — §3.0.3 정지(termination) 3중 강제

L1 런은 **세 가지 독립적 정지 조건** 중 하나라도 충족하면 런타임이 강제로 종료한다 (`MUST`). 정지는 프롬프트 지시가 아니라 런타임이 강제한다(§5.1).

| 정지 차원 | 트리거 | termination_reason |
|---|---|---|
| **예산(budget)** | max_turns·step_budget·token_budget·wall_clock·cost cap 소진 | `budget_exhausted` / `timed_out` |
| **무진전(no-progress)** | 연속 N 스텝 동안 verify 게이트 통과·todo 완료·state 변화 0 | `failed` (no_progress 하위사유) |
| **반복/오실레이션(oscillation)** | 동일 action/tool-call 시그니처 또는 동일 state가 K회 순환 반복 | `failed` (oscillation 하위사유) |

**행동계약 (`MUST`):**
- §3.0의 `termination_reason` enum은 유지하되, `failed`인 경우 `failure_subreason ∈ {no_progress, oscillation, …}`을 root span에 추가 기록한다.
- 무진전·오실레이션 감지 신호는 매 스텝의 verify 게이트(L0 Code Gate) 결과와 state diff에서 결정론적으로 산출한다 — LLM 자가판단에 의존하지 않는다.
- 무진전/오실레이션으로 정지한 run의 trace는 §15.2 실패→데이터셋 환류 대상이다(eligible 100% sampling).

> ⚠️ (크리틱 반영: SPEC failure_subreason vs ports enum) SPEC draft는 `failed` + `failure_subreason` 형식을, ports.py draft는 `TerminationReason` enum에 NO_PROGRESS/STALLED를 직접 추가하는 형식을 쓴다. **ports.py가 vocabulary 권위**이므로 enum 직접 추가를 기준으로 하되, SPEC은 root span에 failure_subreason도 기록(관측). 단일 PR 동기화(§8 Q1).
> 소유권: SPEC=정지 차원 존재·기록형식. 임계 N/K·budget ledger 차감·CAS 배선=PLAN_27.

#### SPEC-EDD-03 — §15.2.1 실패→데이터셋 환류 + 4중 평가루프

기존 §15.2 본문에 보강: 평가는 단일 게이트가 아니라 **4계층 중첩 루프**다 (`MUST`). 안쪽일수록 결정론 게이트 필수, 바깥일수록 LLM-Judge/HITL 허용(§16.3.1·§5.1).

| 계층 | 단위 | 트리거 | 주 게이트 | side-effect |
|---|---|---|---|---|
| **L0 스텝** | plan→execute→verify 1회 | 매 스텝 | Code Gate(스키마·타입·단위, 결정론, side-effect 0) | 0 (순수) |
| **L1 런** | 트리거→done 트라젝토리 | run 종료 | Code Gate + LLM-Judge(maker≠checker), 정지 3중(§3.0.3) | run-scoped |
| **L2 릴리스** | PR/배포 | merge/deploy 전 | offline eval + CI 품질게이트 + promotion 승급 | 배포 |
| **L3 프로덕션** | 라이브 트래픽 | 운영 중 상시 | online eval + trace + HITL 체크포인트 + 실패→환류 | 라이브 |

**§15.2.1 행동계약 (`MUST`):**
- 환류는 자동이 아니라 명시적이다: **trace는 자동으로 데이터셋이 되지 않는다** — 실패 run을 명시적으로 선별(LangSmith `list_runs(error=False/True)`)해 `create_dataset` 후 `create_example(s)`로 편입한다.
- user correction은 golden seed로 환류: `create_feedback(run_id, key, score, comment, correction)`의 `correction`이 golden 후보 seed이며, online Run Rule의 `add_to_dataset_prefer_correction`/`use_corrections_dataset`로 보정 데이터셋에 누적한다.
- 환류된 example은 §16.4 data-classification을 통과한 redacted payload ref만 보존(confidential/restricted raw 금지).
- 환류 데이터셋으로 재평가(L2 offline)가 충족되면 §15.3 promotion 임계를 거쳐 자율성 승급 → 해당 경로의 HITL을 점진 제거한다.

> 소유권: SPEC=4계층 배치·환류 방향·트리거·data-class 제약. flywheel 메커니즘/canary/rollback/calibration=PLAN_11, Run Rule REST·trace→dataset sink 운영=PLAN_29. 환류 redaction은 §16.4·data-classification.md canonical 참조.

#### SPEC-EDD-04 — §5.5.3 HITL 최소화 원칙

HITL(인간 게이트)은 가장 비싼 리소스이므로 **최소화 대상**이다 (`MUST`). 자동화의 목표는 HITL을 늘리는 것이 아니라, 평가 신뢰도를 높여 HITL을 안전하게 제거하는 것이다(§5.1·§15.2).

**행동계약 (`MUST`):**
- HITL Gate는 **비가역(irreversible)·고위험(high-blast-radius) side-effect에만** 배치한다 — R3/R4 action(§4.1.1·§5.5.1) 및 §16.7 Action Guardrail Registry가 명시한 action에 한한다. R0~R2 가역 action에 HITL을 기본 배치하지 않는다.
- 가역적이거나 충분히 평가된 경로는 Code Gate + LLM-Judge Gate(§16.3.1)로 닫고, HITL을 요구하지 않는다.
- **HITL 제거 메커니즘은 단조롭다:** eval 신뢰도↑(§15.2.1 환류로 데이터셋 성장) → §15.3 promotion 임계 충족 → autonomy 승급 → 해당 경로 HITL 점진 제거. 역으로 회귀 탐지 시 자율성 강등(§14.2)으로 HITL을 재도입한다.
- 단, MutabilityTier T0(룰엔진·결제·RBAC, §5.3)와 regulated work 뒷단(§16.6 세무사·노무사 검수·도장)의 HITL은 **eval 신뢰도와 무관하게 영구 유지**한다 — L1 영구 HITL(§9.2·§8.3·§20.2)은 제거 대상이 아니다.

> ⚠️ (크리틱 반영: HITL 과배치 방지 — 일관 확인) 모든 draft(SPEC-EDD-04·PLAN_27 CS-4·PLAN_11 C7·PLAN_06 §0.2·ports GateType)가 **HITL=비가역/고위험에만, 가역 불확실성은 code/judge로** 라는 단일 원칙으로 정렬되어 있다. 과배치(가역 액션에 HITL) 사례 없음. T0·regulated 영구 HITL 예외는 SPEC이 명시적으로 보존.
> 소유권: SPEC=HITL 배치 원칙·제거 방향. promotion 임계 수치·승급 자동화=§15.3·PLAN_11. §16.6 regulated 영구 HITL 예외 인용.

#### SPEC-EDD-05 — §3.5 Automations: 트리거 + 트리아지 인박스

§3.4 실행 모드 표에 행 추가:

| 모드 | 트리거 | 진입점 |
|---|---|---|
| **자동화(goal)** | goal 조건 충족(telemetry/state가 정의된 목표 임계 도달) | ingress(channel=system, trigger=external_event), Automation engine 발신 |

Automation은 사용자 메시지 없이 시작되는 run의 진입 메커니즘이다 (`MUST`). 트리거 종류는 **스케줄(cron)·이벤트(webhook)·goal(목표 조건)** 세 가지이며, 모두 §3.2 `ingress`를 통해 동일한 graph·policy gate·budget·정지 계약(§3.0.3)을 거친다.

**행동계약 (`MUST`):**
- Automation이 만든 run도 `RuntimeIdentity`(§3.0.1)와 pinned version·`PolicySnapshot`(§4)을 carry한다. `trigger_type`은 `scheduled|webhook|external_event` 중 하나로 기록한다(§3.1 state schema 일치).
- Automation 결과 중 side-effect를 동반하는 action은 자동 실행되지 않고 **트리아지 인박스(triage inbox)**로 staging된다 (`MUST`). 인박스 항목은 §5.5 write-path 상태머신(proposed→staged→approved→committed)을 그대로 따르며, R3/R4는 §5.5.2 approval-outbox lifecycle을 거친다.
- 트리아지 인박스 항목은 LLM-Judge Gate(§16.3.1)로 우선순위·go/no-go 분류를 받을 수 있으나, 비가역·고위험(R3/R4)은 HITL(§5.5.3) 통과 전 실행 금지다.
- goal 트리거는 telemetry/state의 결정론적 조건 평가로만 발화한다 — LLM 자가판단으로 임의 run을 시작할 수 없다(§5.1).

> 소유권: SPEC=Automation 진입모드·트리거종류·인박스 write-path 준수. 스케줄러/인박스UI/트리아지 메커니즘=신설 PLAN_33/PLAN_06. §3.1 trigger_type·§5.5 write-path·§5.5.2 outbox 재사용.

#### SPEC-EDD-06 — §18.1.1 Readiness 체크리스트 항목 추가

- [ ] 평가 게이트 3종(Code/LLM-Judge/HITL, §16.3.1)이 분류·배치되어 있고, L0/L1은 Code Gate가 필수다. LLM-Judge Gate는 카테고리별 go/no-go(bool)+reason 형식이며 단독으로 차단력을 가진다.
- [ ] 모든 L1 run은 정지 3중(예산·무진전·반복, §3.0.3)이 강제되며, `failed` 종료 시 `failure_subreason`(no_progress/oscillation)을 root span에 기록한다.
- [ ] L3 실패·저eval·user correction이 §15.2.1 데이터셋 환류 경로(명시적 list_runs→create_dataset→create_example, create_feedback correction)를 통과하고, 환류 payload는 §16.4 data-class 제약(redacted ref)을 지킨다.
- [ ] HITL Gate는 §5.5.3에 따라 비가역·고위험(R3/R4) 및 §16.6 regulated 뒷단에만 배치되고, 그 외 가역 경로는 Code+Judge Gate로 닫혀 있다.
- [ ] Automation(스케줄/이벤트/goal, §3.5)이 만든 run도 정책·정지·write-path/approval 게이트를 우회하지 않고, side-effect action은 트리아지 인박스로 staging된다.

기존 'Quality readiness ... offline task_success >= 0.80' 항목은 유지하되, **judge 기반 카테고리는 연속 점수 임계가 아니라 go/no-go(bool) 충족으로 판정한다**는 단서를 덧붙인다(임계 수치는 PLAN_11/quality_gate_config 소유).

> 소유권: SPEC=readiness 항목(행동계약 형식). 실제 게이트 실행·임계 수치·quality_gate_config=PLAN_06·PLAN_11.

#### SPEC-EDD-07 — §15.1.1 trace span schema 보강

| Span | 필수 attribute (추가분) |
|---|---|
| `agent.run` | (기존) + `failure_subreason`(no_progress/oscillation, §3.0.3) |
| `eval.sample` | (기존 eval dataset/ref, score, rubric version) + `gate_kind`(code/llm_judge/hitl, §16.3.1), `feedback_key`, `judge_verdict`(go/no_go:bool), `judge_reason` |
| `guardrail.block` | (기존 type, block/flag, reason, policy version) + `deterministic_block`(bool — Code Gate 차단 여부) |

행동계약: judge 결과 span은 maker run과 별도 child run으로 남긴다(maker≠checker, LangSmith `testing.trace_feedback()`의 judge 별도 child run 패턴과 일치). `eval.sample`에 기록되는 judge 결과는 연속 점수가 아니라 카테고리별 `judge_verdict:bool` + `judge_reason`이다.

> 소유권: SPEC=span schema 정본(§15.1.1이 'PLAN_29가 대체하지 않는다' 명시). attribute 추가만, sink export 매핑(langsmith.span.kind/session_id 네임스페이스/usage_metadata)은 PLAN_29 위임. 두 네임스페이스 혼용 금지는 PLAN_29 소유.

#### SPEC-EDD-08 — §18.2 테스트 레이어 표 + PLAN_33 참조

| 레이어 | 방법 |
|---|---|
| eval gate 3종 | Code Gate(결정론·side-effect 0 단위테스트) / LLM-Judge Gate(카테고리 go/no-go bool + reason, LangSmith `@pytest.mark.langsmith` + `testing.log_feedback`) / HITL Gate(approval 경로) 분리 검증 |
| 정지(termination) | 예산·무진전·반복 3중 강제 테스트(§3.0.3), `failure_subreason` 기록 검증 |
| 실패→환류 | L3 실패 run → 명시적 dataset 편입 → L2 재평가 → promotion 경로 회귀 테스트(§15.2.1) |

footnote: "EDD × Loop Engineering 합성의 계약·센서·배치 규칙은 신설 **PLAN_33(합성 오버레이)**가 소유한다. PLAN_33은 SPEC 행동계약(§3.0.3·§3.5·§5.5.3·§15.2.1·§16.3.1)을 구현 게이트로 받되, 임계(PLAN_11)·정지 배선(PLAN_27)·sink 운영(PLAN_29)·readiness(PLAN_06)를 침범하지 않는다."

> 소유권: SPEC=테스트 레이어 존재·검증대상. 실제 pytest 경로/마커=TESTING.md, eval CI 배선=PLAN_11/PLAN_29, PLAN_33 합성계약=PLAN_33 footnote.

### 4.3 PLAN_11 (eval_promotion)

> **doc_role**: eval 임계값·judge calibration·promotion/canary/rollback·golden flywheel 메커니즘의 소유 문서. PLAN_33 합성을 위해 LLM-judge 출력형상, LangSmith API 정정, 데이터셋 버전관리 의미, HITL 최소화 연동, flywheel 파이프라인을 검증된 API로 명문화한다(임계값/calibration 정책 소유는 유지).

| id | location | 유형 | 제목 |
|---|---|---|---|
| C1 | §2 Phase 1 (3b 신규) | add_section | LLM-judge 출력 = 카테고리별 go/no-go(bool)+reason |
| C2 | §2 Phase 1 (online/offline) | correction | offline eval API 정정 (evaluate/aevaluate, create_dataset/examples) |
| C3 | §2 Phase 1 (9 신규) | correction | HoldoutDatasetRef as_of/tag + 외부 SHA 이중인덱싱 |
| C4 | §2 Phase 2 (7) | correction | annotation queue/feedback API 정정 (rubric_items, typed feedback_source) |
| C5 | §2 Phase 4 | correction | online eval canary API 정정 (Run Rule REST, Alert) |
| C6 | §2 Phase 1 (5) | correction | flywheel 파이프라인 명문화 |
| C7 | §2 Phase 3 (신규) | add_section | HITL 최소화 — promotion이 HITL을 제거 |
| C8 | §2 Phase 1 (3) | correction | CI(L2) eval = langsmith[pytest] |

#### C1 — LLM-judge 출력형상 = 카테고리별 go/no-go(bool) + reason 누적

**3b.** `[PLAN_33]` LLM-judge는 단일 rubric 점수(연속값)나 불안정 threshold를 산출하지 않는다. 대신 **품질 카테고리마다 독립한 go/no-go(bool) 판정 + 판정 사유(reason/comment)를 누적**한다. 게이트 결정은 카테고리 bool들의 결합이고, reason은 사람이 읽는 근거이자 flywheel 환류 입력이다.

- 카테고리 예시(capability별로 EvalRubricRegistry가 바인딩): EXE-01 `vision_extraction_correct`, MON-03 `grant_match_relevant`/`citation_present`, MON-02 `margin_explanation_faithful`, PEO-01 `constraint_explanation_correct`.
- 권장 구현(openevals): `create_llm_as_judge(prompt=..., feedback_key='<category>', continuous=False, use_reasoning=True)` → `EvaluatorResult{key, score: bool, comment: <reason>}`. `continuous=False`가 bool(go/no-go)을 강제한다.
- 자작 경로(openevals 미사용 capability): `model.with_structured_output(Grade, method='json_schema', strict=True)` — `Grade{reasoning: str, is_correct: bool}`. `reasoning`이 reason 누적 필드다.
- **문자열 카테고리 라벨 금지(검증됨)**: openevals 점수 채널은 수치형이므로 하나의 judge가 문자열 카테고리를 라벨링할 수 없다. **카테고리당 별도 `feedback_key` judge**를 둔다. 카테고리 라벨 표면이 필요하면 `client.create_feedback_config('<key>', feedback_config={'type':'categorical','categories':[{'value':1,'label':'Pass'},{'value':0,'label':'Fail'}]})`.
- 누적 규약: 각 카테고리 judge 결과는 `client.create_feedback(run_id=..., key='<category>', score=<0|1>, comment=<reason>)`로 기록(점수는 bool→0/1, comment는 reason). 동일 run의 동일 trace에 결박(`run_id`·`trace_id` NOT NULL).
- 게이트 합성: 배포/승급 게이트는 '필수 카테고리 전원 go' 규칙으로 평가(임계 결합 규칙·필수 카테고리 집합 SSOT는 Phase 2 `EvalRubricRegistry`·`JudgeCalibrationReport` 소유).
- maker≠checker: judge run은 대상 run의 child run으로 분리 기록(CI 경로는 `t.trace_feedback()`).

> 소유권: 임계값 결합 규칙·필수 카테고리 집합 SSOT=Phase 2 EvalRubricRegistry/JudgeCalibrationReport(PLAN_11). 여기는 출력형상(bool+reason)과 judge 구성 방식만. 계약 필드는 ports.py(PLAN_33) 참조만.

#### C2 — offline eval Phase 1 API 정정

- offline eval 실행 API: `client.create_dataset(dataset_name=...)` → `client.create_examples(dataset_id=..., examples=[{'inputs':..., 'outputs':..., 'metadata':...}])` → `evaluate(target, data=..., evaluators=[...], summary_evaluators=[...], experiment_prefix=..., num_repetitions=..., metadata=..., blocking=True)` (비동기 capability는 `aevaluate(...)`).
- evaluator 시그니처(신형): `def evaluator(inputs, outputs, reference_outputs) -> bool` (카테고리별 go/no-go → C1과 정합).
- before/after 회귀 비교는 **SDK 네이티브** `evaluate_comparative()`를 사용한다(직접 diff 로직 작성 금지).
- tenant 격리 dataset 조회: `list_examples(..., filter='exists(metadata,"tenant_id")')` (langsmith v0.1.83+). split 운영: `list_examples(splits=[...])`.
- 의존성 핀: `langsmith>=0.7.13`.

> 소유권: offline eval(배포 전 회귀 탐지)=PLAN_11. LangSmith sink 운영(redaction/retention/REST 배선)=PLAN_29. 여기는 dataset/evaluate 호출 API만.

#### C3 — HoldoutDatasetRef 재현성 = LangSmith as_of/tag + 외부 SHA 이중인덱싱

**9.** `[PLAN_33]` 검증 결과 LangSmith dataset 버전은 **content-SHA가 아니라** 시점(`as_of`)/태그 기반이다. `HoldoutDatasetRef.sha_ref`를 'LangSmith 내부 content-SHA'로 가정하는 해석을 폐기한다.

- **LangSmith 측 버전 핀**: dataset 버전은 `client.update_dataset_tag(dataset_name=..., as_of=<timestamp>, tag='<tag>')`로 태깅, 재현 조회는 `list_examples(dataset_name=..., as_of='<tag-or-timestamp>')`(content-SHA 조회 아님).
- **외부 SHA stamping**: `sha_ref`는 LangSmith 내부 식별자가 아니라, redaction/anonymization을 거친 curated 스냅샷 바이트를 자체 해싱해 박는 **외부 무결성 스탬프**다. tombstone/anonymization 추적 앵커.
- **이중인덱싱 규약**: 한 holdout 스냅샷 = (LangSmith `as_of`/`tag`) ↔ (외부 `sha_ref`) 1:1 매핑. eval/replay는 `as_of`로 데이터를 가져오고, 무결성·privacy 추적은 `sha_ref`로 검증.
- §1.2의 'HoldoutDatasetRef with SHA/ref' 문구는 외부 스탬프 의미로 읽되, LangSmith 측 재현은 `as_of`/`tag`임을 명시.

⚠️ ports.py `HoldoutDatasetRef` 필드 자체에 LangSmith `as_of`/`tag` 좌표를 추가하는 계약 변경은 **PLAN_33/ports 소유** — 본 항목은 의미 정정과 사용 규약만 박고, 필드 추가 제안은 PLAN_33 change-set으로 위임.

> 소유권: 데이터셋 재현성=PLAN_11. ports.py 필드 시그니처 변경=PLAN_33/ports. LangSmith retention/sink 운영=PLAN_29.

#### C4 — annotation queue/calibration feedback API 정정

- annotation queue 생성: `client.create_annotation_queue(name=..., description=..., rubric_instructions=..., rubric_items=[{'feedback_key':..., 'description':..., 'score_descriptions':..., 'value_descriptions':..., 'is_required':True}])`. `rubric_items[].feedback_key`는 C1의 카테고리 키와 동일하게 정렬.
- `judge_disagreement_threshold` 초과 샘플 라우팅은 online 경로의 Run Rule `add_to_annotation_queue_id`(C5)로, 또는 offline 경로에서 명시적으로 큐에 example 추가로 수행.
- SME 재라벨은 `client.create_feedback(run_id=..., key='<category>', score=..., comment=..., correction=<golden_seed>)`로 기록하고, **`feedback_source`는 typed 객체**(App/API/Model/AutoEval)로 지정(scalar `feedback_source_type` 문자열 아님 — 검증됨). 자동 judge=AutoEval source, SME 재라벨=App/API source.
- 기존 feedback 수정은 `client.create_feedback`가 아니라 **PATCH** `/api/v1/feedback/{id}`로 한다(덮어쓰기 금지, 정정만).
- `JudgeCalibrationReport.annotation_queue_routing` 규칙은 위 큐/threshold 라우팅의 설정 표면이다.

> 소유권: judge calibration·disagreement threshold·annotation queue routing=PLAN_11(JudgeCalibrationReport). Run Rule REST 배선 운영(sampling/retention)=PLAN_29(C5 cross-ref).

#### C5 — online eval canary API 정정

- **online eval은 Python client 메서드가 없다** — Run Rule은 **REST(또는 Terraform)** 로만 생성: `POST /api/v1/runs/rules` body `{display_name, sampling_rate(필수), filter, evaluators[], code_evaluators[], add_to_dataset_id, add_to_annotation_queue_id, add_to_dataset_prefer_correction, use_corrections_dataset, group_by='thread_id', webhooks[], alerts[]}`.
- online eval을 켜면 해당 trace가 **extended retention으로 자동 승급**된다(비용 발생) — sampling_rate를 보수화(정상 5% / 오류 100%, PLAN_29 §8 정렬).
- canary 강등 트리거 경보: Alert는 `POST /v1/platform/alerts/{session_id}` body `{attribute: latency|error_count|feedback_score|run_latency|run_count|total_cost, aggregation: avg|sum|pct, window: 1-60min, action: pagerduty|webhook|dynatrace|slack}`. 저eval은 `attribute='feedback_score'`, 고비용은 `attribute='total_cost'`.
- thread(=run trajectory) 단위 집계는 Run Rule `group_by='thread_id'`. join key: 동일 `thread_id`를 LangGraph checkpoint thread_id ↔ LangSmith thread key로 일치(ObservabilityEnvelope `trace_id`/`run_id` ↔ checkpoint_id+thread_id).

⚠️ Run Rule/Alert **REST 엔드포인트의 운영계약**(redaction/retention/배선)은 PLAN_29 소유 — 본 항목은 canary 승급/강등이 어떤 API를 호출하는지(메커니즘)만 박고, sink 정책은 PLAN_29를 따른다.

> 소유권: canary 승급/강등·rollback 결정=PLAN_11. Run Rule/Alert REST 운영계약=PLAN_29.

#### C6 — flywheel 파이프라인 명문화

1. **correction 시드**: 낮은 카테고리 go/no-go(bool=Fail) 또는 `user_correction` 급증 시 `client.create_feedback(run_id=..., key='<category>', score=0, comment=<reason>, correction=<golden_corrected_output>)`로 golden seed를 남긴다.
2. **online 라우팅**: Run Rule(`POST /api/v1/runs/rules`)에 `add_to_annotation_queue_id`(SME 검토) 또는 `add_to_dataset_id` + `add_to_dataset_prefer_correction=True` + `use_corrections_dataset` 설정. prefer_correction은 raw output 대신 SME correction을 dataset 정답으로 채택.
3. **명시적 trace→dataset 승격(불변식)**: '_traces are not automatically datasets_' — 자동 변환 금지. SME 승인·redaction(`redaction_policy_ref`) 통과 후 **명시적으로** `client.list_runs(..., error=False)`로 후보를 골라 `client.create_dataset(...)` + `client.create_example(s)(...)`로 편입.
4. **assertion gate**: 편입 직전 `test_evaluator`가 key+claim 단위 사전 검증을 통과해야 한다(`assertion_eval_passed=True`). 통과분만 `test/evals/golden/{capability}/`로.

이 4단계가 실패→데이터셋 환류 플라이휠의 SSOT다.

> 소유권: golden flywheel 메커니즘=PLAN_11. redaction_policy_ref 준수·Run Rule REST 배선 운영=PLAN_29(호출 파라미터만 박고 정책 위임).

#### C7 — HITL 최소화: promotion이 HITL을 제거한다

`[PLAN_33]` HITL Gate는 최소화 대상(인간 리소스가 가장 비싼 게이트)이다. PLAN_11 promotion 파이프라인이 곧 'HITL 최소화'의 메커니즘이다:

- **승급 = HITL 제거**: capability×tenant의 eval 신뢰도(필수 카테고리 go/no-go 안정 + Wilson 하한 충족 + 롤백 0)가 임계를 넘으면 `propose_autonomy_upgrade`로 자율도를 올리고, **그 결과로 해당 결정 경로의 HITL 체크포인트(interrupt 승인)를 제거/완화**한다. 자율도 상향의 실질 효과는 'judge/code gate가 인간 승인을 대체'하는 것.
- **비가역·고위험만 HITL 잔류**: 승급 후에도 비가역·고위험 side-effect(외부 제출·환불·계약성 행위)는 HITL 유지(MutabilityTier T0/T3은 승급 불가, L4 거부 — 기존 Phase 2 규칙).
- **자율도 ∝ 결정론**: 안쪽(L0 step)은 항상 결정론 code gate 필수, 바깥(L3)일수록 judge/HITL 허용. promotion은 'judge 신뢰도가 충분히 검증된 카테고리'에 한해 HITL→judge gate로 강등하고, judge가 흔들리면(`judge_disagreement_threshold` 초과) annotation queue로 HITL을 다시 끌어올린다(역방향 안전).
- **역방향(강등)**: online canary에서 저eval/오류/고비용(C5 Alert) 감지 시 자동 강등(L3→L2) + 해당 경로 HITL 재활성. HITL 최소화는 단조 감소가 아니라 eval 신뢰도에 비례하는 양방향 제어.
- HITL 제거/유지 경로는 `PromotionProposal.proposed_tier` ↔ capability별 HITL 정책 매핑으로 audit 가능(승인·강등 모두 audit 기록).

> 소유권: promotion/승강 워크플로=PLAN_11. HITL interrupt/resume 런타임 배선·상태머신=PLAN_27, kernel interrupt/resume 계약=ports.py. 여기는 정책 매핑만.

#### C8 — CI(L2) eval = langsmith[pytest]

- CI(L2) eval은 `langsmith[pytest]` 플러그인 위에서 실행: `@pytest.mark.langsmith(output_keys=..., test_suite_name=..., cached_hosts=...)`.
- 입출력/레퍼런스/피드백 로깅: `from langsmith import testing as t` → `t.log_inputs(...)`, `t.log_outputs(...)`, `t.log_reference_outputs(...)`, `t.log_feedback(key='<category>', score=<0|1>)`. judge 카테고리는 `t.trace_feedback()`로 **judge를 별도 child run으로 분리**(maker≠checker 강제).
- 단언 헬퍼: `expect(value).to_contain(...)`, `expect.edit_distance(...).to_be_less_than(...)`, `expect.embedding_distance(...)`.
- CLI/병렬: `pytest --langsmith-output tests`, `pytest -n auto`. forked-PR dry-run은 `LANGSMITH_TEST_TRACKING=false`. env: `LANGSMITH_TEST_SUITE`/`LANGSMITH_EXPERIMENT`/`LANGSMITH_EXPERIMENT_METADATA`/`LANGSMITH_TEST_CACHE`.
- regression suite는 `pytest -m regression`(머지 차단), capability suite는 `pytest -m capability`(비차단). cheap_grader는 결정론 code gate라 LLM 호출 없이 통과해야 한다.

> 소유권: CI 품질게이트(L2) eval 실행 방식=PLAN_11(eval 메커니즘)·PLAN_06(상시 게이트) 경계. readiness/머지차단 정책=PLAN_06(cross-ref). 마커 경로=TESTING.md(기존 -m regression/capability 재사용).

### 4.4 PLAN_27 (agent_runtime_orchestration_contract)

> **doc_role**: Agent run의 생성·실행·중단·승인·재개·dispatch·복구·종료의 런타임/오케스트레이션 계약(durable state machine, all-tool ToolPolicyGateway, approval/outbox atomicity, budget ledger 기반 정지 강제, deterministic replay, async identity handoff)을 소유한다. EDD의 정지·외부강제·L0순수성 메커니즘의 배선 지점.

| id | location | 유형 | 제목 |
|---|---|---|---|
| CS-1 | §4.2.1 (신설) | add_section | 무진전/오실레이션 정지 조건 (NO_PROGRESS/STALLED) |
| CS-2 | §4.2.2 (신설) | add_section | interrupt 노드 resume 재실행 안전성 (side-effect 배치 + outbox) |
| CS-3 | Task 6 Step 4 | modify | deterministic replay = 재실행 → model+seed+temp 핀 |
| CS-4 | §4.3.1 (신설) | add_section | HITL 최소화 배치 규칙 (비가역·고위험만 interrupt) |
| CS-5 | Task 7 Step 3 | modify | BudgetLedger/FailureEnvelope에 무진전·오실레이션 분류 |
| CS-6 | Task 9 / Task 1 | add_red_stub | 무진전/오실레이션 RED 테스트 + self-check 확장 |

#### CS-1 — 무진전/오실레이션 정지 조건 추가

현재 정지 강제는 turn/step/token/cost/wall-clock 5종 한도만 본다(`budget.py::evaluate_budget`). L1의 3중 정지(반복/무진전/예산) 중 '무진전'·'오실레이션'을 런타임이 **코드로** 강제한다(외부강제).

**신규 TerminationReason 후보 2종** (ports.py 계약 변경은 단일 PR 동기화):
- `NO_PROGRESS = "no_progress"` — 연속 N턴 동안 run state의 진전 서명(progress signature)이 동일하거나 도구 결과가 동일 에러로 반복될 때.
- `STALLED = "stalled"` — 동일 (tool_name, args_schema_hash, input_payload_ref) 호출이 임계 횟수 이상 사이클로 반복(오실레이션)될 때.

**budget ledger 확장(소유 유지 — PLAN_27)**: `BudgetUsage`에 진전 추적 필드를 더하고 `evaluate_budget`에 무진전/오실레이션 분기 추가(미배선 `TimeoutPolicy.idle_timeout_ms`도 배선).

```text
progress signature = hash(run_state_projection_subset)  # 결정 가능한 상태 부분집합만
rules (evaluate_budget 확장):
  - if idle_timeout_ms and elapsed_since_last_progress_ms >= idle_timeout_ms: TIMED_OUT  # 스트리밍/IO hang
  - if no_progress_turns >= max_no_progress_turns: NO_PROGRESS
  - if repeated_tool_signature_count >= max_repeated_tool_calls: STALLED
```

**RuntimeControlKnobs 신규 knob**(단일 PR 동기화 대상): `max_no_progress_turns: int = 0`(0=무제한), `max_repeated_tool_calls: int = 0`.

**검증결과 정합**: TerminationReason은 우리 도메인 enum(외부 의존 없음). NO_PROGRESS/STALLED는 LangGraph recursion_limit(GraphRecursionError)와 별개 — recursion_limit은 graph 슈퍼스텝 상한일 뿐 의미적 무진전을 모른다. **maker≠checker**: 무진전/오실레이션 판정은 maker(agent loop) 외부의 결정론적 ledger 함수가 수행(self-judge 금지).

> 소유권: 정지 강제 배선·budget ledger·TerminationReason enum=PLAN_27/budget.py. 결정론적 자원/진전 한도이므로 PLAN_11 침범 아님. ports.py 계약 변경은 §5 단일 PR 동기화.

#### CS-2 — interrupt 노드 resume 재실행 안전성

**라이브 검증된 불변식**: `interrupt()` + `Command(resume=)`로 재개할 때, interrupt를 포함한 노드는 **resume 시 처음부터 재실행**된다. interrupt 호출 *앞*의 모든 side-effect는 resume마다 중복 실행된다.

**명문 규칙(런타임 계약, 외부강제)**:
1. **L0 step 순수성**: plan→execute→verify의 L0 step 본문은 외부 부수효과 0. 외부 쓰기는 L0 안에서 직접 일어나지 않는다.
2. **side-effect는 interrupt 뒤에만**: 모든 외부 쓰기(notify/commit/driver write)는 `interrupt()` 호출 **뒤** 분기에서만. interrupt 앞은 멱등 재실행 가능한 순수 준비(envelope 생성·preview 산출·approval_request staging)만.
3. **idempotency-guard = outbox**: 실제 외부 발송은 `outbox` 행(§7.1 `UNIQUE(tenant_id, idempotency_key)` + `UNIQUE(approval_request_id)`)으로만. resume 재실행해도 outbox insert는 unique 제약으로 1회만. `graph_resumes`의 `resume_nonce`가 재진입을 1회로 제한.
4. **§4.2 Rules 보강**: 'Side-effects MUST NOT precede the interrupt within a node; all external writes are gated by an outbox row whose uniqueness key (idempotency_key / approval_request_id) makes resume re-execution a no-op.'

**검증결과 정합**: HITL resume 동안 동일 trace 유지는 PLAN_29의 `tracing_context(parent=...)` 책임 — 여기서는 '동일 thread_id/run_id를 join key로 보존'만(§4.6 위임). status=interrupted 마커는 LangGraph Server 전용이라 OSS in-process에서는 `graph_runs.status='waiting_approval'`이 권위(혼용 금지).

> 소유권: interrupt/resume/outbox atomicity=PLAN_27 Task 3·§4.3. trace 유지(tracing_context)·sink=PLAN_29. eval 무관(PLAN_11 침범 아님).

#### CS-3 — deterministic replay = 재실행 → model+seed+temp 핀

**라이브 검증**: replay는 **저장된 출력 재생이 아니라 노드 재실행**(get_state_history/get_state/update_state로 특정 checkpoint부터 re-execute; 캐시 재생 아님). 모델 호출이 끼면 버전만 핀해도 출력이 비결정적이다.

```text
Replay re-executes nodes from a checkpoint; it does NOT replay cached outputs.
Therefore deterministic replay of any node that issues a model call additionally REQUIRES pinning the sampling envelope on the ModelRequest/RuntimeIdentity:
  - model_name (이미 RuntimeIdentity.model_name 존재)
  - seed
  - temperature (and top_p if used)
If seed/temperature are not pinnable for the provider, the run is NOT byte-deterministic; replay/eval comparison MUST then compare state/decision categories (예: 승인여부·도구선택·TerminationReason) — NOT raw model text.
```

**ports.py 영향(단일 PR 동기화 후보)**: `ModelRequest`에 `seed: int | None`, `temperature: float | None`(또는 `sampling_ref: str`) 핀 가능 필드 추가 검토.

**검증결과 정합 — eval 경계**: '핀 불가 시 raw text 아닌 state/decision 카테고리 비교'는 L2 golden 비교 *방식*에 대한 런타임 제약 명시일 뿐, eval 비교 로직·임계값·judge는 PLAN_11 소유. LangSmith replay/캐시는 `LANGSMITH_TEST_CACHE`(L2 CI 캐시)와 별개(혼동 금지).

> 소유권: deterministic replay/version pin=PLAN_27 Task 6. eval 비교 임계값·judge·golden flywheel=PLAN_11. LangSmith 캐시 env=L2 CI(PLAN_11/TESTING).

#### CS-4 — HITL 최소화 배치 규칙 (비가역/고위험만 interrupt)

HITL Gate(인간)는 **최소화 대상**(리소스 최대). interrupt는 비가역·고위험 외부 부수효과에만. eval 신뢰도↑→promotion 승급→HITL 점진 제거가 메커니즘(메커니즘=PLAN_11; 여기는 *배치 규칙*만).

```text
reversibility(envelope) × action_risk_tier → decision.kind
  - R0/R1 read/context (가역, 부수효과 0)            -> EXECUTE_SYNC (HITL 금지)
  - R2 가역 쓰기(인앱 알림 등, 되돌리기 가능)          -> EXECUTE_SYNC 또는 자동(autonomy_limits 내) — HITL 금지가 기본
  - R3/R4 비가역·외부 발송(카카오 알림톡·결제·공유)   -> STAGE_AND_INTERRUPT / ENQUEUE_OUTBOX_AFTER_APPROVAL (HITL 필수)
  - platform_service_account auth_type 의 R3+         -> HITL 의무(RuntimeIdentity.auth_type, ports.py 기존 규약 정합)
```

**불변식**: HITL은 'LLM이 불확실해서'가 아니라 '효과가 비가역이라서' 건다. 가역 액션 불확실성은 HITL이 아니라 (a) 결정론 code gate 또는 (b) LLM-as-Judge go/no-go(PLAN_11)로 처리.

**PLAN_31 정합**: Task 1 §4.2 T11-F2(hitl_approval_timeout_ms·worker slot 반납·sweeper)는 'interrupt를 건 뒤' 처리이고, 본 규칙은 'interrupt를 걸지 말지'의 배치 — 상호보완(중복 아님).

> 소유권: interrupt 발생 결정(authorize→decision.kind)=PLAN_27 §4.3 ToolPolicyGateway. 'eval신뢰도→promotion→HITL제거' 메커니즘=PLAN_11(명시). ApprovalGate/autonomy_limits=ports.py·PolicySnapshot 재사용.

#### CS-5 — BudgetLedger/FailureEnvelope에 무진전·오실레이션 분류

**FailureEnvelope.failure_class 확장**:
```python
failure_class: Literal[
    "provider_error", "tool_error", "policy_denied", "timeout",
    "budget_exhausted", "version_unavailable",
    "no_progress", "stalled",   # PLAN_33 합성: L1 무진전/오실레이션 정지
]
```
참고: `RetryPolicy.retry_on`(기본 `('provider_error','timeout')`)에는 `no_progress`/`stalled`를 **넣지 않는다** — 무진전/오실레이션은 재시도로 은폐하면 안 되는 결정적 정지(기존 RetryPolicy docstring 'transient만 재시도' 정합).

**BudgetLedger 진전 추적 필드 추가**:
```python
@dataclass
class BudgetLedger:
    run_id: str
    max_turns: int
    step_budget: int
    token_budget: int
    wall_clock_deadline: datetime
    per_tool_timeout_ms: int
    max_no_progress_turns: int = 0      # 0=무제한
    max_repeated_tool_calls: int = 0    # 0=무제한 (오실레이션 상한)
```

**rollup 규칙**: child subagent가 NO_PROGRESS/STALLED로 정지하면 parent ledger에 `failure_class='no_progress'|'stalled'`로 rollup되며 parent의 무진전 카운터와 합산되지 않는다(child 정지는 termination_candidate로만 상신).

> 소유권: BudgetLedger·FailureEnvelope·subagent budget rollup=PLAN_27 Task 7. RetryPolicy=ports.py 기존 계약 재사용(변경 없음).

#### CS-6 — 무진전/오실레이션 RED 테스트 + self-check 확장

**Task 1 RED stub 보강** — `test/integration/test_runtime_state_machine.py`(awaiting_impl 유지):
```python
def test_no_progress_terminates_run_before_budget_exhausted():
    """동일 progress signature가 max_no_progress_turns 연속이면
    BUDGET_EXHAUSTED 전에 NO_PROGRESS로 정지해야 한다(헛도는 루프 외부강제)."""
    raise NotImplementedError("evaluate_budget must emit NO_PROGRESS on stalled progress signature")


def test_oscillating_tool_calls_terminate_as_stalled():
    """동일 (tool_name,args_schema_hash,input_payload_ref) A->B->A->B 반복이
    max_repeated_tool_calls를 넘으면 STALLED로 정지해야 한다."""
    raise NotImplementedError("evaluate_budget must emit STALLED on oscillation")
```

**Task 9 Step 2 self-check 확장** — `test/unit/domain/test_runtime_contracts.py`가 `TerminationReason`에 `NO_PROGRESS`/`STALLED`, `FailureEnvelope.failure_class`에 `no_progress`/`stalled`, `RuntimeControlKnobs`/`BudgetLedger`에 `max_no_progress_turns`·`max_repeated_tool_calls` 존재를 exact-field 검증.

**TESTING.md 영향 메모**: 본 RED 케이스는 기존 'durable runtime state machine → test_runtime_state_machine.py' 행 아래 포함(신규 행 추가 불필요). TESTING.md 실제 편집은 TESTING.md 소유자로 별도 처리.

> 소유권: test_runtime_state_machine.py·test_runtime_contracts.py·Task 9 self-check=PLAN_27 §3 Target File Map. TESTING.md 행 편집=TESTING.md(기존 매핑 재사용).

### 4.5 PLAN_29 (langsmith_observability_contract)

> **doc_role**: LangSmith/OTel sink 운영 계약(SSOT): sink topology·ObservabilityEnvelope의 sink-facing 표면·redaction/retention/purge 운영·Run Rule/Alert 배선·eval/cost/SLO/readiness evidence metadata. 임계값/승급(PLAN_11)·런타임 상태머신(PLAN_27)·privacy 원칙(PLAN_06)은 소유하지 않는다.

| id | location | 유형 | 제목 |
|---|---|---|---|
| P29-C1 | §4.5 (신설) | add_section | OTel-native → LangSmith OTLP 배선 |
| P29-C2 | §5.1 (신설) | new_contract | Envelope → span attribute 매핑표 (네임스페이스 혼용 금지) |
| P29-C3 | §5.1 / §12 | add_red_stub | 네임스페이스 혼용 금지 RED 센서 |
| P29-C4 | §4.6 (신설) | new_contract | Run Rule / Alert 배선 — REST/Terraform 전용 |
| P29-C5 | §8 | add_note | online eval = extended-retention 자동승급 비용 + redaction |
| P29-C6 | §9.1 (신설) | new_contract | Feedback/Flywheel 운영 — PATCH·typed source·명시 변환 |
| P29-C7 | §9.1 / §10 | add_note | 25,000 runs/trace 상한 |
| P29-C8 | §14 (신설) | add_section | Dependency Pins |
| P29-C9 | §2 Anchor Map | registry_update | PLAN_33 anchor 행 추가 |

#### P29-C1 — §4.5 OTLP Exporter Wiring

LangSmith export는 **OTel-native OTLP/HTTP 경로**를 1차 운영 경로로 고정한다. 다음 env·엔드포인트만 정본:

| env | 값 | 비고 |
|---|---|---|
| `LANGSMITH_OTEL_ENABLED` | `true` | OTLP export 활성 스위치 |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `https://api.smith.langchain.com/otel` (hosted) / self-host base URL | sink mode가 결정 |
| `OTEL_EXPORTER_OTLP_HEADERS` | `x-api-key=<secret-ref>,Langsmith-Project=<project>` | API key는 secret manager 참조만 |

운영 요구사항:
- exporter는 `disabled_local_only`·`otel_collector_only` sink mode에서 비활성(fail-closed). `otel_collector_only`는 vendor-neutral collector로만.
- 필요 OTel 의존성: `opentelemetry-sdk` + `opentelemetry-exporter-otlp-proto-http`(§14). OTLP/gRPC 아니라 **proto-http** 경로 정본.
- `Langsmith-Project` 헤더는 §4.2 project 네이밍(`{env}-{service}-{tenant_or_partition}`)을 따르되, 헤더 tenant 분리가 유일한 격리 통제가 되어선 안 된다.
- exporter 실패는 §4.4 outage behavior로 회수하며, **재시도 시 redaction을 낮추지 않는다**(§7 단방향 경계).

> 소유권: sink topology·exporter boundary=PLAN_29 §1. 런타임 span emit 메커니즘(PLAN_27)·privacy 값(PLAN_06) 미침범.

#### P29-C2 — §5.1 Envelope → Span Attribute 매핑표 (네임스페이스 혼용 금지)

LangSmith는 두 입력 경로가 있고 서로 다른 키를 쓴다 — **혼용 금지**: OTLP 경로(정본)는 `langsmith.*` 네임스페이스, SDK 경로(@traceable·ls.trace, 보조)는 `session_id`/`thread_id` metadata. 한 span에 두 네임스페이스를 동시에 쓰지 않는다.

| Envelope 필드 | OTLP span attribute | 비고 |
|---|---|---|
| `session_id` | `langsmith.trace.session_id` | thread/세션 결합 키. SDK metadata와 **혼용 금지** |
| `span_kind` | `langsmith.span.kind` | |
| `tenant_id`,`store_id`,`capability`,`data_class`,`retention_class`,`policy_snapshot_hash` 등 | `langsmith.metadata.<key>` | §4.2 run tag 동일 키 |
| cost(token/usage) | `usage_metadata`(`input_tokens`/`output_tokens`/`total_tokens`) + `ls_provider`/`ls_model_name` | §10 cost evidence 연결 |
| `trace_id`/`span_id`/`parent_span_id`/`traceparent` | 표준 OTel trace context(W3C traceparent) | checkpoint_id+thread_id ↔ trace_id/run_id join 키 |

- deepagents subagent span은 `lc_agent_name` 필터로 식별. join 규약: 동일 `thread_id`를 LangGraph checkpoint thread key이자 LangSmith thread key로 사용. HITL resume 시 SDK 경로를 보조로 쓸 경우 `tracing_context(parent=headers)`로 parent 전달.
- 한 trace는 **25,000 runs 상한**을 가진다(§8 sampling 설계 제약).

> 소유권: §1 Authority Boundary — sink-facing correlation field set/required span attributes=PLAN_29. envelope 필드 정의 자체=ports.py(35필드 SSOT), 본 매핑은 투영일 뿐 필드 추가/변경 안 함.

#### P29-C3 — 네임스페이스 혼용 금지 RED 센서

`test/unit/observability/test_trace_schema.py`에 케이스 추가(`pytest.mark.awaiting_impl("PLAN_29 span_namespace_no_mix")`):
1. OTLP 경로 export 시 한 span에 `langsmith.trace.session_id`(OTLP)와 SDK `session_id`/`thread_id` metadata가 **동시 부재** 검증.
2. `session_id`가 OTLP에서 `langsmith.trace.session_id`로, `span_kind`가 `langsmith.span.kind`로 매핑됨 검증(§5.1 회귀).

§12 Test Mapping의 test_trace_schema.py 항목에 귀속.

> 소유권: §12 Test Mapping=PLAN_29('New RED stubs must use source-bearing markers' 명시). 마커 문법/semantics 정본=TESTING.md. test_trace_schema.py는 §12에 이미 등재.

#### P29-C4 — §4.6 Run Rule / Alert 배선 (REST/Terraform 전용)

L3 online eval과 alert는 **LangSmith Python client에 대응 메서드가 없다.** REST 또는 Terraform으로만.

**Run Rule** — `POST /api/v1/runs/rules`: `display_name`, `sampling_rate`(필수), `filter`(tenant 필터 `exists(metadata,"tenant_id")`, v0.1.83+), `group_by='thread_id'`, `evaluators[]`(LLM-judge), `code_evaluators[]`(결정론), 환류용 `add_to_dataset_id`/`add_to_annotation_queue_id`/`add_to_dataset_prefer_correction`/`use_corrections_dataset`, `webhooks[]`, `alerts[]`.

**Alert** — `POST /v1/platform/alerts/{session_id}`: `attribute` ∈ {`latency`,`error_count`,`feedback_score`,`run_latency`,`run_count`,`total_cost`}, `aggregation` ∈ {`avg`,`sum`,`pct`}, `window` 1–60min, `action` ∈ {`pagerduty`,`webhook`,`dynatrace`,`slack`}.

운영 요구사항: Run Rule/Alert는 Terraform 또는 REST 스크립트로 선언적·감사가능 관리. `evaluators[]` 환류 결과는 §9 eval dataset privacy(tenant 파티셔닝·redaction)를 따른다. Alert action 대상 자격증명은 secret manager ref로만.

> 소유권: §1·§2 — Run Rule/Alert는 sink 운영 배선(REST endpoint·파라미터). 임계값·judge calibration·promotion=PLAN_11. Alert attribute 값=운영 메트릭(§10 cost/SLO).

#### P29-C5 — online eval = extended-retention 자동승급 비용 + redaction

§8 Operational requirements에 추가:
- **online eval(L3, §4.6 Run Rule evaluators) 적용 trace는 LangSmith가 자동으로 extended retention으로 승급한다 — 비용 영향.** 따라서 (a) online eval `sampling_rate`는 비용·25,000 runs/trace 상한 고려, (b) extended-retention 승급 trace도 §7 redaction-before-emit를 위반하지 않는다(승급은 보존기간만 늘릴 뿐 raw payload 노출 불가).
- online eval extended retention 비용은 §10 `cost_budget`/`slo_readiness` evidence에 비용 차원으로 포함.

> 소유권: §1 — Redaction/retention operations·Cost/SLO evidence=PLAN_29. privacy 원칙(왜 redact)=PLAN_06.

#### P29-C6 — §9.1 Feedback & Golden Flywheel Wiring

- feedback 생성: `client.create_feedback(run_id, key, score, comment, correction)`. `correction`=golden seed.
- feedback **수정은 PATCH** `/api/v1/feedback/{id}` (POST 재생성 아님 — 멱등/감사 보존).
- `feedback_source`는 **typed 객체**(App/API/Model/AutoEval). scalar `feedback_source_type` 문자열로 다루지 않는다.
- **trace는 자동으로 dataset이 되지 않는다**. 환류은 명시적 변환: `list_runs(error=False)` → `create_dataset` → `create_example(s)`. 변환 시 §9 tenant 파티셔닝·anonymization·redaction 적용.
- annotation queue: `create_annotation_queue(name, description, rubric_instructions, rubric_items=[{feedback_key, description, score_descriptions, value_descriptions, is_required}])`. queue payload도 §7 단방향 redaction 경계.
- 카테고리 라벨: `client.create_feedback_config(key, feedback_config={'type':'categorical','categories':[{'value':1,'label':'Pass'},{'value':0,'label':'Fail'}]})`.

임계값·calibration·승급/canary/rollback·golden flywheel *메커니즘 결정*=PLAN_11. PLAN_29는 위 API 운영 배치와 privacy/redaction 정합만.

> 소유권: §1 — Eval trace linkage(run/eval evidence metadata)=PLAN_29, thresholds/calibration/canary/rollback=PLAN_11. feedback create/PATCH·feedback_source·trace→dataset 변환=sink-facing 운영 API(PLAN_29).

#### P29-C7 — 25,000 runs/trace 상한

§5.1의 **25,000 runs/trace 상한**은 운영 설계 제약: 장기 trajectory(L1 run)·다수 subagent fan-out이 한 trace에 누적되어 상한을 넘으면 trace가 잘리거나 거부될 수 있다. (a) 긴 trajectory는 session/thread 경계로 분할(`langsmith.trace.session_id`로 묶음), (b) §4.6 Run Rule `sampling_rate`·§8 retention sampling을 이 상한과 함께 산정. §10 `slo_readiness`/`agent_trace_spans` evidence가 검증.

> 소유권: §1 sink topology·sink-facing operations·readiness evidence=PLAN_29. session/thread 경계는 §5.1 join 규약 참조만(runtime 상태머신=PLAN_27 아님).

#### P29-C8 — §14 Dependency Pins

| 의존성 | 핀 | 용도 |
|---|---|---|
| `langsmith` | `>=0.7.13` | client(create_dataset/create_examples/evaluate/aevaluate/create_feedback), tenant filter `exists(metadata,...)`(v0.1.83+), pytest plugin |
| `opentelemetry-sdk` | (otel exporter 호환) | OTLP span emit(§4.5) |
| `opentelemetry-exporter-otlp-proto-http` | (sdk 호환) | LangSmith OTLP/HTTP export(§4.5, proto-http) |

운영 요구사항: 위 패키지(특히 `openevals`/`agentevals` 추가 시)는 **infrastructure 레이어에서만** import(Clean Arch §4 — domain/application 의존 금지). langsmith CI pytest 경로도 sink-facing 운영 의존성으로 귀속하며, 마커/테스트 경로 정본은 TESTING.md.

> 소유권: sink/exporter 의존성 핀=PLAN_29(§1 exporter boundary, §11). openevals/agentevals infra 격리=Clean Arch 정본 참조만. 마커/테스트 경로=TESTING.md.

#### P29-C9 — PLAN_33 anchor 행 추가

§2 Normative Anchor Map 표에 추가:

| Contract | Normative anchor | PLAN_29 contribution |
|---|---|---|
| L2/L3 eval sink wiring (EDD 4중 루프) | PLAN_33 (EDD×Loop 합성), PLAN_11 (thresholds) | L2 offline eval은 `evaluate()/aevaluate()`, L3 online eval은 Run Rule REST(§4.6); PLAN_33이 배치한 게이트(code/LLM-judge/HITL)의 LangSmith sink-facing 배선을 PLAN_29가 제공 |

또한 §1 Authority Boundary 표 'Eval trace linkage' 행 'Delegated authority' 칸에 'PLAN_33 owns 4중 평가루프 배치 규칙 및 단일 Evaluation Contract SSOT' 추가.

> 소유권: §2 Normative Anchor Map=PLAN_29. 임계값=PLAN_11, 배치규칙=PLAN_33, sink배선=PLAN_29 3분할 유지.

### 4.6 PLAN_06 (crosscutting)

> **doc_role**: 전 capability에 걸치는 크로스커팅(보안·PII·Trace·Cost·Autonomy·eval→promotion)의 상시 병행 + 출시 게이트(readiness gate) 소유. PLAN_33의 L2/L3 결정론-매핑·online eval automation 운영계약·cost 1급 메트릭을 readiness/상시게이트 표면에서 강제한다.

| id | location | 유형 | 제목 |
|---|---|---|---|
| P06-EDD-1 | Phase 2.5 (신설) | add_section | Automations + 트리아지 인박스 = Run Rule 운영계약 |
| P06-EDD-2 | §0.2 (신설) | add_section | 게이트 결정론 매핑 (4중 루프 × 3종) |
| P06-EDD-3 | Phase 5 Cost | add_note | Cost를 1급 readiness 메트릭으로 |
| P06-EDD-4 | Phase 6 | modify | 출시 게이트에 결정론 매핑 + online eval automation |
| P06-EDD-5 | §7 Notes | add_note | PLAN_33 연계 + Evaluation Contract SSOT 경계 |

#### P06-EDD-1 — Phase 2.5 Automations & Triage Inbox

> **범위 경계**: 트리거 *진입점* 자체(channel=cron/event/user_message)는 **SPEC §3.4 실행 모드** 소유. 이 Phase는 그 트리거가 만든 live run에 대한 **online eval automation(L3) + 트리아지 인박스 라우팅의 readiness/상시게이트 계약**만 추가. threshold·calibration=PLAN_11, sink REST 배선·redaction-before-export·retention=PLAN_29. 여기는 *어느 게이트가 release를 막는가*만.

**Automation 트리거 분류(SPEC §3.4 정합, EDD L3 매핑)**:

| 트리거 | SPEC §3.4 ingress | L3 online eval | readiness 관점 |
|---|---|---|---|
| 스케줄(cron) | `channel=cron, trigger=scheduled` | sampling 기반 | unattended 실행 → 100% guardrail 강제 필수 |
| 이벤트(webhook) | `channel=event, trigger=webhook/external_event` | sampling 기반 | 외부입력 → prompt_injection 회귀 통과 필수 |
| goal/대화 | `channel=web/app/magiclink, trigger=user_message` | sampling 기반 | HITL 체크포인트 존재 → 샘플링 비율 낮춤 가능 |

**RED**
- `test/integration/test_online_eval_automation.py`: Run Rule 계약 형상 검증 — `display_name`, `sampling_rate`(필수, 0<rate≤1), `filter`(`eq(metadata.tenant_id,...)`/`eq(metadata.capability,...)`), `evaluators[]`/`code_evaluators[]`, `add_to_annotation_queue_id`, `group_by='thread_id'`. online eval은 trace를 extended retention으로 자동 승급하므로 `retention_class` 태깅 assertion. `awaiting_impl("PLAN_06 Phase2.5 online_eval_automation")`.
- `test/integration/test_triage_inbox_routing.py`: online eval 임계 미달/`user_correction` 시 annotation queue 라우팅(`add_to_annotation_queue_id`). 인박스 항목 tenant-scoped·cross-tenant 노출 0. `add_to_dataset_prefer_correction`/`use_corrections_dataset` 사용 시 golden seed 환류(PLAN_11 flywheel 위임). `awaiting_impl("PLAN_06 Phase2.5 triage_inbox")`.
- `test/security/test_automation_unattended_guardrails.py`: cron/event(무인) 트리거 run은 guardrail(금액 cap·야간발송·rate limit·kill switch) 100% 적용·bypass 0.

**GREEN**
- `src/application/automations/run_rule_policy.py`: Automation별 online eval Run Rule **정책 객체** 산출(결정론적 도메인 정책; REST `POST /api/v1/runs/rules` 배선은 PLAN_29 소유, 여기는 정책 형상만). 필드: display_name·sampling_rate·filter·evaluators·code_evaluators·add_to_annotation_queue_id·group_by·alerts. **Python client 메서드 없음 → REST/Terraform 배선은 PLAN_29 위임** 주석.
- 트리아지 인박스 라우팅: online eval 임계 미달 run → annotation queue 라우팅 정책. annotation queue 정의(name·rubric_instructions·rubric_items[feedback_key,description,is_required])는 PLAN_11 judge calibration 소유라 ref만.

**Quality Gate**: Run Rule 정책 형상(sampling_rate 필수·filter tenant-scope·group_by='thread_id') 통과 · 트리아지 인박스 cross-tenant 격리 0 · unattended guardrail 100% · online eval→extended retention 자동승급 태깅 확인 · threshold=PLAN_11·REST 배선=PLAN_29 위임(중복 0).

> 소유권: 'online eval automation이 release를 막는가'의 게이트 정의=PLAN_06(readiness/상시게이트·cross-cutting guardrail). threshold/calibration=PLAN_11(ref만), Run Rule REST 배선·redaction-before-export·retention=PLAN_29, 트리거 진입점=SPEC §3.4, flywheel 메커니즘=PLAN_11.

#### P06-EDD-2 — §0.2 게이트 결정론 매핑

> 관통원칙: **자율도 ∝ 결정론**. 이 매핑이 readiness gate(§Phase 6)·상시게이트의 판정 기준. **모든 EDD 게이트가 결정론적이지 않다.**

| 루프 | 표면 | Code Gate (결정론) | LLM-as-Judge Gate (확률론) | HITL Gate (인간) |
|---|---|---|---|---|
| **L0 스텝** | 매 step | **필수**: 스키마/타입/단위, side-effect 0 | 금지(L0 순수) | 금지 |
| **L1 런** | 한 run | 정지 3중(반복/무진전/예산) 결정론 강제 | 허용: run 품질 judge(maker≠checker) | 비가역·고위험 한정 |
| **L2 릴리스** | CI/배포 | **필수**: cheap_grader(MON-02 마진·PEO-01 제약·outbox enqueue) CI 차단 | 허용: LLM-judge 배포 블로킹 경보 | admin 승급 승인(propose→approve) |
| **L3 프로덕션** | online | 결정론 alert(total_cost·error_count) | 허용: online eval judge(reference-free, 샘플링) | 최소화 — eval 신뢰도↑→promotion 승급→점진 제거 |

**게이트 3종 정의(readiness 판정 규칙)**:
1. **Code Gate** — `deterministic_block`. L0/L1 필수, L2 cheap_grader CI 차단. exit 0이어도 skip/awaiting_impl이면 release-green 아님.
2. **LLM-as-Judge Gate** — rubric 점수+threshold가 아니라 **카테고리별 go/no-go(bool) + reason/comment 누적**. openevals `create_llm_as_judge(continuous=False→bool, use_reasoning=True)` → `EvaluatorResult{key, score:bool, comment}`. 단독 사용 가능. threshold 보정=PLAN_11.
3. **HITL Gate** — **최소화 대상**. 비가역·고위험(T3 자동제출 금지)에만. 메커니즘=eval 신뢰도↑→promotion 승급(§Phase 4)→HITL 점진 제거. interrupt 뒤 idempotency-guard(outbox) 필수.

**자율도∝결정론 불변식(readiness 강제)**: L0/L1에서 LLM-judge·HITL을 결정론 게이트의 *대체*로 쓰면 readiness-blocking. 안쪽 루프의 결정론 게이트 부재는 출시 차단 사유.

> ⚠️ (크리틱 반영: §0.2 표 vs PLAN_33 §3관통원칙 표 중복 우려) PLAN_06 §0.2 매핑 표와 PLAN_33의 3관통원칙/배치 매트릭스가 중복될 수 있다. 권고(§8 Q): **PLAN_33이 원칙·배치 매트릭스 원본을 소유**(SSOT)하고, PLAN_06 §0.2는 그것을 readiness 강제 규칙으로 *참조*(single-source)하는 구조가 더 깔끔. 본 반영 맵은 양쪽 표를 보존하되 중복임을 명시.
> 소유권: '게이트별 release-blocking 판정 규칙'=PLAN_06. threshold 숫자=PLAN_11, marker/skip 의미=TESTING.md, interrupt/resume 배선=PLAN_27. cheap_grader vs llm_judge 분리=PLAN_11 [T8-F6].

#### P06-EDD-3 — Cost를 1급 readiness 메트릭으로

- **cost 1급 readiness**: cost 집계는 `ports.py`의 `ModelUsage` TypedDict(`input_tokens`·`output_tokens`·`model_name`·`latency_ms`·`estimated_cost_krw`)를 단일 형상으로 사용(이미 materialize). LangSmith span 매핑 시 cost는 `usage_metadata`(`input_tokens`/`output_tokens`/`total_tokens`, `ls_provider`/`ls_model_name`)로 — **두 네임스페이스 혼용 금지**.
- **L3 cost alert(결정론)**: cost 임계 초과는 Alert `POST /v1/platform/alerts/{session_id}` — `attribute=total_cost`, `aggregation=sum`, `window`(1–60min), `action=webhook|slack`. soft cap은 `TokenBudget.warning_threshold_pct` 교차 시 `NotifyPort` 이벤트 → 사장 알림; hard cap은 `evaluate_budget`의 `max_cost_krw` 도달 시 `BUDGET_EXHAUSTED` 종료(이미 budget.py 강제). 야간 retry 루프 고액청구 방어 = soft cap 경보 → 개입 → hard cap.
- **cost readiness 차원**: readiness manifest `cost_budget` entry(PLAN_29 §10)는 token/cost를 run·tenant·feature·model 4차원 집계 가능함을 active test로 증명해야 release-green. Alert REST 배선·retention=PLAN_29.

Quality Gate 추가: cost 4차원 집계 active test 통과 · `total_cost` alert 형상 확인 · soft cap `warning_threshold_pct`→`NotifyPort` 발행 확인 · usage_metadata/OTLP 네임스페이스 혼용 0.

> 소유권: Phase 5 Cost Model + readiness gate=PLAN_06. Alert REST 배선·retention=PLAN_29(§10). TokenBudget/ModelUsage 계약=ports.py(이미 반영). threshold 숫자=C4 창업자 sign-off.

#### P06-EDD-4 — 출시 게이트에 결정론 매핑 + online eval automation 흡수

대표 범위 추가: `test/integration/test_online_eval_automation.py`·`test_triage_inbox_routing.py`·`test/security/test_automation_unattended_guardrails.py`(Phase 2.5) readiness 보조 marker. `test/unit/observability/test_cost_budget.py`는 4차원 집계 + `total_cost` alert 형상 포함하도록 확장.

Quality Gate(출시 게이트) 추가:
- **게이트 결정론 매핑(§0.2) 강제**: L0/L1에서 결정론 Code Gate 부재 0(LLM-judge/HITL로 대체 0) · L1 정지 3중 활성 · L2 cheap_grader CI 차단 활성 · L3 cost/error 결정론 alert 형상 존재.
- **Automation 무인경로**: cron/event 트리거 unattended run의 guardrail 100% 적용(bypass 0) · online eval Run Rule sampling_rate 필수·filter tenant-scope · 트리아지 인박스 cross-tenant 격리 0.
- **HITL 최소화 증거**: eval 신뢰도→promotion 승급→HITL 제거 경로가 audit 가능(propose→approve, T3 자동제출 0 유지).

> 소유권: Phase 6 출시 게이트=PLAN_06. 무진전/오실레이션 감지 *구현*(budget ledger 배선)=PLAN_27(PLAN_06은 '출시 시 무진전 정지 게이트 활성인가'만 검증). readiness manifest schema=PLAN_28, marker=TESTING.md, observability entry=PLAN_29.

#### P06-EDD-5 — §7 Notes: PLAN_33 연계 + Evaluation Contract SSOT 경계

- **PLAN_33 연계**: PLAN_33은 계약+센서+배치규칙만 소유(메커니즘 침범 금지). PLAN_06은 그중 **L2/L3 결정론 매핑(§0.2)·online eval automation 운영계약(§Phase 2.5)·cost 1급 readiness 메트릭(§Phase 5)·출시 게이트 흡수(§Phase 6)**를 소유. 위임 경계: L1 정지 3중(반복/**무진전**/예산) *구현*=PLAN_27(budget ledger; 현재 budget.py는 turn/step/token/cost/wall-clock만 강제, 무진전 미구현), eval threshold·judge calibration·promotion/canary/flywheel=PLAN_11, LangSmith/OTel sink REST·redaction-before-export·retention·Run Rule/Alert 배선=PLAN_29.
- **단일 Evaluation Contract SSOT(갭⑤)**: eval 계약 표면(`EvaluatorVersion`·`HoldoutDatasetRef`·`JudgeCalibrationReport`·`EvalBacktestRun`·`PromotionProposal`·`EvalRubricRegistry`·`ObservabilityEnvelope`·`ModelUsage`)의 **권위는 `ports.py`**(이미 materialize). PLAN_06은 이 계약을 readiness 게이트에서 *소비/강제*할 뿐 재정의하지 않는다. SSOT 통합 문서가 필요하면 PLAN_33이 인덱스로 묶고, 필드 권위는 ports.py가 유지.

> 소유권: Notes=cross-doc 위임 경계 기록. eval 계약 필드 권위=ports.py, threshold/flywheel=PLAN_11, sink 배선=PLAN_29, budget ledger 무진전 구현=PLAN_27. PLAN_06은 readiness 소비만 선언.

### 4.7 PLAN_01 (foundation)

> **doc_role**: 멀티테넌시·Kernel 스켈레톤·승인모델·Runtime Identity·OKF 등 모든 capability가 의존하는 공유 기반의 contract-first 포트 표면과 kernel/HITL 실행 계약을 소유한다. EDD 평가 임계값·judge·promotion·budget ledger 강제·observability sink 운영은 소유하지 않는다(PLAN_11/27/29/06).

| id | location | 유형 | 제목 |
|---|---|---|---|
| P01-EDD-1 | §4 Phase 4 GREEN (신설) | add_section | kernel 계약에 L0 순수성 + interrupt-after-side-effect + idempotency-guard |
| P01-EDD-2 | §4 Phase 4 QG | add_red_stub | L0 순수성·interrupt-after-side-effect RED 센서 |
| P01-EDD-3 | §4 Phase 3 GREEN / Phase 4 ingress | new_contract | Automation 트리거 진입점(seam)을 kernel ingress 앞 포트로 |
| P01-EDD-4 | §4 Phase 3 REFACTOR / Phase 4 QG | modify | thread_id = LangSmith thread key (관측 join key) |

#### P01-EDD-1 — kernel 계약에 L0 순수성 + interrupt-after-side-effect

> 근거: EDD 4중 평가 루프 L0 불변식 — 매 plan→execute→verify 스텝은 결정론·side-effect 0이어야 평가·replay 가능. LangGraph HITL 공식 의미론 라이브 검증 반영. **임계값/judge/promotion은 PLAN_11·27 소유 — 여기는 kernel이 강제하는 구조 계약만.**

- **L0 순수성(plan/verify 노드)**: `ingress→context_load→plan→agent_loop→gate` 경로의 plan·verify 단계는 순수 — 외부 side-effect 0, 동일 입력·동일 pinned `PolicySnapshot.snapshot_hash`에서 결정론적 gate decision(`ToolDecision`) 산출. side-effect는 `act` 노드(승인 후)에서만. 이미 `KernelOrchestrator`가 `_INTERRUPT_KINDS={STAGE_AND_INTERRUPT, ENQUEUE_OUTBOX_AFTER_APPROVAL}` 판정 시 side-effect 전에 `WAITING_APPROVAL`로 중단(`side_effects=()`)하므로 이 동작을 **L0 순수성 계약**으로 정명.
- **interrupt-after-side-effect 규칙**: LangGraph `interrupt()` 노드는 `Command(resume=...)`로 재개될 때 **interrupt 지점부터 노드 재실행**. 외부 side-effect는 반드시 (a) interrupt **뒤** + (b) outbox idempotency-guard. 현 `KernelOrchestrator.resume()`이 `consume_resume_nonce()`로 nonce를 정확히 1회만 소비한 뒤 `executor()`를 호출하는 동작이 이 규칙의 application 레이어 구현. infra 바인딩(`hitl.py`) 시 `interrupt()`/`Command(resume=)` 매핑은 이 계약을 wrap하며 재실행 안전성을 깨지 않는다.
- **계약 sentinel**: `test/integration/test_hitl_resume.py`(중단 시 side-effect 0 + resume nonce 1회 소비)·`test/integration/test_graph_nodes.py`(gate 분기 결정론)가 상시 강제. EDD 관점에서 이 두 테스트가 곧 L0 Code Gate.

> 소유권: PLAN_01=kernel 스켈레톤·HITL resume 실행 계약(Phase 4). 임계값·judge·promotion 미수정, 'kernel이 강제하는 구조 불변식'만. budget ledger 강제=PLAN_27.

#### P01-EDD-2 — L0 순수성·interrupt-after-side-effect RED 센서

- **[PLAN_33 EDD L0] L0 순수성 회귀 센서** — `test/integration/test_graph_nodes.py`에 결정론 케이스: 동일 입력+동일 `snapshot_hash`로 2회 실행 시 gate decision(`ToolDecision.kind`) 동일 + plan/verify 노드 side-effect 0. `@pytest.mark.awaiting_impl("PLAN_33 EDD L0 결정론 게이트")`.
- **[PLAN_33 EDD L0] interrupt-after-side-effect 재실행 안전성 센서** — `test/integration/test_hitl_resume.py`에 케이스: `resume()`를 동일 `resume_nonce`로 2회 호출 시 두 번째는 거부(`ResumeAlreadyConsumed`)되고 `executor()`는 정확히 1회만(외부 side-effect 중복 0). `@pytest.mark.awaiting_impl("PLAN_33 EDD L0 재실행 안전성")`.

> 소유권: 테스트 경로·마커 정본=TESTING.md지만, Phase별 Quality Gate 체크리스트는 각 PLAN 소유 — PLAN_01 Phase 4 게이트로 정당. 마커 출처 인자에 PLAN_33 명시.

#### P01-EDD-3 — Automation 트리거 진입점(seam)

GREEN(Phase 3, 추가):
- *(seam — PLAN_33 Automations가 구현)* `src/application/triggers.py`: `TriggerSource` VO + `TriggerEnvelope`를 `RuntimeIdentity` 생성 직전 진입점으로 정의. kernel `ingress` 노드는 사람 메시지뿐 아니라 **자동 트리거**(스케줄/이벤트/goal)로도 진입할 수 있어야 한다.

```python
# 트리거 진입 계약 (ports.py 또는 application/triggers.py — Phase 3 식별자 모델 옆)
TriggerKind = Literal['user_message', 'schedule', 'event', 'goal']  # PLAN_33 Automations 4종
class TriggerEnvelope(Protocol):
    kind: TriggerKind
    tenant_id: str            # 트리거도 tenant scope 필수 (cross-tenant 0)
    actor_id: str             # schedule/event는 platform actor, goal은 owner actor
    event_id: str             # RuntimeIdentity.event_id로 전파 (멱등·trace 조인 키)
    idempotency_key: str      # 동일 트리거 중복 발화 차단 (outbox 멱등과 동일 키 규약)
    payload_ref: str          # 스케줄 spec / 이벤트 페이로드 ref (본문 비신뢰=ingest_untrusted)
```

- ingress는 `TriggerEnvelope`를 받아 actor/tenant를 `context_schema`로 주입(메시지 비파싱 원칙 그대로 — 자동 트리거 payload도 `ingest_untrusted` 경유, 권한 상승 불가). 트리아지 인박스·스케줄러/이벤트 버스 배선·goal 평가는 **PLAN_33 Automations 소유**, PLAN_01은 **진입 seam(VO + ingress 수용)** 만 고정.

GREEN(Phase 4, ingress 주석 보강): ingress 노드 checkpoint 시 `TriggerEnvelope.kind`/`event_id`를 `RuntimeIdentity`에 carry — 사람/자동 트리거를 동일 kernel 경로로 통합하되 audit에서 구분 가능하게.

> ⚠️ (크리틱 반영: TriggerKind 4종 vs 3종) PLAN_01 draft는 `TriggerKind = Literal['user_message','schedule','event','goal']`(4종, user_message 포함)을, ports.py(PORTS-EDD-06)·PLAN_33(§3.5)은 `{schedule,event,goal}`(3종, Automation 전용)을 쓴다. 권고: **ports.py의 3종(Automation 트리거)을 권위**로 하고, PLAN_01 seam의 `user_message`는 별도 채널 구분으로 분리(트리거 vs 채널 혼동 방지). ports.py가 vocabulary SSOT.
> 소유권: PLAN_01=Runtime Identity 주입·kernel ingress(기반 계약). 트리거 진입 seam만, 스케줄러/이벤트버스/트리아지/goal 평가=PLAN_33 Automations. RuntimeIdentity.event_id 재사용으로 표면 최소 확장.

#### P01-EDD-4 — thread_id = LangSmith thread key (관측 join key)

REFACTOR(Phase 3): `RuntimeIdentity.thread_id`는 (a) LangGraph checkpointer thread key이자 (b) **LangSmith thread key와 동일 값**이어야 한다. 동일 thread의 multi-turn 대화/HITL resume이 LangSmith에서 하나의 thread로 묶이도록, ObservabilityEnvelope(`trace_id`/`run_id`) ↔ LangGraph checkpoint(`checkpoint_id`+`thread_id`) 조인에서 `thread_id`를 단일 join key로 못박는다. tenant 인코딩 규약은 이 join key 안에서.

> **네임스페이스 혼용 금지 (LangSmith 라이브 검증)**: SDK 경로는 `session_id`/`thread_id`를 metadata로, OTLP 경로는 `langsmith.trace.session_id` span attribute로 — **두 네임스페이스를 한 sink에서 혼용하지 않는다.** 어느 경로든 `thread_id` 값 자체는 LangGraph checkpoint thread_id와 **동일 문자열**이어야 thread join이 성립. 구체 sink 매핑(OTLP attribute명·session_id 경로)은 **PLAN_29 소유**, PLAN_01은 'thread_id가 단일 join key'라는 식별자 계약만.

Quality Gate(Phase 4): **[PLAN_33 EDD L3] thread join key 정합** — `RuntimeIdentity.thread_id`(=resume 시 Postgres 적재 키) == LangSmith thread key. HITL resume 후에도 동일 thread_id로 trace 이어짐(tracing_context parent 전파). `test/unit/application/test_identity.py`에 thread_id 안정성(resume 전후 불변) 케이스 추가.

> 소유권: PLAN_01=RuntimeIdentity 식별자 모델(thread_id). 구체 OTLP/SDK sink 매핑·redaction·retention=PLAN_29. 식별자 계약 vs sink 운영계약 분리.

### 4.8 TESTING.md

> **doc_role**: 백엔드 Agent Kernel 테스트 하네스의 단일 출처 — 테스트 경로·마커·RED 스텁 인벤토리·PLAN↔테스트 매핑·readiness/eval 마커 정책을 소유한다(메커니즘·임계값은 각 PLAN 소유).

| id | location | 유형 | 제목 |
|---|---|---|---|
| TESTING-CH1 | §2.1 (신규 하위표) | add_section | PLAN_33 신규 RED 스텁 6종 인벤토리 |
| TESTING-CH2 | §2.4 | add_section | test/evals/ 구조 + 4종 마커 등록 게이트 |
| TESTING-CH3 | §2.5 (신설) | add_section | 4중 평가루프 ↔ 테스트 계층 배치 |
| TESTING-CH4 | §3 | add_section | PLAN_33 매핑 표(Area↔Evidence) |
| TESTING-CH5 | §0 | modify | 'green인 것'에 always-green 센서 2종 |
| TESTING-CH6 | §2.1 | add_note | harness always-green 센서 마커 부재 규칙 |

#### TESTING-CH1 — PLAN_33 신규 RED 스텁 6종 인벤토리

| plan | phase/task | file | status | active_now | activation_gate | source_doc |
|---|---|---|---|---|---|---|
| PLAN_33 | Evaluation Contract SSOT 계약 회귀 | `test/unit/domain/test_evaluation_contract.py` | missing_stub | no | PLAN_33 start (W7 eval slice) | PLAN_33, ports.py |
| PLAN_33 | 결정론 매핑 센서(always-green) | `test/harness/test_determinism_mapping.py` | missing_stub | **yes** | 즉시(센서) | PLAN_33 §3관통원칙 |
| PLAN_33 | 무진전/오실레이션 감지 | `test/integration/test_no_progress_detection.py` | missing_stub | no | PLAN_27 budget ledger GREEN 후 | PLAN_33, PLAN_27 |
| PLAN_33 | Automation 트리거+트리아지 인박스 | `test/integration/test_automation_trigger.py` | missing_stub | no | PLAN_33 Automations slice | PLAN_33 |
| PLAN_33 | inward-promotion(HITL→judge→code-gate) 불변식 | `test/harness/test_inward_promotion_invariant.py` | missing_stub | **yes** | 즉시(센서) | PLAN_33 §게이트3종, PLAN_11 |
| PLAN_33 | eval suite 구조/마커 | `test/evals/{capability,regression,golden}/` | missing_dir | no | PLAN_11 start | PLAN_33 §2.4, PLAN_11 |

주의: `test/harness/*` 2종(`test_determinism_mapping.py`·`test_inward_promotion_invariant.py`)은 §0/§2 always-green 센서 규약을 따라 **`awaiting_impl` 마커를 달지 않는다**(상시 실행, 즉시 GREEN 회귀가드). 나머지 4종은 신규 스텁 출처-인자 규칙에 따라 `@pytest.mark.awaiting_impl("PLAN_33 ...")`.

> 소유권: 테스트 파일 경로·status·activation_gate·마커 부여=TESTING.md 고유. 메커니즘(무진전=PLAN_27, eval 임계값=PLAN_11, automation=PLAN_33 본문)은 source_doc 열로 위임만.

#### TESTING-CH2 — test/evals/ 구조 + 4종 마커 등록 게이트

```
test/evals/
├── __init__.py
├── capability/        # '오를 언덕' — 능력 신장 측정. -m capability, CI 비차단
│   ├── test_exe01_capability.py
│   ├── test_mon03_capability.py
│   ├── test_peo01_capability.py
│   └── test_mon02_capability.py
├── regression/        # backslide 방지. -m regression, CI 머지 차단
│   └── test_promoted_cases.py   # promote_to_regression() 승급분만
└── golden/            # capability별 라벨 데이터셋(읽기 전용 픽스처)
    ├── exe01/  mon03/  peo01/  mon02/
```

**마커 등록 선결 게이트(중요)**: `cheap_grader`·`llm_judge`·`capability`·`regression` 4종은 §2.4 표에 쓰이지만 현재 `pyproject.toml [tool.pytest.ini_options].markers`에 미등록이다. repo는 `addopts = "-q --strict-markers"`이므로 미등록 마커 사용 시 collection error. PLAN_11/PLAN_33 착수 첫 GREEN 단계에서 4종 마커를 pyproject.toml에 등록(등록 자체는 pyproject.toml 소유; 여기서는 게이트만 명시):
```
"cheap_grader: code-based 결정론 grader (CI 머지 게이트)",
"llm_judge: LLM 판정 grader (preview/prod 전용, CI 머지 비차단)",
"capability: 능력 측정 suite (CI 비차단, 리포트 전용)",
"regression: backslide 방지 suite (CI 머지 차단)",
```

**LangSmith CI 연동(L2)**: `test/evals/`의 데이터셋 기반 테스트는 `langsmith[pytest]`의 `@pytest.mark.langsmith(output_keys=..., test_suite_name=...)`로 작성, judge 점수는 `from langsmith import testing as t`의 `t.log_feedback(key, score)`/`t.trace_feedback()`로 별도 child run(maker≠checker). 실행은 `pytest --langsmith-output test/evals`. forked PR 누수 방지는 `LANGSMITH_TEST_TRACKING=false` dry-run.

> 소유권: 디렉터리 트리·마커 등록 게이트·pytest 실행 커맨드=TESTING.md. eval 임계값/judge calibration/promotion=PLAN_11. golden은 경로·픽스처만(라벨 기준·threshold=PLAN_11).

#### TESTING-CH3 — §2.5 평가 4중 루프 ↔ 테스트 계층 배치

| 루프 | 범위 | 게이트 성격 | 강제 테스트 계층/마커 | 대표 파일 |
|---|---|---|---|---|
| **L0 스텝** | plan→execute→verify 1스텝 | Code Gate(결정론·side-effect 0) | `test/unit/**`, `test/harness/test_determinism_mapping.py`(센서) | grader/budget 단위 + 결정론 매핑 센서 |
| **L1 런** | 트리거→done 1 트라젝토리 | Code Gate + LLM-judge(go/no-go) · 정지 3중 | `test/e2e/test_*_loop.py`(`e2e_loop`), `test/integration/test_no_progress_detection.py` | capability 루프 + 무진전 감지 |
| **L2 릴리스** | PR/배포 | 오프라인 eval + CI 품질게이트 + promotion | `test/evals/{capability,regression}/`(`capability`/`regression`), `test/integration/test_promotion.py` | LangSmith dataset eval + regression 머지차단 |
| **L3 프로덕션** | 라이브 트래픽 | 온라인 eval + trace + HITL + 실패→환류 | `test/integration/test_eval_sampling_retention.py`·`test_automation_trigger.py`, `test/harness/test_inward_promotion_invariant.py` | online sampling/retention + automation + inward-promotion |

**배치 불변식(관통원칙 ③)**: 안쪽 루프(L0/L1)는 Code Gate **필수**(결정론·`deterministic_block`), 바깥(L2/L3)일수록 LLM-judge/HITL 허용. 이 단조성은 `test/harness/test_determinism_mapping.py`가 always-green 센서로 강제(L0/L1 테스트가 judge-only 마커만 갖고 code-gate 마커가 없으면 실패). `test/e2e/test_*_loop.py`의 `e2e_loop` 마커는 L1 트라젝토리 센서로 유지. `test/evals/`는 L2 전용으로 `e2e_loop`와 혼용하지 않는다.

> 소유권: 루프↔테스트 계층/마커 배치=TESTING.md. 정지 3중 임계/배선=PLAN_27, online eval 운영계약=PLAN_29, promotion 승급=PLAN_11(표의 source 위임).

#### TESTING-CH4 — §3에 PLAN_33 매핑 표 추가

### PLAN_33 EDD×Loop Engineering 합성 오버레이
| Area | Evidence |
|---|---|
| thin overlay / authority boundary | `docs/plans/PLAN_33_*.md` (계약+센서+배치만; 메커니즘은 PLAN_11/27/29/06 위임) |
| Evaluation Contract SSOT 계약 회귀 | `test/unit/domain/test_evaluation_contract.py` (ports.py eval 6종 + ObservabilityEnvelope eval_ref parity) |
| 결정론 단조성 센서(L0/L1 code-gate 필수) | `test/harness/test_determinism_mapping.py` (always-green) |
| 무진전/오실레이션 감지(정지 3중의 3번째) | `test/integration/test_no_progress_detection.py` (budget ledger 경유) |
| Automations 트리거 + 트리아지 인박스 | `test/integration/test_automation_trigger.py` |
| inward-promotion 불변식(HITL→judge→code 단조 제거) | `test/harness/test_inward_promotion_invariant.py` (always-green) |
| 실패→데이터셋 환류 플라이휠 | `test/integration/test_eval_sampling_retention.py`(PLAN_29 공유) + `test_automation_trigger.py` |
| eval suite 구조/golden | `test/evals/{capability,regression,golden}/` (§2.4) |

Evidence가 PLAN_11(임계값)·PLAN_27(상태머신/budget)·PLAN_29(sink/retention)와 공유될 때는 'PLAN_29 공유'처럼 명시해 이중 소유를 드러낸다.

> 소유권: PLAN→test 역인덱스=TESTING.md. PLAN_33 문서 내용·메커니즘=PLAN_33/PLAN_11/27/29('Evidence' 포인터만).

#### TESTING-CH5 — §0 'green인 것'에 always-green 센서 2종

§0의 '지금 green인 것: test/harness/test_harness_selfcheck.py 5개 + test/unit/domain/test_runtime_contracts.py 7개' 줄 뒤에 추가:
- PLAN_33 착수 시 always-green 센서 2종 합류: `test/harness/test_determinism_mapping.py`(L0/L1 결정론 단조성 회귀가드)·`test/harness/test_inward_promotion_invariant.py`(HITL→judge→code-gate 단조 제거 불변식). 이 둘은 `test/harness/`의 self-check·미러·clean-arch 센서와 동급으로 **`awaiting_impl` 마커 없이 상시 실행**. `pytest -m "not awaiting_impl"` 카운트는 이 2종 추가 시 갱신(현재 12 passed → +2).

> 소유권: green 테스트 인벤토리·마커 lifecycle=TESTING.md. 카운트는 stale 방지를 위해 '갱신 대상'으로만 표기.

#### TESTING-CH6 — harness always-green 센서 마커 부재 규칙

§2.1 마지막 문단(출처-인자 규칙) 뒤에 추가: 예외: `test/harness/` 아래 always-green 센서(self-check·미러·clean-arch·`test_determinism_mapping`·`test_inward_promotion_invariant`)는 `awaiting_impl`을 **달지 않는다**. src 구현 유무와 무관하게 계약/배치 회귀를 즉시 잡는 상시 가드이므로 status 열은 `active_green`(센서), activation_gate는 '즉시'. 신규 harness 센서 추가 시 `.codex/prompts/` 미러 불변식과 무관(테스트 자산은 `test/`만).

> 소유권: 마커 부여/부재 규칙=TESTING.md. 미러 불변식은 .claude/.codex 자산 한정이고 test/는 대상 아님.

### 4.9 PLAN_00 index

> **doc_role**: 활성 계획 레지스트리 + 문서 권위/충돌해소 표 + 빌드 순서·종속 그래프의 단일 표면. "어떤 PLAN이 현재 기준인가"와 "지금 무엇을 막고 있는가(blocking gate)"를 판정. 메커니즘/임계값/계약 substance는 소유하지 않고 포인터만 소유.

| id | location | 유형 | 제목 |
|---|---|---|---|
| CH-00-1 | §1.1 Active Plan Registry | registry_update | PLAN_33 행 추가 |
| CH-00-2 | §1.1 상태값 enum | add_note | 신규 enum 도입 금지 확인 |
| CH-00-3 | §1.2 Document Authority | add_section | PLAN_33 권한범위(advisory, 메커니즘은 PLAN_11/27/29 우선) |
| CH-00-4 | §6 빌드 순서 | add_section | PLAN_33 위치(PLAN_11/27/29/06 인접, 상시 오버레이) |
| CH-00-5 | §4 문서 세트 맵 | add_section | PLAN_33 파일 행 |
| CH-00-6 | §8 진행 현황 | add_note | PLAN_33 항목 + overlay 목록 |

#### CH-00-1 — §1.1 Active Plan Registry 행 추가

PLAN_31 행 다음(컬럼: plan_id | doc_status | implementation_status | gate_status | blocking_gate | next_action | supersedes/superseded_by | last_reviewed):

| PLAN_33 | Proposed Overlay | Awaiting Impl | Open | — | EDD×Loop 4중 평가루프(L0/L1/L2/L3) 배치규칙과 단일 Evaluation Contract SSOT를 PLAN_11/27/29/06·ports.py·TESTING에 동기화; 5개 갭(무진전·오실레이션 감지 / eval 동작 활성화 / 실패→데이터셋 환류 / Automations 트리거+트리아지 인박스 / Evaluation Contract SSOT)을 소유 PLAN으로 라우팅 | complements PLAN_11/27/29/06; does not supersede eval thresholds·runtime mechanics·sink ops | 2026-06-24 |

컬럼 값: doc_status=Proposed Overlay(PLAN_29 'Accepted Overlay' 패턴, 합의 전이므로 Proposed). implementation_status=Awaiting Impl(eval 계약 6종 존재하나 동작은 RED 스텁). gate_status=Open / blocking_gate=—(advisory 오버레이라 capability 착수/출시를 직접 막지 않음; blocking gate는 PLAN_06·25·27·28·29 소유). next_action=5개 갭을 각 소유 PLAN으로 라우팅.

> 소유권: §1.1=PLAN_00 고유. gate_status=Open + blocking_gate=—로 blocking gate 소유(PLAN_06/25/27/28/29) 미침범. next_action은 메커니즘 정의 없이 '라우팅'만.

#### CH-00-2 — §1.1 상태값 enum 재사용 확인 노트

PLAN_33 행은 기존 상태값 enum만 사용(신규 값 도입 없음): doc_status 'Proposed Overlay'는 enum(Draft/Proposed/Accepted/Applied/Superseded/Archived) 중 'Proposed'에 PLAN_28/29의 'Accepted Overlay' 명명관습 결합. 표기 일관성을 엄격히 하려면 doc_status='Proposed' + supersedes 컬럼에 'overlay; complements PLAN_11/27/29/06'로 분리. implementation_status='Awaiting Impl'·gate_status='Open'은 enum 그대로.

> ⚠️ (크리틱 반영: doc_status 표기 충돌) PLAN_28/29='Accepted Overlay', PLAN_31='Proposed'. PLAN_33은 미합의라 'Proposed Overlay' 제안하나 enum 엄격 적용 시 'Proposed' + supersedes 분리 표기 권고. 팀 표기 관습 확정 필요(§8 Q).
> 소유권: §1.1 enum 정의=PLAN_00. 신규 enum 미도입, 기존 값만 재사용.

#### CH-00-3 — §1.2 Document Authority 행 추가

PLAN_31 행 다음(컬럼: 문서 | 권한 범위 | 충돌 시 우선순위):

| PLAN_33 | EDD×Loop 합성 오버레이 — 4중 평가루프(L0/L1/L2/L3)의 *배치 규칙*, 게이트 3종(Code Gate 결정론 / LLM-as-Judge Gate 카테고리별 go/no-go bool+reason 누적 / HITL Gate 최소화)의 *계층 배정 원칙*, 단일 Evaluation Contract SSOT의 *상호참조 인덱스* | **advisory**. 메커니즘·임계값·운영 substance 미소유. eval 임계값·judge calibration·promotion/canary/rollback·golden flywheel=**PLAN_11** 우선 / 런타임 정지강제 배선·budget ledger·무진전 감지=**PLAN_27** 우선 / LangSmith·OTel sink 운영·redaction/retention·Run Rule/Alert REST=**PLAN_29** 우선 / readiness·상시 게이트=**PLAN_06** 우선 / 계약 권위=**SPEC·ports.py**, 테스트 경로·마커=**TESTING.md** 우선. PLAN_33은 이들 위에 '평가=다층 불변식' 배치만 얹는다 |

LLM-as-Judge Gate 계약: openevals create_llm_as_judge(*, prompt, feedback_key, continuous=False→bool, use_reasoning=True)→EvaluatorResult{key, score:bool, comment:reason}, 카테고리당 별도 feedback_key judge(choices=list[float]이라 문자열 카테고리 불가). Online eval(L3)은 Run Rule POST /api/v1/runs/rules(Python client 없음→REST/Terraform) 및 Alert POST /v1/platform/alerts/{session_id}를 PLAN_29가 소유.

> 소유권: §1.2=PLAN_00 고유. 권한 범위를 '배치 규칙/계층 배정 원칙/상호참조 인덱스'로 한정, 충돌 시 PLAN_11/27/29/06/SPEC/ports.py/TESTING 모두 우선 명시.

#### CH-00-4 — §6 빌드순서/종속그래프

PLAN_06 블록 아래에 PLAN_33을 상시 오버레이 노드로 추가:

```
PLAN_06 크로스커팅 (보안·PII·trace·cost·autonomy·eval·readiness) ← 상시 병행, 출시 게이트
        │
        ▼
PLAN_33 EDD×Loop 합성 오버레이 (4중 평가루프 배치 + Evaluation Contract SSOT)
        ← advisory·상시. 메커니즘은 PLAN_11(eval/promotion)·PLAN_27(정지강제·budget)·
          PLAN_29(LangSmith/OTel sink)·PLAN_06(readiness)이 소유; PLAN_33은 배치규칙+SSOT 인덱스만
```

불릿 추가: **상시 오버레이(PLAN_33)**: capability·크로스커팅과 병행. 4중 루프(L0 매 plan→execute→verify code gate 결정론·side-effect 0 / L1 트리거→done 트라젝토리 maker≠checker·정지 3중=반복·무진전·예산 / L2 PR offline eval + CI 품질게이트 + promotion 승급 / L3 라이브 online eval + trace + HITL 체크포인트 + 실패→데이터셋 환류)를 어느 빌드 단계에 배치하는지 규정하되, 동작 substance는 인접 PLAN이 GREEN으로 만든다. 빌드 종속 없음(계약·센서·배치규칙 레이어). 관통원칙: 자율도∝결정론.

주의: PLAN_11은 §1.1에서 collapsed 'PLAN_08~23' 행(Phase 2 backlog) 안에 있으므로 그래프에 별도 노드로 그리지 않고 '메커니즘 소유' 참조로만 인용.

> 소유권: §6=PLAN_00 고유. '빌드 종속 없음·동작 substance는 인접 PLAN이 GREEN으로'로 PLAN_11/27/29/06 구현 메커니즘 미침범. PLAN_11 collapsed 구조 존중.

#### CH-00-5 — §4 문서 세트 맵 행 추가

PLAN_31 행 다음(컬럼: 파일 | 범위 | SPEC 근거 | 종속 | 우선):

| **PLAN_33_edd_loop_synthesis.md** | EDD×Loop 합성 오버레이. 4중 중첩 평가루프(L0/L1/L2/L3) 배치규칙, 게이트 3종(Code/LLM-Judge/HITL) 계층 배정, 단일 Evaluation Contract SSOT 인덱스. 5개 갭을 소유 PLAN으로 라우팅 | §15·§16·§17·§18 + PLAN_11/27/29 eval·runtime·observability 계약 | 종속: 06·11·27·29 / 적용 대상: 00·06·11·25·27·29·`ports.py`·TESTING | P1 상시 보정 |

파일명은 미생성(Awaiting Impl)이므로 §4 맵에 행만 예약. 이 행이 없으면 §1.1·§1.2·§6의 PLAN_33 참조가 dangling 된다(인덱스 불변식).

> ⚠️ (크리틱 반영: 파일명 통일) PLAN_33 §3.1·CH-00-5는 `PLAN_33_edd_loop_synthesis.md`/`PLAN_33_edd_loop_synthesis_overlay.md` 두 표기가 혼재한다. 권고: **`PLAN_33_edd_loop_synthesis_overlay.md`로 통일**(PLAN_33 draft target_doc 기준). 실제 신설 시 단일 파일명 확정.
> 소유권: §4=PLAN_00 고유. 범위 컬럼을 '배치규칙·계층 배정·SSOT 인덱스·라우팅'으로 한정. 메커니즘 소유 PLAN은 '종속'으로만.

#### CH-00-6 — §8 진행 현황 + overlay 목록

PLAN_31 항목 다음에 추가:
- [ ] **PLAN_33 EDD×Loop 합성 오버레이 (2026-06-24, Proposed)**: EDD×Loop Engineering 합성. 4중 평가루프(L0/L1/L2/L3) 배치규칙 + 게이트 3종(Code Gate 결정론 / LLM-as-Judge Gate=openevals create_llm_as_judge feedback_key별 go/no-go bool + comment:reason 누적 / HITL Gate 최소화=비가역·고위험 side-effect에만) + 단일 Evaluation Contract SSOT. 5개 갭을 소유 PLAN으로 라우팅(무진전·오실레이션→PLAN_27 budget ledger / eval 동작 활성화→PLAN_11 / 실패→데이터셋 환류 inward-promotion→PLAN_11 golden flywheel / Automations 스케줄·이벤트·goal 트리거+트리아지 인박스→PLAN_07 또는 신규 / Evaluation Contract SSOT→ports.py+PLAN_33). 상태: **Proposed(미합의)** — 채택분은 소유 PLAN QG/ports.py에 흡수.

overlay 목록 문장에 추가: '추가 개정 overlay: … PLAN_29 LangSmith Observability Contract + **PLAN_33 EDD×Loop 합성 오버레이(advisory)** — Playbook은 advisory이고, …'. overlay는 advisory이며 메커니즘은 PLAN_11/27/29/06이 소유함을 재확인.

> 소유권: §8=PLAN_00 고유. 상태 'Proposed(미합의)' + '채택분은 소유 PLAN QG/ports.py에 흡수'로 PLAN_11/27/29/06/ports.py 미침범. PLAN_31 패턴 미러링.

---

## 5. LangSmith 계약 정정 모음 (검증된 API 표)

> 모든 drafts가 인용하는 LangSmith API는 라이브 검증된 표기만 유지한다. 아래는 **틀린 가정 → 정정**의 단일 표면이다. `docs_link_only` 외부 URL은 discovery 전용이며 구현 근거로 인용하지 않는다 — 착수 시 context7 MCP/공식 docs로 라이브 재검증한다(AGENTS.md).

| 영역 | ❌ 틀린 가정 | ✅ 검증된 정정 |
|---|---|---|
| feedback 수정 | `create_feedback`로 덮어쓰기 / POST 재생성 | **PATCH** `/api/v1/feedback/{id}` (멱등·감사 보존) |
| feedback_source | scalar `feedback_source_type` 문자열 | **typed 객체** (App/API/Model/AutoEval). 자동 judge=AutoEval, SME=App/API |
| alert 엔드포인트 | `POST /v1/alerts/rules` | **`POST /v1/platform/alerts/{session_id}`** (attribute/aggregation/window/action) |
| dataset 버전 | content-SHA 조회 | **`as_of`/`tag`**: `update_dataset_tag(as_of=,tag=)` + `list_examples(as_of=)`. content-SHA 아님 |
| online eval / Run Rule | `client.online_eval(...)` 같은 Python client 메서드 존재 | **Python client 메서드 없음** → **REST `POST /api/v1/runs/rules`** 또는 Terraform만 |
| judge choices | 한 judge가 문자열 카테고리 라벨링 | choices=list[float](수치형) → **카테고리당 별도 `feedback_key` judge**. 라벨은 `create_feedback_config(...,type='categorical')` |
| 네임스페이스 | OTLP `langsmith.*` 와 SDK `session_id` metadata 혼용 | **혼용 금지**. 한 span에 한 네임스페이스. OTLP가 정본(`langsmith.trace.session_id`/`langsmith.span.kind`/`langsmith.metadata.<k>`) |
| trace→dataset | online eval/hook이 trace를 자동으로 dataset화 | **'traces are not automatically datasets'** — 명시적 `list_runs(error=...)`→`create_dataset`→`create_example(s)` |
| replay | 저장된 출력 재생(캐시) | **노드 재실행**(get_state_history/get_state/update_state). model 호출 시 model+seed+temperature 핀 필요; 불가 시 state/decision 카테고리 비교(raw text 아님) |
| LANGSMITH_TEST_CACHE | graph replay 캐시 | **L2 CI 테스트 hosts 캐시** (graph replay와 별개, 혼동 금지) |

**검증된 정상 API (그대로 사용):**
- offline eval: `create_dataset(dataset_name=)` → `create_examples(dataset_id, examples=[{inputs,outputs,metadata}])` → `evaluate(target, data=, evaluators=[], summary_evaluators=[], experiment_prefix=, num_repetitions=, blocking=True)` / 비동기 `aevaluate(...)`. before/after는 SDK 네이티브 `evaluate_comparative()`.
- evaluator 시그니처(신형): `def evaluator(inputs, outputs, reference_outputs) -> bool` (카테고리 go/no-go).
- judge(openevals): `create_llm_as_judge(prompt=, feedback_key=, continuous=False, use_reasoning=True)` → `EvaluatorResult{key, score:bool, comment}`. 자작: `model.with_structured_output(Grade{reasoning,is_correct}, method='json_schema', strict=True)`.
- feedback: `create_feedback(run_id, key, score, comment, correction)` (correction=golden seed).
- annotation queue: `create_annotation_queue(name, description, rubric_instructions, rubric_items=[{feedback_key, description, score_descriptions, value_descriptions, is_required}])`.
- Run Rule body: `{display_name, sampling_rate(필수), filter, evaluators[], code_evaluators[], add_to_dataset_id, add_to_annotation_queue_id, add_to_dataset_prefer_correction, use_corrections_dataset, group_by='thread_id', webhooks[], alerts[]}`.
- Alert body: `{attribute∈{latency,error_count,feedback_score,run_latency,run_count,total_cost}, aggregation∈{avg,sum,pct}, window∈1-60min, action∈{pagerduty,webhook,dynatrace,slack}}`.
- tenant 필터: `filter='exists(metadata,"tenant_id")'` (v0.1.83+). split: `list_examples(splits=[...])`.
- CI(L2): `langsmith[pytest]` → `@pytest.mark.langsmith(output_keys=, test_suite_name=)`, `from langsmith import testing as t` → `t.log_inputs/log_outputs/log_reference_outputs/log_feedback/trace_feedback`, `expect(...).to_contain/edit_distance/embedding_distance`. forked-PR dry-run `LANGSMITH_TEST_TRACKING=false`.
- OTLP: env `LANGSMITH_OTEL_ENABLED=true`, `OTEL_EXPORTER_OTLP_ENDPOINT=https://api.smith.langchain.com/otel`, `OTEL_EXPORTER_OTLP_HEADERS=x-api-key=...,Langsmith-Project=...`. cost span: `usage_metadata`(input_tokens/output_tokens/total_tokens) + `ls_provider`/`ls_model_name`. subagent: `lc_agent_name`. 한 trace **25,000 runs 상한**.
- 의존성 핀: `langsmith>=0.7.13`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`(proto-http, gRPC 아님).
- 운영 사실: online eval 적용 trace는 **extended retention으로 자동 승급**(비용 발생) — sampling_rate 보수화(정상 5%/오류 100%).

> 본 표는 drafts에 잔존했을 수 있는 오류를 정정·통일한 것이다. 검토 결과 10개 drafts는 위 정정을 이미 일관되게 반영하고 있었다(틀린 표기 잔존 없음). 즉 §5는 잔존 오류 수정이 아니라 **단일 검증 표면의 통합**이다.

---

## 6. 교차검증 결과 (critique 정리 + 수정 적용 내역)

> ⚠️ **critique 원문 부재**: 워크플로우 `result.critique` 필드는 `"완료."`로만 캡처되었고(critique agent는 298초·8 tool calls·181K 토큰 실행했으나 resultPreview도 `"완료."`), 구조화된 교차검증 본문이 보존되지 않았다. 따라서 본 §6은 **각 draft의 `ownership_note`·검증된 API 규칙·프롬프트 설계결정으로부터 교차검증을 재구성**한 것이다. 원문이 복구되면 본 절을 갱신해야 한다.

### 6.1 소유권 충돌 (재구성)

| 충돌 | 진단 | 적용 |
|---|---|---|
| PLAN_33이 메커니즘(threshold·상태머신·sink) 재정의 위험 | 모든 draft가 `*_ref`/플래그만 보유, 메커니즘 미보유로 자기제약 | ✅ §0 위임표 + 각 §의 소유권 주석으로 명시. 침범 0 |
| TerminationReason enum을 ports/PLAN_27/SPEC가 각각 추가 | vocabulary 권위 = ports.py 단일 | ✅ ports.py 권위 기준, PLAN_27 §4.2 전이표·test exact-value 단일 PR 동기화로 통일(§4.1) |
| HoldoutDatasetRef as_of/tag 의미 정정을 PLAN_11·ports 둘 다 건드림 | 의미 정정=PLAN_11, 필드 시그니처=ports.py/PLAN_33 | ✅ PLAN_11(C3)은 의미·사용 규약만, 필드 추가는 PLAN_33/ports로 위임 |
| 단일 Evaluation Contract SSOT 위치 | 필드=ports.py, 값=PLAN_11, 배치=PLAN_33 3층 분리 | ✅ §2에 3층 SSOT 결정 명문화 |

### 6.2 중복 (재구성) — 병합/단일화 권고

drafts 간 **같은 개념을 다른 이름의 계약으로 중복 제안**한 사례를 식별하고 단일화 권고를 본문에 `⚠️ (크리틱 반영)`으로 부착했다:

| 중복 쌍 | 위치 | 단일화 권고 |
|---|---|---|
| `EvalContractBinding`(P33) ↔ `EvaluationContract`/`EvalLayerSpec`(ports) | §3.2 / §4.1 PORTS-EDD-04 | ports의 중첩 구조 채택, Binding은 layer 1행 별칭으로 흡수. loop_level 어휘 `L0_step`/...로 통일 |
| `JudgeVerdict`(P33: passed:bool+run_id) ↔ `JudgeVerdict`(ports: verdict:Literal+evaluator_version) | §3.3 / §4.1 PORTS-EDD-03 | 병합: `{verdict|passed:bool, category|feedback_key, reason, evaluator_version|judge_version_ref, run_id, trace_id}`. run 결박 필수 |
| `AutomationTrigger`+`TriageItem`(P33) ↔ `TriggerSpec`+`Automation`+`AutomationInbox`(ports) | §3.5 / §4.1 PORTS-EDD-06 | ports 3종(정규화) 채택, P33 route Literal·risk_tier fail-closed 불변식 보존 |
| `FlywheelCandidate`(P33: 3단계 게이트 플래그) ↔ `FeedbackFlywheelEntry`(ports: promotion_status) | §3.6 / §4.1 PORTS-EDD-07 | 병합: 3단계 플래그(거부 불변식) + promotion_status enum |
| TerminationReason 1종(P33) ↔ 2종(ports/PLAN_27/SPEC) | §3.4 / §4.1 / §4.4 | 미해결 — PLAN_27 정지 설계자 확정(§8 Q1). 본 맵은 2종 기록 |
| §0.2 게이트 매핑 표(PLAN_06) ↔ 3관통원칙/배치 매트릭스(PLAN_33) | §4.6 / §3 | PLAN_33이 원본 SSOT, PLAN_06은 readiness 강제로 참조 |
| TriggerKind 4종(PLAN_01: user_message 포함) ↔ 3종(ports/PLAN_33) | §4.7 / §4.1 | ports 3종 권위, user_message는 채널 구분으로 분리 |
| 파일명 `PLAN_33_edd_loop_synthesis.md` ↔ `..._overlay.md` | §4.9 / §3 | `..._overlay.md`로 통일 |

### 6.3 judge = go/no-go(bool) 일관성

✅ **일관**. 모든 draft(SPEC-EDD-01·PLAN_11 C1·ports JudgeVerdict·PLAN_06 §0.2·PLAN_00 CH-00-3)가 'rubric 연속 점수+threshold가 아니라 카테고리별 go/no-go(bool) + reason 누적'으로 정렬. openevals `continuous=False→bool`·카테고리당 별도 feedback_key·choices=list[float] 제약을 동일하게 인용. 연속값 거부 불변식이 ports JudgeVerdict·test_gate_placement.py로 코드 강제됨.

### 6.4 HITL 과배치 수정

✅ **과배치 없음**. 모든 draft가 'HITL=비가역/고위험(R3/R4)에만, 가역 불확실성은 code/judge로, eval 신뢰도↑→promotion→점진 제거(양방향)'로 정렬(SPEC-EDD-04·PLAN_27 CS-4·PLAN_11 C7·PLAN_06 §0.2·ports GateType/EnforcementMode). T0·regulated 영구 HITL 예외도 SPEC이 명시 보존. HITL을 'LLM 불확실성'에 거는 안티패턴 없음.

### 6.5 LangSmith API 정정

✅ §5 통합 표 참조. drafts에 틀린 API 표기 잔존 없음(feedback PATCH·typed source·`/v1/platform/alerts/{session_id}`·as_of/tag·Run Rule REST·feedback_key별 judge·네임스페이스 혼용 금지·traces-not-datasets·replay=재실행을 모두 정확히 반영).

### 6.6 누락 갭 점검

5개 갭 모두 ≥1개 owning PLAN + ports 계약 + RED 센서로 커버됨을 확인:
- ① 무진전/오실레이션 → ports TerminationReason + progress.py(P33) + PLAN_27 CS-1/5/6 + PLAN_06 readiness.
- ② eval 동작 → PLAN_01 L0 센서 + PLAN_11 C1/C8 + test/evals/.
- ③ 실패→환류 → ports FeedbackFlywheelEntry/FlywheelCandidate + PLAN_11 C6 + PLAN_29 §9.1 + SPEC §15.2.1.
- ④ Automations+트리아지 → ports TriggerSpec/Automation/AutomationInbox + PLAN_06 Phase 2.5 + SPEC §3.5 + PLAN_01 seam.
- ⑤ Evaluation Contract SSOT → ports EvaluationContract + PLAN_33 §2 3층 결정 + SPEC §16.3.1.

### 6.7 SSOT 위치 — §2 참조

3층 분리(필드=ports.py / 값=PLAN_11 §8 / 배치=PLAN_33). 단일 문서 SSOT는 채택하지 않음(중복·소유 충돌 회피).

---

## 7. 반영 순서 권고 (의존 순서)

> 단일 PR 동기화 규약(HARNESS_PROTOCOL §5): ports.py ↔ test_runtime_contracts.py ↔ TESTING.md는 **항상 같은 PR**. 아래 순서는 문서 의존(계약 표면이 먼저, 메커니즘/레지스트리가 나중)을 따른다.

1. **ports.py** (PORTS-EDD-01~08) — 신규 7계약 + TerminationReason 확장 + 모듈 docstring. 계약 표면이 가장 먼저(다른 모든 변경이 이 계약을 참조). 동시에 test_runtime_contracts.py sentinel + TESTING.md RED 인벤토리(TESTING-CH1) 동기화.
   - ⚠️ **선결 차단**: §4.8 TESTING-CH2의 4종 마커(cheap_grader/llm_judge/capability/regression)를 pyproject.toml에 등록(--strict-markers라 미등록 시 collection error). 이것이 test/evals/ materialize의 P0.
2. **SPEC** (SPEC-EDD-01~08) — 행동계약 최상위(Store OS wins 1순위). 게이트 3종·정지 3중·4계층 루프·HITL 최소화·Automations·readiness 항목·trace span을 먼저 박아야 하위 PLAN이 정당하게 받는다.
3. **TESTING.md** (TESTING-CH1~6) — RED 인벤토리·마커·4루프↔계층 배치·PLAN_33 매핑. ports/SPEC와 동기화.
4. **PLAN_33 신설** — §0~§7 골격. 위 1~3을 위임표로 가리키는 thin overlay.
5. **메커니즘 owning PLAN** (병렬 가능):
   - **PLAN_27** (CS-1~6) — 무진전/오실레이션 정지 배선·interrupt 재실행·replay·HITL 배치. 갭① 구현 게이트.
   - **PLAN_29** (P29-C1~9) — OTLP 배선·span 매핑·Run Rule/Alert REST·feedback/flywheel sink·의존성 핀.
   - **PLAN_11** (C1~8) — judge 출력형상·offline/online API·as_of/tag·calibration·flywheel·HITL 최소화·CI eval.
   - **PLAN_06** (P06-EDD-1~5) — readiness 게이트·결정론 매핑·Automations 운영계약·cost 1급·출시 게이트.
   - **PLAN_01** (P01-EDD-1~4) — kernel L0 순수성·trigger seam·thread_id join key.
6. **PLAN_00** (CH-00-1~6) — 레지스트리 등재(§1.1/1.2/4/6/8). 다른 모든 변경이 확정된 뒤 인덱스 마감(dangling 방지).

**임계경로**: ports.py(+pyproject 마커) → SPEC/TESTING → PLAN_27(갭① budget ledger)이 PLAN_06 readiness '무진전 게이트 활성' 검증의 선결. PLAN_11 flywheel은 PLAN_29 sink 배선에 의존.

---

## 8. Open Questions (통합 + LangSmith uncertainty)

> drafts 10개의 open_questions를 통합하고 중복을 병합했다. **Q1이 최우선**(다수 문서 동기화 차단).

**Q1 (최우선) — TerminationReason 1종 vs 2종.** `NO_PROGRESS` 1종(오실레이션 흡수, PLAN_33 §3.4) vs `NO_PROGRESS`+`STALLED` 2종(ports/PLAN_27/SPEC). 결정 시 ports.py·PLAN_27 §4.2 전이표·test_runtime_contracts.py exact-value·SPEC failure_subreason을 **한 PR로 동기화**. 결정 주체=PLAN_27 정지 강제 설계자. (drafts: PLAN_33 OQ1·PLAN_27 OQ1·ports OQ3·SPEC OQ1)

**Q2 — 중복 계약 단일화 (§6.2).** JudgeVerdict 2안, EvalContractBinding/EvaluationContract, AutomationTrigger/TriggerSpec, FlywheelCandidate/FeedbackFlywheelEntry, TriggerKind 3/4종, 파일명 — ports.py 권위로 병합하되 P33의 불변식(run 결박·3단계 게이트 플래그·route fail-closed)을 보존하는 단일 형상 확정 필요.

**Q3 — JudgeVerdict ↔ JudgeCalibrationReport 경계.** 카테고리 go/no-go(P33)와 disagreement_threshold(PLAN_11)가 인접. JudgeVerdict.passed 산출이 PLAN_11 calibration을 거치는지 명문 위임 문장을 PLAN_11 §7에 추가해야 양 SSOT 충돌 회피. `judge_disagreement_threshold` 기본값을 연속 점수 불일치가 아니라 bool 불일치율(judge vs SME)로 재정의 필요. (PLAN_33 OQ2·PLAN_11 OQ4)

**Q4 — 필수 카테고리 집합 SSOT.** '어느 go/no-go 카테고리가 게이트 차단인지'를 EvalRubricRegistry 명시 필드로 둘지 별도 정책 레코드로 둘지. 현재 EvalRubricRegistry는 4종 ref 바인딩만 있고 '필수 카테고리' 표면 부재. (PLAN_11 OQ2)

**Q5 — loop_level 어휘를 SPEC에 정식 정의할지.** EvalContractBinding/EvaluationContract의 L0~L3 어휘가 SPEC에 정식 정의 없음(현재 PLAN_33 도입). SPEC §15/§18에 한 줄 추가해 ports.py Literal과 동기화할지. (PLAN_33 OQ3)

**Q6 — HoldoutDatasetRef에 as_of/tag 좌표 필드 추가 여부.** content-SHA 가정 폐기 후, ports.py에 LangSmith as_of/tag 좌표 필드를 추가할지(추가 시 test_runtime_contracts.py exact-field 동시 갱신). (PLAN_11 OQ1·ports OQ는 sha_ref 유지·rename 별도 PR)

**Q7 — Automations 소유 PLAN 미정.** 스케줄/이벤트/goal 트리거 + 트리아지 인박스를 PLAN_07(Phase 2)에 흡수할지 신규 PLAN으로 분리할지. AutomationInbox Protocol이 Phase 1(ports) vs Phase 2(구현)인지. goal 트리거가 Phase 1 범위인지(MVP는 schedule/event 중심) Phase 2 fail-closed인지. (PLAN_00 OQ2·ports OQ4·PLAN_33 OQ4·SPEC OQ3)

**Q8 — online eval extended-retention 비용 SSOT.** sampling_rate 기본값·비용 상한을 PLAN_11(eval 신뢰도)이 정할지 PLAN_29(retention 운영)·PLAN_06(cost readiness)이 정할지. (PLAN_11 OQ3·PLAN_29 OQ1·PLAN_06 OQ3·PLAN_00 OQ5)

**Q9 — §0.2 매핑 표 중복.** PLAN_06 §0.2 vs PLAN_33 3관통원칙 표 single-source 구조 확정(PLAN_33 원본, PLAN_06 참조 권고). (PLAN_06 OQ4)

**Q10 — 계약 sentinel 위치.** P0/P1 계약 sentinel을 test_runtime_contracts.py에 통합할지 별도 파일로 둘지(통합=단일 회귀 표면, 분리=PLAN_33 추적성). test_harness_selfcheck contract self-check 기대 목록 갱신과 연동. (PLAN_33 OQ5)

**Q11 — progress signature 정의.** 'run_state_projection의 어느 부분집합'으로 정의할지(model raw text 제외, 도구선택·승인상태·step 카운터 등 구조화 필드만). 구체 필드 목록은 PLAN_01 P4 Kernel 스켈레톤 착수 시 확정. (PLAN_27 OQ2)

**Q12 — ModelRequest seed/temperature 핀.** byte-deterministic 위해 핀 필드 추가 vs sampling_ref 추상화. provider별 seed 지원 편차 → PolicySnapshot이 핀 가능 여부를 알아야 할 수 있음. (PLAN_27 OQ3)

**Q13 — reversibility 판정 소스.** ToolCallEnvelope에 reversible:bool 추가 vs PolicySnapshot ActionRiskTier→reversibility 도출. 후자가 단일 출처지만 R2 비가역 케이스 존재 가능. (PLAN_27 OQ4)

**Q14 — LangSmith 버전 핀 라이브 재검증 (잔존 uncertainty).** §5의 `langsmith>=0.7.13` 및 `opentelemetry-sdk`/`opentelemetry-exporter-otlp-proto-http` 정확한 호환 버전 매트릭스는 **착수 시 context7 MCP/공식 docs로 라이브 재검증** 필요(현재 패키지명·하한만 확정). Run Rule REST body 필드·Alert attribute enum도 LangSmith API 버전에 따라 변동 가능 — 구현 직전 재확인. (PLAN_29 OQ3·AGENTS.md docs_link_only 정책)

**Q15 — PLAN_33 doc_status 표기.** 'Proposed Overlay'(PLAN_28/29 'Accepted Overlay' 관습) vs enum 엄격 'Proposed'+supersedes 분리. 팀 표기 관습 확정. (PLAN_00 OQ1)

**Q16 — PLAN_11 독립 행 승격.** PLAN_11이 §1.1 collapsed 'PLAN_08~23' 안에 있어 PLAN_33이 강하게 의존. EDD 일부가 Phase 1로 당겨지면 PLAN_11을 §1.1 독립 행으로 승격할지. (PLAN_00 OQ3)

---

*문서 끝. drafts 10개 content 손실 없이 보존, critique 부재분은 §6 서두·재구성으로 보완, LangSmith API §5 단일 검증 표면으로 통일.*
