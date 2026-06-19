# 구현 계획 — PLAN_11 LangSmith 자동 eval & L3 승급 (WS-4)

**Phase 2 · Operator OS** · **상위**: [PLAN_07_phase2.md](./PLAN_07_phase2.md) · **종속**: PLAN_01·06
**Status**: Planned · **SPEC**: §15 · 진단 §E-5 · PLAN_06 Phase 4 확장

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

> PLAN_11은 Phase 2 workstream이다. 아래 `RED:` 경로는 현재 selectable RED inventory가 아니라 **future/backlog reference**이며, PLAN_11 착수 시 `awaiting_impl` 스텁으로 materialize하고 `TESTING.md` RED Stub Inventory에 편입한다.

### Phase 1: eval dataset & 계측
- RED: `test/integration/test_capability_eval.py` — capability별 dataset, 채택률/승인률/롤백/무수정률·silent wrong answer·citation/user correction 집계, 테넌트별 분리
- GREEN: LangSmith eval 연계, telemetry 집계기, PLAN_29 dataset privacy metadata 기록
- Gate: 메트릭 정확·테넌트 격리·offline eval rubric 충족·dataset privacy/export/deletion gate 충족

#### PLAN_31 반영 — Phase 1 설계 보강

**1. capability suite vs regression suite 분리** `[T8-F1]`
- `test/evals/capability/` — "오를 언덕"(낮은 pass rate 허용, 능력 한계 탐색).
- `test/evals/regression/` — backslide 방지(~100% 유지 목표). 일관 통과 시 `promote_to_regression()` 호출로 편입.
- CI 머지 차단: `pytest -m regression`(실패 시 머지 불가). `pytest -m capability`는 비차단(트렌드 추적 전용).

**2. online vs offline eval 역할 분리** `[T7-F9]`
- **online eval**: ingestion hook(`eval.sample_decision` span)으로 실행 중 수집. reference-free 판정, 10~20% 샘플링. drift 경보 트리거 역할.
- **offline eval**: 배포 전 curated dataset + ground truth 사용. before/after 비교로 회귀 탐지. LangSmith eval run 결과가 `HoldoutDatasetRef`에 바인딩.
- 두 경로는 독립 파이프라인으로 유지(online 결과가 자동으로 offline dataset이 되지 않음 — "traces are not automatically datasets" 원칙 준수).

**3. cheap-grader(CI) vs LLM-judge(preview/prod) 분리** `[T8-F6]`
- **code-based grader** — MON-02 마진 계산 정확도·PEO-01 제약 충족 여부·outbox enqueue 성공처럼 결정론적 검증 가능한 항목: `@pytest.mark.cheap_grader`, CI 게이트 필수.
- **LLM-judge** — EXE-01 Vision 결과 품질·MON-03 지원금 매칭 초안 적합성처럼 언어 이해가 필요한 항목: `@pytest.mark.llm_judge`, preview/prod 배포 단계에서 실행.
- cheap_grader 실패 시 CI 차단; llm_judge 실패는 배포 블로킹 경보(자동 롤백 트리거 후보).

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
- GREEN: `propose_autonomy_upgrade` 자동 생성(임계+하한), 이상탐지
- Gate: 임계·하한·MutabilityTier T0 거부·quality readiness 통과

#### PLAN_31 반영 — Phase 2 설계 보강

**7. judge calibration 골든셋 경로** `[T8-F3]`
- 착수 시 capability 4개 × 5라벨 = 20 라벨로 체크인 시작 → 운영 중 ~100으로 성장.
- `JudgeCalibrationReport` 필드: `judge_disagreement_threshold`(기본값 TBD, 착수 시 확정), `calibration_set_ref`(SHA), `annotation_queue_routing` 규칙.
- `judge_disagreement_threshold` 초과 샘플은 annotation queue에 자동 라우팅 → SME 재라벨링 → calibration set 갱신.

**8. EvalRubricRegistry 등 계약 materialize** `[T8-F8]` — ✅ **2026-06-19 조기 materialize 완료**
> Sprint 0(PLAN_31 §8.1)에서 계약 표면을 앞당겨 반영했다. 아래 6종이 `src/domain/interfaces/ports.py`에 frozen dataclass로 존재하고(`RollbackTarget` 제외 — PLAN_27 Task 6~7 관리), `test/unit/domain/test_runtime_contracts.py::test_eval_contracts_match_plan_11_section_8`가 exact-field로 검증한다(GREEN, non-awaiting). 동작(threshold·승급 파이프라인) 테스트는 PLAN_11 본착수까지 `awaiting_impl` 유지. 아래 필드 목록이 그 SSOT다:
  - `EvalBacktestRun` — baseline window, run_id, evaluator_version
  - `EvaluatorVersion` — version id, rubric_ref, judge_type
  - `HoldoutDatasetRef` — SHA/ref, capability, tenant_scope
  - `JudgeCalibrationReport` — calibration_set_ref, judge_disagreement_threshold, annotation_queue_routing
  - `PromotionProposal` — original `RuntimeIdentity`, `PolicySnapshotRef`, proposed_tier
  - `RollbackTarget` — known-good version refs(전 `*_version` 필드)
- `TESTING.md` RED Stub Inventory에 위 6종 스텁 편입(Phase 1 blocking 아님, 착수 gate 조건).

### Phase 3: 승인 → autonomy_set
- RED: `test/integration/test_promotion_approve.py` — admin 승인 → `autonomy_set`(tenant,capability), audit, 강등 경로
- GREEN: 승인 파이프라인(propose→approve, 직접쓰기 금지 — 진단 §E-6)
- Gate: 승급/강등·audit·테넌트별
### Phase 4: online eval canary & rollback
- RED: `test/integration/test_canary_rollback.py` — tenant/capability canary 승급, 오류/저eval/고비용 시 pinned known-good rollback, unavailable version fail-closed
- GREEN: `VersionRegistry`(`graph_version`, `prompt_version`, `agent_version`, `tool_registry_version`, `model_policy_version`, `policy_version`, `okf_commit_sha`, `ruleset_version`) + canary controller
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

## 4. Progress: P1~P4 0% · Overall 0%

## 5. Notes
PLAN_06 Phase 4의 Phase 2 확장. 승급은 항상 propose→admin approve(자율 직접쓰기 금지).

**PLAN_31 반영 — Tier 2 기회 (Phase 2 / Backlog)**

- **Evals-as-Code / GitOps** `[T8-F4]`: judge를 저장소 내 구조화 객체(Python dataclass 또는 YAML)로 관리 → PR 리뷰·CI 검증·reconciliation(zombie judge 삭제)으로 eval 파이프라인 버전 관리. Phase 1에서 `test/evals/` 디렉터리 구조와 `EvaluatorVersion` 스텁을 배치하는 것이 진입점. 자동 GitOps reconciliation은 Phase 2 backlog.
- **Open-weight 모델 right-sizing** `[T9-F9]`: eval로 frontier vs open-weight 비용·정확도를 capability별 비교 후 `provider_allowlist` 승급. "eval 없이 open 전면 전환 금지" 원칙 적용.
- **Self-healing 회귀 루프** `[T1-F9]`: 7일 baseline Poisson + 트리아지 레이어(통계 플래그를 직접 promote에 연결하지 않음). Phase 1 Wilson 하한과 보완 관계. Phase 3+ backlog.
- **trajectory 압축·screening** `[T12-F8]`: trace 볼륨 대비 압축(role·tool·latency 핵심 필드만) 후 screener subagent. 정상 5% / 오류 100% 샘플링 명문화. PLAN_29 §8 협업.

---
*PLAN_11 eval & 승급 · 2026-06-14*
