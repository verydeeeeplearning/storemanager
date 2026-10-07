# PLAN_31 — LangChain 핸드북 인사이트의 Store OS 반영 분석

**Handbook → System Insight Register (교차분석 결과)**

| 항목 | 내용 |
|---|---|
| 문서 | PLAN_30 핸드북(109챕터)을 우리 시스템 설계(PLAN_01~29 + SPEC + `ports.py`)에 대조한 **인사이트 레지스터** |
| 상태 | **Proposed — analysis/insight register**. 적용 로그(§7.1): **Tier 0 계약 4종 `ports.py` 반영 완료(계약 테스트 GREEN)** · **Tier 1/2 권고를 전체 대상 문서(PLAN_01·02·03·04·05·05B·06·08·11·25·27·28·29 + SPEC·data-classification·TESTING) QG/Notes에 흡수 완료** · PLAN_00 레지스터 등록 완료 · PLAN_31 번호충돌 해결(learning-site → PLAN_32). 채택(accept)/ADR 승격은 팀 트리아지 후 |
| 작성일 | 2026-06-19 |
| 방법 | 교차분석 워크플로: sonnet 리더 4(현재 아키텍처 digest) + 테마 12(핸드북 패턴 distill × 시스템 대조) + finding별 **적대적 검증**(이미 반영된 false-gap 제거). 108 findings → **106 생존 / 2 false-gap 제거** |
| 권위 | 본 문서는 **advisory 분석**이다. 핸드북 `CH-xx`는 **패턴/아키텍처 증거(≠ normative API)**. 실제 계약 변경은 대상 PLAN(특히 PLAN_27/01/06/11/28/29)·`ports.py`·SPEC에 반영될 때 효력. 문서 충돌 시 [PLAN_00 §1.2 권위표](./PLAN_00_index.md)를 따른다 |

> ⚠️ ID 표기: 테마별 에이전트가 finding 번호를 각자 `Fx`로 매겨 테마 간 ID가 충돌한다(모든 테마에 `T1-F1`이 존재). 본문은 `[테마키] 제목`으로 인용하고, §6 부록 표에서 `theme_key + raw_id`로 유일하게 식별한다.

---

## 0. Executive Summary

### 0.1 집계

| 분류 | 수 |
|---|---|
| 총 finding | 108 (검증 후 **106 생존**, 2 false-gap 제거) |
| type | gap 49 · risk 24 · opportunity 14 · **confirmation 19** |
| severity (비-confirmation) | high 22 · medium 48 · low 17 |
| 가장 많이 지목된 대상 | **`ports.py` 62** · PLAN_27 54 · PLAN_06 46 · PLAN_01 45 · PLAN_11 27 · PLAN_28 22 |

### 0.2 핵심 통찰 3가지

**통찰 1 — 레버리지는 소수의 계약(`ports.py`)에 집중되어 있다.**
106개 중 62개가 `ports.py`를 건드린다. 그런데 그 대부분은 **4개의 작은 계약 수정**으로 수렴하며, 이 4개가 보안·런타임·observability·subagent **6개 테마를 동시에 닫는다**(아래 재발 빈도 참조). 즉, 광범위한 격차의 근원은 "설계 누락"이 아니라 "계약 타입을 코드로 내리지 않은 placeholder" 몇 개다.

| Hub 계약 이슈 | 재발 finding 수 | 성격 |
|---|---|---|
| `injection_policy: str` → typed Literal/StrEnum | **8** | 보안·메모리·skills·observability 횡단 |
| async carrier에 `PolicySnapshotRef` 부재(`SideEffectJob`·`ReviewJob`) | **7** | 버전 동결 재현 + 인젝션 후 policy bypass |
| `SubagentRuntimeManifest`/`BudgetLedger` 계약 부재 | **10** | subagent lifecycle 전반 |
| `ObservabilityEnvelope` materialize 완료, `policy_event_ref` residual | **9** | trace·eval·cost·규제 증거 바인딩 |
| `provider_allowlist`/egress 강제 메커니즘 | **8** | Trifecta ③ 반경 축소 |
| Wilson 파라미터 미정의 | **9** | 자율성 승급 게이밍 방어 |
| `ToolCallEnvelope.category`에 'notify' 누락 | **3** | 발송 step이 syscall boundary 밖으로 샘 |

**통찰 2 — 설계 방향은 베스트프랙티스와 강하게 정렬되어 있다(confirmation 19).**
단일 enforcement seam(`ToolPolicyGateway` + `ModelGatewayPort`), frozen `PolicySnapshot` 기반 deterministic replay, 결정적 근로기준법 룰엔진(= CH-51 "interpreter skill"), 4계층 trace + redaction default-on, `ApprovalGate` 기반 HITL, CAS `RunStateStore` durable 토대, 법제처→OKF 근거-전용 분리 — 모두 핸드북 패턴과 1:1로 맞다. **격차는 "방향"이 아니라 "계약을 코드로 내려 테스트로 강제"하는 실행 단계**에 있다.

**통찰 3 — 격차의 다수는 "구현 0% 미착수"의 자연 결과다.**
checkpointer.py·0003_durable.sql·eval 파이프라인 등은 "잘못 설계됨"이 아니라 "아직 안 만듦"이다. 따라서 본 레지스터의 사용법은 **새 작업 발명이 아니라, 각 항목을 대상 PLAN의 Quality Gate·RED 테스트로 편입해 착수 시점에 빠뜨리지 않게 하는 것**이다.

---

## 1. Tier 0 — 즉시 계약 수정 (`ports.py` + PLAN_27 Tasks) · 최고 레버리지 · 대부분 effort S

> 구현 착수(PLAN_01 Phase 4) **이전에**, `ports.py` PR 1~2건으로 닫을 수 있는 항목. 각 항목은 PLAN_27/28에서 이미 **요구**되었으나 코드 계약으로 내려오지 않았다 → 새 결정이 아니라 미이행 계약의 이행.

