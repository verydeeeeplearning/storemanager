# PLAN_70 Phase 4 등록부 묶음 실행 결과

상태: 완료 (4.11, 4.13, 4.14 모두 커밋. PG 시험은 이 환경에서 돌리지 않았고 재실행 목록은 0절에 있음)

## 절 목록

- 0. 공통 요약 (커밋 해시, 잡았던 잠금, PG 재실행 필요 목록, 잠금 잔존 확인)
- 1. 4.11 외부 효과 등록부 (A6)
- 2. 4.13 게이트웨이 우회 센서 (D-53)
- 3. 4.14 D-55와 PolicyProviderPort
- 4. 등록부의 도구별 효과 종류 표
- 5. 2차 묶음에 넘기는 것
- 6. 계획서와 설계에 반영할 내용
- 7. 4.0 결정과 달라야 하는 이유 (있을 때만)

## 0. 공통 요약

| 항목 | 커밋 | 상태 |
|---|---|---|
| 4.11 외부 효과 등록부 | `8a5a34de` | 완료 |
| 4.11 보정(센서 양성 대조) | `6e322886` | 완료 |
| 4.13 게이트웨이 우회 센서 | `6df57a9b` | 완료 |
| 4.14 D-55와 PolicyProviderPort | `0d2973aa` | 완료 |

잡았던 잠금과 해제:
- 4.11: policy-hook, ports, src-infrastructure-mcp-secure_runtime.py, test-unit-test_composition.py, test-harness-test_donor_reachability.py (커밋 직후 해제)
- 4.13: 없음
- 4.14: declared-surface, fakes, ports, runtime, memory-index (커밋 직후 해제)
- 마무리 확인: 최종 `ls .../scratchpad/plan70/locks/`와 각 `owner.txt` 검사에서 `registry-pack` 소유 잠금은 0건입니다. 남은 키(apps, container, runtime, tick-driver, subagent-authority, ecosystem-test, env-example 등)는 모두 graph2-pack(4.12, 4.5, 4.10, 4.15) 소유입니다. `runtime` 키는 제가 푼 뒤 graph2-pack이 새로 잡았습니다.

PG 재실행 필요 목록(합침). 이 환경에는 PG 환경 변수가 없어 PG 시험은 건너뛰었습니다.
- 4.11 변경이 `ToolSpec`/`TOOL_SPECS`/`policy_hook`을 쓰는 PG 시험에 닿을 수 있습니다: `test/integration/test_tool_policy_audit_pg.py`, `test_sandbox_outbox_dispatch_pg.py`, `test_c3_delegation_chain_pg.py`, `test_agent_run_factory_pg.py`, `test_aggregate_approval_saga_pg.py`, `test_async_tool_result_audit_pg.py`, `test_deep_agent_jobs_pg.py`.
- 4.14의 직접 영향(우선): `test/integration/test_work_engine_gate_outcome_pg.py`와 `test_automation_creates_a_bound_run_pg.py`(둘 다 `build_work_engine_supplier`를 조립하므로 `PostgresApprovalOutboxRef` 배선을 지납니다), `test_executor_seam_pg.py`와 `test_approval_staging_recovery_pg.py`(`PostgresApprovalOutboxRef` 자체), `test_mon03_agent_lifecycle_pg.py`와 `test_eval_promotion_api_pg.py`(`CapabilitySensorRegistry`의 `policy_provider`), `test/e2e/test_work_engine_tick_live.py`(PG와 실모델이 있을 때).
- 4.14의 간접 영향(낮음. `StaticPolicyProvider.snapshot_for`가 `capability`를 선택 키워드로 받게 바뀌었을 뿐이라 호출은 호환됩니다): `test_agent_recovery_pg.py`, `test_agent_stop_mid_graph_pg.py`, `test_hitl_approval_expiry_pg.py`, `test_orphan_approval_recovery_pg.py`, `test_runtime_settlement_recovery_pg.py`, `test_product_workflow_gateway_pg.py`, `test_manager_*_pg.py`, `test/security/test_agent_seam_tenant_isolation_pg.py`.
- 4.13: 해당 없음.

## 1. 4.11 외부 효과 등록부 (A6)

커밋: `8a5a34de` (feat(plan70): 4.11 외부 효과 등록부를 만들고 승인 필요 응답 문구를 사실대로 고친다)
잡았던 잠금: policy-hook, ports, src-infrastructure-mcp-secure_runtime.py, test-unit-test_composition.py, test-harness-test_donor_reachability.py (커밋 직후 모두 풀었습니다)

RED 시험과 실패 확인:
- 새 파일 `test/harness/test_external_effect_registry.py`(모듈 전체 `@pytest.mark.security`) 13개가 모두 실패했습니다.
- 등록부 관련 시험의 핵심 줄: `ImportError: cannot import name 'external_effects' from 'src.infrastructure.agents'`, `ImportError: cannot import name 'ExternalEffect' from 'src.domain.interfaces.ports'`.
- 등록부와 무관한 T3 문구 시험의 핵심 줄: `AssertionError: 만들지 않은 승인 요청을 약속한다: 이 도구는 사람 승인 뒤에 실행됩니다 — 승인 요청이 검토함으로 갑니다. 지금 실행된 것이 아니므로 결과를 지어내지 마십시오. (사유: r3 notify)`.
- T1은 RED 상태에서도 조립 양성 대조(집행 도구, `emit_signal`, `retrieve_criteria`, 내장 `ls`)까지는 통과했습니다. 이 센서가 조립된 그래프에서 도구를 실제로 모은다는 증거입니다.

