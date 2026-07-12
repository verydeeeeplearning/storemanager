# TESTING.md — 백엔드 Agent Kernel 테스트 하네스 (단일 출처)

> LangGraph active runtime 커널의 테스트 운영 규칙 단일 출처. deepagents는 planned/contract-only 하니스로, 실제 lifecycle wiring 전까지 active runtime으로 보지 않는다. 웹 UI E2E는 `e2e/SSOT.md`.
> 이 하네스는 **PLAN_01·PLAN_06 + 각 capability(PLAN_03/04/05/05B) Phase 5**의 RED 단계를 정확한 경로로 미리 깐 것이다.

Phase 2(PLAN_08~23)는 2026-07-13에 로컬 수직 슬라이스까지 구현됐다. `test/unit/phase2/`는 순수 domain/use-case 규칙, `test/integration/test_phase2_platform_schema.py`는 로컬 schema/JWT/RLS, FastAPI composition root는 runtime approval CAS→approval-linked outbox→run resume, control/quota, signed POS webhook, eval/promotion/canary, growth/internal-operation, dashboard, automation registry를 연결한다. `e2e/tests/`와 web/mobile typecheck는 runtime approval·대시보드 inspector·직원 출퇴근/업무/동의 표면을 센싱한다. 이 GREEN은 **로컬 DB/API 경계**의 증거일 뿐, hosted 배포나 외부 공급자 실행의 완료를 뜻하지 않는다. PLAN_21은 PLAN_35/36으로 superseded 상태를 유지하며 활성 `awaiting_impl` RED는 0개다.

## 0. 현재 상태
- Phase 2에는 로컬 Postgres migration(0014~0024), FastAPI router/composition, store/tenant RBAC, runtime approval의 immutable envelope·CAS·단일 linked outbox·durable resume 경계가 있다. 승인 API는 효과를 직접 실행하지 않고 재개만 인가한다. control-plane 정책/동의/일일 quota ledger, POS HMAC webhook, eval dataset·promotion·canary, 성장 초안/캠페인 preview, 내부 운영 read model/추천, dashboard inspector, 직원앱 출퇴근·업무완료·동의, automation registry의 event→review inbox가 모두 로컬 API로 검증된다.
- 로컬 bootstrap도 migration runner·Compose one-shot migration service·E2E CI mock-production guard까지 배선됐다. 다만 웹 E2E의 mock은 실제 Supabase/공급자 계정을 대체하지 않는다.
- 아직 사람/외부 게이트인 것은 vendor OAuth 및 실제 publish/send, 카카오 채널·템플릿 심사와 credential, POS 파트너/가맹점 live credential, 세무·법률 sign-off, hosted/native/cloud rollout, 실제 platform identity·tenant 설정이다. 이 항목은 로컬 API가 존재해도 자동으로 열린 것으로 취급하지 않는다.
- 지금 green인 것: harness self-check, domain/runtime contracts, PLAN_01·02 기반 seam, MVP capability seam, PLAN_06/27/28/29 security/readiness/observability 대표 센서.
- Readiness current-state note: 2026-06-25 기준 `pytest -m readiness`는 28개 readiness 테스트를 수집해 GREEN이다. PLAN_06 online eval automation/triage/unattended guardrail과 PLAN_34 deployment-readiness entries도 로컬 계약 테스트로 materialize되어 manifest에서 collected/passing/release-claim allowed 상태다. 실제 LangSmith Run Rule REST 배선과 Cloud Run/Scheduler/Supabase/CI rollout은 운영값·시크릿 사인오프 후 composition root에서 진행한다.
- **TDD 전환 절차**: 해당 PLAN phase 구현 시 ① `src/...` GREEN 작성 ② 해당 테스트의 `awaiting_impl` 마커 제거 + 본문 작성 ③ `pytest` green 확인.

### 0.1 신규 계약 테스트 — PLAN_31 Tier 0 적용 완료 (2026-06-19, GREEN) [PLAN_31 T0-1~T0-4]

`test/unit/domain/test_runtime_contracts.py`는 `awaiting_impl` 없이 **현재 GREEN**이며, PLAN_31 Tier 0 계약 4종을 검증한다.

