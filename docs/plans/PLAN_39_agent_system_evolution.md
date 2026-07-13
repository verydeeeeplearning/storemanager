# PLAN_39 — Store OS Agent System 정상화·고도화

| 항목 | 내용 |
|---|---|
| 상태 | **M0.1~M6 production code path 구현 완료; local·GitHub CI 기술 게이트 GREEN, 외부 release 입력 대기** |
| 채택일 | 2026-07-13 |
| 원안 | `.omx/plans/store-os-agent-system-evolution-plan-20260713.md` |
| 소유권 | Outer LangGraph=identity·durability·policy·HITL·outbox, inner agent/subagent=typed decision·artifact proposal |

## 결정

Outer LangGraph가 run identity, version freeze, checkpoint, approval, resume, outbox와 실제 부수효과를
소유한다. LangChain inner agent, Deep Agents, MCP client와 sandbox는 이 권한을 우회하지 않는다.
모든 모델 호출은 `ModelGateway`, 모든 tool 호출은 server-owned registry와 `ToolPolicyGateway`, 모든
외부효과는 기존 approval-linked outbox를 통과한다.

## 구현 상태

| 단계 | 활성 구현 | 핵심 증거 |
|---|---|---|
| M0.1 identity/version freeze | `RuntimeIdentity`와 full `PolicySnapshot` 원자 저장, exact round-trip, live-policy fallback 제거, 배포 artifact manifest와 실행 identity exact match | `0025_agent_runtime_identity.sql`, `run_state_store.py`, `run_context.py`, `runtime/artifacts.py` |
| M0.2 ModelGateway/budget | NVIDIA text route, 별도 policy-pinned embedding route, selective redaction·DCM·privacy binding, pre-call durable reservation, measured usage settlement, active `cost_ref` trace | `model/gateway.py`, `routing_gateway.py`, `budget_ledger.py`, `runtime_trace.py` |
| M0.3 tool binding/audit | canonical ToolSpec·schema hash·sanitizer·tenant quota, stateless HMAC decision receipt, policy-bound real executor, success/failure durable audit exactly once | `kernel/policy_hook.py`, `tool_quota.py`, `tool_audit_sink.py`, `runtime/tool_execution.py` |
| M0.4 HITL/checkpoint RLS | PostgresSaver 초기화 job, app role NOBYPASSRLS, checkpoint 3-table tenant RLS, tenant-bound connection, approval/outbox crash-window exactly once | `0028_checkpoint_rls.sql`, `runtime/checkpointer.py`, `setup_storeos_checkpointer.py` |
| M0.5 trace/baseline | active graph의 model→policy→tool→approval/outbox terminal trajectory, redaction-before-export, OTel/LangSmith fan-out와 request-end/SIGTERM flush | `observability/runtime_trace.py`, `graph_driver.py`, `api/main.py` |
| M1 typed decision/context/executor | factual sensor, deterministic safe context projection, OKF citations, `AgentDecision`, canonical arguments, real capability handlers와 immutable R3 proposal | `agent_context.py`, `agent_decision.py`, `capability_tick.py`, `runtime/tool_execution.py` |
| M2 eval/canary | server-owned golden curation, 실제 model/budget/checkpointer를 쓰는 no-act shadow, frozen observation window·eligible cohort digest, authenticated independent review, DB-recomputed same-holdout primary·safety·cost·p95 evidence, maker/checker promotion, deterministic tenant canary assignment·rollback | `evaluation/`, `runtime/canary.py`, `runtime/run_factory.py`, `api/eval_promotion.py`, `0038_eval_experiment_gate.sql` |
| M3 LangChain middleware/inner agent | `create_agent` 기반 bounded R0/R1 inner loop, before-model context/turn guard, ModelGateway adapter, tool-policy wrapper, after-model typed output 검증 | `agents/inner_agent.py` |
| M4 memory | tenant/user/agent namespace, consent·purpose·TTL·provenance, propose-only soft memory, quarantine, delete/export와 RLS; canonical State/OKF authority 없음 | `memory/soft_memory.py`, `api/soft_memory.py`, `0031_agent_soft_memory.sql` |
| M5 Deep Agents | MON-03 async dossier의 parent→child durable lifecycle, depth/child/model/tool/time/budget cap, VFS·task context 격리, cancel/failure rollup, parent trace join | `agents/mon03_deep_agent.py`, `deep_agent_jobs.py`, `0033_deep_agent_jobs.sql` |
| M6 MCP/sandbox | reviewed manifest만 허용하는 MCP adapter, protocol/schema/hash/credential pin, output quarantine; 승인 완료 outbox에서만 remote ephemeral sandbox 실행 | `mcp/`, `sandbox/`, `outbox/authorized_dispatcher.py`, `0034_mcp_sandbox_audit.sql`, `0040_sandbox_exactly_once.sql` |