| # | 계약 수정 | 근거 finding | 근거 CH | 대상 | 핵심 액션 |
|---|---|---|---|---|---|
| **T0-1** | `OKFSearchResult.injection_policy`를 `str` → `Literal['allow','sanitize','quarantine','block']`(PLAN_28 §7 어휘) | [T2]·[T4]·[T5]·[T6]·[T7]·[T10] (8건) | CH-03/04/39/61 | `ports.py`, PLAN_01 Phase 7 QG, `test_runtime_contracts.py` | typed admission gate. `block` 시 `KnowledgeContext.prompt_allowed=False` 강제 경로를 `context_load`/`policy_gate` 노드에 명시. **여러 finding이 서로 다른 어휘(`allow_with_citation` 등)를 제안했으나 PLAN_28 §7 `allow/sanitize/quarantine/block`이 정본** |
| **T0-2** | `PolicySnapshotRef`(11필드) frozen dataclass 추가 + `SideEffectJob`·`ReviewJob`의 `policy_version: str`을 `policy_snapshot_ref`로 교체/보강 | [T1]·[T2]·[T3]·[T6] (7건) | CH-11/52/91 | `ports.py`, PLAN_27 Task 6, `test_async_identity_handoff.py` | async 경로의 버전 동결 재현 + **인젝션 성공 후 비동기 경로 policy bypass 차단**(보안). PLAN_27 §4.5가 이미 모든 async carrier에 필수로 규정 |
| **T0-3** | `ToolCallEnvelope.category` Literal에 `'notify'` 추가 | [T2]·[T5]·[T6] (3건) | CH-31 | `ports.py`, PLAN_27 Task 2, PLAN_01 Phase 5 GREEN | `NotifyPort.send()`가 `category='notify'`, `R2`(인앱)/`R3`(카카오)로 `ToolPolicyGateway.authorize()` 경유. PLAN_27 Task 2 테스트가 `notify_send`를 이미 대상으로 두는데 category에 없어 불일치 |
| **T0-4** ✅ | subagent lifecycle 계약 materialize: `SubagentRuntimeManifest`·`BudgetLedger`·`FailureEnvelope` (PLAN_27 §5 Task 7 canonical 필드) | [T3] (4건, F1/F4/F5/F6) | CH-17/18/19/29 | `ports.py`, PLAN_27 Task 7 | **착수 결과(06-19): 세 계약 모두 부재였고 canonical 필드로 신규 추가함**(워크플로 verifier의 "FailureEnvelope 이미 존재" 주장은 `RuntimeState` 오인 — §7.1 erratum). PLAN_31이 제안한 확장 필드(`description`/`output_schema_ref`/`execution_mode`/`retention_policy`)는 ports.py에 넣지 않고 PLAN_27 Task 7 'proposed extension'으로 기록(canonical 보존) |
| **T0-5** ↪ | DCM-003(직원 사진) `llm_allowed=deny`를 `ModelGatewayPort` fail-closed에 연결 | [T6] high | CH-44/46/52 | PLAN_27 Task 4, PLAN_06 Phase 2, `test_model_gateway_privacy.py` | **착수 결과: `ModelRequest`는 이미 `data_class`/`redaction_profile`/`trace_policy`를 분해 보유 → ports.py 신규 필드 불필요.** fail-closed enforcement는 미구현 gateway adapter 영역이므로 **doc-absorption으로 이동**(PLAN_27 Task 4 + PLAN_06 Phase 2 QG의 DCM-003/006/007 parametrize) |

**왜 Tier 0인가:** 위 5개는 (a) effort S, (b) 이미 상위 PLAN에서 요구된 계약, (c) **각각 다수 테마를 동시에 닫는** 항목이다. PLAN_01 Phase 4(커널 구현) 착수 전에 `ports.py`에서 정리하면 이후 모든 capability·테스트가 올바른 타입 위에서 출발한다.

---

## 2. Tier 1 — Phase 1 설계 보강 (클러스터별)

> 대상 PLAN의 Quality Gate / RED 테스트에 편입할 항목. "문서 한 줄 결정"으로 끝나는 것부터 effort M까지.

### 2.1 런타임 회복탄력성 — PLAN_01 Phase 4/6, PLAN_27 Task 1/3
- **[T1] 노드 단위 RetryPolicy/TimeoutPolicy** (med): `RuntimeControlKnobs.retry_policy: str="none"`를 구조화 dataclass로 승격. `retry_on` predicate는 transient(ConnectionError/5xx)만, 결정적 실패(ValueError/ToolDenied)는 제외 → **버그 은폐 방지**. (CH-09)
- **[T1] error_handler atomic 라우팅 노드** (med): 현재 graph 노드열(`ingress→…→finalize_projection`)에 실패 핸들러 노드/conditional edge 부재. `model_turn`/`tool_execute` 실패 → `TerminationReason` 기록 + outbox DLQ 경로를 graph 배선 수준에 명시. (CH-09)
- **[T1] SAGA 보상 트랜잭션** (med, L): PLAN_01 Phase 5가 이미 "compensation 없으면 R3/R4 거부"를 게이트로 두는데 **보상 경로 자체는 미설계**. `SideEffectJob.compensation_ref` + outbox worker 역순 enqueue(멱등 키 별도 발급). MON-02(외부 side-effect 0)는 제외. (CH-10)
- **[T1] idle_timeout 분리** (risk, med→low): `wall_clock_timeout_ms`가 hard cap으로 worst-case는 막으므로 severity는 낮음. 우선순위는 **PLAN_04 Phase 2 QG에 "Bizinfo/K-Startup fetch timeout 검증" 추가**. (CH-09)
- **[T11] Double-texting 정책** (gap, med): CAS만으로는 "실행 중 run에 새 입력" 시나리오 미해결. PLAN_27 §4.2 전이표에 `running + 신규입력 → enqueue`(기본), `waiting_approval + 신규입력 → reject` 행 추가 + `concurrent_input_policy` knob. (CH-13)
- **[T11] HITL approval timeout / worker slot 반납** (risk, high): `interrupt()`가 durable storage에 쓰고 **프로세스 슬롯을 실제 반납**하는지 검증 + `hitl_approval_timeout_ms` + sweeper 주체 명시. 사람이 3일 뒤 답해도 worker 고갈 없어야. (CH-13)
- **[T1] DeltaChannel**(opp, low): 장기 루프 체크포인트 O(N²) 완화. 단 LangGraph beta opt-in이며 "마이그레이션 불필요" 전제는 검증에서 제거됨 → Phase 4 QG에 "append-only 필드 체크포인트 크기 프로파일 측정" 항목만. (CH-12)

### 2.2 보안 하드닝 — PLAN_06 Phase 2/3, PLAN_02 Phase 1, PLAN_27
- **[T6] Lethal Trifecta 동시 성립** (risk, high): MON-03·EXE-01이 ①민감데이터+②저신뢰입력+③외부통신 3요소를 모두 가짐. capability별 Trifecta 표 + `provider_allowlist` 구체값(예: MON-03=`["bizinfo.go.kr","k-startup.or.kr"]`)을 PolicySnapshot seed로, 허용외 DENY 테스트. (CH-45/46)
- **[T6] Auth Proxy / credential-not-in-runtime** (gap, high): DCM-007 "credential refs, never raw secrets"는 있으나 계약 미하강. `ToolCallEnvelope`에 raw credential 유입 시 BaseDriver 거부 불변식 + `credential_ref` resolve 패턴. (CH-52)
- **[T6] egress allowlist 코드 강제** (risk, high): `provider_allowlist`는 계약에 있으나 driver HTTP 호출을 실제로 막는 메커니즘 미설계. `ToolPolicyGateway`가 allowlist 검사 → DENY → DriverError. "HTTP_PROXY 의존 금지, 정책 레이어 인코딩". (CH-45/52)
- **[T6] Sandbox 연결 패턴 결정** (gap, med): **"Store OS는 Pattern 2(Sandbox-as-Tool) 채택"을 한 문장 명문화**. DCM-007(credential 외부) + ToolPolicyGateway(tool call wrap) 구조가 이미 Pattern 2와 정합 → 새 결정이 아니라 implicit 선택의 문서화. (CH-48)
- **[T2] Monitor→Enforce 전환** (gap, med): seam이 처음부터 fail-closed면 개발 초기 false positive로 흐름이 깨짐. `gateway_shadow_mode` 플래그(테넌트·capability별)로 DENY를 audit-only로 수집 후 Enforce. (CH-91)