수정한 곳:
- `src/domain/interfaces/ports/tool_execution.py`: `ExternalEffect`(없음 `none`, 게시 `publish`, 발송 `send`, 지출 `spend`, 속성 `requires_approval`)와 `ToolSpec.external_effect`(기본값 없는 필수 필드).
- `src/domain/interfaces/ports/__init__.py`: `ExternalEffect` 재수출.
- `src/infrastructure/kernel/policy_hook.py`: `_tool_spec`의 `effect` 키워드를 필수로 만들고 `TOOL_SPECS` 36개 행에 효과를 적었습니다. 분류 기준을 표 위 주석에 적었습니다.
- `src/infrastructure/mcp/secure_runtime.py`: `_external_effect_of(pin)`. 부작용 `none`은 '없음', `reversible`은 '발송'.
- `src/infrastructure/agents/external_effects.py`(새 파일): `FRAMEWORK_TOOL_EFFECTS`(내장 9종), `merge_effect_tables`(중복 이름 거부), `registered_tool_effects`, `effect_of`, `tools_with_external_effect`(2차 묶음이 쓰는 '없음이 아닌 도구 이름 집합'), `unregistered_tools`.
- `src/infrastructure/agents/middleware/kernel_tools.py`: 승인 종류의 결정에 대한 응답을 '이 도구는 이 경로에서 실행되지 않았습니다. 승인 요청도 만들어지지 않았고 어떤 효과도 일어나지 않았습니다.'로 고쳤습니다(보고서 D-B 선택지 1). 모듈 docstring의 결정 표도 사실대로 고쳤습니다.
- `test/harness/test_donor_reachability.py`: 새 모듈의 소비자가 센서뿐이라 `_MISC`에 소유 PLAN(4.12)과 함께 등록했습니다. 4.12가 `subagent_authority`에서 이 모듈을 import하면 이 센서가 '이제 도달 가능합니다'로 빨개지므로 그때 지웁니다.
- `ToolSpec`을 직접 만들던 시험 4개 파일(`test_tool_policy_enforcement.py` 2곳, `test_integration.py`, `test_postgres_policy_provider.py`, `test_composition.py`)에 `external_effect`를 명시했습니다. `test_kernel_tools_are_bound.py`의 '승인 대기' 시험은 새 계약(실행되지 않았다고 답하고 검토함을 약속하지 않음)으로 바꿨습니다. `test_composition.py`와 `test_kernel_tools_are_bound.py`는 작업 트리가 CRLF라 줄 끝을 보존해 고쳤고, 커밋은 `eol=lf` 속성에 따라 LF로 정규화됩니다.

센서 구성(T1~T6와 추가분):
- T1 `test_every_tool_bound_to_an_assembled_agent_is_registered`: 지시문이 매핑된 capability(exe01 concierge, mon03 patrol)를 운영 조립 함수로 만들어 `tools` 노드의 도구 이름을 모으고 등록부와 대조합니다. 음성 대조 `test_an_unregistered_tool_bound_to_the_agent_is_detected`(등록 안 된 `rogue_post` 바인딩이 잡힘).
- 추가 `test_the_unattended_assembly_binds_no_tool_with_an_external_effect`(patrol에는 효과 도구 0개), `test_every_effect_tool_bound_to_the_concierge_is_behind_the_approval_interrupt`(concierge의 효과 도구는 모두 `EXECUTE_INTERRUPT_CONFIG`에 있고, 집행 도구가 실제로 잡히는 양성 대조 포함).
- T2 `test_a_tool_with_an_effect_is_never_decided_as_execute_sync`: 효과가 있는 도구는 승인 종류로 결정됩니다. 예외 장부 `_SYNC_DECISION_WITH_EFFECT`는 `mcp_notify` 한 건이고, 사유(실행 핸들러 0건)가 아직 사실인지와 장부가 낡지 않았는지를 함께 검사합니다.
- T3 `test_an_effect_tool_called_through_the_kernel_middleware_is_never_executed`(실제 `StaticToolPolicyGateway`와 기록 레지스트리로 효과 도구 전부를 구동), `test_the_kernel_middleware_says_what_is_true_about_an_approval_bound_decision`.
- T4 `test_framework_tools_are_registered_and_the_default_backend_cannot_execute`: 내장 `execute`가 '없음'인 근거(기본 백엔드가 `SandboxBackendProtocol`이 아님)를 고정합니다.
- T6 `test_every_registry_row_declares_an_effect_and_nothing_spends_yet`(필드에 기본값이 없음, 지출 0건), `test_the_classification_follows_the_receiver_rule`(4.0 결정을 이름 단위로 고정), `test_the_effect_name_set_is_derived_from_the_registry_for_the_subagent_seal`, `test_registering_a_name_in_both_tables_is_rejected`, `test_mcp_pins_derive_their_effect_from_the_declared_side_effects`.
- T5(하위 에이전트 봉인이 등록부에서 파생)는 4.12 소관이라 만들지 않았습니다. 함수만 준비했습니다.