## Production 불변식

1. tenant, identity, policy, privacy, schema/hash, quota, budget 또는 artifact가 불일치하면 provider,
   tool adapter, MCP, sandbox, outbox와 외부효과는 0회다.
2. 모델·middleware·subagent가 제안한 risk/category/schema/approval 값은 권위가 없다. 서버 registry와
   frozen policy만 권위다.
3. inner agent는 R0/R1 read/context tool만 사용하며 checkpointer/HITL/commit/notify를 소유하지 않는다.
4. memory는 propose-only soft context다. canonical State Plane 또는 OKF를 덮거나 자동 승격하지 않는다.
5. MCP 결과는 untrusted input으로 quarantine→schema→sanitizer→trusted projection을 통과한다.
6. sandbox는 host에서 실행하지 않는다. approved/resumed/completed outbox lease와 frozen artifact가
   정확히 맞을 때만 signed remote control plane을 호출한다. 동일 `(tenant, run, request_id)`는 PG
   lease 소유자 1개만 원격 effect를 실행하며, terminal은 저장된 `SandboxResult`를 remote 호출 0회로
   재생한다. lease 만료 후에도 durable remote request status를 먼저 조회해 created/executed/torn-down
   단계를 resume하며, status를 확인할 수 없으면 재실행하지 않는다. teardown 증거가 없으면
   terminal로 마감하지 않고 cleanup recovery 대상으로 남긴다.
7. 신규 run은 traffic-bearing DB route가 현재 `SERVICE_VERSION` manifest에 실재할 때만 생성된다.
   retry/resume은 저장된 원래 bundle을 유지하고, 제거된 artifact는 `version_unavailable`로 끝난다.

## 활성 범위

- M3은 dependent read가 필요한 capability에서만 선택되는 bounded inner loop다. 단일 판단이 충분하면
  typed single-decision 경로를 유지한다.
- M4는 추론된 soft preference 전용이다. 사용자가 직접 설정한 값은 canonical profile에 저장한다.
- M5는 MON-03 장기 조사/dossier 한정 active lifecycle이다. transactional `/tick`의 권한 시스템을
  Deep Agents로 교체하지 않는다.
- M6 MCP는 배포자가 서명·검토한 manifest의 tool만, sandbox는 승인된 outbox의 격리 실행만 담당한다.
  endpoint auto-discovery와 host subprocess 실행은 지원하지 않는다.

## 배포 경로

`.github/workflows/backend-deploy.yml`은 `main` 대상 명시적 `workflow_dispatch`에서만 다음 순서를 강제한다.
`main` push는 배포를 자동 시작하지 않는다.

1. backend 품질 gate
2. GitHub OIDC→GCP Workload Identity Federation
3. digest-pinned image build와 HIGH/CRITICAL vulnerability scan
4. dedicated migration role로 additive migration 적용 및 app SCRAM/NOBYPASSRLS role 검증
5. PostgresSaver schema 생성 후 checkpoint RLS 설치·검증
6. `RUNTIME_ARTIFACTS_JSON`을 commit SHA에 묶은 30 KiB 이하 exact manifest로 생성
7. zero-traffic Cloud Run candidate 배포, production readiness 검증. 실패 시 기존 service의 배포 전
   traffic 비율·tag를 정확히 복원하고 최초 service면 삭제한다.
8. 100% 전환, Cloud Scheduler OIDC `/tick` 설정, 실패 시 배포 전 Cloud Run traffic 비율·tag와
   Scheduler 전체 mutable 설정·ENABLED/PAUSED 상태를 정확히 복원한다. 최초 배포 실패면 새 service/job을 삭제한다.

배포자가 콘솔에서 제공해야 하는 것은 코드로 생성할 수 없는 외부 자원과 secret 값뿐이다. LAB-01은
독립 노무 전문가의 exact-target Ed25519 서명과 그 공개키가 든 trusted-key Secret Manager version이 추가로 필요하다.
구체적인 목록과 검증 명령은 `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md`가 소유한다.

## 검증 센서