| 검증 대상 | 계약 | 근거 finding |
|---|---|---|
| `InjectionPolicy = Literal['allow','sanitize','quarantine','block']` | `OKFSearchResult.injection_policy` typed admission gate | PLAN_31 T0-1 ([T2]·[T4]·[T5]·[T6]·[T7]·[T10]) |
| `PolicySnapshotRef` 11필드 exact-field parity + `SideEffectJob`·`ReviewJob`에 `policy_snapshot_ref` 존재 | async carrier policy bypass 차단 | PLAN_31 T0-2 ([T1]·[T2]·[T3]·[T6]) |
| `ToolCallEnvelope.category` Literal에 `'notify'` 포함 | `NotifyPort.send()` syscall boundary 경유 보장 | PLAN_31 T0-3 ([T2]·[T5]·[T6]) |
| `ModelGatewayPort.embed()` + `EmbeddingResult` | OKF embedding egress도 privacy/provider/budget gateway 경계 경유 | PLAN_27 Task 4 · PLAN_32 |
| `SubagentRuntimeManifest`·`BudgetLedger`·`FailureEnvelope` 필드 존재 | subagent lifecycle 계약 materialize | PLAN_31 T0-4 ([T3] F1/F4/F5/F6) |

이 테스트들은 `ports.py` 계약 변경 시 **즉시 회귀를 잡는 sentinel**이다. 마커 제거/추가 없이 유지한다.

### 0.2 EDD×Loop 합성 계약 테스트 — PLAN_33 P0 적용 (2026-06-24, GREEN) [PLAN_33]

같은 `test/unit/domain/test_runtime_contracts.py`(non-awaiting sentinel) + `test/unit/domain/test_progress.py`(순수 도메인)가 PLAN_33 EDD×Loop 합성 계약을 검증한다. **동작(threshold·calibration·promotion·sink 호출)은 owning PLAN(11/27/29)** 이 소유 — 여기는 형상/배치만.

| 검증 대상 | 계약 | 근거 |
|---|---|---|
| `GateType{code,llm_judge,hitl}`·`EnforcementMode` enum | 게이트 3종 — 모든 EDD 게이트가 결정론적이지 않다 | PLAN_33 P1 |
| `JudgeVerdict{verdict:go/no_go, category, reason, evaluator_version, run_id, trace_id}` | LLM-Judge = 카테고리별 go/no-go(bool) + 사유 누적(rubric 점수 아님) | PLAN_33 P1 |
| `EvaluationContract`·`EvalLayerSpec`·`EvalLoopLevel` | 단일 Eval 배치 SSOT (4중 루프 L0~L3) | PLAN_33 P0 |
| `FeedbackFlywheelEntry`(3단계 게이트 플래그 + promotion_status) | 실패→golden dataset 환류, 'traces are not automatically datasets' | PLAN_33 P4 |
| `TriggerKind`·`TriggerSpec`·`Automation`·`AutomationInbox` | Automations(스케줄/이벤트/goal) + 트리아지 인박스 | PLAN_33 P3 |
| `TerminationReason`에 `no_progress`·`stalled` + `detect_no_progress()` | 정지 3중의 무진전/오실레이션 축(`src/domain/services/progress.py`) | PLAN_33 P2 |

> **단일 PR 동기화**(HARNESS_PROTOCOL §5): `ports.py` ↔ 이 sentinel ↔ 본 문서. EDD 마커 `cheap_grader`·`llm_judge`·`capability`·`regression`는 `pyproject.toml`에 등록됐고, `test/evals/`에는 현재 dataset/Wilson smoke만 materialize됐다(§2.4).
> **P1~P4 GREEN 센서**: `test/unit/domain/test_gate_placement.py`·`test_automation.py`·`test_progress.py` + `test/harness/test_inward_promotion_invariant.py`(상시) + runtime-delegated sensors `test/security/test_gate_placement_runtime.py`·`test/security/test_triage_routing.py`·`test/integration/test_runtime_state_machine.py::test_no_progress_detection_terminates_run`(DB fixture 없으면 skip). 매핑 표: §3 PLAN_33.

### 0.3 PLAN_38 감사 리메디에이션 — 계약 변경(2026-06-27, GREEN) [PLAN_38]

`test/unit/domain/test_runtime_contracts.py`(non-awaiting sentinel)에 다음 계약 변경이 단일 PR 3파일 동기로 반영됐다(ports.py / test_runtime_contracts.py / 본 문서):

