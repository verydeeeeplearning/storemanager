# Phase 4 사전 조사: 4.3과 4.8, 매장 ID 없는 run

조사 기준은 HEAD(`3c74f1bd`, 브랜치 `codex/plan70-agent-manager`)입니다. 파일은 읽기만 했고 시험은 실행하지 않았습니다. 다만 `uv run --frozen --no-sync python -c ...`로 변환 지점 하나를 직접 실행해 확인했습니다(아래 4.3 '현재 상태').

## 요약

| 항목 | 현재 상태(한 줄) | 수정 위치(파일) | PG 필요 | 결정 필요 |
|---|---|---|---|---|
| 4.3 RED | 결함은 HEAD에 그대로 있고 실행으로 재현했습니다. 그러나 지금 운영에서 이 경로에 닿는 매장 없는 run은 없어서 잠재 결함입니다. Phase 5가 소유자·본사 대화 run을 이 경로에 올리면 실제 결함이 됩니다 | `test/unit/agents/test_tick_driver_composition.py`(추가). 선택: `test/unit/agents/infrastructure/test_namespaces.py` | 아니오 | 예: D1, D4 |
| 4.8 GREEN | "None" 문자열은 `parts._agent_context` 한 곳에서만 만들어집니다. 호출처도 `runtime.py:1931` 한 곳입니다 | `src/infrastructure/agents/context.py`(새 함수), `src/infrastructure/composition/parts.py:2832-2837`, `src/infrastructure/composition/runtime.py`의 `driver`(1879행 앞에서 호출) | 아니오 | 예: D2, D3, D5 |

핵심 결론 3가지입니다.

1. 설계 §4.11 3번의 문장은 사실이지만 범위를 바로잡아야 합니다. `("store","None")`은 같은 테넌트 안의 칸이며(`agent_store`의 PK와 RLS가 `tenant_id`를 포함합니다), 다른 테넌트의 칸이 아닙니다. 실제 위험은 교차 테넌트 유출이 아니라 두 가지입니다. 첫째, 매장 단위 지시문(mon03)이 빈 칸을 읽고 '해당 없음'으로 조용히 끝납니다. 둘째, 매장 없는 run이 모두 같은 "None" 칸을 공유합니다.
2. HEAD 운영에서는 매장 없는 run이 이 경로(`AgentGraphDriver`의 patrol/concierge)에 닿지 않습니다. mgr01의 매장 없는 해석 run은 앞에서 typed consumer로 분기하고, 테넌트 전체 자동화는 운영 워커가 생성 단계에서 거절합니다. 따라서 4.3은 지금 터지는 결함을 고치는 일이 아니라, Phase 5가 열기 전에 닫는 예방 조치입니다.
3. 정말 필요한 결정은 4.3 자체가 아니라 Phase 5입니다. 소유자·본사 역할의 매니저 메시지 run은 지금 항상 `store_id=None`으로 만들어집니다(`manager_message_run_handoff.py:56-64`). 설계 §4.2대로 이 run이 Deep Agents 경로를 타면 4.3 거부에 걸립니다. 그래서 Phase 5 착수 전에 '대화 run의 매장 ID를 어디서 정하는가'를 결정해야 합니다(D4).

---

## 4.3 매장 ID 없는 run이 `StoreId("None")`으로 실행되지 않고 거부되는 시험

- 현재 상태(확인):
  - run 생성 시점에 `graph_runs.store_id`는 NULL을 허용하는 uuid 열이며 `stores`에 FK가 걸려 있습니다(`src/infrastructure/persistence/migrations/0015_phase2_platform.sql:328-329`). 따라서 DB에는 "None" 문자열이 저장될 수 없습니다.
  - 복원할 때 NULL은 `None`으로 유지됩니다(`src/infrastructure/kernel/run_state_store.py:268`). `RunContextResolver.resolve`는 `identity`를 그대로 담아 돌려주고 매장 ID를 검사하지 않습니다(`src/application/run_context.py:77-122`). `RuntimeIdentity.store_id`의 타입은 `str | None`입니다(`src/domain/interfaces/ports/runtime_control.py:145`).
  - **"None" 문자열이 생기는 곳은 한 곳입니다.** `src/infrastructure/composition/parts.py:2837`의 `return StoreOsContext(store_id=StoreId(str(ctx.identity.store_id)))`입니다(함수는 2832행의 `_agent_context`). `ctx.identity.store_id`가 `None`이면 `str(None)`이 "None"이 됩니다.
  - `StoreId`의 검증이 이를 막지 못합니다. 패턴이 `\A[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?\Z`이고 128자 상한뿐이어서 "None"이 통과합니다(`src/domain/agents/value_objects/ids.py:14-15`, `:40-41`).
  - 직접 실행으로 재현했습니다. `SimpleNamespace(identity=SimpleNamespace(store_id=None))`를 `parts._agent_context`에 넣으면 `StoreId(value='None')`이 나오고, `store_namespace`는 `('store', 'None')`, `ledger_namespace`는 `('ledger', 'None')`을 돌려줍니다.
  - `resolve_store_id`는 `store_id`가 파이썬 `None`일 때만 `TenantScopeViolationError`를 냅니다(`src/infrastructure/agents/context.py:47-50`). 이미 문자열 "None"으로 바뀐 값은 통과합니다. 따라서 기존의 fail-closed 장치가 이 경로에서는 작동하지 않습니다.
  - 소비 경로: `AgentGraphDriver.__call__`이 `self.context_for(claimed, scope)`를 부르고(`src/infrastructure/agents/tick_driver.py:109`), `graph.invoke(..., context=context, ...)`로 넘깁니다(`:151`). 이 클래스는 테넌트 스코프 없음만 거절하고(`:101-104`) 매장 ID는 보지 않습니다. 이후 `store_namespace`/`ledger_namespace`(`src/infrastructure/agents/persistence/namespaces.py:16-23`)와 `TenantScopeMiddleware._with_scope`(`src/infrastructure/agents/middleware/tenant_scope.py:56-63`, 도구의 `store_id` 인자를 `resolve_store_id(...).value`로 덮어씁니다)가 "None"을 그대로 씁니다.
  - 설계 문서의 줄 번호는 이동했습니다. 설계·r1 근거가 인용한 `parts.py:3075`는 HEAD에서 `parts.py:2837`입니다(Phase 2 삭제 이후).
  - r1 증거(`docs/release/plan70/evidence/r1-deep-agents-runtime.md:98`)는 이 항목을 `[추정]`으로 적었습니다. 이번 조사에서 코드 읽기와 실행으로 확인으로 올렸습니다.
