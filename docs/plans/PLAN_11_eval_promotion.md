# 구현 계획 — PLAN_11 LangSmith 자동 eval & L3 승급 (WS-4)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·06
**Status**: Partial · eval/promotion/canary domain rules + small eval suites GREEN · LangSmith flywheel/controller/API wiring pending · **SPEC**: §15 · 진단 §E-5 · PLAN_06 Phase 4 확장

> 개선 루프 자동화. capability별 eval → `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`. **통계 하한·테넌트별·게이밍 방지**(진단 §E-5).

## 0. Success Criteria
- [ ] capability별 eval dataset(도메인별), 자동 계측(채택률·승인률·롤백·무수정률)
- [ ] offline eval gate + online sampling으로 운영 회귀 탐지
- [ ] silent wrong answer(그럴듯하지만 틀린 답), citation 누락, user correction 급증을 승급 차단 조건으로 반영
- [ ] 임계 충족 시 자동 `propose_autonomy_upgrade` → admin 승인 → `autonomy_set`
- [ ] MutabilityTier T0 L4 거부, 테넌트별 격리 승급(전역 일반화 금지)
- [ ] 통계 하한(Wilson)·이상탐지로 게이밍 방지
- [ ] known-good version rollback(`graph_version`, `prompt_version`, `agent_version`, `tool_registry_version`, `model_policy_version`, `policy_version`, `okf_commit_sha`, `ruleset_version`)
- [ ] eval/retry/rollback은 original run의 pinned versions로 deterministic replay; unavailable version은 `failure_class=version_unavailable`
- [ ] Phase 2 canary policy로 tenant/capability별 점진 승급·자동 강등
- [ ] PLAN_28 compatibility refs: `EvalBacktestRun`, `EvaluatorVersion`, `HoldoutDatasetRef`, `JudgeCalibrationReport`, `PromotionProposal`, `RollbackTarget`가 evaluator version, holdout SHA/ref, human-labeled calibration set, judge disagreement threshold, baseline window, original `RuntimeIdentity`, `PolicySnapshotRef`를 남김
- [ ] PLAN_29 eval privacy refs: LangSmith eval run/promotion evidence는 matrix row id/hash, `retention_class`, `redaction_policy_ref`, `trace_policy_ref`, eval sampling policy, payload anonymization/redaction status를 남김

## 1. Architecture
| Layer | Components |
|---|---|
| Domain | `EvalResult`·`PromotionProposal`·`AutonomyLevel` 규칙(통계 하한), `VersionRegistry`, `CanaryPolicy` |
| Application | `RunCapabilityEval`·`ProposePromotion`·`PromoteCanary`·`RollbackKnownGood` 유스케이스 |
| Infra | LangSmith eval/dataset 연계(PLAN_29 privacy gate), telemetry 집계, propose→approve 파이프라인, version registry storage |

### 1.1 PLAN_28 Control-Plane Compatibility

PLAN_11 owns eval thresholds, calibration rules, canary, rollback, and approval workflow. PLAN_28 only requires immutable refs so a Phase 2 control plane can manage promotion without changing kernel replay contracts.

Required refs:
- `EvaluatorVersion`
- `HoldoutDatasetRef` with SHA/ref
- `JudgeCalibrationReport` with human-labeled calibration set and judge disagreement threshold
- `EvalBacktestRun` with baseline window
- `PromotionProposal` with original `RuntimeIdentity` and `PolicySnapshotRef`
- `RollbackTarget` with known-good version refs

Phase 1 may implement these as scaffolding/static records. Automated canary controller and eval dashboard remain Phase 2.

### 1.2 PLAN_29 Eval Dataset Privacy

PLAN_11 owns thresholds and promotion workflow. PLAN_29 owns LangSmith/OTel sink operation and eval evidence metadata requirements. Eval datasets are curated, tenant-partitioned, anonymized/redacted records derived from eligible traces; trace IDs may be evidence refs, but traces are not automatically datasets.

Every LangSmith eval run or promotion evidence packet must carry:

- `EvaluatorVersion`
- `HoldoutDatasetRef` SHA/ref
- human-labeled calibration set ref
- judge disagreement threshold
- original `RuntimeIdentity`
- original `PolicySnapshotRef`
- data-classification matrix row id/hash
- `retention_class`
- `redaction_policy_ref`
- `trace_policy_ref`
- eval sampling policy
- payload anonymization/redaction status

Dataset access/export/deletion rules:

- default export is disabled;
- access is limited to eval/admin roles;
- no cross-tenant examples without anonymization and explicit policy;
- consent withdrawal, staff offboarding, or tenant deletion triggers dataset example deletion or anonymization according to `data-classification.md`;
- holdout/calibration sets are immutable by SHA/ref for reproducibility, but privacy deletion records must tombstone or anonymize affected examples.

## 2. Phases