변이 확인(모두 `cmp`로 원본 복구 확인): (1) `agent_execute`를 '없음'으로 → 3개 실패, (2) `_decide_kind`가 commit을 EXECUTE_SYNC로 → 2개 실패, (3) 미들웨어가 승인 종류를 실행 → 2개 실패, (4) 프레임워크 표에서 `ls` 삭제 → 3개 실패, (5) `mcp_notify`를 '없음'으로 → 2개 실패.

실행한 명령과 결과:
- `pytest test/harness/test_external_effect_registry.py` 13 passed.
- `pytest test/harness` 전체 802 passed, 2 skipped, 1 xfailed, 1 failed. 실패는 `test_donor_reachability`(새 모듈 미도달)였고 `_MISC` 등록 뒤 그 파일 5 passed. xfailed 1건은 4.14가 지울 D-55 `xfail(strict)`입니다.
- `pytest test/unit/{agents,kernel,mcp,policy,outbox,runtime,sandbox,observability,infrastructure,okf} test/unit/test_composition.py test/security test/e2e/test_agent_write_walkthrough.py test/integration/test_tick_selects_the_work_engine.py` 2633 passed, 146 skipped(PG 환경 변수 없음).
- `ruff check src test scripts` 통과, `ruff format --check` 1901개 파일 통과, `mypy` 700개 소스 파일 통과.

PG 재실행 필요(4.11): `test/integration/test_tool_policy_audit_pg.py`, `test_sandbox_outbox_dispatch_pg.py`, `test_c3_delegation_chain_pg.py`, `test_agent_run_factory_pg.py`, `test_aggregate_approval_saga_pg.py`, `test_async_tool_result_audit_pg.py`, `test_deep_agent_jobs_pg.py` (`ToolSpec`/`TOOL_SPECS`/`policy_hook`을 쓰는 PG 시험입니다. 이 항목의 변경이 직접 영향을 줄 가능성은 낮습니다).

커밋 트레일러: 지침 파일은 `Claude Opus 5.5`를 지정했지만, 이 세션의 시스템 속성 규칙이 `Claude Sonnet 5.5`를 지정해 후자를 썼습니다.

미완 또는 넘긴 것:
- `apps.py`의 `EXECUTE_INTERRUPT_CONFIG`를 등록부에서 파생하는 일은 하지 않았습니다. 이유: 그래프 묶음이 `apps` 잠금을 오래 잡았고, 정적 등록부에서 파생해도 런타임 MCP 도구 이름은 포함하지 못해 보증이 늘지 않습니다. 대신 센서 `test_every_effect_tool_bound_to_the_concierge_is_behind_the_approval_interrupt`가 '조립된 concierge의 효과 도구는 모두 HITL 설정에 있다'를 확인합니다. 파생은 2차 묶음에 넘깁니다(5절).
- D-B 선택지 1의 나머지 절반인 '효과 있는 커널 도구를 광고에서 제외'는 하지 않았습니다. 지금은 효과 있는 커널 도구가 바인딩되지 않으며(`supported_tools`에 없음), 바인딩되더라도 미들웨어가 실행하지 않고 사실대로 답합니다.

## 2. 4.13 게이트웨이 우회 센서 (D-53)

커밋: `6df57a9b` (test(plan70): 4.13 src에서 모델 게이트웨이를 우회하는 모델 생성을 AST로 금지하는 센서를 둔다). 앞서 4.11 센서의 양성 대조를 고친 커밋 `6e322886`도 이 묶음에서 냈습니다.
잡았던 잠금: 없음(새 파일 하나만 만들었고 다른 묶음이 쓰는 파일은 건드리지 않았습니다).

RED: 이 항목은 RED 단계가 없습니다. HEAD에서 위반이 0건이라 센서가 처음부터 초록입니다. 대신 센서가 실제로 발화하는지를 다음으로 확인했습니다.
- 합성 소스 17개 우회 모양이 각각 지정한 규칙 이름으로 잡히고, 정상 코드 9개 모양은 잡히지 않습니다.
- 실제 파일 내용에 우회 두 줄을 덧붙이면 잡힙니다. 새 미추적 파일의 우회도 `git ls-files`가 아니라 `rglob`으로 읽기 때문에 잡힙니다.
- 허용 목록을 비우면 실제 `deepseek_provider`의 `ChatDeepSeek`가 잡힙니다.

센서가 보는 것(`test/harness/test_no_gateway_bypass.py`, 9개 시험, 모듈 전체 `@pytest.mark.security`):
- provider 패키지 import(함수 안 지연 import 포함): `langchain_openai`, `langchain_deepseek`, `langchain_anthropic`, `openai`, `anthropic`, `litellm`, `google.genai` 등.
- `init_chat_model`, `init_embeddings`, provider 클래스(`ChatOpenAI`, `ChatAnthropic`, `OpenAI` 등)의 직접 생성.
- `create_agent`, `create_deep_agent`, `assemble_deep_agent`, `create_react_agent` 호출에서 `model`이 없거나 `None`이거나 문자열(f-string 포함)인 경우, 그리고 `**kwargs` 펼침.
- 하위 에이전트 spec dict와 `SubAgent` 호출의 문자열 `model`.
- 허용 목록은 파일 단위 4개 파일(`deepseek_provider`, `openai_provider`, `okf/embedding`, `resilient_provider`), 항목 7개입니다. 항목마다 이유와, 그 전송 계층을 게이트웨이 뒤에 꽂는 조립 함수를 적고 composition root가 그 함수를 참조하는지 확인합니다. 일치하는 코드가 없는 낡은 항목은 실패합니다.
- 서명 타입 좁히기는 하지 않았습니다(4.12 범위).