- 수정 위치: 아래 4.8 참고.
- 다른 항목과 겹치는 파일: 아래 'F. 다른 Phase 4 항목과 겹치는 파일' 참고.
- RED 시험 안:
  - **시험 1(핵심, 단위)**: `test/unit/agents/test_tick_driver_composition.py`에 추가합니다. 이름 안: `test_a_run_without_a_store_is_refused_before_anything_starts`. `@pytest.mark.security`를 붙입니다(같은 파일의 fail-closed 시험들이 같은 표시를 씁니다).
    - Arrange: 같은 파일의 `_ctx(identity=make_identity(tenant_id=_TENANT, run_id=_RUN, store_id=None))`, `_Resolver`, `_RecordingGraph`를 쓰고, `build_agent_tick_driver`를 256-281행 시험처럼 `graph_factory=lambda **_kw: graph`로 조립합니다. `research_for`는 호출 여부를 기록하는 람다로 둡니다.
    - Act/Assert: `with pytest.raises(TenantScopeViolationError, match="store")`로 `driver(_claimed(), _Scope())`를 감쌉니다. 이어서 `graph.invocations == []`(그래프가 한 번도 불리지 않음)와 `researched == []`(조사 착수 같은 부수 효과가 없음)를 단언합니다.
    - 현재 결과(추정, 시험은 실행하지 않았습니다): 예외가 나지 않고 `graph.invocations[0][1].store_id == StoreId("None")`이 되어 `DID NOT RAISE`로 실패합니다.
  - **시험 2(변환 지점 직접, 단위)**: 같은 파일에 `parts._agent_context`를 직접 부르는 매개변수화 시험을 추가합니다. 입력 `None`, `""`, `"   "`, 단언은 모두 `TenantScopeViolationError` 또는 `InvalidIdentifierError`(둘 다 `DomainError`)입니다. 빈 문자열과 공백은 지금도 `StoreId` 패턴에서 거절되므로 처음부터 초록이고, `None` 하나만 RED입니다. 양성 대조로 uuid 문자열이 `StoreOsContext(store_id=StoreId(uuid))`가 되는 경우를 함께 단언합니다(이미 256-285행 시험이 같은 경로를 재므로 중복이면 생략 가능합니다).
  - **시험 3(선택, 두 번째 방어선)**: `test/unit/agents/infrastructure/test_namespaces.py`의 `TestScopeResolutionFailsLoudly`에 '이미 "None" 문자열이 된 컨텍스트'를 거절하는 시험을 추가합니다. 구현은 D5를 따릅니다.
  - **PG는 필요 없습니다.** 생성 쪽은 기존 PG 시험이 이미 잽니다(`test/integration/test_automation_to_graph_run_pg.py:331-381`이 `store_id=None`인 mon03 자동화 run의 생성과 `graph_runs.store_id IS NULL`을 확인합니다). 구동 쪽은 위 단위 시험이 잽니다. 두 쪽을 잇는 PG 시험(테넌트 전체 run을 만들고 tick으로 구동해 실패 종결과 `agent_store`에 `'None'` 칸이 없음을 확인)은 가능하지만, 운영 워커가 이 run을 만들지 못하므로 비용 대비 이득이 작습니다. 권고하지 않습니다.
  - 이미 있는 시험이 재는 것과 못 재는 것:
    - `test/unit/agents/infrastructure/test_namespaces.py:57-78`: 런타임 없음, 컨텍스트 없음, `store_id` 속성 없음, `"../other"`는 거절하는지 잽니다. 못 재는 것: 값이 `None`이던 것이 "None"으로 바뀐 경우, 문자열 "None"입니다.
    - `test/unit/agents/test_tick_driver_composition.py:256-285`: 정상 매장 ID가 컨텍스트로 가는지(양성 경로)만 잽니다. 음성 경로는 없습니다.
    - `test/integration/test_automation_to_graph_run_pg.py:331-381`, `test/integration/test_automation_creates_a_bound_run_pg.py:282-292`: 테넌트 전체 run의 생성 규칙만 잡니다. 구동하지 않습니다.
    - `StoreId("None")`을 단언하는 시험은 `test/`에 없습니다(`git grep`으로 확인).