| 범위 | 대표 센서 |
|---|---|
| M0.1~M0.2 | `test/integration/test_runtime_state_machine.py`, `test/security/test_model_gateway_privacy.py`, `test/integration/test_model_budget_ledger.py` |
| M0.3~M0.4 | `test/security/test_tool_gateway_policy.py`, `test/integration/test_agent_tool_execution_pg.py`, `test/security/test_checkpoint_tenant_isolation.py` |
| M0.5~M2 | `test/integration/test_agent_trace_spans.py`, `test/integration/test_runtime_trajectory_eval_canary_pg.py`, `test/integration/test_golden_shadow_runtime_pg.py`, `test/integration/test_eval_promotion_api_pg.py` |
| M3 | `test/unit/agents/test_inner_agent.py`, `test/integration/test_capability_graph.py` |
| M4 | `test/security/test_soft_memory_rls.py`, `test/security/test_soft_memory_api_security.py`, `test/integration/test_soft_memory_pg.py` |
| M5 | `test/e2e/test_mon03_deep_agent_job.py`, `test/integration/test_deep_agent_jobs_pg.py` |
| M6 | `test/unit/mcp/`, `test/unit/deploy/test_live_dependency_readiness.py`, `test/security/test_mcp_sandbox_production_boundary.py`, `test/integration/test_sandbox_outbox_dispatch_pg.py` |

최종 판정은 `ruff check .`, `mypy src`, `pytest -m security`, `pytest -m readiness`, full `pytest`,
웹 `pnpm run e2e:test`, production Docker build를 모두 실행한 결과로 기록한다. 외부 endpoint가 필요한
검증은 skip을 pass로 세지 않고 실제 rollout run URL과 smoke 결과를 별도 증거로 남긴다.

### 2026-07-13 local production preflight

| 게이트 | 결과 |
|---|---|
| lock/install/lint/type | `uv lock --check`, `uv pip check`, Ruff, mypy 230 files GREEN |
| Python | 1,594 collected; 1,586 pass + 실제 외부 credential 전용 8 skip |
| security | PostgreSQL·checkpoint RLS·AGE/pgvector·sandbox lifecycle authority 강제, 255 pass |
| readiness | 34 tests pass; fresh manifest는 독립 노무 검수 2건만 release claim 차단 |
| web/mobile | Playwright 12 pass, web+mobile typecheck, Next production build GREEN |
| image | digest-pinned Wolfi/Python 3.12 production Docker build·runtime import GREEN; Trivy OS/Python HIGH/CRITICAL 0 |
| provider | `z-ai/glm-5.2` NVIDIA live minimal inference와 usage metadata 확인 |

### 2026-07-13 GitHub `main` production preflight

- 검증 커밋: `de16c19db4cd418944f35dab5e3c16edfe1d0322`
- 실행: <https://github.com/verydeeeeplearning/storemanager/actions/runs/29256300183>
- 전체 회귀 `1,486 passed / 8 external-live skipped`, security `238 passed`, readiness `33 passed`.
- `Fresh readiness manifest gate`는 `lab01_calc_accuracy`와 `lab01_eligibility_exposure`만 정확히 차단했다.
- 해당 run에서 deploy job은 실행되지 않았다. production 배포는 별도 `workflow_dispatch`이며, 독립 노무
  검수와 production 계정 입력을 release claim으로 위조하지 않는 fail-closed 경계를 유지한다.

외부 credential live 8건과 hosted rollout은 local pass로 세지 않는다. 현재 GitHub `production`
environment에는 `GCP_PROJECT_ID`와 `GCP_REGION`만 있고 Secret은 0개이며, 로컬에는 `gcloud`와 GCP
자격증명이 없으므로 deploy 실행 증거는 아직 없다. 채팅에 노출된 NVIDIA 키는 위 smoke 이후 폐기하고
새 키만 Secret Manager에 넣는다.

## Definition of Done

- [x] M0 binding/enforcement mismatch에서 provider/adapter/effect 0
- [x] create→resume→outbox/eval까지 identity/version freeze
- [x] safe factual context와 citations를 보는 typed decision
- [x] model-selected tool/arguments가 server validation 후 real handler를 구동
- [x] success/failure `record_result`와 durable authority audit 완결
- [x] approval 전 효과 0, 승인 후 outbox/sandbox exactly once
- [x] active trajectory, server-owned golden shadow, deterministic canary/rollback
- [x] bounded LangChain middleware inner loop
- [x] consent/TTL/provenance/RLS를 갖춘 propose-only soft memory
- [x] MON-03 Deep Agents durable lifecycle
- [x] reviewed MCP와 approved-outbox remote sandbox boundary
- [x] 최종 local security/full test·web E2E·type/build·container build·HIGH/CRITICAL scan GREEN
- [ ] fresh readiness release claim GREEN (`lab01_calc_accuracy`, `lab01_eligibility_exposure` 독립 노무 검수 필요)
- [ ] 외부 production project/secret/endpoint 설정 후 GitHub deployment GREEN