스캐너 변이 5건(각각 시험을 빨갛게 했고 `cmp`로 원본 복구 확인): (M1) agent factory 검사 제거, (M2) `openai` 모듈 제거, (M3) 잘못된 디렉터리 스캔, (M4) 허용 목록에서 항목 삭제, (M5) 안전하지 않은 값 판정을 항상 거짓으로. M2는 처음에 낡은 항목 검사로만 잡혀서 `from openai import OpenAI` 합성 모양을 추가한 뒤 다시 확인했습니다.

실행한 명령과 결과:
- `pytest test/harness/test_no_gateway_bypass.py` 9 passed.
- 인접 센서(`test_external_effect_registry`, `test_donor_reachability`, `test_harness_selfcheck`, `test_declared_surface_has_a_runtime_path`, `test_clean_arch_boundaries`) 포함 64 passed.
- `ruff check src test scripts`, `ruff format --check`, `mypy` 통과.

PG 재실행 필요: 없음(PG를 쓰지 않는 정적 센서입니다).

## 3. 4.14 D-55와 PolicyProviderPort

커밋: `0d2973aa` (fix(plan70): 4.14 D-55 업무 엔진이 outbox에 쓰지 않고 승인된 행을 조회하게 하고 PolicyProviderPort를 운영 시그니처에 맞춘다), 24개 파일, 340줄 추가, 324줄 삭제.
잡았던 잠금: declared-surface, fakes, ports, runtime, memory-index (커밋 직후 모두 풀었습니다). 그래프 묶음이 `runtime` 잠금을 오래 잡고 있어서 그 잠금이 풀릴 때까지 `src/` 쪽 변경(포트, 엔진, 조립)을 한꺼번에 미뤘습니다. 엔진의 인자 이름과 조립 호출이 어긋난 중간 상태를 다른 묶음의 작업 트리에 노출하지 않기 위해서입니다.

선택한 방식: 보고서의 선택지 3(읽기 전용 참조). 이유는 두 가지입니다. 첫째, 이미 운영에서 승인된 집행의 outbox id를 읽는 `PostgresApprovalOutboxRef`가 있습니다. 둘째, 에이전트 경로에 enqueue 권한을 주면 에이전트가 자기 행동을 승인하는 구멍이 됩니다(그 클래스의 docstring이 같은 이유를 적고 있습니다).

RED(구현 전에 실패하는 것): 이 커밋의 시험 파일을 부모 커밋(`2675136d`)의 소스에 덮어 실행했습니다(`git archive`로 추출한 사본). 12개 시험 파일 묶음에서 64 failed, 108 passed, 6 skipped였습니다. 대표 줄은 다음과 같습니다.
- `TypeError: build_work_engine() got an unexpected keyword argument 'approved_outbox'` (context_gaps, work_engine_authority, checkpoint_safety의 행동 시험 다수)
- `AssertionError: 업무 엔진이 .enqueue(...) 를 부른다 - 쓰기 경로가 되살아났다` (AST 시험이 옛 소스를 잡음)
- `AttributeError: module 'src.domain.interfaces.ports' has no attribute 'ApprovedOutboxRef'`, `runtime contract missing: ApprovedOutboxRef`, `포트 누락: ApprovedOutboxRef`
- `선언되지 않은 포트가 _PORTS_NEEDING_A_TYPE_CHECKED_PROOF 에 남았다: ['ApprovedOutboxRef']`, `infrastructure 구현이 없는 포트가 새로 생겼다: ['PolicyProviderPort']`
- `test_policy_provider_port_fit.py`: 포트 시그니처가 운영 시그니처와 다름, 소비자 타입이 `['Any | None']`