| 검증 대상 | 계약 변경 | 근거 |
|---|---|---|
| `ports.DeliveryResult`·`Actor`·`PendingWrite` | `Any` 자리표시자 → 실제 도메인 타입(DeliveryResult=런타임 import, Actor/PendingWrite=TYPE_CHECKING). `test_port_aliases_are_real_types` sentinel | 감사 F-K |
| `ports.BudgetLedger` | `@dataclass` → `@dataclass(frozen=True)`(불변). `__dataclass_params__.frozen` sentinel + `debit_parent_ledger`가 새 ledger 반환(순수) | 감사 domain-3 |
| `ports.AuditSink` | 신규 `@runtime_checkable Protocol`(`record(entry)`). ModelGateway durable audit seam(인메모리 list 보완). names sentinel + `hasattr(record)` | 감사 infra-api-observ-deploy-8 |
| `ports.SensorPort`·`RunContext`·`Observation` + `RuntimeState.capability` | F-D /tick 실배선 기질: ClaimedRun→RunContext 하이드레이션. SensorPort(observe)·RunContext(identity·policy·control·capability)·Observation DTO 신규, RuntimeState에 `capability` default 필드. `test_fd2_run_context_substrate_contracts` sentinel | 감사 F-D Phase 4(F-D-2) |
| `ports.ApprovalDecisionReader` | 신규 `@runtime_checkable Protocol`(`decision_for_run(run_id, scope)->str|None`). HITL durable resume tri-state 신호('yes'/'no'/None) — 거부 run terminal화로 park starvation 차단. names sentinel + `hasattr(decision_for_run)` | 감사 F-D Phase 6(F-D-3·INV-3) |
| `ports.ImageSanitizerPort`·`SanitizedImage` | 신규 `@runtime_checkable Protocol`(`sanitize(bytes)->SanitizedImage`) + frozen VO(data/format/width/height). vision egress 정화 경계(EXIF/GPS 제거·포맷 화이트리스트·decode-bomb 가드). names sentinel + `hasattr(sanitize)` + VO 필드 exact | PLAN_38 9A sec-vision |

후속(다음 ralph 런): F-I egress fail-closed·F-J AGE 원자성·F-D /tick 실배선·§6 보안 동적검증은 `PLAN_38_audit_remediation.md` Phase별로 진행.

## 1. 실행
```
pytest                      # 전체 커널 테스트
pytest -m "not awaiting_impl"   # 지금 도는 것만(하네스 self-check)
pytest -m security          # 침투/회귀 (cross-tenant·권한상승·injection·자동제출금지)
pytest -m integration       # 인프라 통합 (RLS·checkpointer·outbox·OKF)
pytest -m readiness         # 출시 게이트 (SPEC §18)
pytest -m e2e_loop          # capability 전체 운영 루프
```

## 2. 계층 구조 (Clean Architecture)
- `src/domain/interfaces/ports.py` — **contract-first** 포트(계약). capability·infra가 의존할 단일 표면.
- `test/conftest.py` — `awaiting_impl` 자동 skip 훅 + 공통 픽스처(actor/tenant/페이크).
- `test/fakes.py` — in-memory 테스트 더블(포트 구현). 실제 어댑터가 생기면 픽스처만 교체.
- 테스트는 포트에 대해 작성, 지금은 페이크로 검증 → 실제 구현으로 무중단 전환.

### 2.1 RED Stub Inventory 운영 규칙

| 필드 | 의미 |
|---|---|
| `plan` | 소유 PLAN. 공동 소유면 primary PLAN을 쓰고 source_doc에 보조 PLAN을 기록 |
| `phase/task` | PLAN phase 또는 PLAN_27 Task |
| `file` | 실제 존재하는 테스트 파일 또는 future/backlog reference |
| `status` | `materialized_stub`, `active_green`, `future/backlog`, `missing_stub` |
| `active_now` | 현재 selectable RED inventory에 포함되는지 |
| `activation_gate` | 언제 `awaiting_impl` 제거/본문 구현 대상이 되는지 |
| `source_doc` | 근거 문서 |

대표 inventory:

| plan | phase/task | file | status | active_now | activation_gate | source_doc |
|---|---|---|---|---|---|---|
| PLAN_27 | Task 0 canonical contract parity | `test/unit/domain/test_runtime_contracts.py` | active_green + expandable | yes | W1.1 | PLAN_27, PLAN_01 |
| PLAN_28 | control-plane-ready kernel contract | `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md` + readiness manifest self-check | materialized_doc / missing_test_stub | yes | W1.1/W7.6 | PLAN_28 |
| PLAN_29 | LangSmith/OTel observability contract | `docs/plans/PLAN_29_langsmith_observability_contract.md` + observability readiness entries | materialized_doc / active_green_readiness | yes | W7.2/W7.6 | PLAN_29 |
| PLAN_01 | P2 C5 backend GUC/direct disabled | `test/security/test_jwt_rls.py` | materialized_stub | yes | W1.2 | PLAN_01 |
| PLAN_07/33 | automation registry + event→review inbox | `test/integration/test_automation_registry_api_pg.py`, `test/security/test_triage_routing.py` | active_green_local_api | yes | scheduler/event bus·goal trigger는 fail-closed, hosted activation 별도 | PLAN_07, PLAN_33 |
| PLAN_08 | JWT direct path + tenant control/quota API | `test/integration/test_phase2_platform_schema.py`, `test/integration/test_control_plane_api_pg.py`, `test/integration/test_tenant_quota.py` | active_green_local_api | yes | 실제 platform identity/config·hosted RLS smoke | PLAN_08 |
| PLAN_09 | Kakao consent/template/dispatch guards | `test/unit/phase2/test_foundations.py`, `test/unit/drivers/test_notify.py` | active_green_contract; send_not_implemented | yes | transport·Skill/photo endpoint 구현 후 채널 심사/키 | PLAN_09 |
| PLAN_10 | POS mapper/ingest + signed webhook local boundary | `test/integration/test_pos_webhook_api_pg.py`, POS mapper/driver/ingest tests | active_green_local_api | yes | partner OAuth·가맹점 동의·live credential/worker/downstream activation | PLAN_10 |
| PLAN_11 | eval dataset/Wilson/promotion/canary local control plane | `test/integration/test_eval_promotion_api_pg.py`, `test/unit/phase2/test_foundations.py`, `test/evals/` | active_green_local_api | yes | LangSmith telemetry flywheel·운영 데이터·online traffic activation | PLAN_11 |
| PLAN_12~17 | GRO/INT draft/read/preview + internal-operation APIs | `test/integration/test_growth_api_pg.py`, `test/integration/test_internal_operations_api_pg.py`, `test/unit/phase2/test_growth.py` | active_green_local_api | yes | Google/Meta/Kakao/MOLIT/supplier source OAuth·publish/send·live data | PLAN_12~17 |
| PLAN_18~19 | 발주 추천·프랜차이즈 로드맵 local API | `test/integration/test_internal_operations_api_pg.py`, `test/unit/phase2/test_operations.py` | active_green_local_api | yes | supplier/POS live order execution과 real source activation | PLAN_18~19 |
| PLAN_20 | 세무 규칙/notice seam | `test/unit/phase2/test_operations.py`, 관련 세무 단위 테스트 | active_green_contract | yes | 세무 법률 sign-off·SaaS/신고 실행 | PLAN_20 |
| PLAN_22 | 직원 출퇴근·업무·동의 mobile/API boundary | `test/integration/test_employee_operations_api_pg.py`, web/mobile typecheck | active_green_local_api | yes | push/native-device/store rollout | PLAN_22 |
| PLAN_23 | runtime approval UI + redacted dashboard inspector + 직원앱 표면 | `e2e/tests/*.spec.ts`, `test/integration/test_product_approval_bridge.py`, `test/integration/test_dashboard_api_pg.py`, web/mobile typecheck | active_green_local_surface | yes | hosted identity, live data/push, native/hosted rollout | PLAN_23 |

`awaiting_impl` marker는 가능하면 `awaiting_impl("PLAN_x Phase/Task ...")`처럼 출처 인자를 가진다. bare marker는 legacy 허용 상태지만, 신규 stub은 출처 인자를 필수로 한다.

### 2.2 Readiness marker policy

- `pytest -m readiness`는 출시 게이트의 대표/capstone만이 아니라 W12 출시 판단에 직접 필요한 gate를 포함해야 한다.
- Readiness "green" means all blocking PLAN_28 manifest entries are collected, non-`awaiting_impl`, non-skipped, passing, and `release_claim_allowed=true`.
- `pytest -m readiness` exit 0 is insufficient when selected tests are skipped or only capstone stubs are selected.
- `test/readiness/*`는 manifest/capstone 역할을 한다.
- quality, SLO, runbook, trace/privacy/gateway처럼 readiness에 직접 영향을 주는 테스트는 `security`/`integration`/`unit` marker와 함께 `readiness` 보조 marker를 가질 수 있다.
- 최소 readiness 범위는 `test/readiness/test_readiness_gate.py`, `test/readiness/test_runbooks_minimal.py`, `test/integration/test_quality_readiness.py`, `test/unit/observability/test_slo_readiness.py`, trace/privacy/gateway 대표 테스트를 포함하도록 PLAN_06/25와 동기화한다.
- PLAN_28 readiness manifest schema는 `test_id`, `marker`, `source_plan`, `w12_requirement`, `owner`, `active_now`, `blocking`, `command`, `implementation_state`, `awaiting_impl_source`, `collected_by_readiness`, `last_result`, `release_claim_allowed`를 필수 필드로 한다.
- `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py`는 manifest membership이 marker collection과 drift 나면 실패해야 한다.
- W12 전에는 `pytest -m "readiness and not awaiting_impl"`가 blocking evidence set을 수집하고 zero skip/pass해야 한다.

