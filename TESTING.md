# TESTING.md — 백엔드 Agent Kernel 테스트 하네스 (단일 출처)

> LangGraph/deepagents 커널의 테스트 운영 규칙 단일 출처. 웹 UI E2E는 `e2e/SSOT.md`.
> 이 하네스는 **PLAN_01·PLAN_06 + 각 capability(PLAN_03/04/05/05B) Phase 5**의 RED 단계를 정확한 경로로 미리 깐 것이다.

Phase 2 계획 문서(PLAN_08~23)의 `RED:` 경로는 **future/backlog reference**다. 해당 Phase 2 workstream 착수 시 `awaiting_impl` 스텁으로 materialize하고 이 문서의 매핑에 편입한다. 현재 selectable RED inventory는 아래 PLAN_01·02·03·04·05·05B·06·26·27 범위다.

## 0. 현재 상태
- 앱(`src/`) 미구현. 모든 capability/커널 테스트는 **`@pytest.mark.awaiting_impl` RED 스텁**으로 자동 skip.
- 지금 green인 것: `test/harness/test_harness_selfcheck.py` 5개 + `test/unit/domain/test_runtime_contracts.py` 7개(픽스처·페이크·계약·runtime contract exact parity·write-path·테넌트격리 불변식 검증).
- **TDD 전환 절차**: 해당 PLAN phase 구현 시 ① `src/...` GREEN 작성 ② 해당 테스트의 `awaiting_impl` 마커 제거 + 본문 작성 ③ `pytest` green 확인.

## 1. 실행
```
pytest                      # 전체 (지금: 12 passed, 104 skipped)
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
| all-tool gateway | `test/security/test_tool_gateway_policy.py` |
| model privacy gateway | `test/security/test_model_gateway_privacy.py` |
| C5 GUC/JWT | `test/security/test_jwt_rls.py` |
| approval/outbox atomicity | `test/integration/test_approval_outbox_atomicity.py` |
| async identity handoff | `test/integration/test_async_identity_handoff.py` |
| subagent runtime manifest | `test/unit/kernel/test_subagent_runtime_manifest.py` |

### PLAN_26 AgentOps Cloud-native Overlay
| Area | 테스트 |
|---|---|
| runtime budgets/cost | `test/unit/kernel/test_run_budgets.py`·`test/unit/observability/test_cost_budget.py` |
| trust boundary/privileged actions | `test/security/test_trust_boundary.py`·`test/security/test_privileged_actions.py` |
| isolation/credentials | `test/security/test_isolation_surfaces.py`·`test/security/test_connector_credentials.py` |
| trace/metrics/SLO | `test/unit/observability/test_trace_schema.py`·`test_metric_dimensions.py`·`test_slo_readiness.py`·`test/integration/test_agent_trace_spans.py` |
| eval/degraded/readiness | `test/integration/test_eval_sampling_retention.py`·`test_degraded_mode.py`·`test_quality_readiness.py`·`test/readiness/test_runbooks_minimal.py` |

### Capability (MVP 4개) — 각 Phase 5 = `test/e2e/*_loop` (Python 전체 루프, Playwright 아님)
| Capability | 단위/통합 | 루프(E2E) |
|---|---|---|
| EXE-01 (PLAN_03) | `test/unit/exe/test_manual_domain.py` · `test/integration/test_manual_{capture,eval,notify,distribute}.py` | `test/e2e/test_exe01_loop.py` |
| MON-03 (PLAN_04) | `test/unit/mon/test_grant_match.py` · `test/integration/test_grant_{ingest,draft,deadline}.py` · `test/security/test_no_auto_submit.py` | `test/e2e/test_mon03_loop.py` |
| PEO-01 (PLAN_05) | `test/unit/peo/test_labor_constraints.py`·`test_conflict.py` · `test/integration/test_{schedule_input,generate_schedule,confirm_schedule}.py` | `test/e2e/test_peo01_loop.py` |
| MON-02 (PLAN_05B) | `test/unit/mon/test_margin_calc.py` · `test/integration/test_margin_{input,report}.py` | `test/e2e/test_mon02.py` |

## 4. 핵심 MUST (출시 게이트 — SPEC §18 / PLAN_06 P6)
- cross-tenant 데이터 접근 0건 · agent는 staging까지만(commit admin) · actor/tenant 권한상승 0
- 자동 제출/자격확정 0건(T3) · 근로/세무 계산 L4 영구 금지 · idempotency · HITL resume · PII 미유출

## 5. 백엔드 vs 웹 E2E 경계
- `test/` (pytest) = 커널 불변식 + capability 루프. **권한·격리·룰엔진 결정성은 여기서 강제**(SPEC §5.1).
- `e2e/` (Playwright) = 웹 UI 표면 센서(`e2e/SSOT.md`).
- Hermes Agent(내부 팀 운영, production 분리)는 두 하네스 대상 아님.