- 결정이 필요한 것: 아래 'E. 결정이 필요한 것' D1~D5.
- 확인과 추정: 맨 아래 'G'.

---

## 4.8 매장 범위 검사를 추가합니다

계획서 4.8은 문구가 짧습니다("매장 범위 검사를 추가합니다"). RED 목록 4.1~4.5가 GREEN 목록 4.6~4.10과 같은 순서로 대응하므로(4.1→4.6, 4.2→4.7, 4.3→4.8, 4.4→4.9, 4.5→4.10), 4.8은 4.3의 구현으로 읽었습니다(추정). 이 해석이 틀리면 알려 주십시오.

- 현재 상태: 위 4.3과 같습니다. 검사가 없습니다.
- 수정 위치(권고안):
  1. `src/infrastructure/agents/context.py`에 새 함수 하나를 둡니다. 안: `require_store_scope(identity) -> StoreId`. `identity.store_id`가 `None`이거나 공백이면 `TenantScopeViolationError`를 내고, 아니면 `StoreId(str(...))`를 돌려줍니다. 이 모듈이 `resolve_store_id`를 이미 소유하므로 '매장 범위가 무엇인가'를 한 파일에 모읍니다.
  2. `src/infrastructure/composition/parts.py:2832-2837`의 `_agent_context`가 위 함수를 부르게 합니다. `StoreOsContext`를 만드는 곳은 `src/` 전체에서 여기 한 곳뿐입니다(`git grep`으로 확인: `StoreOsContext(`는 `parts.py:2837` 하나이고 나머지는 시험입니다).
  3. `src/infrastructure/composition/runtime.py`의 `build_agent_tick_driver` 안 `driver`에서, 같은 함수를 `research_for(ctx, scope)`(1879행) **앞**에서 한 번 부릅니다. 이유: `_agent_context`는 `AgentGraphDriver`가 뒤늦게(`tick_driver.py:109`) 부르므로, 그때는 이미 조사 착수(`research_for`, 부수 효과 있음), 추적 시작 기록(1886행), 체크포인터 연결(1887행), 컨테이너와 그래프 조립이 끝난 뒤입니다. 앞에서 한 번 더 막으면 매장 없는 run이 아무 부수 효과도 남기지 않습니다. `_agent_context` 쪽 호출은 단독 호출 경로를 위한 두 번째 방어선으로 남깁니다.
  - **순서 제약(확인).** `test/unit/agents/test_agent_app_selection.py:63-88`의 `test_the_driver_refuses_to_run_without_an_explicit_execution_decision`은 `make_run_context(capability="mon03")`를 씁니다. `make_identity`의 기본값이 `store_id=None`이므로(`test/builders.py:53-79`) 이 컨텍스트는 매장이 없고, 시험은 `InvalidValue(match="execution decision")`을 기대합니다. 새 검사를 `executes is None or executor_for is None` 검사(`runtime.py:1823-1828`)보다 앞에 두면 이 시험이 다른 메시지로 실패합니다. 따라서 새 호출은 1841-1876행의 '명시 주입 필수' 검사들 뒤, 1879행 `research_for` 앞에 둡니다. 이 위치면 위 시험은 그대로 통과합니다.
  - 이 순서에서도 건드리지 말아야 할 문자열이 있습니다. AST 센서가 `build_agent_tick_driver` 본문을 읽습니다: `test/harness/test_approval_queue_producer.py:151`이 `"if executes is None or executor_for is None:"`을 찾고, `test/unit/observability/test_trace_record_is_not_fatal.py:138`과 `test/unit/agents/test_tick_driver_tracing.py:181`이 `tracer.` 호출 목록을 봅니다. 새 호출은 `tracer`를 쓰지 않으므로 영향이 없습니다.