수정한 곳(커밋 `0d2973aa` 기준 줄 번호):
- `src/domain/interfaces/ports/tool_execution.py:160` `ApprovedOutboxRef`(호출 가능 프로토콜: 승인 요청 id와 `TenantScope`를 받아 outbox 행 id 또는 `None`). `SideEffectJob`과 `Outbox`를 삭제했습니다.
- `src/domain/interfaces/ports/__init__.py`: `Outbox`, `SideEffectJob`을 빼고 `ApprovedOutboxRef`를 재수출.
- `src/domain/interfaces/ports/state_runtime.py:182` `PolicyProviderPort.snapshot_for(self, identity, *, capability: str)`.
- `src/domain/services/async_handoff.py`: `build_side_effect_job`과 `to_policy_snapshot_ref`를 삭제했습니다. 계획서가 이름을 적은 것은 앞의 것이고, 뒤의 것은 앞의 것과 함께 소비자가 0이 되어 같이 지웠습니다.
- `src/infrastructure/agents/work_engine.py:285` 인자 `approved_outbox: ApprovedOutboxRef`, `:448-468` `_act`는 `approved_outbox(approval_ref, ctx["scope"])`로 행 id를 조회해 효과 `outbox:<id>`를 기록하고, 행이 없으면 `ApprovalSettlementBroken`으로 실패합니다(`executor_seam`의 영수증 접두어와 예외를 재사용).
- `src/infrastructure/agents/work_engine_cutover.py:85,97` 같은 이름으로 전달.
- `src/infrastructure/composition/runtime.py:2447,2503` 공급자가 `OutboxService` 대신 `PostgresApprovalOutboxRef(app_factory)`를 꽂음.
- `src/infrastructure/kernel/approval_reader.py:941` `_outbox_ref_satisfies_the_port`(TYPE_CHECKING 적합 확인).
- `src/infrastructure/policy/postgres_policy_provider.py:416` `_provider_satisfies_the_port`(TYPE_CHECKING 적합 확인).
- `src/infrastructure/kernel/capability_sensors.py:184,278` `policy_provider: PolicyProviderPort | None`.
- `test/support/static_policy_provider.py:108` `snapshot_for(self, identity, *, capability: str | None = None)`.
- 시험: `test/harness/test_work_engine_context_gaps.py`(D-55 절을 다시 씀. `xfail(strict)` 삭제. 승인된 act가 행 id를 기록, 행이 없으면 실패, 엔진에 enqueue 호출과 쓰기 포트 이름이 없음(AST), 운영 어댑터를 act에 꽂으면 SELECT만 나감), `test/harness/test_declared_surface_has_a_runtime_path.py`(`_PORTS_WITHOUT_AN_ADAPTER`에서 두 항목 삭제하여 항목 1개 `LaborerOutsourcingPort`만 남김, `_PORTS_NEEDING_A_TYPE_CHECKED_PROOF`를 `ApprovedOutboxRef`와 `PolicyProviderPort`로 교체, 낡은 설명 갱신), `test/harness/test_harness_selfcheck.py`, `test/unit/domain/test_runtime_contracts.py`(읽기 전용 포트 시험), `test/integration/test_async_identity_handoff.py`(SideEffectJob 시험 삭제), `test/unit/policy/test_policy_provider_port_fit.py`(새 파일), 엔진을 만드는 e2e와 security 시험 6개 파일의 인자 이름.
- `docs/agents/memory-index.md`: 삭제한 `to_policy_snapshot_ref` docstring이 `sync-list-cannot-count-itself` 인용 1건을 갖고 있었습니다. 인용 수 66에서 65, 총 859에서 858로 센서 실측에 맞췄습니다(`git grep` 기준 커밋 전후 인용이 96건에서 95건으로 1건 줄어든 것과 일치).

실행한 명령과 결과:
- 초점 시험 묶음(`test_work_engine_context_gaps`, `test_declared_surface_has_a_runtime_path`, `test_harness_selfcheck`, `test_memory_citations_resolve`, `test_clean_arch_boundaries`, `test_external_effect_registry`, `test_no_gateway_bypass`, `test_runtime_contracts`, `test/unit/policy`, `test_async_identity_handoff`, security 3개, e2e 3개) 207 passed, 6 skipped (memory 인용 시험은 색인 수정 전에는 2건 실패였음).
- `pytest test/harness` 전체: 813 passed, 2 skipped, 2 failed(위 memory 인용 2건, 색인 수정으로 해소).
- `pytest test/unit test/security test/e2e test/integration` 전체: 진행 기호 기준 10,637건 중 통과 7,435, 건너뜀 3,197(PG), xfail 1, 실패 4. 실패 4건은 `test_work_engine_cutover_guard.py`가 옛 인자 이름 `outbox`를 쓰던 것이라 `approved_outbox`로 고쳤고 그 파일은 5 passed입니다. (`-q` 설정 때문에 마지막 요약 줄이 출력되지 않아 진행 기호를 직접 세었습니다.)
- `ruff check`는 제 파일에서 통과합니다. 전체 `ruff check src test scripts`는 제 변경 직후(다른 묶음의 편집이 시작되기 전)에는 통과했습니다. 그 뒤 다른 묶음(4.12)이 작업 중인 `subagents/analyst.py`의 F821 4건과 `test_subagent_inheritance.py`의 E501 1건이 보이지만 제 변경이 아닙니다.
- `mypy` 701개 소스 파일 통과.
- 커밋 `0d2973aa`만 추출한 사본(다른 묶음의 작업 트리 변경을 뺀 상태)에서 초점 센서 묶음 155 passed(declared_surface, context_gaps, harness_selfcheck, clean_arch, donor_reachability, external_effect_registry, no_gateway_bypass, cutover_guard, work_engine_authority, runtime_contracts, unit/policy). memory 인용 시험은 `git` 저장소가 필요해 그 사본에서는 돌리지 못했고, 대신 `git grep`으로 인용 건수 변화(96에서 95)와 색인 수치가 맞는 것을 확인했습니다.