### 2.3 Eval 설계 정밀화 — PLAN_11 Phase 1/2, PLAN_06 Phase 4
- **[T8] capability suite vs regression suite 분리** (gap, high): `test/evals/capability/`(오를 언덕) ↔ `test/evals/regression/`(backslide 방지), 일관 통과 시 `promote_to_regression()`. `pytest -m regression`을 CI 머지 차단. (CH-62/63/66/73)
- **[T8] state-change 검증 축** (gap): "Done!"이 아니라 실제 아티팩트(DB row·캘린더·파일) 검증을 7번째 rubric 차원으로. 기존 capability 통합테스트의 state assertion을 eval에서 집계. (CH-62/64)
- **[T8] cheap-grader(CI) vs LLM-judge(preview/prod) 분리** (gap): MON-02 마진·PEO-01 제약은 code-based, EXE-01 Vision·MON-03 초안은 LLM-judge. `@pytest.mark.cheap_grader`/`@pytest.mark.llm_judge`. (CH-64/70/73)
- **[T8] per-capability rubric override** (risk): 단일 공통 6항목 대신 EXE-01=`vision_confidence`, PEO-01=`rule_constraint_satisfied`, MON-02는 groundedness 제거. `EvalRubricRegistry.rubric_overrides`. (CH-64/66)
- **[T8] judge calibration 골든셋 경로** (gap): capability 4×5=20 라벨 체크인 시작 → ~100으로 성장, `JudgeCalibrationReport.judge_disagreement_threshold` 정의. (CH-70/73)
- **[T12/T10] binary judge** (risk): 연속 점수는 alert/자동차단에 비실행적. task_success·tool_correctness·safety·citation은 PASS/FAIL로, 연속값은 예외만. (CH-107)
- **[T8/T10] Wilson 파라미터 코드 상수화** (9건 재발): `wilson_confidence_level=0.95`, `min_sample_size` 확정 + n_trials 다중 시행. 게이밍 방어. (CH-62/73)
- **[T8] EvalRubricRegistry ports.py 계약화** (risk, high): PLAN_28 정의를 PLAN_11 착수 시 `awaiting_impl` 스텁 6종으로 materialize(현 Phase 1 blocking 아님, 착수 gate). (CH-104)

### 2.4 Observability 바인딩 — PLAN_29 → `ports.py`, PLAN_06 Phase 2
- **[T7] `ObservabilityEnvelope`를 ports.py SSOT로** (resolved, high→closed): PLAN_29 §5 35-field envelope는 ports.py + exact-field sensor로 materialize 완료(2026-06-19). 잔여는 `policy_event_ref` proposed 필드와 운영 exporter/purge rollout. (CH-54)
- **[T7] redaction 캡처경계 단일 게이트** (gap, high): "store 이전 1회 강제, 이후 모든 소비자는 redacted만". `원본→redacted→store` 단방향 + annotation queue·eval dataset 2차 전파 차단 테스트. (CH-61)
- **[T7] Run·Trace·Thread ↔ eval granularity 매핑** (risk): `run=agent.step span`, `trace=agent.run span`, `thread=session_id` 한 문장 + 분리 테스트 케이스. (CH-56)
- **[T7] feedback 부착 루프(4출처)** (gap): `ToolDecision.DENY`·`ApprovalGate.reject`·guardrail block을 rule-feedback로 trace에 attach(모델 호출 없이 수집 가능 → eval sampling보다 먼저). (CH-57)
- **[T10] eval 점수의 trace_id 결박** (risk): 규제 증거를 위해 eval 저장 스키마에 `run_id`·`trace_id`·`policy_snapshot_hash` NOT NULL. (CH-92)

### 2.5 메모리·Context 명료화 — PLAN_01/27/28 (대부분 "문서 결정", 구현 부담 낮음)
- **[T4] COALA 3분류 매핑 확정** (gap, S): Procedural(매장별 운영 규칙: "월요일 발주 시간")=`StateRepository` 테넌트 설정 행, Semantic(법제·지원금)=`OKFPort`, Episodic(과거 실행 시퀀스)=**Phase 2 명시 연기**. 문서 수정만. (CH-35)
- **[T11] Checkpoint(단기) ↔ Cross-Run Store(장기) 분리** (gap): run-to-run 사장 선호·working context를 `CrossRunContextStore`(namespace `(tenant,capability,user)`)로 분리, OKF는 curated knowledge 전용. (CH-13)
- **[T4] VFS 압축 임계·needle eval 계약** (gap): tool 결과 offload(>~20k tok)·context >85% summarize cascade·원본 VFS 보존 + 회복가능성 assertion `test_compaction.py`. (CH-22)
- **[T3] context window/goal drift 관리** (risk): `compaction_redaction_profile` 허용값·발동 조건 명시 + summarization 후 goal drift needle 테스트. (CH-17)
- **[T2] wrap_model_call hook 레이어** (gap): retry/budget/fallback enforcement가 seam 밖에 흩어지지 않도록 ModelGateway 구현체가 `budget`·`policy.budget_caps`를 강제하는 QG 항목. (CH-03/04)

### 2.6 비용 가드레일 — PLAN_06 Phase 5, PLAN_27 Task 4
- **[T9] soft-cap tiered alerting** (gap): `TokenBudget`에 `warning_threshold_pct`(예 80) → soft cap 교차 시 `NotifyPort` 이벤트. hard-cap-only는 "밤사이 retry 루프 네자리 청구서" 방어 불가. (CH-81/75)
- **[T9] 비용 trace 귀속** (gap): `ModelResult.usage: dict[str,Any]`를 TypedDict(`input_tokens`·`output_tokens`·`model_name`·`latency_ms`·`estimated_cost_krw`)로 → run/tenant/feature/model 차원 집계. (CH-81)
- **[T9] task-type 라우팅 테이블** (risk): `provider_allowlist`만 있고 task→model 매핑 없으면 단일 provider 고착. purpose별 기본값(Vision=`('anthropic',)`, grant=`('anthropic','openai')`) + intersection 로직. (CH-74/78)
- **[T9] 거버넌스 이벤트의 trace 동거** (gap): BLOCK/REDACT 결정이 별도 대시보드가 아니라 같은 trace에. `ObservabilityEnvelope.policy_event_ref`. (CH-75)

### 2.7 인가·거버넌스 — PLAN_01 Phase 5, PLAN_08
- **[T10/T11] Agent 인가 유형 분리** (gap, 2건): `RuntimeIdentity.auth_type: Literal['on_behalf_of','platform_service_account']` + `caller_actor_id`. **Store OS 매핑: 카카오 알림톡=on-behalf-of(가게 채널 대리), 정부 API=fixed credential(공용 서비스 계정)**. fixed credential은 위험 액션 시 HITL 의무. (CH-87/88/91)
- **[T10] OKF 영구 쓰기 스키마 검증 게이트** (gap): `propose_patch` 검증 실패 시 **커밋하지 않고 에러를 LLM에 되던짐**(재시도 유도). `OKFValidationError`. (CH-39)
- **[T10] Cross-tenant 메모리 누수 방어** (gap, high): `OKFPort.search(scope)`에 "타 테넌트 검색 시 0건" 테스트를 명시 항목으로. (CH-87/39)
- **[T5] okf_commit_sha rollback runbook** (risk): `VERSION_UNAVAILABLE` 종료 시 known-good sha 복원 절차를 PLAN_01 §6 Rollback에. (CH-84)