- `_agent_context`의 호출처(빠짐없이, `git grep -w`): `src/infrastructure/composition/runtime.py:1931` 하나입니다. 나머지는 증거 문서 사본뿐입니다.
- `resolve_store_id`의 소비자(참고, 변경하지 않습니다): `query_masking.py:73`, `review_gate.py:74`, `tenant_scope.py:61`, `namespaces.py:18,23`.
- 예외 종류: `TenantScopeViolationError`를 권고합니다. 이유: (1) `context.py`가 이미 같은 의미로 쓰는 예외입니다("스코프 없는 조회가 성공하는 편이 훨씬 위험하다"). (2) `tick.py:45-74`의 `classify_run_failure`가 `DomainError`를 '재시도 불가(`tool_error`)'로 분류하므로, 이 run은 재시도 루프에 들어가지 않고 바로 종결 실패로 기록됩니다(`tick.py:262-269`, `:309-333`). 영구 결함을 일시 장애처럼 되풀이하지 않습니다. (3) `_safe_failure_detail`(`tick.py:36-42`)은 이 예외의 종류 이름만 로그에 남기므로 원인이 보입니다. `InvalidValue`로 해도 분류는 같습니다. 선택은 D3입니다.
- 다른 항목과 겹치는 파일: 아래 F.
- 확인과 추정: 아래 G.

---

## A. 매장 ID가 run 문맥으로 들어오는 경로 (요약)

| 단계 | 위치 | 매장 ID의 모양 |
|---|---|---|
| run 생성 | `src/infrastructure/runtime/run_factory.py:157-241`(`create`), `:243-368`(`create_automation_run`), `:480-499`(INSERT) | `str | None`. `None`이면 NULL로 저장 |
| 저장 | `graph_runs.store_id uuid NULL` + FK(`0015_phase2_platform.sql:328-329`) | uuid 또는 NULL |
| 복원 | `src/infrastructure/kernel/run_state_store.py:268`, `:164-165`(identity와 행의 일치 검증) | `str | None` |
| 문맥 해석 | `src/application/run_context.py:77-122` | `RunContext.identity.store_id` 그대로 |
| 분기 | `src/infrastructure/composition/runtime.py:1715-1762`(mgr01 단계별 typed consumer), `:1803-1812`(업무 엔진), `:1813` 이후(Deep Agents 경로) | 앞 두 분기는 `_agent_context`에 닿지 않음 |
| 변환 | `src/infrastructure/composition/parts.py:2837` | `StoreId(str(None))` = `StoreId("None")` |
| 사용 | `tick_driver.py:109`, `:151`; `namespaces.py:16-23`; `tenant_scope.py:56-63` | 칸 이름 `("store","None")`, `("ledger","None")` |

같은 'None을 문자열로 바꾸는' 모양이 가까이에 두 곳 더 있습니다. 둘 다 `StoreId`를 만들지는 않으므로 Phase 4 범위 밖이고, 기록만 해 둡니다.
- `run_factory.py:435`: `thread_id=f"thread:{tenant_id}:{store_id}:{session_id}"`. 매장 없는 run의 `identity.thread_id`에 "None"이 들어갑니다. 체크포인트 thread는 `checkpoint_thread_id(tenant_id, run_id)`를 따로 쓰므로(`tick_driver.py:106`) 저장소 키에는 영향이 없습니다(확인).
- `executor_seam.py:153`: `"store_id": identity.store_id or ""`. 집행 승인 payload에 빈 문자열이 들어갑니다. 대시보드가 `approval.store_id IS NULL`을 '테넌트 전체 승인'으로 읽으므로(`src/infrastructure/api/manager.py:1800`) 그 의미로 처리되는지는 이 조사에서 확인하지 못했습니다.

## B. 매장 ID 없는 run이 정상인 경우가 있는가

HEAD에서 매장 없는 run을 만드는 경로는 2가지입니다. 둘 다 지금은 Deep Agents 경로(`AgentGraphDriver`의 patrol/concierge)에 닿지 않습니다.

1. **mgr01 소유자·본사 해석 run (운영에서 실제로 매일 만들어지는 정상 경로).**
   - 생성: `src/infrastructure/persistence/manager_message_run_handoff.py:56-64`가 `access.role in {"owner","hq_admin"}`이면 대화에 매장이 몇 개든 `store_id = None`으로 둡니다. 매장 단위 역할은 매장이 정확히 1개일 때 그 매장을 씁니다. `ManagerWorkScope.store_id`는 선택값입니다(`src/domain/entities/manager_responsibility.py:59-66`).
   - 허용: `run_factory.py:181-187`의 `private_tenant_intake` 예외(capability `mgr01`, `manager_stage == "interpret"`, 역할 owner/hq_admin, `store_id is None`)만 빈 매장을 통과시킵니다. plan·recheck·reassess·round 단계는 매장을 필수로 요구합니다(`:187-189`).
   - 구동: `runtime.py:1715-1762`에서 mgr01은 단계별 typed consumer로 먼저 분기하고 돌아옵니다. 따라서 `parts._agent_context`에 닿지 않습니다(확인).
   - 대화의 매장 범위: `ManagerConversation.store_ids`는 비어 있을 수 없고 여러 개일 수 있습니다(`src/domain/entities/manager_conversation.py:99-100`, 저장은 `agent_conversation_stores`).
   - 의미: 설계 §4.2는 mgr01 run이 `AgentGraphDriver`를 탄다고 합니다. 그러면 소유자·본사의 모든 메시지 run이 4.3 거부에 걸립니다. 그래서 D4가 필요합니다.