### 2.3 C5/JWT direct path split

- Backend worker는 transaction-local GUC를 유지한다. Phase 2 direct path는 검증된 Supabase JWT의 사용자 수정 불가 `app_metadata.tenant_id/role`만 사용한다.
- Data API grant는 membership self-read, consent self, staff task scope, inquiry self, notification self-read로 제한한다. 제어면·평가·시크릿 테이블은 app role 전용이다.
- 검증: `test/integration/test_phase2_platform_schema.py` + `test/unit/infrastructure/test_supabase_jwt.py`. JWT 누락/변조·user_metadata 권한상승은 fail-closed다.

### 2.4 Eval 테스트 마커 및 경로 정책 — PLAN_11 local control plane GREEN, external telemetry pending [PLAN_31 T8-F1/T8-F6/T8-F9]

> Wilson 하한·promotion/canary/rollback·known-good·dataset gate 순수 규칙은 `test/unit/phase2/test_foundations.py`와 작은 `test/evals/` smoke에서 GREEN이다. dataset·pinned model version·eval run·promotion 승인/반려·canary/rollback의 로컬 persistence/API는 `test/integration/test_eval_promotion_api_pg.py`로 검증된다. LangSmith telemetry→dataset flywheel, 실제 운영 데이터 축적과 online traffic activation은 별도 external/rollout gate이며, 자동 무검토 L3 승급은 열지 않는다.

#### Grader 마커 분리

| 마커 | 대상 capability | 성격 | CI 동작 |
|---|---|---|---|
| `@pytest.mark.cheap_grader` | MON-02(마진 계산)·PEO-01(근무제약) | code-based 결정론 grader | Wilson smoke는 full `pytest`에 포함. capability별 전용 grader/별도 marker CI step은 pending |
| `@pytest.mark.llm_judge` | EXE-01(Vision 신뢰도)·MON-03(지원금 초안 품질) | LLM 판정 필요 grader | preview/prod 환경 전용, CI 머지 비차단 |

`cheap_grader`와 `llm_judge`는 단일 테스트에 중복 부여하지 않는다. code-based 검증이 가능한 항목은 반드시 `cheap_grader`를 우선 적용한다.

#### Suite 분리 — capability vs regression

| suite | 경로 | `-m` 마커 | CI 머지 차단 | 설명 |
|---|---|---|---|---|
| capability suite | `test/evals/capability/` | `-m capability` | 비차단 | "오를 언덕" — 능력 신장 측정. 일관 통과 시 `promote_to_regression()` |
| regression suite | `test/evals/regression/` | `-m regression` | active smoke는 full `pytest`로 차단; 별도 marker workflow는 없음 | 현재 Wilson threshold smoke. production dataset/backtest suite는 pending |

`pytest -m regression`은 현재 active Wilson smoke를 실행한다. 이 테스트는 full `pytest`에도 포함되어 실패 시 CI를 막지만, regression 전용 workflow나 production dataset/backtest를 의미하지 않는다. `pytest -m capability`는 비차단(리포트 전용)이다.

#### Golden dataset 경로

- capability별 golden dataset: `test/evals/golden/{capability}/` (예: `test/evals/golden/exe01/`, `test/evals/golden/mon03/`)
- 초기 체크인 규모: capability 4개 × 최소 5 라벨 = 20건 시작 → ~100건으로 성장
- `JudgeCalibrationReport.judge_disagreement_threshold` 정의는 PLAN_11 Phase 1 QG 항목으로 편입

#### 실행 명령 (PLAN_11 착수 후)

```
pytest -m regression                   # 현재 Wilson regression smoke
pytest -m "capability and not awaiting_impl"   # 능력 측정(비차단)
pytest -m cheap_grader                 # 현재 Wilson cheap-grader smoke
pytest -m llm_judge                    # LLM judge (preview/prod 전용)
```

### 2.5 정적/보안 스캐너 상태

현재 CI의 blocking Python gate는 `uv lock --check`, `ruff`, `mypy`, `pytest`, `pytest -m security`, `pytest -m readiness`이다. `bandit`, `semgrep`, `vulture`, `pip-audit`, `import-linter`는 아직 dev dependency/config/CI gate로 활성화되어 있지 않으며, 현 시점에서는 수동 감사 도구 후보로만 취급한다. 이 도구들을 차단 gate로 선언하려면 먼저 dev dependency와 설정 파일, false-positive triage 기준, CI step을 같은 PR에서 추가한다.