> PLAN_11의 순수 규칙 일부는 `test/unit/phase2/test_foundations.py`와 `test/evals/`에 materialize됐다. 아래 `RED:` 통합 경로는 여전히 **production pipeline backlog**이며, 해당 runtime 구현 시 활성 테스트로 편입한다. 활성 `awaiting_impl`가 0이라는 사실은 이 backlog 완료를 뜻하지 않는다.

### Phase 1: eval dataset & 계측
- RED: `test/integration/test_capability_eval.py` — capability별 dataset, 채택률/승인률/롤백/무수정률·silent wrong answer·citation/user correction 집계, 테넌트별 분리
- GREEN target: LangSmith eval 연계, telemetry 집계기, PLAN_29 dataset privacy metadata 기록
- Gate: 메트릭 정확·테넌트 격리·offline eval rubric 충족·dataset privacy/export/deletion gate 충족

#### PLAN_31 반영 — Phase 1 설계 보강

**1. capability suite vs regression suite 분리** `[T8-F1]`

> Status note (2026-07-13): `test/evals/regression/test_phase2_wilson.py` is an active non-`awaiting_impl` smoke and is covered by full `pytest`. A dedicated regression workflow and production dataset/backtest suite are still pending; TESTING.md §2.4 owns marker status.
- `test/evals/capability/` — "오를 언덕"(낮은 pass rate 허용, 능력 한계 탐색).
- `test/evals/regression/` — backslide 방지(~100% 유지 목표). 일관 통과 시 `promote_to_regression()` 호출로 편입.
- 현재 active Wilson regression smoke는 full `pytest` 실패 시 CI를 막는다. regression 전용 workflow와 production dataset/backtest suite는 target state로 남고, `pytest -m capability`는 비차단(트렌드 추적 전용)이다.

**2. online vs offline eval 역할 분리** `[T7-F9]`
- **online eval**: ingestion hook(`eval.sample_decision` span)으로 실행 중 수집. reference-free 판정, 10~20% 샘플링. drift 경보 트리거 역할.
- **offline eval**: 배포 전 curated dataset + ground truth 사용. before/after 비교로 회귀 탐지. LangSmith eval run 결과가 `HoldoutDatasetRef`에 바인딩.
- 두 경로는 독립 파이프라인으로 유지(online 결과가 자동으로 offline dataset이 되지 않음 — "traces are not automatically datasets" 원칙 준수).

**3. cheap-grader(CI) vs LLM-judge(preview/prod) 분리** `[T8-F6]`
- **code-based grader** — MON-02 마진 계산 정확도·PEO-01 제약 충족 여부·outbox enqueue 성공처럼 결정론적 검증 가능한 항목: `@pytest.mark.cheap_grader`. 현재 Wilson smoke 한 건이 full `pytest`에 포함되지만 capability별 전용 grader와 별도 marker CI step은 backlog다.
- **LLM-judge** — EXE-01 Vision 결과 품질·MON-03 지원금 매칭 초안 적합성처럼 언어 이해가 필요한 항목: `@pytest.mark.llm_judge`, preview/prod 배포 단계에서 실행.
- Target state: cheap_grader 실패 시 CI 차단; llm_judge 실패는 배포 블로킹 경보(자동 롤백 트리거 후보). 현재 차단 여부는 TESTING.md §2.4를 따른다.

**4. feedback 4출처 수집 계약** `[T7-F4/T12-F1]`
- 직접 피드백(rule-feedback): `ToolDecision.DENY`·`ApprovalGate.reject`·guardrail block 발생 시 모델 호출 없이 trace에 rule-feedback span attach. eval sampling보다 선행 수집.
- 간접 피드백: 재질문(사장이 답변 후 즉시 같은 주제 재요청)·수락(follow-up 없이 완료)·거부(run 폐기 또는 override) 시그널을 `feedback_source='indirect'`로 기록.
- 두 출처 모두 `ObservabilityEnvelope`의 동일 trace에 결박(`run_id`·`trace_id` NOT NULL) — `[T10-F5]` 준수.

**5. production trace → golden dataset flywheel** `[T8-F9/T7-F6/T12-F3]`
- 낮은 eval score 또는 `user_correction` 급증 trace를 annotation queue로 자동 라우팅.
- SME 승인 → redaction/anonymization(`redaction_policy_ref` 준수) → `test/evals/golden/{capability}/` 편입.
- "traces are not automatically datasets" 원칙: annotation queue 통과·SME 승인·redaction 3단계 모두 완료된 trace만 golden dataset으로 편입.
- assertion-based promotion: key+claim 단위로 `test_evaluator`가 사전 검증 후 편입(`assertion_eval_passed=True` 필드 필수).

**6. capability Learn telemetry 이벤트 스키마** `[T12-F9]`
- 각 capability Phase 5(Learn)에서 flywheel 실동을 보장하는 최소 이벤트 필드를 명시:

| capability | 이벤트명 | 필수 필드 |
|---|---|---|
| EXE-01 | `manual_check.evaluated` | `run_id`, `tenant_id`, `status`, `confidence`, `is_repeat_miss` |
| MON-03 | `grant_match.outcome` | `run_id`, `tenant_id`, `grant_id`, `matched`, `submitted_by_user` |
| MON-02 | `margin_report.reviewed` | `run_id`, `tenant_id`, `period`, `accepted`, `correction_delta_krw` |
| PEO-01 | `schedule_constraint.applied` | `run_id`, `tenant_id`, `rule_id`, `constraint_satisfied`, `override_by_user` |

- 이벤트는 `ObservabilityEnvelope`와 동일 trace에 emit. `retention_class` 및 `redaction_policy_ref` 필드 포함 필수.

### Phase 2: 자동 승급 제안 (통계 보수화)
- RED: `test/unit/test_promotion_thresholds.py` — L1→L2(채택률 Wilson 하한≥0.9, n≥50), L2→L3(승인률≥0.95+롤백0), MutabilityTier T0 L4 거부
- GREEN target: `propose_autonomy_upgrade` 자동 생성(임계+하한), 이상탐지
- Gate: 임계·하한·MutabilityTier T0 거부·quality readiness 통과

#### PLAN_31 반영 — Phase 2 설계 보강

**7. judge calibration 골든셋 경로** `[T8-F3]`
- 착수 시 capability 4개 × 5라벨 = 20 라벨로 체크인 시작 → 운영 중 ~100으로 성장.
- `JudgeCalibrationReport` 필드: `judge_disagreement_threshold`(기본값 TBD, 착수 시 확정), `calibration_set_ref`(SHA), `annotation_queue_routing` 규칙.
- `judge_disagreement_threshold` 초과 샘플은 annotation queue에 자동 라우팅 → SME 재라벨링 → calibration set 갱신.

**8. EvalRubricRegistry 등 계약 materialize** `[T8-F8]` — ✅ **2026-06-19 조기 materialize 완료**
> Sprint 0(PLAN_31 §8.1)에서 계약 표면을 앞당겨 반영했다. 아래 6종이 `src/domain/interfaces/ports.py`에 frozen dataclass로 존재하고(`RollbackTarget` 제외 — PLAN_27 Task 6~7 관리), `test/unit/domain/test_runtime_contracts.py::test_eval_contracts_match_plan_11_section_8`가 exact-field로 검증한다(GREEN, non-awaiting). Threshold·promotion/canary **순수 규칙** 테스트도 존재하지만, LangSmith telemetry→dataset flywheel·승급 승인 persistence/API·online canary controller 통합 테스트와 production wiring은 남아 있다. 아래 필드 목록이 그 SSOT다:
  - `EvalBacktestRun` — baseline window, run_id, evaluator_version
  - `EvaluatorVersion` — version id, rubric_ref, judge_type
  - `HoldoutDatasetRef` — SHA/ref, capability, tenant_scope
  - `JudgeCalibrationReport` — calibration_set_ref, judge_disagreement_threshold, annotation_queue_routing
  - `PromotionProposal` — original `RuntimeIdentity`, `PolicySnapshotRef`, proposed_tier
  - `RollbackTarget` — known-good version refs(전 `*_version` 필드)
- `TESTING.md` RED Stub Inventory에 위 6종 스텁 편입(Phase 1 blocking 아님, 착수 gate 조건).

> **2026-10-07 PLAN_70 개정.** 위 6종 중 `EvaluatorVersion`, `JudgeCalibrationReport`는 `src/` 소비자가 없어 `ports`에서 삭제했고, 본문 §8에서 말하는 `EvalRubricRegistry`도 함께 삭제했다. 남은 계약은 `EvalBacktestRun`, `HoldoutDatasetRef`, `PromotionProposal`(Langfuse 평가 어댑터가 사용)이다. judge calibration 필드(`judge_disagreement_threshold`, `calibration_set_ref`, `annotation_queue_routing`)가 필요해지면 PLAN_11 착수 시 새로 정의한다.

### Phase 3: 승인 → autonomy_set
- RED: `test/integration/test_promotion_approve.py` — admin 승인 → `autonomy_set`(tenant,capability), audit, 강등 경로
- GREEN target: 승인 파이프라인(propose→approve, 직접쓰기 금지 — 진단 §E-6)
- Gate: 승급/강등·audit·테넌트별
### Phase 4: online eval canary & rollback
- RED: `test/integration/test_canary_rollback.py` — tenant/capability canary 승급, 오류/저eval/고비용 시 pinned known-good rollback, unavailable version fail-closed
- GREEN target: `VersionRegistry`(`graph_version`, `prompt_version`, `agent_version`, `tool_registry_version`, `model_policy_version`, `policy_version`, `okf_commit_sha`, `ruleset_version`) + canary controller
- Gate: canary 승급·자동 강등·rollback audit 통과