2. **테넌트 전체 자동화 (`automation_registry.store_id IS NULL`).**
   - 개념이 설계에 있습니다. 컬럼이 NULL 허용이고(`src/infrastructure/persistence/migrations/0024_automation_registry.sql:8`), owner/hq_admin이 API로 만들 수 있으며(`src/infrastructure/api/automation.py:273-289`), 시험 데이터에도 `mon03` 'daily-grant-scan'이 있습니다(`test/integration/test_automation_to_graph_run_pg.py:331-381`).
   - 그러나 생성 단계에서 막힙니다. `run_factory.py:289-293`이 `allow_tenant_wide`가 꺼져 있으면 `PermissionDenied`를 냅니다. 기본값이 `False`이고(`src/application/automations/create_automation_run.py:121`, `:153`), 운영 워커 조립은 이 값을 넘기지 않습니다(`src/infrastructure/composition/runtime.py:269-296`). `src/`에서 `True`로 두는 곳은 없고 시험에서만 켭니다(`git grep -w allow_tenant_wide`). 따라서 운영에서는 이 run이 만들어지지 않습니다.
   - 켜면 문제입니다. 지금 구동 가능한 capability는 `mon03`과 `exe01` 둘뿐이고(`src/infrastructure/agents/instructions.py:154-162`), `mon03` 지시문은 "오늘 이 매장에 해당하는 지원금·정책 공고"를 `retrieve_store_profile`로 확인하라는 매장 단위 작업입니다. 매장이 "None"이면 프로필 조회가 빈 결과이고, 지시문이 '기준을 못 찾으면 요청하지 말고 그대로 두라'고 하므로 run은 오류 없이 '해당 없음'으로 완료됩니다(추정: 지시문 문구와 프로젝트 기록에서 읽은 것이며 실행하지 않았습니다). 발화 0건이 정상과 구별되지 않는 모양입니다.
3. **그 밖에는 없습니다(확인).** `PostgresProductWorkflowGateway`의 run 생성은 `store_id`가 없으면 거절합니다(`src/infrastructure/runtime/product_workflow_gateway.py:69`). 업무 엔진 결속 run은 매장을 필수로 요구합니다(`run_factory.py:85-88`, `test_a_tenant_wide_automation_cannot_be_bound`). mgr01 recheck·reassess·round 생성은 `target.store_id`를 씁니다. MON-03 dossier 워커는 `create_agent`에 도구도 `StoreOsContext`도 주지 않으므로 이 변환과 무관합니다(`src/infrastructure/agents/dossier_graph_seam.py:243-260`, `:248`).

정리: 에이전트 그래프 경로가 요구하는 매장 단위 capability에는 '매장 없는 정상 run'이 없습니다. 정상인 매장 없는 run은 mgr01 소유자·본사 해석 run 하나이며, 이것은 옛 경로(typed consumer)에서만 돕니다.

## C. namespace와 middleware가 매장 ID를 쓰는 방식

- `StoreOsContext`는 `store_id: StoreId` 하나만 가진 frozen dataclass입니다(`src/infrastructure/agents/context.py:18-22`). 호출자가 코드로 넣는 값이고 모델이 채우지 않습니다.
- `build_backend`가 `/store/`(`store_namespace`), `/ledger/`(`ledger_namespace`), `/shared/`(`shared_namespace`)를 라우팅합니다(`src/infrastructure/agents/persistence/backend.py:35-42`). `/store/`는 `("store", id)`, `/ledger/`는 `("ledger", id)`, `/shared/`는 `("shared",)`입니다(`namespaces.py:16-32`). `/shared/`는 매장 없이도 동작합니다.
- `PostgresTenantStore`는 `agent_store`의 모든 질의에 `tenant_id=scope.tenant_id`를 붙입니다(`src/infrastructure/agents/store_seam.py:112-147`). 표의 PK가 `(tenant_id, namespace, key)`이고 RLS가 `tenant_id`로 걸려 있습니다(`0072_agent_store.sql`). namespace에는 매장 ID에 대한 CHECK가 없습니다. 즉 테넌트 간 격리는 DB가, 같은 테넌트 안의 매장 간 격리는 namespace 문자열(앱 코드)이 맡습니다.
- `TenantScopeMiddleware`는 등록된 조회 도구 이름에 대해서만 `store_id` 인자를 컨텍스트 값으로 덮어씁니다(`tenant_scope.py:56-63`). 덮어쓰기만 하고 값이 실제 매장인지는 보지 않습니다. 하위 에이전트(`analyst`)에는 이 middleware가 없어 모델이 준 `store_id`를 그대로 씁니다(r1 증거 90-91행, 4.12의 몫).
- 결과: 매장 없는 run의 영향은 (1) 같은 테넌트 안에서 모든 매장 없는 run이 `("store","None")`, `("ledger","None")`을 공유하고, (2) 매장 단위 읽기가 빈 결과를 돌려 조용히 '해당 없음'으로 끝나는 것입니다. 다른 테넌트 데이터를 읽지는 않습니다(확인: SQL과 PK).