## 3. 플랜 → 테스트 매핑

### PLAN_01 기반 (커널 backbone)
| Phase | 테스트 | 마커 |
|---|---|---|
| P1 도메인·포트 | `test/unit/domain/test_entities.py`·`test_value_objects.py`·`test_write_path.py`·`test_runtime_contracts.py` | — |
| P2 State/RLS | `test/integration/test_rls_isolation.py`·`test_composite_fk.py` · `test/security/test_cross_tenant.py`·`test_jwt_rls.py` | integration/security |
| P3 Identity | `test/unit/application/test_identity.py` · `test/security/test_privilege_escalation.py` · `test/unit/kernel/test_run_budgets.py` | security |
| P4 Kernel/HITL | `test/integration/test_graph_nodes.py`·`test_hitl_resume.py`·`test_runtime_state_machine.py`·`test/unit/kernel/test_run_budgets.py`·`test/unit/kernel/test_subagent_runtime_manifest.py` | integration |
| P5 Write-path/RBAC | `test/security/test_rbac_matrix.py`·`test_tool_gateway_policy.py`·`test_model_gateway_privacy.py`·`test_privileged_actions.py` · `test/unit/application/test_approval_model.py` | security |
| P6 Outbox | `test/integration/test_outbox_idempotency.py`·`test_outbox_retry.py`·`test_approval_outbox_atomicity.py`·`test_async_identity_handoff.py` | integration |
| P7 OKF | `test/integration/test_okf_adapter.py` · `test/unit/test_okf_validate.py`·`test_okf_backlinks.py` | integration |

### PLAN_02 드라이버
| Phase | 테스트 | 마커 |
|---|---|---|
| P1 공통 베이스 | `test/unit/drivers/test_base_resilience.py`·`test_driver_observability.py` | — |
| P2 업로드/Vision | `test/integration/test_upload_driver.py`·`test_vision_eval.py`·`test_vision_gateway.py` | integration |
| P3 기업마당 | `test/unit/drivers/test_bizinfo_mapper.py`·`test/integration/test_bizinfo_fetch.py` | integration |
| P4 소진공/기상청/법제처 | `test/unit/drivers/test_region_mapper.py`·`test_weather_mapper.py`·`test/integration/test_law_ref.py` | integration |
| P5 notify | `test/unit/drivers/test_notify.py` | — |

### PLAN_06 크로스커팅 (출시 게이트)
| Phase | 테스트 |
|---|---|
| P1 PII | `test/security/test_pii_policy.py`·`test_consent_and_purpose.py`·`test_staff_consent.py` |
| P2 Trace/Injection | `test/security/test_trace_redaction.py`·`test_prompt_injection.py`·`test/integration/test_agent_trace_spans.py` |
| P3 Guardrails | `test/unit/test_guardrails.py` |
| P4 Promotion | `test/integration/test_promotion.py`·`test/integration/test_quality_readiness.py` |
| P5 Cost | `test/unit/test_cost_model.py` |
| P6 Readiness | `test/readiness/test_readiness_gate.py`·`test/readiness/test_runbooks_minimal.py` |

### PLAN_27 Agent Runtime Orchestration Contract
| Area | 테스트 |
|---|---|
| durable runtime state machine | `test/integration/test_runtime_state_machine.py` |
| canonical runtime contract parity | `test/unit/domain/test_runtime_contracts.py` |
| all-tool gateway | `test/security/test_tool_gateway_policy.py` |
| model privacy gateway | `test/security/test_model_gateway_privacy.py` |
| C5 GUC/JWT | `test/security/test_jwt_rls.py` |
| approval/outbox atomicity | `test/integration/test_approval_outbox_atomicity.py` |
| async identity handoff | `test/integration/test_async_identity_handoff.py` |
| subagent runtime manifest | `test/unit/kernel/test_subagent_runtime_manifest.py` |

### PLAN_28 AgentOps Control-Plane-Ready Kernel
| Area | Evidence |
|---|---|
| thin overlay / authority boundary | `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md` |
| readiness manifest schema | `test/readiness/readiness_manifest.json` + `test/readiness/test_readiness_manifest.py` |
| canonical data classification path | `docs/specs/data-classification.md` |
| policy snapshot ref propagation | `test/unit/domain/test_runtime_contracts.py` + PLAN_27 async/job tests |
| Phase 1/Phase 2 control-plane boundary | PLAN_25 W5/M2 gate and PLAN_28 out-of-scope section |