### 2.8 Verification Loop / 실시간 grader — PLAN_03/04 (신규 아키텍처 인사이트)
- **[T2] Verification Loop(Loop 2) 구조** (gap, med): 배치 eval 통계와 **별개로**, 단일 run 내 `finalize_projection` 이전에 grader/rubric 노드 삽입. EXE-01=Vision confidence 미달 시 재투입(≤N) 또는 L3 에스컬레이션(코드 강제), MON-03=grant_draft 품질 rubric 미달 시 재투입/degraded. **이것이 "prompt로 품질 보장" 대신 "구조로 품질 보장"의 핵심**. (CH-02/23 RubricMiddleware)

---

## 3. Tier 2 — Phase 2 / Backlog 기회 (opportunity 중심)

| 항목 | finding | 요지 | 대상 |
|---|---|---|---|
| 비기술자 Self-Serve(Prompt-as-Spec) | [T12]·[T10] | 사장·동건이 capability 정책을 직접 편집 + Git-backed lint CI. Phase 1엔 **EXE-01 체크리스트·MON-03 매칭규칙을 하드코딩 대신 config로** 두어 진입점만 확보 | PLAN_03/04 §1, PLAN_07 |
| Evals-as-Code / GitOps | [T8] | judge를 저장소 내 구조화 객체로 → PR 리뷰·CI·reconciliation(zombie 삭제) | PLAN_11, PLAN_28 §2 |
| Open-weight 모델 right-sizing | [T9] (2건) | eval로 frontier vs open 비용·정확도 비교 후 `provider_allowlist` 승급. "eval 없이 open 전면 전환 금지" | PLAN_11 Phase 2/3 |
| Self-healing 회귀 루프 | [T1] | 7일 baseline Poisson + 트리아지 레이어(통계 플래그를 직접 promote에 쓰지 않음). 현 Wilson 하한과 **보완** | PLAN_11 Phase 3+ |
| VFS shared workpaper | [T3] | MON-03 소스별 subagent가 workpaper 기록 → orchestrator reduce에서 교차검증 | PLAN_04 |
| Router 패턴 검토 | [T3] | "오늘의 요약"류 multi-capability 동시 조회에 Supervisor 대비 Router 비교 | PLAN_07 |
| Background Consolidation | [T4] | 야간 trace 반추→일반화→compact. Phase 1은 manual-trigger만 | PLAN_11/06 Phase 4 |
| Prompt Caching breakpoint | [T4] | `ModelRequest.cache_profile` + 고정 prefix(system+tool registry) 분리 | PLAN_06 Phase 5 |
| mid-run 정정 주입 | [T2] | 실행 중 사장 정정 메시지를 `model.turn.before_checkpoint`에서 폴링 주입 | PLAN_27 Task 1 |
| trajectory 압축·screening | [T12] | trace 볼륨 대비 압축(role·tool·latency만) 후 screener subagent. 정상 5%/오류 100% 샘플링 명문화 | PLAN_11 Phase 1, PLAN_29 §8 |
| OKF 회고(debrief) 노드 | [T5] | run 완료 후 optional `knowledge_debrief` → `propose_patch`(propose-only) | PLAN_01 Phase 4 |
| Agent Kernel CI/CD | [T11] | `langgraph deploy`를 backend-tests.yml에 + `pytest -m readiness` zero-skip을 배포 트리거로(명령 인자는 공식 docs 캐싱 필요) | PLAN_25 W12 |

---

## 4. 잘하고 있는 것 (Confirmations 19) — 유지·강화

| 영역 | 정렬된 핸드북 패턴 | 우리 설계 |
|---|---|---|
| 단일 enforcement seam | CH-91 | `ToolPolicyGateway`(모든 R0~R4) + `ModelGatewayPort`(모든 LLM/Vision) |
| exactly-once side-effect | CH-09/10 | approve CAS + outbox insert 단일 트랜잭션, `UNIQUE(tenant,idempotency_key)` |
| deterministic replay | CH-81 | frozen `PolicySnapshot` + `*_policy_version` 전 필드 |
| model neutrality | CH-74/81 | use case에 model_id 하드코딩 없음, `purpose`/`provider_allowlist`로 라우팅 |
| interpreter skill(결정론) | CH-51 | 근로기준법 제약=결정적 코드(LLM 아님), 요율 테이블 `effective_from` |
| 4계층 trace | CH-55 | telemetry/redacted/debug/eval + redaction default-on + per-tenant opt-out |
| 메모리 거버넌스 HITL | CH-39 | `ApprovalGate` stage→approve, propose=staging only (2026-10-07 PLAN_70: `ApprovalGate` 포트 삭제) |
| durable 토대 | CH-13 | CAS `RunStateStore` + `Checkpointer` + Postgres day-1 |
| 법제처→OKF 분리 | CH-38 | `source_type='law_ref'`는 근거 전용, 계산 경로 미사용 |
| PIPA 대응 | CH-92 | DCM 8행(legal_basis·consent·retention·purpose) = EU AI Act 4-layer 틀로 커버 |
| Wilson 승급 | CH-05/58 | L1→L2 Wilson 하한≥0.9 n≥50, propose→approve |

> 강화 포인트: 정렬된 항목도 **"코드/테스트로 강제"** 단계가 남았다(예: seam 우회 경로 없음을 composition root + import graph 정적검증으로, law_ref는 `max_action_risk_tier≤R1`을 계약 레벨로).

---

## 5. 적용 가이드 · 추적성

### 5.1 대상 문서별 finding 빈도 (생존 106 기준)
`ports.py` **62** · PLAN_27 54 · PLAN_06 46 · PLAN_01 45 · PLAN_11 27 · PLAN_28 22 · PLAN_03 17 · PLAN_29 16 · PLAN_04 14 · PLAN_25 9 · data-classification 8 · PLAN_26 7 · PLAN_02 7 · SPEC 6 · PLAN_05 5 · TESTING 3 · 기타(05B/08/16/07/24/30) 각 1~2.

### 5.2 권장 흡수 경로
1. **Tier 0** → `ports.py` 계약 PR 1~2건 (PLAN_27 Task 0/2/4/6/7 체크박스 이행) — PLAN_01 Phase 4 착수 **전**.
2. **Tier 1** → 각 항목을 대상 PLAN의 **Quality Gate / RED 테스트**에 한 줄씩 편입(신규 작업 아님, 게이트 항목).
3. **Tier 2** → PLAN_07(Phase 2) 또는 backlog 등록. self-serve·evals-as-code는 Phase 1에 **진입점만**(config화) 확보.
4. 본 레지스터의 채택 결정은 PLAN_24식 changelog 또는 `docs/adr/`로 승격(C1~C6, D1~D9와 함께).