## E. 결정이 필요한 것

- **D1. 4.3의 범위: 에이전트 경로에서 매장 없는 run을 모두 거부할지, 테넌트 단위 run을 별도 namespace로 받을지.**
  - 선택지 A(권고): 모두 거부합니다. 에이전트 그래프 경로(patrol, concierge, 이후 매니저)는 매장 ID가 있는 run만 구동합니다.
  - 선택지 B: `StoreOsContext`에 테넌트 단위를 표현하는 필드를 더하고(예: `store_id: StoreId | None`과 `authorized_store_ids`), `/store/`와 `/ledger/` 접근은 거절하고 `/shared/`와 새 `("tenant", ...)` 칸을 허용하며, 매장 도구는 컨텍스트 값으로 덮어쓰는 대신 허용 목록 안의 인자만 받습니다.
  - 선택지 C: `store_id=None`을 그대로 `StoreOsContext`에 넘겨 첫 매장 접근에서 `resolve_store_id`가 거절하게 합니다(기존 코드가 이미 이 경우를 거절합니다). 가장 적게 고치지만 모델을 이미 호출한 뒤에야 실패하고(실패가 늦음), 하위 에이전트와 `/shared/`는 막지 못합니다.
  - 권고: A. 근거: (1) 지금 이 경로에 닿는 정상 run이 없어 잃는 기능이 없습니다(B절). (2) B는 컨텍스트, middleware, 도구 스키마, 하위 에이전트 상속(4.12)을 함께 바꾸는 설계라 Phase 4에서 하기에 큽니다. 필요하면 Phase 5의 결정 6(기억 저장소)과 함께 다룹니다. (3) C는 4.12가 닫히기 전에는 하위 에이전트로 우회됩니다. 기록 보존 차원에서 B를 Phase 5의 후보로 남깁니다.
- **D2. 거부 위치.** 후보와 장단점은 다음과 같습니다.

  | 위치 | 장점 | 단점 |
  |---|---|---|
  | run 생성 (`run_factory.py`) | 가장 이릅니다. claim, quota, lease, 종결 실패 행이 생기지 않습니다 | 생성 함수는 typed consumer(mgr01 `private_tenant_intake`)와 테넌트 전체 자동화도 공유합니다. capability가 '매장 필요'인지 알려면 카탈로그 속성을 새로 더해야 하고(`capability_catalog.py` 정의 변경과 parity 시험), 기존 시험(`test_automation_to_graph_run_pg.py:331-381`)이 의도적으로 매장 없는 mon03 run 생성을 확인합니다 |
  | 문맥 해석 (`RunContextResolver.resolve`) | 한 곳입니다 | mgr01 typed consumer, 업무 엔진, dossier도 모두 지나므로 매장 없는 정상 run(B-1)을 죽입니다. 불가 |
  | 변환 지점 (`parts._agent_context`) | 결함이 생기는 바로 그곳, 호출처 1개, 단위 시험이 쉽습니다 | `AgentGraphDriver`가 뒤늦게 부르므로 그 전에 조사 착수(`research_for`), 추적 기록, 체크포인터 연결, 그래프 조립이 이미 일어납니다 |
  | 에이전트 조립 앞 (`runtime.py driver`, 1879행 앞) | 부수 효과 전에 막습니다. 기존 시험 순서를 지킵니다 | 이 함수는 4.1/4.6/4.7/4.9/4.14가 모두 고치는 곳이라 병합 충돌 가능성이 큽니다 |
  | 도구 호출 때 (middleware) | 문맥이 있는 모든 경로에 적용됩니다 | 모델을 이미 호출한 뒤입니다. `TenantScopeMiddleware`는 등록된 도구만 보고, 하위 에이전트에는 아예 없습니다 |

  - 권고: 같은 함수(`require_store_scope`)를 두 곳에서 부릅니다. 주 방어는 `driver`의 `research_for` 앞, 보조 방어는 `_agent_context`입니다. 생성 시점 거부는 Phase 5의 새 깨우기 단계(`5.2`)에서 '새로 만드는 에이전트 run은 매장 ID가 필요하다'로 따로 넣습니다. 그 경우에도 옛 경로의 `private_tenant_intake` 예외는 Phase 8까지 남아야 합니다.