### PLAN_29 LangSmith Observability Contract
| Area | Evidence |
|---|---|
| thin overlay / authority boundary | `docs/plans/PLAN_29_langsmith_observability_contract.md` |
| trace schema/envelope | `test/unit/observability/test_trace_schema.py` |
| metric dimensions | `test/unit/observability/test_metric_dimensions.py` |
| cost evidence | `test/unit/observability/test_cost_budget.py` |
| SLO readiness | `test/unit/observability/test_slo_readiness.py` |
| agent trace spans/order | `test/integration/test_agent_trace_spans.py` |
| eval sampling/retention | `test/integration/test_eval_sampling_retention.py` |
| trace redaction | `test/security/test_trace_redaction.py` |
| model gateway privacy | `test/security/test_model_gateway_privacy.py` |
| connector credentials no-trace | `test/security/test_connector_credentials.py` |
| tenant trace isolation | `test/security/test_isolation_surfaces.py` |

### PLAN_26 AgentOps Cloud-native Overlay
| Area | 테스트 |
|---|---|
| runtime budgets/cost | `test/unit/kernel/test_run_budgets.py`·`test/unit/observability/test_cost_budget.py` |
| trust boundary/privileged actions | `test/security/test_trust_boundary.py`·`test/security/test_privileged_actions.py` |
| isolation/credentials | `test/security/test_isolation_surfaces.py`·`test/security/test_connector_credentials.py` |
| trace/metrics/SLO | `test/unit/observability/test_trace_schema.py`·`test_metric_dimensions.py`·`test_slo_readiness.py`·`test/integration/test_agent_trace_spans.py` |
| eval/degraded/readiness | `test/integration/test_eval_sampling_retention.py`·`test_degraded_mode.py`·`test_quality_readiness.py`·`test/readiness/test_runbooks_minimal.py` |

### 런타임 spine · 지식 플레인 · 관측성 (IMPL_TRAJECTORY, 2026-06-25)
> `/tick` 런타임·OKF AGE·exporter 실배선. DB/kp-db 미가용 시 graceful skip.

| Area | 테스트 |
|---|---|
| `/tick` DB-as-queue (PLAN_34 §3.3) | `test/integration/test_run_queue_pg.py`(lease claim·visibility·격리) |
| `/tick` 런타임 패스 (PLAN_34 §3.2) | `test/integration/test_tick_runtime.py` · api `test/unit/api/test_app.py`(/tick·drain) |
| 실 LangGraph GraphDriver (PLAN_27 T6) | `test/integration/test_graph_driver.py`(interrupt/resume) · `test_tick_langgraph_e2e.py` |
| OKF AGE+pgvector 실어댑터 (PLAN_32) | `test/integration/test_okf_age_adapter.py`(hybrid·격리·staging) |
| 관측성 exporter (PLAN_29) | `test/integration/test_otel_exporter.py` · `test_langsmith_tracer.py`(env-gated·redaction) |

### Capability (MVP 4개 + Phase 1 신규 2개) — 각 Phase 5 = `test/e2e/*_loop` (Python 전체 루프, Playwright 아님)
> 실 PG 통합(`test/integration/test_*_real_repo.py`)은 로컬 Postgres 미가용 시 graceful skip(CI-safe). 2026-06-25 배선.

| Capability | 단위/통합 | 루프(E2E) |
|---|---|---|
| EXE-01 (PLAN_03) | `test/unit/exe/test_manual_domain.py` · `test/integration/test_manual_{capture,eval,notify,distribute}.py` · 실PG `test/integration/test_exe01_real_repo.py` | `test/e2e/test_exe01_loop.py` |
| MON-03 (PLAN_04) | `test/unit/mon/test_grant_match.py` · `test/integration/test_grant_{ingest,draft,deadline}.py` · `test/security/test_no_auto_submit.py` · 실PG `test/integration/test_mon03_real_repo.py`·`test_repo_jsonb.py`·`test_bizinfo_ingest_live.py`(gated) | `test/e2e/test_mon03_loop.py` |
| PEO-01 (PLAN_05) | `test/unit/peo/test_labor_constraints.py`·`test_conflict.py` · `test/integration/test_{schedule_input,generate_schedule,confirm_schedule}.py` · 실PG `test/integration/test_peo01_real_repo.py` | `test/e2e/test_peo01_loop.py` |
| MON-02 (PLAN_05B) | `test/unit/mon/test_margin_calc.py` · `test/integration/test_margin_{input,report}.py` · 실PG `test/integration/test_mon02_real_repo.py` | `test/e2e/test_mon02.py` |
| PEO-02 (PLAN_35) 출퇴근·근태 | `test/unit/peo02/test_attendance_{classifier,entities}.py`·`test_notify_attendance.py` · 실PG `test/integration/test_peo02_persistence.py` | `test/e2e/test_peo02_loop.py` |
| LAB-01 (PLAN_36) 노무 | `test/unit/lab01/*` · `test/security/test_labor_no_autosubmit.py` · 실PG `test/integration/test_lab01_persistence.py` | (Phase 5 알림·web 후속) |