### 5.3 검증에서 제거된 false-gap 2건 (투명 고지)
- **[T7] trace per-claim grounding** → `already_covered`: `OKFSearchResult`가 이미 `citation_ref`·`source_url`·`trust_level`을 갖고, PLAN_04 §0.2가 "공고 source_url·공고ID·추출일·confidence 저장"을 이미 의무화. 추가 작업 불필요.
- **[T11] 배포 preflight 게이트** → `misread`: PLAN_25 W12 체크박스 + P0 Gate Ledger가 이미 `pytest -m readiness` zero-skip을 배포 게이트로 추적. (단 "인프라 레벨 preflight(DB 연결성·마이그레이션 적용)"의 일부 뉘앙스는 PLAN_28 readiness manifest 확장 시 함께 보면 좋음 — 강제 항목 아님.)

---

## 6. Appendix — 전체 106 finding 추적표

> `theme_key` + `raw_id`로 유일 식별. severity/effort/phase는 검증 후 조정값.

| id | theme | type | sev | eff | phase | title |
|---|---|---|---|---|---|---|
| T1-F3 | T1-durable-runtime | risk | high | M | PLAN_01 Phase 4 | Checkpoint 경계는 충분하나 checkpointer.py·DDL 전무 실행 리스크 |
| T1-F5 | T1-durable-runtime | gap | high | S | 즉시(ports.py) | PolicySnapshotRef가 SideEffectJob·ReviewJob에 미포함 |
| T1-F1 | T1-durable-runtime | gap | medium | M | PLAN_01 Phase 4 | 노드 단위 RetryPolicy·TimeoutPolicy 미설계(retry_policy=str) |
| T1-F2 | T1-durable-runtime | gap | medium | L | PLAN_01 Phase 6 | SAGA 보상 트랜잭션 미설계(역순 보상 경로 없음) |
| T1-F7 | T1-durable-runtime | gap | medium | M | PLAN_01 Phase 4 | error_handler atomic 전이/보상 라우팅 노드 부재 |
| T1-F8 | T1-durable-runtime | risk | medium | S | PLAN_01 P4/PLAN_04 P1 | idle_timeout 미설계(장시간 스트리밍 hang 위험) |
| T1-F4 | T1-durable-runtime | opportunity | low | S | PLAN_01 Phase 4 | DeltaChannel 미적용(체크포인트 O(N²)) |
| T1-F9 | T1-durable-runtime | opportunity | low | L | PLAN_11 Phase 3+ | Self-healing Poisson 게이트·트리아지 미설계 |
| T1-F6 | T1-durable-runtime | confirmation | low | S | PLAN_01 Phase 6 | Approval→Outbox exactly-once 정렬 확인 ✅ |
| T2-F5 | T2-harness-middleware | risk | high | S | 즉시(ports.py) | injection_policy str → 결정론적 차단 불가 |
| T2-F6 | T2-harness-middleware | risk | high | S | 즉시(ports.py) | ToolCallEnvelope.category에 notify 누락 |
| T2-F8 | T2-harness-middleware | gap | high | S | PLAN_01 Phase 6 | PolicySnapshotRef async carrier 부재(version freeze) |
| T2-F2 | T2-harness-middleware | gap | medium | M | PLAN_01 Phase 5 | wrap_model_call hook 레이어 부재 |
| T2-F3 | T2-harness-middleware | gap | medium | M | PLAN_03·04 | Verification Loop(Loop 2) 구조 부재 |
| T2-F4 | T2-harness-middleware | gap | medium | S | PLAN_06 Phase 3 | Monitor→Enforce 전환 전략 부재 |
| T2-F7 | T2-harness-middleware | opportunity | low | L | Phase 2 | Learn Loop trace→harness patch 자동화 부재 |
| T2-F9 | T2-harness-middleware | opportunity | low | M | Phase 2 | mid-run 정정 주입 패턴 미설계 |
| T2-F1 | T2-harness-middleware | confirmation | low | S | 착수 시 | ToolPolicyGateway·ModelGatewayPort 단일 seam 정렬 ✅ |
| T3-F1 | T3-subagents-multiagent | gap | high | M | W5 P0 Gate | SubagentRuntimeManifest·BudgetLedger ports.py 부재 |
| T3-F2 | T3-subagents-multiagent | gap | high | S | W5 P0 Gate | PolicySnapshotRef async carrier 부재 |
| T3-F3 | T3-subagents-multiagent | risk | medium | M | W5 Task 7 | inline 전용 — async(fire-and-steer) 경로 부재 |
| T3-F4 | T3-subagents-multiagent | gap | medium | S | PLAN_27 Task 7 | subagent description 라우팅 계약 부재 |
| T3-F5 | T3-subagents-multiagent | gap | medium | M | PLAN_01 Phase 1 | subagent 구조화 출력 계약 부재 |
| T3-F9 | T3-subagents-multiagent | risk | medium | S | PLAN_01 Phase 4 | context window/goal drift 관리 미정의 |
| T3-F6 | T3-subagents-multiagent | opportunity | low | L | PLAN_07 | Router 패턴 적용 미검토 |
| T3-F7 | T3-subagents-multiagent | opportunity | low | M | PLAN_01 Phase 4 | VFS shared workpaper 미활용 |
| T3-F8 | T3-subagents-multiagent | confirmation | low | S | PLAN_27 Task 7 | subagent 최소 tool set(syscall boundary) 정렬 ✅ |
| T4-F5 | T4-memory-context | risk | high | S | 즉시(ports.py) | injection_policy str placeholder |
| T4-F1 | T4-memory-context | gap | medium | M | PLAN_01 Phase 4 | VFS 압축 임계·회복가능성 eval 부재 |
| T4-F2 | T4-memory-context | gap | medium | M | PLAN_06 Phase 2·4 | Trace-as-Fuel 연결 미완(학습 3계층) |
| T4-F3 | T4-memory-context | gap | medium | S | 문서 결정 | COALA 3분류 매핑 미확정 |
| T4-F6 | T4-memory-context | gap | medium | S | PLAN_27 Task 7 | short/long-term 메모리 경계 미분리 |
| T4-F4 | T4-memory-context | gap | low | M | backlog | Background Consolidation 미설계 |
| T4-F8 | T4-memory-context | opportunity | low | S | backlog | Prompt Caching breakpoint 미정의 |
| T4-F7 | T4-memory-context | confirmation | low | S | PLAN_01 Phase 5·7 | 메모리 거버넌스 HITL=ApprovalGate 정렬 ✅ |
| T4-F9 | T4-memory-context | confirmation | low | S | 즉시 | Context 계층 학습 propose→approve 정렬 ✅ |
| T5-F1 | T5-skills | risk | high | S | 즉시(ports.py) | OKF injection_policy str — 스키마 게이트 부재 |
| T5-F4 | T5-skills | gap | medium | S | PLAN_04 Phase 2-3 | MON-03 크롤 소스 신뢰도 게이트 연결 미명세 |
| T5-F5 | T5-skills | gap | medium | S | PLAN_01 Phase 7 | OKF propose_patch 스키마 검증 게이트 부재 |
| T5-F7 | T5-skills | risk | medium | S | PLAN_27 Task 6 | okf_commit_sha rollback 경로 미명세 |
| T5-F8 | T5-skills | gap | medium | S | PLAN_01 Phase 1 | ToolCallEnvelope category notify 누락(headless) |
| T5-F6 | T5-skills | gap | low | M | PLAN_01 Phase 7+ | OKF/VFS 지식 압축 정책 미결정 |
| T5-F9 | T5-skills | opportunity | low | M | Phase 2 | OKF Learn 회고(debrief) 단계 미계획 |
| T5-F2 | T5-skills | confirmation | low | S | PLAN_05 Phase 1 | 근로기준법 룰엔진=interpreter skill 정렬 ✅ |
| T5-F3 | T5-skills | confirmation | low | S | PLAN_01 Phase 7 | 법제처→OKF RuleReference 정렬 ✅ |
| T6-F1 | T6-security-isolation | risk | high | M | PLAN_27 Task 2 | Lethal Trifecta 동시성립 — sandbox 전략 부재 |
| T6-F2 | T6-security-isolation | gap | high | M | PLAN_02 Phase 1 | Auth Proxy 부재 — credential 런타임 노출 |
| T6-F5 | T6-security-isolation | risk | high | S | PLAN_02 Phase 1 | egress allowlist 코드 강제 메커니즘 부재 |
| T6-F7 | T6-security-isolation | risk | high | S | 즉시(ports.py) | PolicySnapshotRef 부재 — 비동기 policy bypass |
| T6-F9 | T6-security-isolation | gap | high | S | 즉시 | DCM-003 deny가 ModelGateway fail-closed 미연결 |
| T6-F3 | T6-security-isolation | gap | medium | S | PLAN_27 Task 7 | Sandbox 연결 패턴(Pattern 2) 미결정 |
| T6-F8 | T6-security-isolation | opportunity | low | S | backlog | 실행 표면 매핑 미완 |
| T6-F6 | T6-security-isolation | confirmation | medium | S | PLAN_06 Phase 2 | injection 방어=구조적 세션 바인딩 정렬 ✅ |
| T6-F4 | T6-security-isolation | confirmation | low | S | PLAN_27 Task 2 | ToolPolicyGateway syscall boundary 정렬 ✅ |
| T7-F1 | T7-observability-traces | resolved | high | M | PLAN_29 §5/§11 | ObservabilityEnvelope ports.py materialized; policy_event_ref/exporter rollout residual |
| T7-F3 | T7-observability-traces | gap | high | M | PLAN_06 Phase 2 | redaction 캡처경계 배치 순서 확정 필요 |
| T7-F4 | T7-observability-traces | gap | medium | M | PLAN_11 Phase 1 | feedback 부착 루프(4출처) 누락 |
| T7-F5 | T7-observability-traces | risk | medium | S | PLAN_06 Phase 2 | Run·Trace·Thread ↔ eval granularity 미매핑 |
| T7-F6 | T7-observability-traces | gap | medium | M | PLAN_11 Phase 1 | production trace→offline eval 환류 미설계 |
| T7-F7 | T7-observability-traces | risk | medium | S | 즉시 | OKF injection_policy str(저신뢰 격리 불가) |
| T7-F9 | T7-observability-traces | gap | medium | S | PLAN_11 Phase 1 | online vs offline eval 역할 분리 미명시 |
| T7-F2 | T7-observability-traces | confirmation | low | S | 확정 | 4계층 trace 설계 정렬 ✅ |
| T8-F1 | T8-evals-promotion | gap | high | M | W5말 gate | capability vs regression eval 분리 미명시 |
| T8-F8 | T8-evals-promotion | risk | high | M | PLAN_11 Phase 1 | EvalRubricRegistry ports.py 계약 부재 |
| T8-F2 | T8-evals-promotion | gap | medium | S | PLAN_11 Phase 1 | state-change 검증 축 누락 |
| T8-F3 | T8-evals-promotion | gap | medium | M | PLAN_11 Phase 1-2 | judge calibration 골든셋 경로 미정의 |
| T8-F6 | T8-evals-promotion | gap | medium | S | PLAN_11 Phase 1 | cheap-grader(CI) vs LLM-judge 분리 미비 |
| T8-F7 | T8-evals-promotion | risk | medium | M | PLAN_11 Phase 1 | rubric capability별 미분화(단일 6항목) |
| T8-F9 | T8-evals-promotion | gap | medium | M | PLAN_11 Phase 1-2 | production trace→eval dataset 환류 부재 |
| T8-F4 | T8-evals-promotion | opportunity | low | M | Phase 2 | Evals-as-Code/GitOps 미채택 |
| T8-F5 | T8-evals-promotion | confirmation | low | S | PLAN_11 Phase 2 | Wilson 하한 보수화 정렬(파라미터 미정) ✅ |
| T9-F2 | T9-model-cost | gap | medium | M | PLAN_06 Phase 5 | tiered alerting 전 hard-cap-only |
| T9-F3 | T9-model-cost | risk | medium | M | PLAN_27 Task 4 | task-type 라우팅 테이블 부재 |
| T9-F5 | T9-model-cost | gap | medium | S | PLAN_06 Phase 5 | 비용 trace 귀속 계약 부재(usage=Any) |
| T9-F7 | T9-model-cost | gap | medium | S | PLAN_06 Phase 2 | 거버넌스 이벤트 trace 미동거 |
| T9-F9 | T9-model-cost | gap | medium | M | Phase 2 | 모델 선택 right-sizing eval 부재 |
| T9-F4 | T9-model-cost | opportunity | low | M | Phase 2 | open-weight 비용절감 미고려 |
| T9-F1 | T9-model-cost | confirmation | low | S | 확인 | ModelGatewayPort 강제 경계 정렬 ✅ |
| T9-F6 | T9-model-cost | confirmation | low | S | 확인 | PolicySnapshot frozen replay 정렬 ✅ |
| T9-F8 | T9-model-cost | confirmation | low | S | ADR 권장 | model_id 비하드코딩(lock-in 회피) ✅ |
| T10-F4 | T10-governance-compliance | risk | high | M | PLAN_01 Phase 4·6 | HITL durable 보장이 계획에만 머묾 |
| T10-F9 | T10-governance-compliance | gap | high | S | PLAN_01 Phase 7 | cross-tenant 메모리 누수 방어 미완 |
| T10-F2 | T10-governance-compliance | gap | medium | S | PLAN_01 Phase 7 | OKF 영구 쓰기 스키마 검증 게이트 부재 |
| T10-F3 | T10-governance-compliance | gap | medium | M | PLAN_01 Phase 5 | agent 인가 유형(on-behalf-of vs 고정) 미구분 |
| T10-F5 | T10-governance-compliance | risk | medium | S | PLAN_06 Phase 4 | eval 점수 trace_id 미결박(규제 증거) |
| T10-F8 | T10-governance-compliance | risk | medium | S | PLAN_06 Phase 4 | autonomy 승급 Wilson 파라미터 미정(게이밍) |
| T10-F6 | T10-governance-compliance | opportunity | low | M | Phase 2 | Prompt-as-Spec lint CI 부재 |
| T10-F1 | T10-governance-compliance | confirmation | low | S | 확인 | 단일 enforcement seam 정렬 ✅ |
| T10-F7 | T10-governance-compliance | confirmation | low | S | 배포 단계 | PIPA=EU AI Act 4-layer 커버 ✅ |
| T11-F2 | T11-deploy-controlplane | risk | high | S | W5 Task 1 | HITL interrupt worker 자원 점유(타임아웃 미완) |
| T11-F3 | T11-deploy-controlplane | gap | medium | M | W7 OKF adapter | Checkpoint↔Cross-Run Store 이원성 미분리 |
| T11-F4 | T11-deploy-controlplane | gap | medium | S | W5 Task 0 | Agent Authorization 유형 미분리(Assistant/Claw) |
| T11-F6 | T11-deploy-controlplane | gap | medium | M | W12 | Agent Kernel CI/CD 파이프라인 미정의 |
| T11-F7 | T11-deploy-controlplane | gap | medium | S | W5 Task 1 | Double-texting 정책 미결정 |
| T11-F5 | T11-deploy-controlplane | opportunity | low | S | W8 | MON-03 Stateful Cron 패턴 미적용 |
| T11-F1 | T11-deploy-controlplane | confirmation | low | M | W5 | Durable Execution 토대 정렬 ✅ |
| T11-F9 | T11-deploy-controlplane | confirmation | low | S | W5 Task 2 | ToolPolicyGateway Middleware-as-Code 정렬 ✅ |
| T12-F9 | T12-learning-ux | risk | high | M | W6-W9 capability | Learn 루프 telemetry 이벤트 스키마 부재 |
| T12-F1 | T12-learning-ux | gap | medium | S | W7.4 | 간접 피드백(Indirect Feedback) 수집 계약 부재 |
| T12-F2 | T12-learning-ux | gap | medium | M | W7.4 | online drift 탐지 계약 부재 |
| T12-F3 | T12-learning-ux | gap | medium | M | W11 | assertion-based promotion 계약 부재 |
| T12-F5 | T12-learning-ux | gap | medium | M | W8A | 렌더 결과→agent 공유 상태 설계 부재 |
| T12-F8 | T12-learning-ux | risk | medium | S | W7.4-7.5 | trajectory 압축·screening 미계획(비용 병목) |
| T12-F4 | T12-learning-ux | risk | low | S | W7.4 | eval rubric 연속값 — binary 권장 |
| T12-F7 | T12-learning-ux | opportunity | low | L | Phase 2 | 비기술자 Self-Serve 경로 없음 |
| T12-F6 | T12-learning-ux | confirmation | low | S | 확인 | Wilson 기반 자율성 승급 정렬 ✅ |