- **D3. 예외 종류.** `TenantScopeViolationError`(권고) 또는 `InvalidValue`. 둘 다 재시도 불가로 분류됩니다. RED 시험의 `match`는 메시지의 영문 토큰 `store`로 맞추는 안을 권합니다(레포 안 메시지가 영문과 한글을 섞어 씁니다).
- **D4. Phase 5 선행 결정: 소유자·본사 역할의 대화 run에서 매장 ID를 어디서 정하는가.** 지금은 항상 `None`입니다(`manager_message_run_handoff.py:56-64`). 4.3이 들어가면 Phase 5가 이 값을 채워야 합니다.
  - 선택지 가: 대화의 매장이 정확히 1개면 그 매장을 run 매장으로 씁니다. 여러 개이면 점주가 매장을 고르게 합니다(웹이 이미 선택 매장을 가집니다: `ProductIdentity.store_id`, `manager.py` 브리핑의 `store_id` 인자). 선택하지 않았으면 매장을 되묻는 답변만 만들고 도구는 부르지 않습니다.
  - 선택지 나: 메시지마다 대화의 매장별로 run을 하나씩 만듭니다. 비용과 답변 병합 문제가 큽니다.
  - 선택지 다: 선택지 B(테넌트 단위 컨텍스트)를 도입합니다. Phase 5 계획서의 '대상은 대화 매장만'(5.3)을 `authorized_store_ids` 검증으로 구현합니다.
  - 권고: 가. 근거: 설계 §4.4의 쓰기 도구 공통 규칙이 '매장 범위는 모델 인자가 아니라 실행 문맥에서 넣는다(P2)'이고, 4.5의 1번 middleware가 이를 맡습니다. 가는 이 구조를 바꾸지 않습니다. 다만 사용자 경험(다매장 소유자의 질문)이 걸려 있으므로 사용자 확인이 필요합니다. 영향 파일: `manager_message_run_handoff.py:56-64`, `run_factory.py:181-187`, `manager_run_producer.py:112-134`(`create_interpretation`), 계획서 5.2, 5.8, 5.9.
- **D5. 선택: 두 번째 방어선을 `resolve_store_id`에 둘지.** 안: 이미 문자열이 된 `"None"`, `"null"`, `"undefined"`(대소문자 무시)를 `TenantScopeViolationError`로 거절합니다(`context.py:53` 앞, 3줄 안팎). 운영 매장 ID는 uuid이고 시험은 `store-001` 꼴을 써서 충돌이 없습니다. 이유: 변환 지점이 하나여도 이후 다른 곳에서 같은 실수를 하면 막을 장치가 없습니다. `StoreId` 값 객체(도메인)에 넣는 것은 권하지 않습니다. 전송 중 사고를 도메인 규칙으로 올리는 일이기 때문입니다. 필수는 아닙니다.

## F. 다른 Phase 4 항목과 겹치는 파일

| 파일 | 4.3/4.8이 바꾸는 부분 | 같이 바꾸는 다른 항목 |
|---|---|---|
| `src/infrastructure/composition/runtime.py` (`build_agent_tick_driver`의 `driver`, 1700-1968행) | 1879행 앞 호출 1줄 | 4.1/4.6(게이트웨이 연결: 1829-1840행 `TracingModelGateway`, 3618행 `build_runtime_model_gateway`), 4.7(`HarnessProfile`, 그래프 조립 1910-1927행), 4.9(실행 확인 middleware 주입), 4.14(집행 등록부, 1902-1909행 executor 조립). 이 함수의 AST를 읽는 센서가 3개 있습니다(위 4.8) |
| `src/infrastructure/composition/parts.py` (`_agent_context` 2832-2837행) | 이 함수 | 같은 파일의 `_default_agent_graph`(3015-3048행)는 4.7이, `build_runtime_tool_registry`와 가드 등은 4.14/4.11이 건드릴 수 있습니다. 함수 단위로는 겹치지 않습니다 |
| `src/infrastructure/agents/context.py` | 새 함수 `require_store_scope`(와 D5의 선택 방어) | 4.12(하위 에이전트가 매장 범위를 상속)가 `resolve_store_id`를 소비하면 같은 파일에 닿을 수 있습니다. `test/unit/agents/test_subagent_authority.py:137-140`이 이미 `resolve_store_id(None)`을 씁니다 |
| `test/unit/agents/test_tick_driver_composition.py` | 시험 1, 2 추가 | 4.1, 4.4, 4.5, 4.6, 4.9의 RED 시험도 같은 조립 헬퍼(`_build`, `_Resolver`, `_ctx`, `_RecordingGraph`)를 쓰는 이 파일에 모일 가능성이 큽니다. 병합 충돌을 줄이려면 시험 1·2를 파일 끝에 한 덩어리로 추가하고, 헬퍼는 건드리지 않는 쪽이 안전합니다 |
| `test/unit/agents/test_agent_app_selection.py` | 변경 없음. 순서 제약의 근거 시험 | 4.6이 `resolve_context` 대역이나 필수 주입 인자를 바꾸면 이 시험의 조립 인자가 영향을 받을 수 있습니다 |
| `src/infrastructure/agents/tick_driver.py` | 변경 없음(권고안) | 4.4/4.5/4.9가 `recursion_limit`(51-54, 107행)과 중지 요청 처리를 고칩니다. 4.3/4.8이 이 파일에 검사를 넣지 않는 이유: `context_for`를 직접 주어 `AgentGraphDriver`를 쓰는 PG 시험이 6개 파일에 있고(`test_agent_recovery_pg.py`, `test_approval_staging_recovery_pg.py`, `test_c3_delegation_chain_pg.py`, `test_orphan_approval_recovery_pg.py`, `test_outer_retry_wall_clock_pg.py`, `test_runtime_settlement_recovery_pg.py`), 그중 `test_agent_recovery_pg.py:124`, `test_c3_delegation_chain_pg.py:273`, `test_outer_retry_wall_clock_pg.py:98`, `test_runtime_settlement_recovery_pg.py:231`은 컨텍스트로 `None`을 줍니다. `AgentGraphDriver` 안에 매장 검사를 넣으면 이 시험들이 깨집니다 |