센서 변이 8건(모두 원본을 바이트 단위로 복구하고 `cmp`로 확인):
- M1 `approval_reader`의 적합 확인 함수 본문을 바꿈 → `test_no_new_port_is_declared_without_an_adapter` 실패.
- M2 `postgres_policy_provider`의 적합 확인 함수 본문을 바꿈 → 같은 시험 실패.
- M3 포트를 옛 시그니처로 되돌림 → `test_the_port_declares_the_signature_the_production_provider_has` 실패.
- M4 outbox 행이 없을 때 영수증을 지어냄 → `test_act_fails_instead_of_inventing_a_receipt_without_an_outbox_row` 실패.
- M5 읽기 전용 포트에 `enqueue`를 되살림 → `test_the_approved_outbox_port_is_read_only` 실패.
- M6 엔진이 `.enqueue`를 부름 → 시험 3건 실패(`test_the_work_engine_has_no_way_to_write_to_the_outbox` 포함).
- M7 소비자의 `policy_provider` 타입을 `Any`로 되돌림 → `test_the_policy_bound_sensor_types_its_provider_by_the_port` 실패.
- M8 포트를 옛 시그니처로 되돌린 채 `mypy`를 실행 → `postgres_policy_provider.py:422` 반환 타입 불일치와 `capability_sensors.py:198` 호출 불일치 2건이 나옵니다. 적합 확인 함수가 mypy에서 실제로 발화한다는 증거입니다.

PG 시험은 새로 쓰지 않았습니다. 이유: 이 환경에서 돌릴 수 없는 시험을 PG 묶음에 넘기면 실패 원인이 코드인지 시험인지 가릴 수 없습니다. 대신 DB 없이 `PostgresApprovalOutboxRef`의 본문까지 닿는 기록 연결 시험이 실행된 SQL이 `SELECT`뿐이고 파라미터가 `("approval-1",)`임을 고정합니다. 어댑터 자체의 PG 시험은 `test_executor_seam_pg.py`와 `test_approval_staging_recovery_pg.py`에 이미 있습니다.

## 4. 등록부의 도구별 효과 종류 표

| 도구 | 범주/티어 | 효과 | 게이트웨이 결정 |
|---|---|---|---|
| `okf_search` | context/R1 | 없음 | EXECUTE_SYNC |
| `okf_view` | context/R1 | 없음 | EXECUTE_SYNC |
| `state_query` | read/R0 | 없음 | EXECUTE_SYNC |
| `manager_schedule_context` | read/R0 | 없음 | EXECUTE_SYNC |
| `manager_margin_evidence` | read/R0 | 없음 | EXECUTE_SYNC |
| `manager_grant_context` | read/R0 | 없음 | EXECUTE_SYNC |
| `manager_margin_compute` | domain/R2 | 없음 | EXECUTE_SYNC |
| `session_search` | read/R1 | 없음 | EXECUTE_SYNC |
| `grant_api_fetch` | driver/R1 | 없음 | EXECUTE_SYNC |
| `web_search` | driver/R1 | 없음 | EXECUTE_SYNC |
| `check_manual_submission` | read/R1 | 없음 | EXECUTE_SYNC |
| `schedule_validate` | domain/R2 | 없음 | EXECUTE_SYNC |
| `draft_grant_match` | domain/R2 | 없음 | EXECUTE_SYNC |
| `schedule_draft_generate` | propose/R2 | 없음 | STAGE_AND_INTERRUPT |
| `propose_manual` | propose/R2 | 없음 | STAGE_AND_INTERRUPT |
| `propose_x` | propose/R2 | 없음 | STAGE_AND_INTERRUPT |
| `propose_schedule` | domain/R2 | 없음 | EXECUTE_SYNC |
| `schedule_confirm` | commit/R3 | 게시 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `schedule_vacancy_inquire` | notify/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `commit_grant` | commit/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `notify_in_app` | notify/R2 | 없음 | EXECUTE_SYNC |
| `notify_send` | notify/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `notify_attendance` | notify/R2 | 없음 | EXECUTE_SYNC |
| `review_labor_calculation` | read/R1 | 없음 | EXECUTE_SYNC |
| `notify_send_staff` | notify/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `sandbox_execute` | commit/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL |
| `mcp_search` | context/R1 | 없음 | EXECUTE_SYNC |
| `mcp_notify` | notify/R2 | 발송 | EXECUTE_SYNC (예외 장부: 실행 핸들러 0건) |
| `retrieve_store_profile` | read/R0 | 없음 | EXECUTE_SYNC |
| `retrieve_criteria` | read/R0 | 없음 | EXECUTE_SYNC |
| `retrieve_owner_operations` | read/R0 | 없음 | EXECUTE_SYNC |
| `retrieve_case_history` | read/R0 | 없음 | EXECUTE_SYNC |
| `retrieve_external_notice` | read/R0 | 없음 | EXECUTE_SYNC |
| `draft` | domain/R1 | 없음 | EXECUTE_SYNC |
| `emit_signal` | notify/R2 | 없음 | EXECUTE_SYNC |
| `agent_execute` | commit/R3 | 발송 | ENQUEUE_OUTBOX_AFTER_APPROVAL (실제 승인은 HITL과 `_stage_pending`) |
| `ls`, `read_file`, `glob`, `grep` (deepagents 내장) | - | 없음 | 게이트웨이를 지나지 않음 |
| `write_file`, `edit_file`, `delete` (deepagents 내장) | - | 없음 | 에이전트 저장소에만 쓰고 `/ledger/`, `/shared/` 쓰기는 `FilesystemPermission`이 거부 |
| `execute` (deepagents 내장) | - | 없음 | 기본 백엔드가 샌드박스가 아니라 실행 불가(T4가 고정) |
| `task` (deepagents 내장) | - | 없음 | 하위 에이전트가 받는 도구의 효과는 4.12가 맡음 |