## 3. Risk/Rollback
| Risk | P | I | Mitigation |
|---|---|---|---|
| 게이밍(무성의 승인) | 중 | 중 | 롤백률·무수정률·이상탐지 병행 |
| 작은 표본 | 중 | 중 | Wilson 하한·n 최소(`wilson_confidence_level=0.95`) |
| 테넌트 일반화 오류 | 중 | 높음 | (tenant,capability) 격리 승급 |
| silent wrong answer | 중 | 높음 | offline rubric + online sampling + user correction 감지 |
| rollback 실패 | 낮음 | 높음 | known-good registry, canary 전 사전 스냅샷 |
| trace→dataset 자동화 오남용 | 중 | 높음 | annotation queue+SME 승인+redaction 3단계 필수(traces are not automatically datasets) `[T8-F9]` |
| LLM-judge calibration 부재 | 중 | 중 | 골든셋 20 라벨 착수→~100 성장, `judge_disagreement_threshold` 초과 시 annotation queue 재라우팅 `[T8-F3]` |
| Learn telemetry 누락으로 flywheel 미작동 | 중 | 높음 | capability별 최소 이벤트 스키마 필수 필드 계약화(Phase 1 gate) `[T12-F9]` |
Rollback: 오작동 capability 즉시 강등(L3→L2)·kill switch.

## 4. Progress: contract/domain rules + minimal capability/regression tests GREEN; P1~P4 LangSmith telemetry/dataset flywheel, persistence/API approval pipeline and online canary runtime pending

## 5. Notes
PLAN_06 Phase 4의 Phase 2 확장. 승급은 항상 propose→admin approve(자율 직접쓰기 금지).

**PLAN_31 반영 — Tier 2 기회 (Phase 2 / Backlog)**

- **Evals-as-Code / GitOps** `[T8-F4]`: judge를 저장소 내 구조화 객체(Python dataclass 또는 YAML)로 관리 → PR 리뷰·CI 검증·reconciliation(zombie judge 삭제)으로 eval 파이프라인 버전 관리. Phase 1에서 `test/evals/` 디렉터리 구조와 `EvaluatorVersion` 스텁을 배치하는 것이 진입점. 자동 GitOps reconciliation은 Phase 2 backlog.
- **Open-weight 모델 right-sizing** `[T9-F9]`: eval로 frontier vs open-weight 비용·정확도를 capability별 비교 후 `provider_allowlist` 승급. "eval 없이 open 전면 전환 금지" 원칙 적용.
- **Self-healing 회귀 루프** `[T1-F9]`: 7일 baseline Poisson + 트리아지 레이어(통계 플래그를 직접 promote에 연결하지 않음). Phase 1 Wilson 하한과 보완 관계. Phase 3+ backlog.
- **trajectory 압축·screening** `[T12-F8]`: trace 볼륨 대비 압축(role·tool·latency 핵심 필드만) 후 screener subagent. 정상 5% / 오류 100% 샘플링 명문화. PLAN_29 §8 협업.

---
*PLAN_11 eval & 승급 · 2026-06-14*

---

## PLAN_33 EDD×Loop 반영 (2026-06-24)

> **출처**: `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md` §4.3 (change-set C1~C8) + §5 (검증된 LangSmith API 표) + §6.3/6.5 (judge bool 일관성·API 정정 교차검증).
> **성격**: 본 섹션은 **additive overlay**다 — 위 기존 섹션(§0~§5)을 재작성·삭제하지 않는다. PLAN_33은 PLAN_11을 대체하지 않는 **thin overlay**이며, 채택 시 그 계약·센서가 본 PLAN_11/ports.py/TESTING.md에 흡수될 때 효력을 가진다.
> **이 문서(PLAN_11)가 소유하는 메커니즘 의무**: eval 임계값·judge calibration·promotion/canary/rollback·**golden flywheel 메커니즘**. 아래는 PLAN_33 합성을 위해 그 메커니즘을 **검증된 LangSmith API로 명문화**한 것이다(임계값/calibration 정책 소유권은 그대로 유지).
> **소유권 경계(침범 금지)**: 계약 *필드 형상*=`ports.py`(PLAN_33이 materialize) · 런타임 상태머신·정지 강제 배선·budget ledger=PLAN_27 · LangSmith/OTel **sink 운영**(redaction/retention/Run Rule·Alert REST 배선)=PLAN_29 · readiness/머지차단 정책=PLAN_06 · 게이트 *배치규칙*(loop_level×gate_kind)=PLAN_33 §1~§2 · 테스트 경로·마커=TESTING.md. PLAN_11은 이들을 **참조만** 하고 재정의하지 않는다.