Phase 5와의 겹침(참고): `manager_message_run_handoff.py`, `run_factory.py:181-187`, `manager_run_producer.py`, 계획서 5.2, 5.8, 5.9(D4).

실행 묶음 제안(추정): 4.3과 4.8은 변경이 작고(소스 3곳, 시험 1파일) 서로 한 쌍이므로 한 묶음으로 두는 것이 자연스럽습니다. `runtime.py`의 `driver`를 같이 고치는 4.6, 4.7, 4.9, 4.14와는 같은 함수 안에서 줄이 겹치므로, 병렬로 진행하지 말고 순서를 정해 한 번에 하나씩 병합하는 편이 안전합니다. 4.3/4.8 쪽은 한 줄 호출이라 어느 순서에서든 재적용이 쉽습니다.

## G. 확인과 추정

확인(직접 읽었거나 실행했습니다):
- `parts.py:2832-2837`의 변환과 `StoreId("None")` 생성. 실행으로 `('store','None')`, `('ledger','None')`까지 재현했습니다.
- `_agent_context`의 호출처가 `runtime.py:1931` 하나, `StoreOsContext(`의 `src` 내 생성처가 `parts.py:2837` 하나.
- `graph_runs.store_id`가 uuid NULL 허용 + FK(`0015_phase2_platform.sql:328-329`)여서 "None"은 DB에 저장되지 않음.
- `agent_store`의 PK와 RLS가 `tenant_id`를 포함하여 "None" 칸이 테넌트 안에 한정됨.
- mgr01 단계별 분기가 `_agent_context` 앞에서 일어남(`runtime.py:1715-1762`).
- 소유자·본사 해석 run의 `store_id=None` 생성(`manager_message_run_handoff.py:56-64`)과 `private_tenant_intake` 예외(`run_factory.py:181-187`).
- 운영 자동화 워커가 `allow_tenant_wide`를 켜지 않음(`runtime.py:269-296`, `src/`에서 `True` 설정 0건).
- 에이전트 그래프로 구동되는 capability가 `mon03`, `exe01` 둘뿐(`instructions.py:154-162`).
- `classify_run_failure`가 `DomainError`를 재시도 불가로 분류하고 `run_tick`이 이를 종결 처리함(`tick.py:45-74`, `:262-333`).
- 기존 시험 중 새 검사의 위치 때문에 깨질 수 있는 것은 `test_agent_app_selection.py:63-88` 하나(`runtime.py:1823-1828`보다 뒤에 두면 안전). 이를 위해 `build_agent_tick_driver`에 `graph_factory=` 또는 `resolve_context=`를 주는 시험을 전부 열어 봤고, 나머지는 `_STORE`/`store_id=_STORE`를 주거나(`test_tick_driver_composition.py`, `test_tick_driver_tracing.py`, `test_tick_selects_the_work_engine.py`), `AgentGraphDriver`에 `context_for`를 직접 주어 `_agent_context`를 거치지 않거나, mgr01/prepared 분기에서 먼저 반환합니다.

추정(읽지 못했거나 추론했습니다):
- 계획서 4.8이 4.3의 구현을 뜻한다는 해석.
- 시험 1이 현재 `DID NOT RAISE`로 실패한다는 것(변환은 실행으로 확인했으나 pytest는 실행하지 않았습니다).
- mon03 매장 없는 run이 오류 없이 '해당 없음'으로 완료된다는 점(지시문과 조회 도구 구조에서 읽은 것이며 실제로 돌려 보지 않았습니다).
- `executor_seam.py:153`의 빈 문자열이 승인 저장 단계에서 어떻게 처리되는지(읽지 않았습니다).
- 웹의 선택 매장을 소유자 대화 run의 매장으로 쓸 수 있다는 D4 가안(`ProductIdentity.store_id`와 브리핑 API의 `store_id` 인자가 있음은 확인했으나, 대화 생성 API가 이를 어떻게 받는지는 읽지 않았습니다).
- 보안 표시(`@pytest.mark.security`)를 시험 1에 붙여도 `test/harness/test_security_gate_scope.py`의 기준선(파일 223, 함수 956, 허용 표류 10%)에 닿지 않는다는 점. 실측이 이미 225/963이라 여유는 있으나 이번에 다시 세지는 않았습니다.