---

## 7. Notes & Method

- 분석은 PLAN_30 핸드북을 패턴 소스로, 시스템 27개 PLAN + SPEC + `ports.py`를 평가 대상으로 한 워크플로(sonnet 리더 4 + 테마 12 + finding별 적대적 검증)로 수행. 105 subagent, ~5.9M subagent token.
- **honesty**: 핸드북 `CH-xx`는 패턴 증거이며 normative API가 아니다. 일부 권고는 공식 LangChain docs 캐싱(discovery-only)이 필요한 API 표면(`langgraph deploy` 인자, DeltaChannel 기본값 등)을 가리키며, 본문에 그 사실을 표기했다.
- **적대적 검증의 가치**: 2건의 false-gap(이미 반영/오독)이 제거되었고, 여러 finding의 severity·범위가 검증에서 하향·정밀화되었다(예: idle_timeout severity 하향).
- 후속: 채택(accept)/ADR 승격은 팀(태환=AI 설계) 트리아지 결정. 채택분은 PLAN_24식 changelog/ADR로 승격.

---

## 7.1 적용 로그 (2026-06-19, /ralph 실행)

PLAN_31을 작성한 직후 같은 날 실행으로 Tier 0 계약 + Tier 1/2 문서 흡수 + 레지스터 등록을 적용했다.