### PLAN_33 EDD×Loop 합성 오버레이
| Phase | GREEN(센서·순수 도메인) | RED(awaiting_impl, 런타임 위임) |
|---|---|---|
| P0 평가계약 SSOT | `test/unit/domain/test_runtime_contracts.py::test_edd_loop_synthesis_contracts_match_plan_33` | — |
| P1 게이트 배치 | `test/unit/domain/test_gate_placement.py` (validate_gate_placement·judge=go/no_go) + `test/security/test_gate_placement_runtime.py` (HITL R3/R4·maker≠checker) | — |
| P2 무진전/오실레이션 | `test/unit/domain/test_progress.py` (detect_no_progress) + `test/integration/test_runtime_state_machine.py::test_no_progress_detection_terminates_run` (CAS 전이; DB fixture 없으면 skip) | — |
| P3 Automations/트리아지 | `test/unit/domain/test_automation.py` (validate_automation·decide_triage_route) + `test/security/test_triage_routing.py` (AutomationInbox 라우팅) | — |
| P4 환류 플라이휠 | `test/harness/test_inward_promotion_invariant.py` (always-green 센서, is_promotable) | — (승급 임계는 PLAN_11) |

도메인 서비스: `src/domain/services/{gate_placement,progress,automation,flywheel}.py` (순수 — ports+stdlib만).

> 합성 오버레이. 메커니즘은 PLAN_11(eval/promotion)·PLAN_27(정지 배선·HITL gateway)·PLAN_29(sink)·PLAN_07(AutomationInbox)에 위임. 상세: `docs/plans/PLAN_33_edd_loop_synthesis_overlay.md` + `docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md`.

### PLAN_34 Production 배포 토폴로지 (deployment overlay · 하류)

> 로컬 배포 기질 계약은 active GREEN. 실제 Cloud Run/Scheduler/Supabase/CI rollout은 운영값·시크릿 사인오프 후 진행한다. 결정 D34-1~8(PLAN_34 §0.3).

| Phase | 파일 | 검증 |
|---|---|---|
| 1 | `test/unit/deploy/test_build_contract.py` | non-root · `uv.lock` frozen · 시크릿 비-bake |
| 2 | `test/unit/deploy/test_health.py` · `test/integration/test_graceful_drain.py` | liveness 의존성 미검사 · readiness 의존성 반영 · drain in-flight 유실 0 |
| 3 | `test/integration/test_tick_driver.py` | 동시 tick 중복 claim 0 · 부분진행 resume · 가시성 타임아웃 회수 · outbox 중복 dispatch 0 |
| 4 | `test/security/test_deploy_surface.py` | 시크릿 런타임 주입(이미지 비노출) · service_role 경로 분리 · checkpoint RLS(D34-8) |
| 5 | `test/unit/deploy/test_ci_contract.py` | 게이트 실패 시 배포 차단 · Discord notify-only · webhook 시크릿 env-only |

**readiness 기여(PLAN_28 §4 deployment-readiness entries)**: `health_liveness_no_dependency` · `readiness_reflects_dependencies` · `graceful_drain_no_inflight_loss` · `tick_idempotent_claim` · `checkpoint_schema_rollback_compatible` · `secret_not_baked_in_image` · `service_role_path_isolated`. Blocking entry는 collected · non-`awaiting_impl` · non-skipped · passing일 때만 release claim 가능(PLAN_06 P6 정합).

## 4. 핵심 MUST (출시 게이트 — SPEC §18 / PLAN_06 P6)
- cross-tenant 데이터 접근 0건 · agent는 staging까지만(commit admin) · actor/tenant 권한상승 0
- 자동 제출/자격확정 0건(T3) · 근로/세무 계산 L4 영구 금지 · idempotency · HITL resume · PII 미유출

## 5. 백엔드 vs 웹 E2E 경계
- `test/` (pytest) = 커널 불변식 + capability 루프. **권한·격리·룰엔진 결정성은 여기서 강제**(SPEC §5.1).
- `e2e/` (Playwright) = 웹 UI 표면 센서(`e2e/SSOT.md`).
- Hermes Agent(내부 팀 운영, production 분리)는 두 하네스 대상 아님.