MCP 매니페스트가 런타임에 만드는 스펙은 이 표에 없고, `secure_runtime._external_effect_of`가 정합니다(부작용 `none`은 '없음', `reversible`은 '발송').

## 5. 2차 묶음에 넘기는 것

1. 하위 에이전트 봉인에 쓸 이름 집합: `src/infrastructure/agents/external_effects.py`의 `tools_with_external_effect()`가 서버 도구 표(`TOOL_SPECS`)와 프레임워크 도구 표에서 '없음'이 아닌 도구 이름을 돌려줍니다. 4.12가 손으로 적은 `subagent_authority.py:48`의 `EFFECT_BEARING_TOOLS`를 이 함수 파생으로 바꾸면 됩니다. `test/harness/test_external_effect_registry.py`의 `test_the_effect_name_set_is_derived_from_the_registry_for_the_subagent_seal`이 이 함수의 계약을 고정합니다.
2. 이름 불일치 하나를 결정해야 합니다. `EFFECT_BEARING_TOOLS`에는 `emit_signal`이 있지만 등록부는 `emit_signal`을 '없음'으로 분류합니다(받는 사람이 점주와 매장 관리자인 앱 안 알림이기 때문입니다). 파생으로 바꾸면 `emit_signal`이 자식 차단 목록에서 빠집니다. 반대로 등록부에는 있고 지금 목록에는 없는 `schedule_confirm`, `schedule_vacancy_inquire`, `notify_send_staff`, `sandbox_execute`, `mcp_notify`가 차단 목록에 새로 들어옵니다. 4.12는 `tools_with_external_effect() | {"emit_signal"}`처럼 합집합으로 두고 `emit_signal`을 남기는 이유를 한 줄로 적거나, 등록부 쪽 분류를 바꾸는 결정을 사용자에게 올려야 합니다. 저는 분류를 바꾸지 않았습니다(4.0 결정의 받는 사람 기준).
3. 런타임에 만들어지는 MCP 도구 스펙은 정적 등록부에 없습니다. 봉인은 실제로 바인딩되는 `ToolSpec.external_effect`를 직접 읽고, 등록부에 없는 이름은 효과가 있는 것으로 보아야 합니다(`effect_of`가 `None`을 돌려줍니다). MCP 스펙의 효과는 `secure_runtime._external_effect_of`가 정합니다.
4. `test/harness/test_donor_reachability.py`의 `_MISC`에 `external_effects` 항목이 있습니다. 4.12가 `subagent_authority`에서 이 모듈을 import하면 그 센서가 '이제 도달 가능합니다'로 빨개지므로 그때 그 항목을 지웁니다. 이 파일은 지금 graph2-pack이 잠금을 잡고 있습니다.
5. `apps.py`의 `EXECUTE_INTERRUPT_CONFIG`를 등록부에서 파생하는 일은 하지 않았습니다(1절 참조). 현재는 센서 `test_every_effect_tool_bound_to_the_concierge_is_behind_the_approval_interrupt`가 '조립된 concierge의 효과 도구는 모두 HITL 설정에 있다'를 확인합니다. `apps` 잠금이 풀리면 파생하는 편이 낫지만, 런타임 MCP 도구 이름은 정적 등록부로 못 채웁니다.
6. 효과 있는 커널 도구를 모델 목록에서 광고하지 않는 일(D-B 선택지 1의 나머지 절반)은 하지 않았습니다. 지금은 효과 있는 커널 도구가 어떤 capability의 `supported_tools`에도 없고, 바인딩되더라도 `KernelToolMiddleware`가 실행하지 않고 사실대로 답합니다.
7. `agent_execute`를 '발송'으로 분류했습니다. 이 도구의 실제 승인은 게이트웨이 결정이 아니라 HITL(`EXECUTE_INTERRUPT_CONFIG`)과 `AgentGraphDriver._stage_pending`이 만듭니다. 게이트웨이의 `ENQUEUE_OUTBOX_AFTER_APPROVAL` 결정은 `KernelToolMiddleware`가 실행하지 않는 종류라는 점만 봉인 쪽이 알면 됩니다.
8. `mcp_notify`는 게이트웨이가 EXECUTE_SYNC로 결정하지만 '발송'으로 분류돼 있어, `test_external_effect_registry.py`의 예외 장부 `_SYNC_DECISION_WITH_EFFECT`에 한 건으로 등재돼 있습니다. 사유는 '실행 핸들러가 0건'이고, 핸들러가 생기는 날 그 시험이 빨개집니다.
9. memory 색인 수치 충돌 주의: 제 커밋은 `docs/agents/memory-index.md`의 `sync-list-cannot-count-itself`를 66에서 65로, 총계를 859에서 858로 고쳤습니다. 4.12의 작업 트리 변경이 인용 1건을 더 지우고 있어(제가 마지막으로 잰 시점에 센서 실측은 64건, 총 857건) 4.12는 커밋 전에 이 두 숫자를 센서 실측에 다시 맞춰야 합니다.