**Tier 0 — `ports.py` 계약 4종 반영(계약 테스트 GREEN, ruff/mypy clean):**
- `OKFSearchResult.injection_policy`: `str` → `InjectionPolicy = Literal['allow','sanitize','quarantine','block']` (PLAN_28 §7).
- `PolicySnapshotRef`(11필드, PLAN_27 §4.5) 신규 + `SideEffectJob`·`ReviewJob`에 `policy_snapshot_ref` 추가(`policy_version`은 denormalized index로 유지).
- `ToolCallEnvelope.category`에 `'notify'` 추가.
- `SubagentRuntimeManifest`·`BudgetLedger`·`FailureEnvelope` 신규(PLAN_27 §5 Task 7 canonical 필드).
- `test/unit/domain/test_runtime_contracts.py`에 exact-field + Literal-value 검증 추가 → `pytest -m "not awaiting_impl"` 전체 GREEN.

**Tier 1/2 — 문서 흡수(surgical, finding-ID 역참조, 전 대상 문서):**
- *1차 배치:* PLAN_01(Phase 4/5/6/7 QG + COALA), PLAN_02(egress allowlist·Auth Proxy·Sandbox Pattern 2), PLAN_04(소스→OKF 매핑·fetch timeout·stateful cron), PLAN_06(Phase 2/4/5), PLAN_11(capability/regression suite·online-offline·judge calibration·flywheel·telemetry schema), PLAN_27(notify category·subagent proposed extension·double-texting·HITL timeout·routing·DCM parametrize).
- *2차 배치(완전 커버리지):* PLAN_03(Verification Loop·구조화출력 `ManualCheckEvalResult`·VFS workpaper·렌더결과 공유상태·telemetry), PLAN_05(rule_constraint rubric·interpreter-skill 정적검증), PLAN_05B(pure tool loop 실행표면·SAGA 비대상·rubric 조정), PLAN_08(agent auth_type Assistant/Claw·cross-tenant anonymization), PLAN_25(Agent Kernel CI/CD·실행표면 매핑표), PLAN_28(EvalRubricRegistry materialize·injection_policy/PolicySnapshotRef ✅적용 note), PLAN_29(policy_event_ref·eval trace 결박·redaction 순서·Envelope→ports handoff), **SPEC**(§4 notify·§5 auth_type·§6 injection_policy typed note — 기존 계약 문장 보존, 추가-only), **data-classification**(DCM-003/006/007 fail-closed), **TESTING.md**(신규 계약 테스트 GREEN 기록·eval 마커/suite 경로).
- PLAN_00 레지스터 등록(§1.1·§1.2·§4·§8). PLAN_31 번호충돌은 별도 learning-site 문서를 `PLAN_32_handbook_learning_site.md`로 개명하여 해소했으나, 그 결과 PLAN_32(OKF Knowledge Plane)와 번호가 다시 충돌했다. 해당 learning-site 문서는 산출물(MkDocs 사이트) 완료 후 2026-08-07 레포 정리에서 삭제됐다(git 히스토리에서 복구 가능). **PLAN_32 번호의 정본은 `PLAN_32_okf_knowledge_plane_raganything.md` 하나다.**