### A. judge 출력형상 — 카테고리별 go/no-go(bool) + reason 누적 (rubric score 폐기) `[C1]`

LLM-as-Judge는 **단일 rubric 연속 점수나 불안정 threshold를 산출하지 않는다.** 대신 **품질 카테고리마다 독립한 go/no-go(bool) 판정 + 판정 사유(reason/comment)를 누적**한다. 게이트 결정은 카테고리 bool들의 결합이고, reason은 사람이 읽는 근거이자 flywheel 환류 입력이다.

- **카테고리 예시(capability별로 `EvalRubricRegistry`가 바인딩)**: EXE-01 `vision_extraction_correct`, MON-03 `grant_match_relevant`/`citation_present`, MON-02 `margin_explanation_faithful`, PEO-01 `constraint_explanation_correct`.
- **권장 구현(openevals)**: `create_llm_as_judge(prompt=..., feedback_key='<category>', continuous=False, use_reasoning=True)` → `EvaluatorResult{key, score: bool, comment: <reason>}`. `continuous=False`가 bool(go/no-go)을 강제한다.
- **자작 경로(openevals 미사용 capability)**: `model.with_structured_output(Grade, method='json_schema', strict=True)` — `Grade{reasoning: str, is_correct: bool}`. `reasoning`이 reason 누적 필드.
- **문자열 카테고리 라벨 금지(검증됨)**: openevals 점수 채널은 수치형(`choices=list[float]`)이라 하나의 judge가 문자열 카테고리를 라벨링할 수 없다. **카테고리당 별도 `feedback_key` judge**를 둔다. 카테고리 라벨 표면이 필요하면 `client.create_feedback_config('<key>', feedback_config={'type':'categorical','categories':[{'value':1,'label':'Pass'},{'value':0,'label':'Fail'}]})`.
- **누적 규약**: 각 카테고리 judge 결과는 `client.create_feedback(run_id=..., key='<category>', score=<0|1>, comment=<reason>)`로 기록(score=bool→0/1, comment=reason). 동일 run의 동일 trace에 결박(`run_id`·`trace_id` NOT NULL).
- **게이트 합성**: 배포/승급 게이트는 '필수 카테고리 전원 go' 규칙으로 평가한다. **임계 결합 규칙·필수 카테고리 집합 SSOT는 Phase 2 `EvalRubricRegistry`·`JudgeCalibrationReport`가 소유**(본 PLAN_11 §2 Phase 2).
- **maker≠checker**: judge run은 대상 run의 child run으로 분리 기록(CI 경로는 `from langsmith import testing as t; t.trace_feedback()`).

> 계약 형상은 ports.py `JudgeVerdict`(PLAN_33이 materialize: `passed: bool` + `reason` + `feedback_key` + `judge_version_ref`(→ `EvaluatorVersion.version_id` 참조) + `run_id`/`trace_id` NOT NULL)가 보유. PLAN_11은 **출력형상(bool+reason)과 judge 구성 방식 + 임계 결합 규칙(필수 카테고리 집합)** 을 소유한다.

### B. offline eval API 정정 `[C2]`

배포 전 회귀 탐지(offline eval)의 호출 표면을 검증된 API로 고정한다.

- 실행 파이프라인: `client.create_dataset(dataset_name=...)` → `client.create_examples(dataset_id=..., examples=[{'inputs':..., 'outputs':..., 'metadata':...}])` → **`evaluate(target, data=..., evaluators=[...], summary_evaluators=[...], experiment_prefix=..., num_repetitions=..., metadata=..., blocking=True)`** (비동기 capability는 **`aevaluate(...)`**).
- **evaluator 시그니처(신형)**: `def evaluator(inputs, outputs, reference_outputs) -> bool` (카테고리별 go/no-go → A와 정합).
- before/after 회귀 비교는 **SDK 네이티브 `evaluate_comparative()`** 를 사용한다(직접 diff 로직 작성 금지).
- tenant 격리 dataset 조회: `list_examples(..., filter='exists(metadata,"tenant_id")')` (langsmith v0.1.83+). split 운영: `list_examples(splits=[...])`.
- 의존성 핀: `langsmith>=0.7.13`.

> offline eval(배포 전 회귀 탐지) 메커니즘=PLAN_11. LangSmith sink 운영(redaction/retention/REST 배선)=PLAN_29. 본 항목은 dataset/evaluate **호출 API**만.

### C. HoldoutDatasetRef 재현성 — `as_of`/`tag` (content-SHA 폐기) + 외부 SHA 이중인덱싱 `[C3]`

검증 결과 LangSmith dataset 버전은 **content-SHA가 아니라 시점(`as_of`)/태그 기반**이다. `HoldoutDatasetRef.sha_ref`를 'LangSmith 내부 content-SHA'로 가정하는 해석을 **폐기**한다.