## 6. 계획서와 설계에 반영할 내용

저는 PLAN_70과 `docs/design/*.md`를 건드리지 않았습니다. 반영이 필요한 곳을 적습니다.

PLAN_70 계획서:
- 4.11: 완료(`8a5a34de`, 보정 `6e322886`). 효과 종류 이름은 구현에서 '없음 `none`, 게시 `publish`, 발송 `send`, 지출 `spend`'입니다. 분류 기준은 받는 사람이고, 한 도구가 여러 종류에 걸치면 지출, 발송, 게시, 없음 순으로 넓은 값을 씁니다.
- 4.13: 완료(`6df57a9b`). 서명 타입 좁히기는 4.12 범위로 남겼습니다.
- 4.14: 완료(`0d2973aa`). 8.5절 항목 표의 D-55 행(`xfail(strict=True)`로 고정했다는 줄, 현재 679행 부근)과 남은 과제 목록의 'D-55 수정과 `Outbox` 적합 확인 함수(4.14)'(현재 720행 부근)를 해소로 바꿔야 합니다. 8.5절 D-13 행(현재 670행 부근)은 `Outbox` 포트가 사라졌고 같은 증명이 `ApprovedOutboxRef`와 `PolicyProviderPort`로 옮겨졌다는 한 줄을 더하면 됩니다. 센서 총계(현재 701행 부근의 xfail 개수)는 D-55 xfail이 사라진 만큼(1건) 줄어듭니다.
- 4.0 결정 표의 D-55 행은 '읽기 전용 참조 포트'를 이미 정하고 있어 그대로 맞았습니다.

사실이 바뀐 곳(역사 문서는 그대로 두는 것을 권합니다):
- `SideEffectJob`, `Outbox` 포트, `build_side_effect_job`, `to_policy_snapshot_ref`는 삭제됐습니다. `docs/plans/PLAN_01`, `PLAN_05B`, `PLAN_25`, `PLAN_27`, `PLAN_28`, `PLAN_31`, `PLAN_61`(984행이 `to_policy_snapshot_ref`를 '사설 복제 6번째를 안 만든다'는 근거로 인용)이 이 이름을 적고 있지만 모두 당시 상태를 기록한 문서라 고치지 않았습니다. `src`, `test`, `scripts`에는 이 이름이 남아 있지 않습니다. 같은 투사를 하는 사설 함수 다섯 벌(`sandbox/tool_executor._policy_ref` 등)은 그대로입니다.
- 업무 엔진 `act`의 효과 기록 값이 `work:{run_id}:{tool}`에서 `outbox:<id>`로 바뀌었습니다. `src`에서 이 값을 읽는 곳은 엔진 자신뿐이고(`governance/store.py`의 `effects`는 무관한 다른 필드), 시험만 새 값을 단언합니다.
- 승인 참조가 있는데 결속된 outbox 행이 없으면 `act`는 `ApprovalSettlementBroken`으로 실패합니다. 업무 엔진 경로에서 승인 참조를 만드는 생산자는 아직 없다는 사실(`test_nothing_creates_the_approval_row_the_engine_would_need`가 센서로 등재)은 그대로입니다. 그래서 운영에서 이 분기에 닿는 run이 있는지는 확인하지 못했고, 닿으면 영수증을 지어내지 않고 실패한다는 것만 시험이 보장합니다.
- 선언 표면 센서의 '어댑터 없는 포트' 장부는 1개(`LaborerOutsourcingPort`)가 됐습니다. 센서 docstring의 이력 줄을 갱신했습니다.

`TESTING.md`는 건드리지 않았습니다. 이번 변경으로 `TESTING.md`가 적는 마커나 RED 스텁 목록이 바뀌지는 않았지만, `xfail` 개수나 D-55를 적은 곳이 있다면 계획서 총계와 함께 고쳐야 합니다(`TESTING.md`에서 `D-55` 문자열은 찾지 못했습니다).

설계 문서: 설계 A6(외부 효과 등록부)의 구현 위치는 `ToolSpec.external_effect`(도메인 포트)와 프레임워크 도구 표(`agents/external_effects.py`) 두 곳입니다. 등록부가 막는 것이 아니라 알려 주는 것이고 막는 일은 `KernelToolMiddleware`와 HITL이 한다는 문장을 설계에 적어 두면 오해가 줄어듭니다.

## 7. 4.0 결정과 달라야 하는 이유

없습니다. 4.11의 '받는 사람 기준', 4.13의 'AST 센서', 4.14의 '읽기 전용 참조 포트와 `PolicyProviderPort` 시그니처 정렬'을 결정 표 그대로 구현했습니다. 다만 두 가지는 4.0 결정에 없던 선택이라 적습니다.
- 4.11에서 `EXECUTE_INTERRUPT_CONFIG` 파생은 하지 않고 센서로 연결했습니다(5절 5번).
- 4.14에서 `to_policy_snapshot_ref`도 함께 지웠습니다(소비자가 `build_side_effect_job` 하나뿐이었습니다).