**⚠️ Erratum — 워크플로 적대적 검증의 오판 1건:** 교차분석 워크플로의 verifier가 "`FailureEnvelope`는 ports.py에 이미 존재(L286-295)"라고 판정했으나(그래서 T3 일부 finding을 misread/partial로 하향), **실제 ports.py에는 `FailureEnvelope`가 없었다**(해당 라인은 `RuntimeState`). /ralph의 fresh-grep 재검증으로 발견하여 3개 subagent 계약(`SubagentRuntimeManifest`·`BudgetLedger`·`FailureEnvelope`)을 모두 신규 추가했다. 교훈: LLM verifier의 "이미 존재" 판정도 grep로 재확인할 것.

---

## 8. Tier 0.5 — 잔여 계약 보강 (M1 선결, Sprint 0)

> Tier 0(4종)는 `ports.py`에 반영 완료. 그러나 PLAN_31 권고 중 **계약 표면에 아직 안 내려간 ~18종**이 남아 있다(2026-06-19 grep 확인). 이것들은 **M1(포트 계약 동결) 전에** `ports.py` + 계약테스트로 반영해야 W1.4 Kernel이 완전한 계약 위에 올라간다. 두 묶음으로 나눈다.

### 8.1 Canonical — 즉시 materialize (정의가 이미 타 PLAN에 확정됨)
| 계약 | canonical 출처 | finding | 상태 |
|---|---|---|---|
| `ObservabilityEnvelope` (35필드) | PLAN_29 §5 | T7-F1 | ✅ **materialize 완료(2026-06-19)** — ports.py + `test_observability_envelope_matches_plan_29_section_5`(35 exact-field, proposed `policy_event_ref` 제외) green |
| Eval 계약 6종: `EvalRubricRegistry`·`EvalBacktestRun`·`EvaluatorVersion`·`HoldoutDatasetRef`·`JudgeCalibrationReport`·`PromotionProposal` | PLAN_28 §2·§6, **필드 SSOT PLAN_11 §8 [T8-F8]** | T8-F8 | ✅ **materialize 완료(2026-06-19)** — PLAN_11 §132-136 필드 분해를 SSOT로 frozen dataclass 6종 + `test_eval_contracts_match_plan_11_section_8`(exact-field) green. `RollbackTarget`은 제외(PLAN_27 Task 6~7 관리). 동작(threshold·승급) 테스트는 PLAN_11까지 awaiting_impl 유지 |
| `SubagentRuntimeManifest` 확장: `description`·`input_schema_ref`·`output_schema_ref`·`execution_mode`·`retention_policy` | PLAN_27 Task 7 'proposed extension' | T0-4·T3-F3·F4·F5·T4-F6 | ✅ **채택·materialize 완료(2026-06-19)** — ports.py(5필드, execution_mode/retention_policy Literal) + 계약테스트 15필드 green |

### 8.2 Needs design decision — 어휘/필드 확정 후 materialize
| 계약 | 결정 필요 사항 | 반영 PLAN | finding |
|---|---|---|---|
| ✅ `RuntimeIdentity.auth_type: Literal['on_behalf_of','platform_service_account']` + `caller_actor_id` **(materialize 완료 2026-06-19, 사용자 승인 — defaulted on_behalf_of/None, SPEC §3.0.1·PLAN_27 §4.1 동기화. 구현 상세는 PLAN_08)** | 인가 유형 필드 확정 | PLAN_08·PLAN_01 P3 | T10-F3·T11-F4 |
| ✅ `SideEffectJob.compensation_ref: str \| None` + 역순 보상 경로 **(materialize 완료 2026-06-19)** | 보상 계약 | PLAN_01 P6 | T1-F2 |
| ✅ `RuntimeControlKnobs`: 구조화 `RetryPolicy`/`TimeoutPolicy`, `idle_timeout_ms`, `hitl_approval_timeout_ms`, `concurrent_input_policy` **(materialize 완료 2026-06-19)** — `RetryPolicy`(retry_on=transient `failure_class`만, 기본 `("provider_error","timeout")`)·`TimeoutPolicy`(wall_clock/per_tool/idle/hitl_approval)·`concurrent_input_policy: Literal['enqueue','reject','interrupt']=enqueue`. timeout 2종은 flat에서 TimeoutPolicy로 이동. | retry_on predicate·timeout 분리·double-texting 기본값 | PLAN_01 P4·PLAN_27 Task 1 | T1-F1·F8·T11-F2·F7 |
| ✅ `ModelResult.usage` → TypedDict(input_tokens·output_tokens·model_name·latency_ms·estimated_cost_krw) **(materialize 완료 2026-06-19 — `ModelUsage` TypedDict)** | ~~현재 `dict[str,Any]` placeholder~~ 해소 | PLAN_27 Task 4 | T9-F5 |
| ✅ `TokenBudget.warning_threshold_pct` (soft-cap alerting) **(materialize 완료 2026-06-19, `int \| None=None`)** | soft/hard cap 분리 | PLAN_06 P5 | T9-F2 |
| ✅ `ModelRequest.cache_profile: Literal['full','prefix_only','none']` **(materialize 완료 2026-06-19, 기본 none)** | prefix 분리 기준 | PLAN_06 P5(Phase 2 placeholder) | T4-F8 |
| ⏸️ `CrossRunContextStore` Protocol (namespace `(tenant,capability,user)`) **(보류 — PLAN_01 §1.1 COALA에서 Episodic = Phase 2 명시 연기. Phase 2에서 materialize)** | 단기/장기 메모리 경계 | PLAN_01 P7·PLAN_08 | T11-F3 |
| ⏸️ `ObservabilityEnvelope.policy_event_ref` (BLOCK/REDACT) **(보류 — proposed. PLAN_29 §5: 팀 트리아지 전 envelope 필드 미포함, `guardrail.block` span 이벤트로만 기록)** | proposed | PLAN_29 §5 | T9-F7 |

### 8.3 적용 규칙
- **8.1**은 M1 전에 `ports.py`에 추가 + `test/unit/domain/test_runtime_contracts.py`에 exact-field/Literal 검증(Tier 0와 동일 방식). domain 순수성(stdlib only) 유지.
- **8.2**는 해당 PLAN에서 어휘/필드를 확정한 뒤 같은 방식으로 materialize. 확정 전까지는 PLAN의 'proposed'로 둔다.
- 모든 추가는 finding-ID 역참조. SPEC 계약 코드블록(injection_policy·auth_type·notify category 포함)은 ports.py와 동기화 완료(2026-06-25). 이후 포트 변경은 동일 PR에서 SPEC 코드블록까지 함께 갱신한다.

---

*내 가게 매니저 · PLAN_31 핸드북 인사이트 반영 분석 · 팀 내부 전용 · 2026-06-19*