- **LangSmith 측 버전 핀**: `client.update_dataset_tag(dataset_name=..., as_of=<timestamp>, tag='<tag>')`로 태깅, 재현 조회는 `list_examples(dataset_name=..., as_of='<tag-or-timestamp>')` (content-SHA 조회 아님).
- **외부 SHA stamping**: `sha_ref`는 LangSmith 내부 식별자가 아니라, redaction/anonymization을 거친 curated 스냅샷 바이트를 자체 해싱해 박는 **외부 무결성 스탬프**다(tombstone/anonymization 추적 앵커).
- **이중인덱싱 규약**: 한 holdout 스냅샷 = (LangSmith `as_of`/`tag`) ↔ (외부 `sha_ref`) 1:1 매핑. eval/replay는 `as_of`로 데이터를 가져오고, 무결성·privacy 추적은 `sha_ref`로 검증.
- §1.2의 'HoldoutDatasetRef SHA/ref' 문구는 **외부 스탬프 의미로 읽되, LangSmith 측 재현은 `as_of`/`tag`** 임을 명시한다.

> 데이터셋 재현성(의미·사용 규약)=PLAN_11. ports.py `HoldoutDatasetRef` **필드 시그니처에 `as_of`/`tag` 좌표 추가** = PLAN_33/ports 소유(본 항목은 의미 정정만, 필드 추가는 위임). LangSmith retention/sink 운영=PLAN_29.

### D. annotation queue / calibration feedback API 정정 + judge calibration `[C4]`

judge calibration·disagreement·annotation queue routing은 PLAN_11이 소유한다(`JudgeCalibrationReport`). 검증된 API로 고정:

- **annotation queue 생성**: `client.create_annotation_queue(name=..., description=..., rubric_instructions=..., rubric_items=[{'feedback_key':..., 'description':..., 'score_descriptions':..., 'value_descriptions':..., 'is_required':True}])`. `rubric_items[].feedback_key`는 A의 카테고리 키와 동일하게 정렬.
- **`judge_disagreement_threshold` 초과 샘플 라우팅**: online 경로는 Run Rule `add_to_annotation_queue_id`(아래 F), offline 경로는 명시적으로 큐에 example 추가.
- **judge calibration 골든셋(disagreement=bool 불일치율)**: judge 판정(go/no-go bool)과 SME 인간 라벨(bool) 간 **불일치율**이 `judge_disagreement_threshold`를 넘으면 calibration 부족 신호 → annotation queue 재라우팅 → SME 재라벨 → calibration set 갱신. disagreement는 **bool 판정 불일치율**이지 연속 점수 편차가 아니다(A의 go/no-go 일관). 골든셋은 capability 4개 × 5라벨=20 라벨 착수 → 운영 중 ~100 성장(기존 §2 Phase 2 "7. judge calibration 골든셋 경로"와 정합).
- **SME 재라벨**: `client.create_feedback(run_id=..., key='<category>', score=..., comment=..., correction=<golden_seed>)`로 기록하고, **`feedback_source`는 typed 객체**(App/API/Model/AutoEval)로 지정(scalar `feedback_source_type` 문자열 **아님** — 검증됨). 자동 judge=AutoEval source, SME 재라벨=App/API source.
- **기존 feedback 수정**: `client.create_feedback` 재생성/덮어쓰기 금지 → **PATCH `/api/v1/feedback/{id}`** (멱등·감사 보존, 정정만).
- `JudgeCalibrationReport.annotation_queue_routing`이 위 큐/threshold 라우팅의 **설정 표면**이다.

> judge calibration·disagreement threshold·annotation queue routing 정책=PLAN_11(`JudgeCalibrationReport`). Run Rule REST 배선 운영(sampling/retention)=PLAN_29(F cross-ref).

### E. flywheel 파이프라인 명문화 (correction→Run Rule→명시 list_runs→create_example) `[C6]`

실패→데이터셋 환류 플라이휠의 **메커니즘 SSOT**는 PLAN_11이 소유한다(기존 §2 Phase 1 "5. production trace → golden dataset flywheel"의 검증된 API 명문화):

1. **correction 시드**: 낮은 카테고리 go/no-go(bool=Fail) 또는 `user_correction` 급증 시 `client.create_feedback(run_id=..., key='<category>', score=0, comment=<reason>, correction=<golden_corrected_output>)`로 golden seed를 남긴다.
2. **online 라우팅(Run Rule, prefer_correction)**: Run Rule(`POST /api/v1/runs/rules`)에 `add_to_annotation_queue_id`(SME 검토) 또는 `add_to_dataset_id` + **`add_to_dataset_prefer_correction=True`** + `use_corrections_dataset` 설정. prefer_correction은 raw output 대신 SME correction을 dataset 정답으로 채택.
3. **명시적 trace→dataset 승격(불변식)**: **'traces are not automatically datasets'** — 자동 변환 금지. SME 승인·redaction(`redaction_policy_ref`) 통과 후 **명시적으로** `client.list_runs(..., error=False)`로 후보를 골라 `client.create_dataset(...)` + `client.create_example(s)(...)`로 편입.
4. **assertion gate**: 편입 직전 `test_evaluator`가 key+claim 단위 사전 검증을 통과해야 한다(`assertion_eval_passed=True`). 통과분만 `test/evals/golden/{capability}/`로.

이 4단계가 **실패→데이터셋 환류 플라이휠의 SSOT**다. 3단계 게이트(SME 승인 ∧ redaction ∧ assertion) 모두 통과해야 편입되며, PLAN_33의 `FlywheelCandidate`(ports.py)가 이 3단계 플래그 + 거부 불변식을 계약화한다.

> golden flywheel 메커니즘=PLAN_11. redaction/anonymization(`redaction_policy_ref`) 준수·Run Rule REST 배선 운영=PLAN_29(호출 파라미터만 박고 정책 위임). `FlywheelCandidate` 계약 형상=ports.py(PLAN_33 materialize).

### F. online eval canary API 정정 `[C5]`

online canary 승급/강등·rollback 결정은 PLAN_11이 소유한다(§2 Phase 4). 호출하는 API:

- **online eval은 Python client 메서드가 없다** — Run Rule은 **REST(또는 Terraform)** 로만 생성: `POST /api/v1/runs/rules` body `{display_name, sampling_rate(필수), filter, evaluators[], code_evaluators[], add_to_dataset_id, add_to_annotation_queue_id, add_to_dataset_prefer_correction, use_corrections_dataset, group_by='thread_id', webhooks[], alerts[]}`.
- online eval을 켜면 해당 trace가 **extended retention으로 자동 승급**(비용 발생) → sampling_rate를 보수화(정상 5% / 오류 100%, PLAN_29 §8 정렬).
- **canary 강등 트리거 경보(Alert)**: `POST /v1/platform/alerts/{session_id}` body `{attribute∈{latency,error_count,feedback_score,run_latency,run_count,total_cost}, aggregation∈{avg,sum,pct}, window∈1-60min, action∈{pagerduty,webhook,dynatrace,slack}}`. 저eval은 `attribute='feedback_score'`, 고비용은 `attribute='total_cost'`.
- **thread(=run trajectory) 단위 집계**: Run Rule `group_by='thread_id'`. join key — 동일 `thread_id`를 LangGraph checkpoint thread_id ↔ LangSmith thread key로 일치(`ObservabilityEnvelope` `trace_id`/`run_id` ↔ checkpoint_id+thread_id).

> canary 승급/강등·rollback 결정=PLAN_11. Run Rule/Alert **REST 엔드포인트의 운영계약**(redaction/retention/배선)=PLAN_29(본 항목은 어떤 API를 호출하는지만 박고 sink 정책은 PLAN_29를 따른다).

### G. HITL 최소화 — promotion이 HITL을 제거한다 `[C7]`

HITL Gate는 **최소화 대상**(인간 리소스가 가장 비싼 게이트)이다. PLAN_11 promotion 파이프라인이 곧 'HITL 최소화'의 메커니즘이다:

- **승급 = HITL 제거**: capability×tenant의 eval 신뢰도(필수 카테고리 go/no-go 안정 + Wilson 하한 충족 + 롤백 0)가 임계를 넘으면 `propose_autonomy_upgrade`로 자율도를 올리고, **그 결과로 해당 결정 경로의 HITL 체크포인트(interrupt 승인)를 제거/완화**한다. 자율도 상향의 실질 효과는 'judge/code gate가 인간 승인을 대체'하는 것.
- **비가역·고위험만 HITL 잔류**: 승급 후에도 비가역·고위험 side-effect(외부 제출·환불·계약성 행위)는 HITL 유지(MutabilityTier T0/T3은 승급 불가, L4 거부 — 기존 §0/§2 Phase 2 규칙).
- **자율도 ∝ 결정론**: 안쪽(L0 step)은 항상 결정론 code gate 필수, 바깥(L3)일수록 judge/HITL 허용. promotion은 'judge 신뢰도가 충분히 검증된 카테고리'에 한해 HITL→judge gate로 강등하고, judge가 흔들리면(`judge_disagreement_threshold` 초과) annotation queue로 HITL을 다시 끌어올린다(역방향 안전).
- **역방향(강등)**: online canary에서 저eval/오류/고비용(F의 Alert) 감지 시 자동 강등(L3→L2) + 해당 경로 HITL 재활성. **HITL 최소화는 단조 감소가 아니라 eval 신뢰도에 비례하는 양방향 제어.**
- HITL 제거/유지 경로는 `PromotionProposal.proposed_tier` ↔ capability별 HITL 정책 매핑으로 audit 가능(승인·강등 모두 audit 기록).

> promotion/승강 워크플로=PLAN_11. HITL interrupt/resume 런타임 배선·상태머신=PLAN_27, kernel interrupt/resume 계약=ports.py. 본 항목은 정책 매핑만.

### H. CI(L2) eval = `langsmith[pytest]` `[C8]`

- CI(L2) eval은 **`langsmith[pytest]`** 플러그인 위에서 실행: `@pytest.mark.langsmith(output_keys=..., test_suite_name=..., cached_hosts=...)`.
- 입출력/레퍼런스/피드백 로깅: `from langsmith import testing as t` → `t.log_inputs(...)`, `t.log_outputs(...)`, `t.log_reference_outputs(...)`, `t.log_feedback(key='<category>', score=<0|1>)`. judge 카테고리는 **`t.trace_feedback()`** 로 judge를 별도 child run으로 분리(maker≠checker 강제).
- 단언 헬퍼: `expect(value).to_contain(...)`, `expect.edit_distance(...).to_be_less_than(...)`, `expect.embedding_distance(...)`.
- CLI/병렬: `pytest --langsmith-output tests`, `pytest -n auto`. forked-PR dry-run은 `LANGSMITH_TEST_TRACKING=false`. env: `LANGSMITH_TEST_SUITE`/`LANGSMITH_EXPERIMENT`/`LANGSMITH_EXPERIMENT_METADATA`/`LANGSMITH_TEST_CACHE`. (⚠️ `LANGSMITH_TEST_CACHE`는 **L2 CI 테스트 hosts 캐시**이지 graph replay 캐시가 아니다 — 혼동 금지.)
- Target state에서 regression suite는 `pytest -m regression`(머지 차단), capability suite는 `pytest -m capability`(비차단)로 운용한다. 현재 차단 여부는 TESTING.md §2.4를 따른다. cheap_grader는 결정론 code gate라 LLM 호출 없이 통과해야 한다.

> CI 품질게이트(L2) eval **실행 방식**=PLAN_11(eval 메커니즘). readiness/머지차단 정책=PLAN_06(cross-ref). 마커 경로=TESTING.md(기존 `-m regression`/`-m capability` 재사용).

### I. PLAN_11이 PLAN_33으로부터 위임받는 production RED 경로 (미materialize backlog)

PLAN_33이 위임한 아래 경로는 아직 파일/marker로 materialize되지 않은 production integration backlog다. 구현 착수 시 `TESTING.md`에 등재하고 GREEN으로 만드는 것은 PLAN_11의 책임이다:

| Phase | 테스트 경로 | 마커 | PLAN_11 책임 |
|---|---|---|---|
| Phase 1/flywheel | `test/integration/test_flywheel_promotion.py` | materialize 시 `integration, awaiting_impl('PLAN_33 P4 / PLAN_11 flywheel')` | ① 3단계 게이트(SME∧redaction∧assertion) 미통과 trace는 dataset 미편입 ② 편입 후 regression 일관통과 → `promote_to_regression()` 제안 (E의 flywheel 4단계 GREEN) |
| Phase 1 | `test/unit/domain/test_flywheel_candidate.py` | — (non-awaiting sentinel) | `FlywheelCandidate` exact-field + `failure_signal` Literal + 3단계 게이트 불변식(미충족 시 `holdout_dataset_ref=None`) — ports.py P4 GREEN 시 상시 GREEN |
| Phase 2 | `test/unit/domain/test_judge_verdict.py` | — (non-awaiting sentinel) | `JudgeVerdict` exact-field + `passed: bool`(연속값 거부) + `run_id`/`trace_id` NOT NULL — A의 go/no-go 출력형상을 코드로 강제 |

- `JudgeVerdict`의 **연속값 거부 불변식**과 maker≠checker(judge가 maker와 다른 run_id)는 PLAN_33 `test/security/test_gate_placement.py`(`security, awaiting_impl('PLAN_33 P1')`)가 추가로 강제 — judge 출력형상(A)의 보안 회귀 센서다.
- 계약 sentinel은 ports.py 변경 즉시 회귀를 잡으므로 **마커 없이 상시 GREEN**으로 운영한다. `test_flywheel_promotion.py`는 아직 존재하지 않으며, production flywheel 구현을 시작할 때 `awaiting_impl` + 출처 인자로 먼저 materialize한다.

> 테스트 경로·마커 정본=TESTING.md(PLAN_11은 위 매핑 제공, 등재는 TESTING.md 소유). 계약 *필드 형상*=ports.py(PLAN_33 materialize). PLAN_11은 **동작(flywheel·threshold·calibration·promotion)** 을 GREEN으로 만드는 책임을 진다.

---
*PLAN_11 PLAN_33 EDD×Loop 반영 · 2026-06-24*
