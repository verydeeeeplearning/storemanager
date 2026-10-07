# R1. 매니저 에이전트가 재사용할 수 있는 Deep Agents 실행 경로와 빠진 것

> 질문: 이 레포에 이미 있는 Deep Agents 실행 경로 중 매니저 에이전트가 그대로 재사용할 수 있는 것과 빠진 것은 무엇인가.
> 표기: [확인] 코드에서 확인, [추정] 코드에서 직접 확인하지 못한 추론.
> 범위: 레포 파일을 읽기만 했다. 테스트·DB·서버는 실행하지 않았다. `archive/reference/` 는 근거에서 제외했다. deepagents 동작은 설치본 `.venv/Lib/site-packages/deepagents`(0.7.5) 소스로 확인했다.

## 0. 핵심 결론

1. **run 단위 실행 뼈대는 그대로 쓸 수 있다.** `graph_runs` lease 큐, `run_tick`, `AgentGraphDriver` 의 재개 분기, PostgresSaver + checkpoint RLS, 승인 주차·재개·nonce 소비, outbox, durable stop 소비가 모두 동작하는 형태로 있다(1절, 3절). 매니저 에이전트가 "깨어날 때마다 run 1개" 로 동작하면 이 뼈대에 변경이 거의 없다.
2. **장기 thread 는 지금 구조와 맞지 않는다.** checkpoint thread 는 `"{tenant}:{run_id}"` 로 고정되고(`checkpoint_safety.py:39-54`, `tick_driver.py:106`), 완료 판정·보존 청소기·승인 결속(`approve:{run_id}`)이 모두 thread = run 을 전제한다(1.6절). 대화·책임의 연속성은 run 을 넘어 남는 `agent_store`(`store_seam.py:67-193`)나 매니저 도메인 테이블에 두는 편이 기존 장치와 충돌하지 않는다[추정].
3. **mgr01 은 현재 Deep Agents 경로에 닿지 않는다.** driver 가 mgr01 을 5개 단계 consumer 로만 분기하고(`runtime.py:1715-1762`), mgr01 지시 매핑이 없으며(`instructions.py:244-246`), mgr01 은 개발 허가에서만 run 이 열린다(`parts.py:900-914`).
4. **재사용 전에 막아야 할 틈이 셋 있다.** 첫째, /tick 에이전트 경로의 게이트웨이가 conn_factory 없이 조립돼 인메모리 예산 원장을 쓴다(`runtime.py:2861-2866`, `gateway.py:586`). 둘째, deepagents 가 자동으로 추가하는 general-purpose subagent 와 `analyst` 에는 TenantScope·ReviewGate·커널 middleware·HITL 이 붙지 않는다(`deepagents/graph.py:744-815`, `analyst.py:92-101`). 셋째, store_id 가 없는 run 은 `StoreId("None")` 로 흘러간다(`parts.py:3075`). 셋 다 영향은 실측하지 않았다.
5. **매니저 고유 기능은 효과 경로는 있으나 에이전트 도구가 없다.** 연락(preparation → 승인 → APP outbox), 재개 약속 원장, 사람 인계, 결정 증명 쓰기 경계는 있다. 에이전트가 이것들을 부르는 도구(연락 제안, 다음 확인 예약, 근거 있는 완료, 인계)는 없다(6절 표).
6. **MON-03 async lifecycle 은 "한 번의 장시간 생성 작업" 의 선례이지 자율 루프의 선례가 아니다.** child 는 도구·승인·checkpointer 가 없고 MON-03 전용이다(5.3절). 권위 핀 대조와 lease 확인 middleware 는 패턴으로 가져올 수 있다.

## 1. 실행 수명

### 1.1 run 생성
- [확인] 실 run 은 `PostgresAgentRunFactory.create()` 가 한 트랜잭션에서 `graph_runs` 행과 canary 배정을 만든다(`src/infrastructure/runtime/run_factory.py:157-241`). run_id 는 `uuid5("store-os:run:{tenant}:{idempotency_key}")` 로 결정론적으로 만든다(`run_factory.py:203`). 따라서 같은 멱등 키로 다시 요청하면 기존 행을 돌려준다(`run_factory.py:204-218`).
- [확인] 생성 시 `RuntimeIdentity` 와 `PolicySnapshot` 을 `graph_runs.runtime_identity`·`policy_snapshot` 에 얼린다(`run_factory.py:429-499`). 이후 재개는 live 정책을 다시 읽지 않는다(`src/application/run_context.py:1-5`, `:116-121`).
- [확인] 서비스 주체 run 은 `create_automation_run()` 이 만든다. 자동화 등록부 행을 `FOR SHARE` 로 잠그고 서비스 자격 버전과 회수 epoch 를 다시 확인한 뒤 만든다(`run_factory.py:243-320`). R3/R4 자동화는 얼린 정책에 사람 승인 임계값이 있어야 한다(`run_factory.py:318`, `:468-471`).
- [확인] mgr01 은 `create()` 안에서 별도 분기를 가진다. `manager_stage == "interpret"` 이고 owner/hq_admin 이면 store_id 없이 만들 수 있고(`run_factory.py:181-187`), mgr01 은 workflow 결속을 받지 못한다(`run_factory.py:190-191`). `manager_stage == "plan"` 이면 미리보기 정책을 요구한다(`run_factory.py:462-467`).

### 1.2 claim · lease · /tick 구동
- [확인] 큐는 Postgres `graph_runs` 자체다. `claim_due()` 가 `FOR UPDATE SKIP LOCKED` 로 1건씩 lease 를 잡고 `run_version` 을 1 올린다(`src/infrastructure/kernel/run_queue.py:132-229`). claim 대상은 terminal·`waiting_approval`·`cancelling` 이 아닌 상태, `execution_mode='live'`, 중지 요청 없음, `retry_not_before <= now()`, lease 없음 또는 만료다(`run_queue.py:26-28`, `:152-159`).
- [확인] claim 조건에 **최초 시작 시각(not_before) 컬럼이 없다.** 시간 조건은 재시도 backoff 용 `retry_not_before` 하나뿐이다(`run_queue.py:157`). 따라서 `graph_runs` 행을 미래 시각에 실행되도록 예약하는 장치는 큐에 없고, 예약은 run 을 늦게 만드는 별도 장치가 맡는다(4절).
- [확인] lease 는 30~3600초(기본 600초)로 제한한다(`run_queue.py:32`, `:89-92`). `/tick` 은 구동 중 별도 스레드로 lease 를 갱신하고(`src/infrastructure/runtime/tick.py:93-149`), 갱신에 실패하면 lost 로 표시해 결과를 기록하지 않는다(`tick.py:306-308`).
- [확인] 한 tick 은 `run_tick()` 에서 claim → quota 예약 → `driver(run, scope)` → stop 소비 확인 → `settle` → 실패 기록 순서로 돈다(`tick.py:173-347`). 마지막에 outbox 를 1회 dispatch 한다(`tick.py:334`).
- [확인] 실패는 `classify_run_failure()` 가 유형으로 분류하고(`tick.py:45-74`), `record_failure()` 가 얼린 재시도 정책(기본 3회, 30초 backoff, provider/storage/timeout 만 재시도)으로 terminal 여부를 정한다(`run_queue.py:36-40`, `:67-86`, `:281-357`). 만료된 lease 도 재시도 1회를 소비한다(`run_queue.py:231-250`).

### 1.3 승인 대기 주차(park)와 재개
- [확인] driver 가 `termination_reason="waiting_approval"` 을 돌려주면 `settle()` 이 `status='waiting_approval'` 로 바꾸고 lease 를 푼다(`run_queue.py:471-523`). 이 상태는 claim 대상이 아니다(`run_queue.py:27`).
- [확인] `AgentGraphDriver` 는 인터럽트가 처음 생기는 지점과 재claim 지점 모두에서 승인 행 저장(`_stage_pending`)을 확인한 뒤에만 대기로 주차한다(`src/infrastructure/agents/tick_driver.py:118-137`, `:156-166`, `:231-258`). 저장 실패는 예외로 올려 재시도하게 한다(`tick_driver.py:232-236`).
- [확인] 사람의 결정은 `PostgresApprovalProcessor._decide()` 가 한 트랜잭션에서 처리한다. 승인이면 `approval_requests` 를 approved 로, outbox 행을 삽입하고, `graph_runs` 를 `waiting_approval → resuming` 으로 바꾼다(`src/infrastructure/kernel/approval_reader.py:632-651`, `:843-934`). 거부면 run 을 곧바로 `approval_rejected` terminal 로 끝낸다(`approval_reader.py:653-671`, `:606-615`).
- [확인] `resuming` 은 claim 대상이다. 재claim 된 run 에서 driver 는 `approval_resume.prepare()` 로 결정을 읽고(`tick_driver.py:123-125`), `hitl_decisions()` 가 yes/no 를 HITL 미들웨어가 읽는 `{"decisions":[{"type":"approve"|"reject"}]}` 로 바꾼 뒤 `Command(resume=...)` 로 그래프를 이어 간다(`tick_driver.py:130-138`, `:312-330`). 그래프가 끝나면 `acknowledge()` 가 같은 binding·lease·nonce 를 다시 확인한다(`tick_driver.py:201-229`, `src/infrastructure/kernel/approval_resume.py:58-68`).
- [확인] 승인 결속 키는 `approve:{run_id}` 하나다(`approval_resume.py:75`). driver 도 run 당 승인 요청 1건만 허용한다(`tick_driver.py:244-247`). 따라서 **한 run 은 승인 1회만 거칠 수 있다.**

### 1.4 종료
- [확인] 체크포인트 상태로 종료를 판정한다. `next==()` 이고 `created_at` 이 있으면 이미 완료로 보고 재invoke 하지 않는다(`tick_driver.py:12-22`, `:143-145`). 실패한 task 나 input 체크포인트만 남은 경우는 `failed` 로 끝낸다(`tick_driver.py:388-407`).
- [확인] 중지는 `stop_requested_at` 컬럼으로 표현한다. `consume_stop_request()` 는 현재 단계가 끝난 뒤 그 run_version 의 중지 요청만 소비해 `cancelled` 로 끝낸다(`run_queue.py:406-433`, `tick.py:270-280`). 버려진 중지 요청도 claim 전에 소비한다(`run_queue.py:394-404`). `RunContextResolver.resolve()` 는 미소비 중지 요청이 있으면 `RunStopRequested` 로 구동을 거부한다(`run_context.py:87-88`).

### 1.5 thread_id 와 checkpointer 의 출처
- [확인] checkpoint thread_id 는 `checkpoint_thread_id(tenant_id, run_id)` = `"{tenant_uuid}:{run_uuid}"` 다(`src/domain/services/checkpoint_safety.py:39-54`). `AgentGraphDriver` 가 `claimed.run_id` 로 이 값을 만든다(`tick_driver.py:105-108`). 업무 엔진 갈래도 같다(`src/infrastructure/agents/work_engine_cutover.py:174`).
- [확인] DB 의 RLS 정책은 thread_id 를 `:` 로 나눈 두 부분이 모두 정규 UUID 인지와 첫 부분이 `app.tenant_id` 와 같은지만 검사한다(`src/infrastructure/persistence/migrations/0028_checkpoint_rls.sql:8-35`, `:98-109`). **두 번째 부분이 실제 `graph_runs.run_id` 인지는 검사하지 않는다.**
- [확인] checkpointer 는 `build_graph_checkpointer(dsn, tenant_id=...)` 가 run 마다 만드는 `PostgresSaver` 다. 전용 autocommit 커넥션을 열고 superuser·BYPASSRLS 역할을 거부한 뒤 `app.tenant_id` 를 설정한다(`src/infrastructure/runtime/checkpointer.py:74-80`, `:144-207`). driver 는 run 이 끝나면 닫는다(`src/infrastructure/composition/runtime.py:1887`, `:1965-1968`).
- [확인] `RuntimeIdentity.thread_id` 는 `"thread:{tenant}:{store}:{session}"` 이라는 별도의 논리 식별자다(`run_factory.py:435`). 이 값은 체크포인트 키로 쓰이지 않는다(`grep` 결과, 체크포인트 키 생산자는 `checkpoint_safety.py:39` 하나뿐).

### 1.6 한 thread 가 여러 run 에 걸쳐 이어질 수 있는가
- [확인] **현재는 thread = run 이다.** 키 생산자가 `(tenant, run_id)` 만 받고(`checkpoint_safety.py:39`), driver 는 `claimed.run_id` 로만 키를 만든다(`tick_driver.py:106`).
- [확인] 체크포인트 보존 청소기는 terminal run 의 `"{tenant}:{run_id}"` thread 만 찾아 지운다(`src/infrastructure/runtime/checkpoint_retention.py:66-105`).
- [추정] DB 는 run 이 아닌 UUID(예: 책임 ID)를 두 번째 부분으로 쓰는 thread 를 막지 않으므로, 장기 thread 를 만드는 것 자체는 스키마 변경 없이 가능하다(`0028_checkpoint_rls.sql:20-29`). 그러나 그렇게 하면 다음 세 곳이 깨진다. 첫째, 보존 청소기가 그 thread 를 영영 찾지 못해 체크포인트가 무한히 쌓인다(`checkpoint_retention.py:76-89`). 둘째, `AgentGraphDriver` 의 완료 판정(`next==()` 이고 `created_at` 있음 → 멱등 종료, `tick_driver.py:143-145`)이 두 번째 run 의 시작을 "이미 완료" 로 오판한다. 셋째, 승인 결속이 `approve:{run_id}` 라서(`approval_resume.py:75`) 같은 thread 의 다른 run 이 그 thread 의 인터럽트를 재개할 수 없다.
- [추정] 따라서 장기 대화·책임 단위의 연속성은 체크포인트 thread 를 공유하는 방식보다, run 마다 새 thread 를 쓰고 필요한 상태를 durable store(2.7절의 `PostgresTenantStore`) 또는 도메인 테이블에서 다시 읽는 방식이 현재 장치와 맞는다. 체크포인트 thread 를 공유하려면 키 생산자, driver 의 완료 판정, 보존 청소기, 승인 결속을 함께 바꿔야 한다.

## 2. 에이전트 구성

### 2.1 설치 버전
- [확인] 설치본은 `deepagents 0.7.5`, `langgraph 1.2.11`, `langgraph-checkpoint-postgres 3.1.0`, `langchain 1.3.15`, `langchain-core 1.5.4` 다(`.venv/Lib/site-packages/*.dist-info` 목록). `pyproject.toml:21` 이 `deepagents==0.7.5` 로 고정한다.

### 2.2 `create_deep_agent` 사용처
- [확인] `create_deep_agent` 호출은 `src/infrastructure/agents/apps.py` 의 세 함수뿐이다. `build_online_agent`(`apps.py:68-88`), `build_patrol_agent`(`apps.py:118-148`), `build_concierge_agent`(`apps.py:151-179`).
- [확인] /tick 기본 경로는 `parts._default_agent_graph()` 가 executor 유무로 patrol 과 concierge 중 하나를 고른다(`src/infrastructure/composition/parts.py:3253-3286`). executor 는 `executes(capability)` 가 참일 때만 만들고(`runtime.py:1902`), 그 집합은 현재 `{"exe01"}` 하나다(`src/infrastructure/agents/instructions.py:193`).
- [확인] 두 앱 모두 `context_schema=StoreOsContext`, `store=container.store`, `backend=container.backend`, `permissions=container.permissions` 를 넘기고 `checkpointer` 는 driver 가 준 PostgresSaver 다(`apps.py:138-148`, `:169-179`).
- [확인] mgr01 의 현재 모델 호출은 `create_deep_agent` 가 아니라 `create_agent` + `ToolStrategy` 다. checkpointer 없이 1회 `invoke` 하고, `ModelCallBudget(min(max_turns, 4))` 와 `recursion_limit=min(step_budget, 24)` 를 건다(`src/infrastructure/agents/manager_intelligence.py:201-265`). MON-03 dossier 워커도 `create_agent`(도구 0개, checkpointer 없음)를 쓴다(`src/infrastructure/agents/dossier_graph_seam.py:224-260`).

### 2.3 적용 middleware (순서 포함)
- [확인] Store OS 가 넘기는 목록은 `TenantScopeMiddleware → ReviewGate → (KernelToolMiddleware) → ModelCallBudget → IdentityOutputGuard` 이고, concierge 는 끝에 `HumanInTheLoopMiddleware` 를 더한다(`apps.py:54-65`, `:165-168`, `src/infrastructure/agents/config/container.py:97-111`).
- [확인] deepagents 0.7.5 는 이 목록을 자기 기본 스택 **뒤에** 붙인다. 기본 스택은 `FilesystemMiddleware → SubAgentMiddleware → Summarization → PatchToolCalls` 이고, 사용자 middleware 는 "마지막 core 항목 뒤" 에 삽입된다(`.venv/.../deepagents/graph.py:817-860`, `:201-231`). 따라서 `apps.py:7` 주석의 "TenantScope 가 가장 바깥" 은 Store OS middleware 사이의 순서만 맞고, deepagents 기본 middleware 보다는 안쪽이다.
- [확인] 각 middleware 의 역할은 다음과 같다.
  - `TenantScopeMiddleware`: 지정 도구의 `store_id` 인자를 런타임 컨텍스트 값으로 덮어쓴다(`src/infrastructure/agents/middleware/tenant_scope.py:42-63`).
  - `ReviewGate`: `emit_signal` 을 가로채 `DisposeJudgmentUseCase` 로 처분하고, 통과하면 `case_id` 를 주입한다(`src/infrastructure/agents/middleware/review_gate.py:45-90`).
  - `KernelToolMiddleware`: 커널 도구 호출을 봉투로 만들어 `ToolPolicyGateway.authorize` → `ToolExecutionRegistry.execute` 로 보낸다(`src/infrastructure/agents/middleware/kernel_tools.py:104-143`).
  - `ModelCallBudget`: state 의 `AIMessage` 수가 상한 이상이면 `GuardrailError` 를 낸다(`src/infrastructure/agents/middleware/guardrails.py:44-63`). 기본 상한 400(`apps.py:39-45`).
  - `IdentityOutputGuard`: 모델 출력의 사업자번호를 가린다(`guardrails.py:26-41`).

### 2.4 도구 결합(커널 도구 포함)
- [확인] 기본 도구는 `retrieve_*`(카탈로그에서 생성), `emit_signal`, 그리고 run 마다 만드는 커널 도구다(`container.py:113-115`). patrol 은 `draft` 를, concierge 는 `draft` 와 `agent_execute` 를 더한다(`apps.py:108-115`).
- [확인] 커널 도구는 **스키마 전용 스텁**이다. 본문은 `RuntimeError` 를 내고, 실제 실행은 `KernelToolMiddleware` 가 한다(`src/infrastructure/agents/tools/kernel.py:1-15`, `:68-90`). 도구와 middleware 는 함께 주입해야 하며 한쪽만 있으면 조립이 실패한다(`container.py:220-228`).
- [확인] 광고 목록은 (registry 가 실행할 수 있는 도구) ∩ (frozen `policy.allowed_tools`) ∩ (capability 로 푼 스펙)으로 좁힌다. mgr01 은 여기에 `manager_feature_id` 의 workload 경로(`context_tool`, `compute_tool`)만 남긴다(`src/infrastructure/composition/runtime.py:2321-2347`, `src/domain/services/manager_workload_catalog.py:15-29`).
- [확인] 승인이 필요한 결정(`STAGE_AND_INTERRUPT`, `ENQUEUE_OUTBOX_AFTER_APPROVAL`)을 받은 커널 도구 호출은 **아무것도 하지 않고** 모델에게 "승인 대기" 문장만 돌려준다(`kernel_tools.py:14-24`, `:114-115`). 즉 커널 도구 경로는 승인 행을 만들지 않는다.

### 2.5 HITL interrupt 설정
- [확인] HITL 은 `agent_execute` 하나에만 건다(`apps.py:96-105`). `interrupt_on` 인자가 아니라 middleware 목록으로 넘긴다(`apps.py:165-168`).
- [확인] 허용 결정은 approve/edit/reject 로 선언하지만(`apps.py:98-100`), 재개 변환기 `hitl_decisions()` 는 yes→approve, no→reject 두 가지만 만든다(`tick_driver.py:309-330`). 따라서 **edit 재개 경로는 없다.**
- [확인] `agent_execute` 의 실체는 `ApprovalBoundExecutor` 다. 직접 효과를 내지 않고 승인 요청을 stage 하며, 승인 후 재호출되면 outbox job 참조만 조회한다(`src/infrastructure/agents/executor_seam.py:69-123`).
- [확인] HITL 은 도구 실행 **전에** 멈추므로, 승인 행은 driver 의 `stage_for` 다리가 인터럽트 값에서 만든다(`tick_driver.py:73-95`, `runtime.py:1937-1952`).

### 2.6 subagent
- [확인] /tick 경로는 `build_agent_subagents()` 로 `analyst`(조회 도구만)와, Tavily 키가 있을 때 `searcher` 를 붙인다(`runtime.py:2693-2725`). 둘 다 `seal_subagent()` 로 봉인한다. 봉인은 외부효과 도구(`agent_execute`, `emit_signal` 등)와 R2 이상 도구를 거부하고, `checkpointer`·`store`·`subagents` 키를 거부한다(`src/infrastructure/agents/subagent_authority.py:46-109`).
- [확인] deepagents 0.7.5 는 호출자가 `general-purpose` 라는 이름의 subagent 를 주지 않으면 **기본 general-purpose subagent 를 자동으로 추가**한다. 이 subagent 는 부모의 도구 전체(`_tools`)를 받고, middleware 는 Filesystem/Summarization/PatchToolCalls 에 "기본 슬롯 이름과 같은" 사용자 middleware 만 상속한다(`.venv/.../deepagents/graph.py:744-815`). Store OS 의 `TenantScope`·`ReviewGate`·`KernelToolMiddleware`·`HumanInTheLoopMiddleware` 는 이름이 달라 상속되지 않는다. 레포 안에서 이 기본 subagent 를 끄거나 봉인하는 코드는 찾지 못했다(`grep general.purpose` 결과 0건, 테스트 1건 `test/integration/test_deep_agent_jobs_pg.py:61` 은 다른 용도).
- [확인] `analyst` spec 에도 middleware 가 없다(`src/infrastructure/agents/subagents/analyst.py:92-101`). 조회 도구는 `store_id` 를 인자로 받고 그 값을 그대로 쓴다(`src/infrastructure/agents/tools/retrieval.py:68-71`).
- [추정] 따라서 subagent 안에서는 `store_id` 를 모델이 정하고, 기본 general-purpose subagent 는 `emit_signal` 을 ReviewGate 없이, `agent_execute` 를 HITL 없이 부를 수 있다. `emit_signal` 은 `case_id` 가 비어 있으면 실패하지만 모델이 값을 채우면 통과한다(`src/infrastructure/agents/tools/signal.py:77-83`). 커널 도구는 스텁이라 실패한다(fail-closed). 이 영향은 실측하지 않았으므로 매니저 에이전트 설계 전에 테스트로 확인해야 한다.

### 2.7 store / backend
- [확인] backend 는 `CompositeBackend` 다. `/scratch/` 와 미매칭 경로는 `StateBackend`(run 안의 휘발 상태), `/store/`·`/ledger/` 는 매장별 namespace 의 `StoreBackend`, `/shared/` 는 매장 무관 `StoreBackend` 다(`src/infrastructure/agents/persistence/backend.py:28-42`, `src/infrastructure/agents/persistence/namespaces.py:16-32`).
- [확인] 에이전트 권한은 `/ledger/`·`/shared/` 쓰기만 거부한다(`backend.py:45-56`). 따라서 `/store/` 는 에이전트가 파일 도구로 쓸 수 있다(`src/infrastructure/agents/persistence/paths.py:6-11` 표는 쓰기 주체를 "Concierge(제한)" 으로 적는다).
- [확인] production store 는 `PostgresTenantStore` 다. `agent_store` 테이블에 tenant RLS 로 저장하고 run(=tenant) 마다 새로 만든다(`src/infrastructure/agents/store_seam.py:67-89`, `runtime.py:2563`). 이 store 는 run 을 넘어 유지되므로 **장기 기억을 둘 수 있는 유일한 기존 장치**다.
- [확인] 매장 스코프는 frozen identity 의 `store_id` 로 `StoreOsContext` 를 만든다(`parts.py:3070-3075`). 이때 `StoreId(str(ctx.identity.store_id))` 를 쓰고, `StoreId` 검증은 영숫자 패턴만 본다(`src/domain/agents/value_objects/ids.py:14-31`).
- [추정] store_id 가 없는 tenant 범위 run(예: mgr01 의 private tenant intake, `run_factory.py:181-187`)을 이 경로로 구동하면 `StoreId("None")` 이 검증을 통과해 `("store","None")` namespace 를 조용히 읽는다. 매장이 없는 대화 thread 를 Deep Agents 로 돌리려면 이 지점을 먼저 막아야 한다.

## 3. 보장 위치

### 3.1 현재 권한·tenant·store 범위
- [확인] tenant 격리는 세 겹이다. 첫째, 모든 DB 연결이 `scope.apply(conn)` 로 `app.tenant_id` 를 설정하고 RLS 가 막는다(예: `run_queue.py:198-199`, `store_seam.py:84-85`). 둘째, checkpoint 테이블도 thread_id 의 tenant 부분으로 RLS 를 건다(`0028_checkpoint_rls.sql:98-109`). 셋째, checkpointer 커넥션은 BYPASSRLS 역할을 거부한다(`checkpointer.py:74-80`).
- [확인] store 범위는 middleware 가 정한다. `TenantScopeMiddleware` 가 조회 도구 인자를, `KernelToolMiddleware` 가 봉투의 identity 를 frozen `RunContext` 에서 채운다(`tenant_scope.py:56-63`, `kernel_tools.py:125-143`). `ApprovalBoundExecutor` 도 모델이 준 `store_id` 를 버린다(`executor_seam.py:105`).
- [확인] 도구 인가(`StaticToolPolicyGateway._validate_call`)는 **frozen** identity·policy 만 대조한다. tenant 일치, deny 목록, 정책·registry 버전, allowlist 의 risk tier, 스키마 해시, 예약 인자 금지, commit 의 멱등 키를 본다(`src/infrastructure/kernel/policy_hook.py:613-657`). 사람의 **현재** 멤버십·역할을 DB 에서 다시 읽지 않는다.
- [확인] "접수자의 현재 권한" 재확인은 매니저 전용 저장소에 있다. 재확인 대상 해석기가 `app.manager_recheck_owner()` 로 현재 역할을 읽고, 없으면 `PermissionDenied` 를 낸다(`src/infrastructure/persistence/manager_wakeup_store.py:280-301`). 소비 단계는 이 예외를 받으면 run 을 만들지 않고 사람에게 인계한다(`src/application/use_cases/consume_manager_wakeups.py:82-87`).
- [추정] 따라서 장기 thread 에서 run 사이에 권한이 회수돼도, 일반 Deep Agents 경로는 run 생성 때 얼린 정책으로 계속 움직인다. 매니저 에이전트는 깨어날 때마다(run 생성 직전) 매니저 저장소의 현재 권한 확인을 거쳐야 한다.

### 3.2 예산
- [확인] 예산은 네 겹이다.
  1. 모델 호출 수: `ModelCallBudget`(기본 400, `apps.py:39`).
  2. 그래프 스텝: `/tick` driver 의 `recursion_limit` 은 `AGENT_RECURSION_LIMIT` 기본 60 이다(`tick_driver.py:51-54`, `:105-108`).
  3. 토큰·비용: `RunContextResolver` 가 frozen 정책의 `budget_caps` 7종을 요구하고 하나라도 없으면 거부한다(`run_context.py:30-38`, `:136-142`). `GatewayBoundModelFactory` 는 `token_budget` 이 없으면 생성 자체를 거부한다(`src/infrastructure/agents/model_seam.py:73-79`). 모델 요청에는 `lease_owner`·`run_version` 이 실린다(`model_seam.py:244-245`). `PostgresModelBudgetLedger.reserve` 는 `graph_runs` 행을 잠그고 lease_owner·run_version·lease 만료·identity·policy 를 대조한 뒤 run 단위로 예약하고 월간 tenant 예산도 함께 예약한다(`src/infrastructure/model/budget_ledger.py:346-553`).
  4. 도구 호출 수: 정책의 `max_tool_calls`·`max_tool_calls_per_day` 를 durable quota 로 집행한다(`policy_hook.py:695-708`).
- [확인] 그런데 /tick 의 에이전트 driver 가 쓰는 게이트웨이는 `build_model_gateway()` 를 **conn_factory 없이** 부른다(`runtime.py:2861-2866`, `:2542-2547`, 운영 진입점 `src/infrastructure/api/worker_main.py:116-122` 는 `model_gateway` 를 넘기지 않는다). `build_model_gateway` 는 conn_factory 가 있을 때만 `PostgresModelBudgetLedger` 와 감사 sink 를 붙이고(`runtime.py:3519-3534`), 없으면 `StaticModelGateway` 기본값 `InMemoryModelBudgetLedger` 가 쓰인다(`src/infrastructure/model/gateway.py:586`). 인메모리 원장은 lease·run_version 을 대조하지 않고 프로세스 안에서만 누적한다(`budget_ledger.py:206-307`). 같은 파일의 dossier 워커는 `build_model_gateway(app_factory)` 로 durable 원장을 쓴다(`runtime.py:2031`). 이 차이를 고정하는 테스트는 찾지 못했다(`test/unit/test_composition.py:516-525` 는 conn_factory 를 준 경우만 본다). durable 원장과 frozen 모델 라우팅을 함께 붙이는 `build_runtime_model_gateway(conn_factory)` 는 정의돼 있지만(`runtime.py:3549-3590`) production 호출자가 없고 테스트(`test/unit/test_composition.py:537`, `:551`)에서만 불린다.
- [추정] 따라서 현재 /tick 경로에서 run 누적 토큰·비용 상한과 lease 펜스는 **프로세스 수명 안에서만** 성립한다. 여러 tick·여러 인스턴스에 걸쳐 도는 장기 매니저 에이전트에서는 이 상한이 tick 마다 초기화될 수 있다. 매니저 에이전트를 이 경로에 올리기 전에 게이트웨이에 durable 원장을 붙이는 작업이 선행돼야 한다.
- [확인] `apps.py:47-51` 주석은 "recursion_limit 은 max_model_calls 보다 커야 한다" 고 적지만, /tick driver 의 기본값은 60 이고 `ModelCallBudget` 기본값은 400 이다(`tick_driver.py:51`, `apps.py:39`). 같은 run 에 두 값이 함께 걸린다.
- [추정] 따라서 현재 /tick 경로에서는 60 스텝(모델 호출 약 20~30회)에서 `GraphRecursionError` 가 먼저 난다. 매니저 에이전트가 긴 루프를 돌려면 이 두 값을 함께 다시 정해야 한다.

### 3.3 durable stop
- [확인] 중지는 `graph_runs.stop_requested_at` 하나로 표현한다. claim 은 중지 요청이 있는 run 을 제외하고(`run_queue.py:156`), lease 갱신도 거부한다(`run_queue.py:459`). driver 가 돌아온 뒤 `consume_stop_request()` 가 그 run_version 의 요청만 소비해 `cancelled` 로 끝낸다(`run_queue.py:406-433`, `tick.py:270-280`).
- [확인] 매니저 업무 중지·인계 API(`/v1/manager/cases/{case_id}/stop`, `takeover`)는 연결된 run 에 중지 요청을 쓰거나 즉시 `cancelled` 로 바꾸고, 대기 중인 승인 요청을 `cancelled` 로 바꾼다(`src/infrastructure/api/manager.py:2323-2341`, `src/infrastructure/runtime/manager_case_control.py:195-205`, `:207-328`).
- [확인] 중지 요청은 `run_version` 을 1 올린다(`manager_case_control.py:272-273`). 그래프 내부에서 중지를 매 모델·도구 경계마다 확인하는 middleware 는 없다(Store OS middleware 목록 `apps.py:54-65`, `container.py:97-111` 에 해당 항목 없음). lease 갱신은 중지 요청이 있으면 실패해 `heartbeat.lost` 가 되지만(`run_queue.py:455-469`, `tick.py:132-149`), driver 는 그래프가 돌아올 때까지 기다린다(`tick.py:239-261`).
- [추정] durable 예산 원장을 쓰는 경로라면 run_version 불일치로 다음 모델 호출 예약이 거부돼(`budget_ledger.py:413-437`) 사실상 다음 모델 경계에서 멈춘다. 그러나 3.2절대로 /tick 에이전트 경로는 인메모리 원장을 쓰므로 이 펜스가 없고, 중지는 그래프 1회 구동(최대 recursion_limit)이 끝난 뒤에야 반영된다. 장기 루프에서 "중지 가능" 을 보장하려면 `before_model`/`wrap_tool_call` 에서 `graph_runs.stop_requested_at` 을 확인하는 middleware(dossier 의 `LeaseHeartbeat` 와 같은 모양, `dossier_graph_seam.py:94-113`)가 필요하다.

### 3.4 외부 효과 멱등성(outbox)
- [확인] 외부 효과는 outbox 행으로만 나간다. 승인 처리 트랜잭션이 `approval_requests` 상태 변경, outbox 삽입(`ON CONFLICT (approval_request_id) DO NOTHING`), `graph_runs` 전이를 함께 한다(`approval_reader.py:843-934`).
- [확인] 승인 요청의 멱등 키는 내용 해시에 결속한다. `payload_ref`, `outbox_idempotency_key`, `tool_call_id` 가 모두 `run_id + action + detail` 의 sha256 에서 나온다(`executor_seam.py:125-172`). 커널 도구의 멱등 키는 `run_id + tool_name + 정렬된 인자` 의 sha256 이다(`kernel_tools.py:49-56`).
- [확인] outbox 는 매 tick 끝에 `outbox.dispatch(scope, dispatcher)` 로 보낸다(`tick.py:334`). 운영 dispatcher 는 HMAC 서명 HTTPS relay 이며(`src/infrastructure/outbox/http_dispatcher.py:1-6`, `parts.py:2203-2227`), sandbox/MCP 효과는 `AuthorizedOutboxDispatcher` 가 다시 인가한다(`runtime.py:810-875`).
- [확인] 매니저 연락은 별도 경로가 있다. 매니저 Case 에서 불변 APP 문의 preparation 을 만들고(`src/infrastructure/persistence/manager_contact_preparations.py:1-6`), 승인 시 `PostgresApprovalProcessor` 가 현재 원천을 다시 검증하며(`approval_reader.py:691-740`), outbox 소비자가 수신자별 단계 증거를 남긴다(`src/infrastructure/outbox/manager_contact_app.py:1`). 이 run 은 claim 조건에서 preparation·Case 상태·버전·`execute_before` 를 다시 확인한다(`run_queue.py:160-179`).

### 3.5 승인 결속
- [확인] 승인은 run 당 1건이며 키는 `approve:{run_id}` 다(`approval_resume.py:75`, `tick_driver.py:244-247`).
- [확인] 재개 전 `prepare()` 와 그래프 종료 후 `acknowledge()` 가 같은 binding(승인 행 지문, outbox 결속, lease, run_version, 중지 요청 없음)을 두 번 확인하고 nonce 를 소비한다(`approval_resume.py:52-187`).
- [확인] 승인자는 요청자와 달라야 하고, 예약된 에이전트 제안자 ID 는 승인할 수 없으며, 필요한 역할을 가져야 한다(`approval_reader.py:684-746`). 요청자를 에이전트로 기록하는 장치가 있다(`executor_seam.py:154-159`, `instructions.py:217-220`).
- [확인] 거부는 run 을 `approval_rejected` terminal 로 즉시 끝낸다(`approval_reader.py:653-671`). 즉 거부 뒤 같은 run 이 대안을 이어서 판단하는 경로는 없다.

## 4. 예약

미래 시각에 실행을 시작하는 기존 장치는 세 가지다. 공통점은 **run 을 미리 만들어 두지 않고, 때가 되면 run 을 새로 만든다**는 것이다. `graph_runs` 큐 자체에는 시작 시각 컬럼이 없기 때문이다(1.2절, `run_queue.py:152-159`).

### 4.1 `agent_wakeup_commitments` + `agent_wakeup_claims` (PLAN68 K05/K06)
- [확인] `agent_wakeup_commitments` 는 "언제 일을 재개하는가" 의 단일 원장이다. (tenant, subject, purpose) 마다 active 행 1개만 허용하고, 재예약은 supersede, 중지는 cancel, 소비는 consume 으로 닫는다(`src/infrastructure/persistence/migrations/0145_manager_wakeup_commitments.sql:1-36`). `recurrence_seconds` 는 300초 이상이다(`0145:13`).
- [확인] 목적(purpose)은 `case_monitoring_recheck`, `case_reassessment`, `responsibility_round` 세 가지로 닫혀 있다(`src/domain/entities/wakeup_commitment.py:20-30`). 삽입 트리거가 목적별로 대상과의 정합을 강제한다. 예를 들어 `case_monitoring_recheck` 는 `manager_cases.lifecycle='monitoring'` 이고 `next_check_at = due_at` 일 때만 들어간다(`0145:46-55`, `src/infrastructure/persistence/migrations/0172_manager_responsibility_rounds.sql:109-128`). 반복 책임 회차는 `manager_decision_writer` 역할과 결정 증명이 있어야 쓴다(`0172:82`, `:168-175`).
- [확인] `agent_wakeup_claims` 는 due 회차 1건을 워커 1개가 lease 로 claim 하고 run 1개에 연결하는 행이다. 삽입 트리거가 "active 이고 `due_at<=clock_timestamp()`" 인 약속만 claim 하게 하고, 전이 트리거가 claimed→linked/attention, 만료 재claim(generation+1) 만 허용한다(`src/infrastructure/persistence/migrations/0147_manager_wakeup_claims.sql:1-83`). lease 상한은 300초다(`src/domain/entities/wakeup_claim.py:31`).
- [확인] 동작 순서는 `ConsumeManagerWakeups` 가 정한다. due 회차 claim → attention 이면 사람에게 인계 → 대상 해석(접수자 현재 권한 확인, 실패 시 `owner_access_lost` 인계) → 같은 멱등 키로 run 생성 → claim 에 run 연결(`consume_manager_wakeups.py:59-94`). 모델은 부르지 않는다(`consume_manager_wakeups.py:3-7`).
- [확인] /tick 은 테넌트마다 메시지 pass → 원천 사건 pass → 재개 약속 pass(재확인·재판단·회차) → `run_tick` 순서로 돈다. 따라서 같은 tick 에 생성된 run 이 곧바로 구동될 수 있다(`src/infrastructure/composition/runtime.py:3104-3192`). 각 pass 는 `MANAGER_WAKEUPS_ENABLED`, `MANAGER_REASSESSMENT_ENABLED`, `MANAGER_RESPONSIBILITIES_ENABLED` 플래그로 켠다(`runtime.py:1300`, `:1360`, `:1451`).
- [확인] 원천 자료 수신은 K07 원천 사건 pass 가 대상 업무의 재확인을 앞당긴다(`src/infrastructure/persistence/manager_source_event_store.py:1-6`, `runtime.py:3122-3132`). 즉 "시각" 외에 "원천 사건" 으로도 깨울 수 있다.
- [추정] 이 장치는 매니저 에이전트의 "자기 다음 확인 예약" 에 가장 가깝다. 다만 목적이 세 가지로 닫혀 있고 각 목적이 특정 도메인 행(`manager_cases.next_check_at`, 책임 회차)과의 정합을 트리거로 요구하므로, 에이전트가 임의 시각을 예약하려면 새 목적(예: 에이전트 thread 확인)과 그 정합 규칙을 추가해야 한다. 그 경우에도 "결정 → 약속" 쓰기는 지금처럼 결정 증명을 거친 서버 쓰기로 두어야 한다.

### 4.2 `automation_scheduler` (PLAN_60 P2.7)
- [확인] `/tick` 밖의 별도 Job 이다. 테넌트를 돌며 `automation_registry` 의 `trigger_kind='schedule'` 행의 cron 을 서울 시각으로 맞춰 보고, 이번 분에 맞으면 `AutomationEventWorker.handle` 로 이벤트를 넘긴다(`src/infrastructure/runtime/automation_scheduler.py:67-145`, `runtime.py:2158-2245`).
- [확인] `event_id` 를 분 단위 버킷에 묶어 같은 분의 재시도가 같은 run 으로 수렴한다(`automation_scheduler.py:10-13`, `:122-145`). cron 해석 실패는 건너뛰지 않고 오류로 센다(`automation_scheduler.py:15-19`, `:102-111`).
- [확인] 이 경로가 만드는 run 은 `create_automation_run()` 으로 **서비스 주체**가 소유한다. 그래서 승인 요청이 점주 검토함에서 자기 요청으로 제외되지 않는다(`automation_scheduler.py:3-8`, `run_factory.py:243-320`).
- [추정] cron 은 고정 주기라서 "에이전트가 판단해 정한 다음 시각" 을 표현하지 못한다. 대신 "매일 정해진 시각에 매니저 thread 를 깨운다" 같은 고정 리듬에는 그대로 쓸 수 있다. 다만 mgr01 은 workflow 결속을 받지 않고(`run_factory.py:190-191`) 자동화 run 은 `require_agent_run_capability` 를 거치므로(`run_factory.py:295`), mgr01 자동화를 열려면 capability 쪽 결정이 필요하다.

### 4.3 MON-03 job 의 `deadline_at`
- [확인] `deep_agent_jobs` 는 시작 시각 예약이 아니라 **마감 시각**(`deadline_at = now() + timeout_seconds`)만 가진다(`src/infrastructure/agents/deep_agent_jobs.py:285-296`). enqueue 즉시 claim 대상이다(`deep_agent_jobs.py:395-416`). 따라서 미래 시작 장치로는 쓸 수 없다.

## 5. MON-03 async Deep Agents lifecycle

### 5.1 무엇인가
- [확인] F06 지원사업 dossier 조사를 tick 밖에서 돌리는 durable lease 큐다. `0033` 스키마의 `deep_agent_jobs`·`deep_agent_job_events`·`deep_agent_results` 위에 있다(`deep_agent_jobs.py:1-24`). 이름은 "Deep Agents" 지만 현재 실행 그래프는 `create_deep_agent` 가 아니라 **도구 없는 `create_agent` + `ToolStrategy`** 다(`dossier_graph_seam.py:224-260`).
- [확인] 존재 이유는 시간이다. job 의 `timeout_seconds` 상한은 86400초(24시간)이고 run lease 상한은 3600초라서 tick 안에서 끝낼 수 없다(`deep_agent_jobs.py:9-13`, `:220-221`, `runtime.py:1984-1989`).
- [확인] MON-03 전용이다. enqueue 가 `run.capability != "mon03"` 이면 거부하고(`deep_agent_jobs.py:206-207`), job_kind 는 `mon03_grant_dossier` 로 고정이다(`deep_agent_jobs.py:235-236`).

### 5.2 어떻게 구동되는가
1. [확인] 생산: tick 안에서 `research_for(ctx, scope)` 가 그래프 구동 **전에** 조사 준비된 Case 를 골라 enqueue 한다(`runtime.py:1877-1879`, `parts.py:2695-2735`). DB 트리거 `deep_agent_parent_freeze` 가 부모 run 의 frozen identity·정책·**보유 중인 lease** 와 일치해야 INSERT 를 허용하므로 enqueue 는 tick 안에서만 성공한다(`deep_agent_jobs.py:19-23`). job_id 는 `uuid5(tenant + idempotency_key)` 이고 같은 키의 재요청이 입력을 바꾸면 거부한다(`deep_agent_jobs.py:257-311`).
2. [확인] 소비: 별도 Cloud Run Job 인 `DossierWorker` 가 테넌트를 순회하며 테넌트 스코프로 `claim_next` 한다(`src/infrastructure/agents/dossier_worker.py:1-17`, `:70-99`). claim 은 버전 불일치·마감 초과·시도 소진 job 을 먼저 terminal 로 닫고, queued 또는 lease 만료 running 1건을 `FOR UPDATE SKIP LOCKED` 로 잡는다(`deep_agent_jobs.py:322-433`).
3. [확인] 실행: `FrozenPinDossierGraphs` 가 부모 run 의 frozen identity·policy 를 다시 읽어 job 의 핀과 대조하고(run_version 이 아니라 권위 동일성), 코드의 프롬프트 해시를 매니페스트와 대조한 뒤 그래프를 세운다(`dossier_graph_seam.py:1-34`, `:163-185`, `:224-260`). `LeaseHeartbeat` middleware 가 모델 경계마다 job lease 를 확인·연장한다(`dossier_graph_seam.py:94-113`).
4. [확인] 결과: 본문은 Postgres 에 넣지 않고 Storage 에 쓰고 `storage:` 참조·digest·usage 만 남긴다(`src/infrastructure/agents/dossier_draft_seam.py:70-87`, `src/infrastructure/agents/dossier_runner.py:68-99`). 실패는 예외 종류만 `error_code` 로 남긴다(`dossier_runner.py:74-87`).
5. [확인] 취소: 바깥 LangGraph 권위만 취소할 수 있고 child 는 자기 취소를 못 한다(`deep_agent_jobs.py:635-665`).

### 5.3 장기 자율 작업의 선례가 되는가
- [확인] 선례가 되는 부분: (a) 부모 run 의 권위를 얼려 child 에 핀으로 복사하고 실행 시점에 다시 대조하는 방식(`dossier_graph_seam.py:54-76`, `:163-185`), (b) 모델 경계마다 lease 를 확인하는 middleware(`dossier_graph_seam.py:94-113`), (c) 본문 대신 참조만 저장하는 결과 계약(`dossier_draft_seam.py:1-9`), (d) 테넌트 순회 워커와 테넌트별 실패 격리(`dossier_worker.py:13-17`, `:70-87`).
- [확인] 선례가 되지 못하는 부분: child 는 도구가 없고(`dossier_graph_seam.py:245-248`), 승인·outbox·직접 실행 권한이 없으며(`src/application/mon03_dossier.py:1-6`), checkpointer 가 없어 1회 invoke 로 끝난다(`dossier_draft_seam.py:78`). 즉 "깨어나서 읽고, 계산하고, 제안하고, 다시 예약하는" 루프가 아니라 **한 번의 장시간 생성 작업**이다.
- [추정] 예산 결속에 확인되지 않은 틈이 있다. 워커는 `resolver.resolve(parent_run_id, scope)` 를 lease_owner 없이 부르므로(`dossier_graph_seam.py:228`, `runtime.py:2059-2077`) `RunContext.lease_owner` 가 `None` 이다(`run_context.py:76-115`). `PostgresModelBudgetLedger.reserve` 는 lease_owner 가 없으면 "run claim mismatch" 로 거부하고, 위임 경로(`deep-agent:{job_id}:{worker}`)도 부모 run 이 아직 모델 호출 가능 상태이며 `parent_run_version` 이 현재 run_version 과 같을 것을 요구한다(`budget_ledger.py:397-466`, `:53-62`). 반면 dossier 모듈 주석은 "부모 tick 은 계속 진행해 버전이 올라가 있다" 고 적는다(`dossier_graph_seam.py:9-13`). 레포에서 `deep-agent:` lease_owner 를 만드는 production 코드는 찾지 못했다. 따라서 Postgres 예산 원장을 쓰는 운영 게이트웨이에서 dossier 모델 호출이 실제로 통과하는지는 이 조사에서 확인하지 못했다. 장기 매니저 작업에 이 패턴을 빌리려면 이 지점을 먼저 실측해야 한다.

## 6. 재사용 표

대상 요구는 다음 9가지다. ① 매장 매니저 대화 또는 책임 단위의 지속 thread, ② 예약 시각에 깨어남, ③ 원천 자료 읽기, ④ 계산, ⑤ 연락 제안(HITL 승인 → outbox), ⑥ 자기 다음 확인 예약, ⑦ 근거 있는 완료, ⑧ 사람 인계, ⑨ 중지 가능.

판정 기준은 다음과 같다. "그대로" 는 코드 변경 없이 배선만으로 쓸 수 있다는 뜻이다. "확장" 은 기존 장치를 고치거나 넓혀야 한다는 뜻이다. "없음" 은 해당 장치가 레포에 없다는 뜻이다. 판정은 1~5절의 [확인] 근거를 바탕으로 한 판단이다.

| 구성요소 | 근거 | 요구 | 판정 | 이유 |
|---|---|---|---|---|
| `graph_runs` 큐(claim·lease·settle·park·재시도·stop 소비) | `run_queue.py:132-613` | ①②⑨ | 그대로 | run 1회 구동 단위로는 그대로 맞는다. 깨어날 때마다 run 1개를 만드는 설계면 변경이 없다. |
| `run_tick` + lease heartbeat | `tick.py:93-347` | ②⑨ | 그대로 | 테넌트별 구동, 실패 분류, 중지 소비가 이미 있다. |
| `AgentGraphDriver`(INV-1 재개 분기, 승인 주차·재개) | `tick_driver.py:57-258` | ①⑤ | 그대로(run 단위) / 확장(장기 thread) | thread_id 가 run_id 에 고정되고(`:106`), 완료 판정이 "history 있음 + next 없음" 이라(`:143-145`) 한 thread 를 여러 run 이 이어 쓰면 두 번째 run 이 곧바로 완료로 끝난다. 승인은 run 당 1건이고(`:244-247`) edit 재개가 없다(`:309-330`). |
| PostgresSaver + checkpoint RLS | `checkpointer.py:144-207`, `0028_checkpoint_rls.sql` | ① | 그대로(run 단위) / 확장(장기 thread) | RLS 는 run 이 아닌 UUID 도 허용하므로 장기 thread 키 자체는 막지 않는다(`0028:20-29`). |
| checkpoint 보존 청소기 | `checkpoint_retention.py:53-119` | ① | 확장(장기 thread 시) | terminal run 의 `tenant:run_id` thread 만 지운다. run 이 아닌 키의 thread 는 영영 남는다. |
| `PostgresTenantStore`(`agent_store`) + `CompositeBackend` | `store_seam.py:67-193`, `backend.py:28-56` | ①⑦ | 그대로 | run 을 넘어 남는 tenant RLS 저장소다. 대화 요약·작업 메모를 `/store/{store_id}/...` 에 둘 수 있다. 다만 `/store/` 는 에이전트 쓰기가 열려 있어(`backend.py:53-56`) 관측 데이터와 메모 구획을 권한으로 나눠야 한다. |
| run 생성(`PostgresAgentRunFactory.create`, `create_automation_run`) | `run_factory.py:157-510` | ①② | 확장 | mgr01 은 개발 허가에서만 열리고(`parts.py:900-914`), workflow 결속을 금지하며(`run_factory.py:190-191`), 단계(`manager_stage`)별 정책 분기가 있다(`:462-467`). 에이전트 단계용 authority_context·정책 스냅샷 규칙을 새로 정해야 한다. |
| `RunContextResolver` | `run_context.py:76-187` | 공통 | 그대로 | frozen identity·policy·예산 복원과 중지·stale claim 거부가 있다. |
| driver 의 mgr01 분기 | `runtime.py:1715-1762` | 공통 | 확장 | mgr01 run 은 5개 단계 consumer 로만 가고 Deep Agents 경로(`:1813-1968`)에 닿지 않는다. mgr01 의 `instruction_for` 매핑도 없다(`instructions.py:244-246`). |
| `create_deep_agent` 조립(patrol/concierge) | `apps.py:118-179`, `parts.py:3253-3286` | 공통 | 확장 | 기본 general-purpose subagent 가 Store OS middleware 없이 부모 도구 전체를 받는다(`graph.py:744-815`). analyst 도 TenantScope 가 없다(`analyst.py:92-101`). tenant 범위 run 은 `StoreId("None")` 로 흘러간다(`parts.py:3075`). |
| `TenantScopeMiddleware` | `tenant_scope.py:26-63` | ③ | 그대로(주 에이전트) | subagent 에는 적용되지 않는다(2.6절). |
| `KernelToolMiddleware` + `build_agent_kernel_tools` + `StaticToolPolicyGateway` + `ToolExecutionRegistry` | `kernel_tools.py:59-165`, `runtime.py:2247-2362`, `policy_hook.py:465-708` | ③④ | 그대로 / 확장 | 인가·quota·감사·capability 축소·mgr01 workload 축소가 이미 있다(`runtime.py:2321-2347`). 그러나 결과로 `payload_ref` 문자열만 모델에 돌려준다(`kernel_tools.py:119-123`). 모델이 원천 내용을 읽어야 하면 아래 재판단 middleware 방식이 필요하다. |
| `ManagerReassessToolMiddleware` | `manager_reassess_tools.py:32-83` | ③④ | 그대로 | 같은 인가 경로로 실행하고 sanitized 투영을 모델에 돌려주며 모든 호출을 기록한다. 매니저 workload 도구(`manager_schedule_context`, `manager_margin_evidence`, `manager_margin_compute`, `manager_grant_context`, `manager_workload_catalog.py:15-29`)를 읽기·계산 도구로 쓸 수 있다. |
| `ModelCallBudget`, `IdentityOutputGuard` | `guardrails.py:26-63` | 공통 | 그대로 / 확장 | `ModelCallBudget` 은 state 의 `AIMessage` 수를 센다(`:56`). thread 를 run 사이에 이어 쓰면 상한이 run 이 아니라 thread 누적이 된다. |
| `GatewayBoundModelFactory` | `model_seam.py:48-170` | 공통 | 그대로 | mgr01 privacy 설정(`manager_intake`, `confidential`, `DCM-009`, `metrics_only`, 국외이전 금지)을 그대로 넘길 수 있다(`manager_intelligence.py:213-223`). |
| 모델 예산 원장(게이트웨이 배선) | `runtime.py:2861-2866`, `gateway.py:586`, `budget_ledger.py:346-553` | 공통 | 확장 | /tick 에이전트 경로는 인메모리 원장이다. durable 원장(`build_runtime_model_gateway`, `runtime.py:3549`)은 production 호출자가 없다. |
| HITL + `ApprovalBoundExecutor` + `stage_for` + approval resume | `apps.py:96-105`, `executor_seam.py:69-172`, `tick_driver.py:73-258`, `approval_resume.py:37-187` | ⑤ | 확장 | 승인 대기·재개·nonce 소비의 뼈대는 그대로 쓸 수 있다. 그러나 `agent_execute` 는 자유 텍스트(action/detail)이고 run 당 1건이며, 거부 시 run 이 끝난다(`approval_reader.py:653-671`). |
| 매니저 연락 preparation + 승인 처리기 매니저 분기 + APP outbox | `manager_contact_preparations.py:1-6`, `approval_reader.py:691-740`, `manager_contact_app.py:1`, `run_queue.py:160-179` | ⑤ | 그대로(효과 경로) / 없음(연결 도구) | 현재 원천 재검증, 수신자별 단계 증거, 요청자≠승인자가 이미 있다. 에이전트의 도구 호출을 이 preparation 생성으로 잇는 도구는 없다. |
| outbox + HMAC relay + 인가 dispatcher | `tick.py:334`, `http_dispatcher.py:1-6`, `runtime.py:810-875` | ⑤ | 그대로 | 승인 트랜잭션이 outbox 를 만들고 tick 끝에서 보낸다. |
| `agent_wakeup_commitments`/`claims` + `ConsumeManagerWakeups` | `0145`, `0147`, `0172`, `consume_manager_wakeups.py:34-94` | ②⑥⑧ | 확장 | claim·run 생성·연결·attention 인계·현재 권한 확인이 이미 있다. 목적이 3가지로 닫혀 있고 각 목적이 특정 도메인 행과의 정합을 트리거로 요구한다(`wakeup_commitment.py:20-30`, `0145:46-55`). 에이전트가 정한 임의 시각을 담을 목적과 정합 규칙이 없다. |
| 원천 사건 pass(K07) | `manager_source_event_store.py:1-6`, `runtime.py:3122-3132` | ②③ | 그대로 | 원천 수신이 대상 업무의 재확인을 앞당긴다. |
| `automation_scheduler` | `automation_scheduler.py:67-145`, `runtime.py:2158-2245` | ② | 확장 | 고정 cron 리듬에는 맞지만 mgr01 자동화 run 은 capability·workflow 규칙에 막힌다(`run_factory.py:190-191`, `:295`). |
| MON-03 `deep_agent_jobs` 큐·워커 | `deep_agent_jobs.py`, `dossier_worker.py`, `dossier_graph_seam.py` | 장시간 작업 | 없음(매니저용) | MON-03 전용이고 도구·승인·checkpointer 가 없다. 권위 핀 대조와 lease 확인 middleware 는 패턴으로만 가져올 수 있다. |
| durable stop + 매니저 중지·인계 API | `run_queue.py:394-433`, `manager_case_control.py:207-328`, `api/manager.py:2323-2341` | ⑨⑧ | 그대로 / 확장 | 업무 단위 중지·인계와 연결 run 취소, 대기 승인 취소가 이미 있다. 그래프 내부에서 매 경계마다 중지를 확인하는 middleware 는 없다. |
| 사람 인계(attention·handover) | `consume_manager_wakeups.py:78-87` | ⑧ | 그대로(깨어남 단계) / 없음(에이전트 도구) | 깨어남 단계의 인계는 있다. 에이전트가 스스로 "사람에게 넘긴다" 를 고르는 도구는 없다. |
| 후보 결정론 검증(`_candidate`) | `manager_intelligence.py:413-453` | ⑥⑦ | 그대로(규칙) / 확장(도구화) | 근거 참조가 주어진 목록 안에 있는지, 다음 확인 시각이 미래의 시간대 있는 값인지 등을 이미 검증한다. 이 규칙을 "다음 확인 예약" 과 "근거 있는 완료" 도구의 인자 검증으로 옮길 수 있다. |
| 매니저 결정 쓰기(결정 증명 + `manager_decision_writer`) | `0172_manager_responsibility_rounds.sql:45-48`, `:168-175` | ⑥⑦ | 그대로(쓰기 경계) / 없음(에이전트 도구) | 결정을 증명과 함께 서버가 쓰는 경계가 있다. 에이전트의 도구 호출을 이 경계로 보내는 도구는 없다. |

### 6.1 요구별 요약
- ① 지속 thread: [추정] run 마다 새 checkpoint thread 를 쓰고 대화 이력·작업 메모는 `agent_store` 또는 매니저 도메인 테이블에서 다시 읽는 방식이 기존 장치와 충돌하지 않는다. checkpoint thread 를 공유하려면 4곳(키 생산자, driver 완료 판정, 보존 청소기, 승인 결속)을 함께 바꿔야 한다.
- ② 예약 깨어남: 재개 약속 claim 단계와 원천 사건 pass 를 그대로 쓸 수 있다. 다만 run 생성기(`ManagerWakeupRunPort`)가 에이전트 단계 run 을 만들도록 확장해야 한다.
- ③④ 읽기·계산: 매니저 workload 도구와 `ManagerReassessToolMiddleware` 를 그대로 쓸 수 있다.
- ⑤ 연락 제안: 효과 경로(preparation → 승인 → aggregate outbox → APP)는 있다. 에이전트 도구와 이 경로를 잇는 다리, run 당 1승인 제약, 거부 후 이어서 판단하는 경로가 없다.
- ⑥ 다음 확인 예약: 원장은 있으나 에이전트용 목적과 쓰기 도구가 없다.
- ⑦ 근거 있는 완료: 검증 규칙과 쓰기 경계는 있으나 도구가 없다.
- ⑧ 사람 인계: 깨어남 단계의 인계는 있고, 에이전트가 고르는 인계 도구는 없다.
- ⑨ 중지: 업무 단위 중지와 run 중지 소비는 있다. 그래프 안 경계 확인과 durable 예산 펜스가 없다.

## 7. 코드 주석에 기록된 함정

아래는 코드 주석(🚨, 🔒, 🔴, ⚠️)이 실측과 함께 적어 둔 함정 중 자율형 매니저 설계에 직접 관련된 것이다. 각 항목의 "설계 영향" 은 이 조사의 판단이다.

### 7.1 실행 수명·재개
1. **HITL 은 도구 실행 전에 멈추므로, 승인 행 생산자를 도구 안에 두면 run 이 영원히 대기한다.** 2026-08-26 실측에서 `waiting_approval` run 에 승인 행이 0건이었다(`tick_driver.py:76-91`, `runtime.py:1937-1941`). 설계 영향: 매니저의 연락 제안 도구도 승인 행을 인터럽트 쪽 다리에서 만들어야 한다.
2. **인가·집행을 도구 본문에 두면 HITL 과 인가가 서로를 상쇄한다**(`src/infrastructure/agents/tools/kernel.py:8-11`). 그래서 커널 도구 본문은 닿으면 실패하는 스텁이다.
3. **`next` 만으로는 "한 번도 안 돈 run" 과 "끝난 run" 을 구별할 수 없어 `created_at` 으로 나눈다.** 이 분기가 없으면 커밋 직후 죽은 run 이 다음 tick 에 모델 호출과 외부 효과를 한 번 더 낸다(`tick_driver.py:20-22`). 설계 영향: 장기 thread 를 공유하면 이 판정 자체가 틀어진다(1.6절).
4. **checkpointer 는 HITL 이 아니라 크로스-tick 내구성 때문에 필요하다.** 없으면 재claim 된 run 이 처음부터 다시 돌며 모델 호출과 외부 효과를 중복한다(`apps.py:132-136`).
5. **HITL 재개 값 형식**: `"yes"`/`"no"` 를 그대로 넘기면 `TypeError` 가 난다. 결정 수는 중단된 tool call 수와 같아야 하고, `snapshot.interrupts` 와 `task.interrupts` 를 더하면 두 배가 된다(`tick_driver.py:312-343`).
6. **승인 저장을 확인하기 전에 대기로 주차하지 않는다.** 저장 실패를 `waiting_approval` 로 돌려주면 claim 대상에서 빠져 영원히 다시 불리지 않는다(`tick_driver.py:231-236`).
7. **PostgresSaver 는 전용 커넥션을 소유하므로 run 마다 닫아야 한다.** 닫지 않으면 tick 마다 커넥션이 샌다(`runtime.py:1965-1968`).

### 7.2 조립의 조용한 기본값
8. **포트 미주입은 예외 없이 dev 스텁으로 떨어진다.** `store`→`InMemoryStore`(원장이 tick 마다 증발), `notifier`→`ConsoleNotifier`(알림이 stdout 으로 사라짐), `grounding`→`AlwaysGrounded`(근거 대조 무조건 통과), `stale_sources`→위반 없음(`container.py:136-157`, `runtime.py:1654-1671`). 그래서 driver 는 지시·store·notifier·grounding·조사·tracer·신선도·커널 도구·결정론 갈래·집행 판정을 모두 명시 주입으로 강제한다(`runtime.py:1673-1696`, `:1819-1876`). 설계 영향: 매니저 에이전트 조립도 같은 강제를 따라야 한다.
9. **`RunContext` 를 손으로 만들면 durable 중지 확인, stale claim 확인, 정책의 token_budget 이 빠진다.** 실측에서 token_budget 이 None 이 돼 모델 팩토리가 거부했다(`runtime.py:1705-1708`).
10. **관측 발화의 예외를 tick 이 잡지 않으면 관측 결함 하나가 결정론적 무한 재시도가 된다**(`runtime.py:1880-1886`).
11. **원장 주입이 `if` 안에 있어 조용히 버려진 적이 있다**(`runtime.py:3519-3522`, "wiring exists vs wiring runs"). 설계 영향: 3.2절의 인메모리 원장 문제와 같은 부류다.
12. **`None` 을 명시로 넘겨도 키워드 존재만 보는 AST 센서를 통과한다**(`parts.py:3211-3212`).

### 7.3 도구·권한
13. **광고는 테넌트 허용목록과 capability 까지 좁힌다.** 넓게 보여 주면 모델이 거절당할 도구를 계속 고른다(`runtime.py:2260-2263`, `:2332-2337`). **quota·audit 를 빼면 R3 가 영구 거부되고, 그 거부는 정책 거부와 모양이 같다**(`runtime.py:2265-2267`).
14. **승인 대기를 성공으로 말하면 모델에게 거짓을 말하는 것이다.** 사유 없이 침묵하면 모델이 같은 호출을 반복한다(`kernel_tools.py:22-24`, `executor_seam.py:10-12`).
15. **도구 안에서 outbox 에 enqueue 하면 에이전트가 자기 행동을 승인하는 경로가 생긴다.** enqueue 는 사람이 승인한 트랜잭션에서 끝낸다(`executor_seam.py:90-94`).
16. **집행 capability 를 켜는 일은 네 곳이 함께 움직인다**(TOOL_SPECS, capability_catalog, 지시 매핑, 요청자를 에이전트로 기록하는 승인 사슬). 요청자와 승인자가 같으면 승인 행이 점주 검토함에서 제외돼 **아무에게도 보이지 않는다**(`instructions.py:211-220`).
17. **subagent 의 독립 영속·손자 금지는 `deepagents==0.7.5` 구조가 주는 보장이라 업그레이드가 조용히 깰 수 있다**(`subagent_authority.py:18-24`). **차단 목록을 리터럴로 두면 도구 이름 변경 때 조용히 빗나간다**(`subagent_authority.py:49-60`). 설계 영향: 기본 general-purpose subagent(2.6절)도 같은 버전 의존 구조의 일부다.
18. **게이트웨이 차단을 빈 메시지로 돌려주면 ReAct 루프가 "할 말이 없다" 로 읽고 조용히 끝난다**(`model_seam.py:40-45`, `:131-137`). **도구 호출 payload 에 OpenAI 형상의 `name` 키를 쓰면 개인 식별 가드에 걸려 모든 도구 호출이 차단된다**(`model_seam.py:300-303`).
19. **`TokenBudget` 은 호출당 슬라이스다.** 누적 상한을 넣으면 첫 호출이 run 전체 예산을 예약해 두 번째 호출이 막힌다(`run_context.py:171-183`).

### 7.4 장시간·예약
20. **조사를 tick 안에서 끝낼 수 없는 이유는 물리다**(job 최대 24시간 > run lease 최대 1시간, `runtime.py:1984-1989`). 설계 영향: 매니저 에이전트의 한 번 깨어남은 lease 안에서 끝나야 하고, 그보다 긴 작업은 별도 큐로 보내야 한다.
21. **lease 는 스스로 연장되지 않는다.** `assert_running` 의 production 호출자가 0건이어서 120초를 넘는 작업은 다른 워커가 다시 집었다(`dossier_graph_seam.py:28-33`).
22. **상한 `DEFAULT_MAX_MODEL_CALLS` 를 24에서 400으로 올린 이유**: 끊긴 실행은 오류가 아니라 미완성 답으로 보인다. 그래도 유한하게 둔다(`apps.py:39-45`). **recursion_limit 은 모델 호출 상한보다 커야 한다**(`apps.py:47-51`). 설계 영향: /tick driver 의 60(`tick_driver.py:51`)과 함께 다시 정해야 한다(3.2절).
23. **그래프 상태에 도메인 dataclass 를 넣으면 역직렬화 경고가 나고 tuple 이 list 로 돌아온다**(`src/infrastructure/agents/work_engine.py:24-29`). 설계 영향: 장기 상태를 checkpoint 에 둘수록 이 문제가 커진다.
24. **권한을 잃은 접수자를 대신해 원천을 읽지 않는다. 사람에게 넘긴다**(`consume_manager_wakeups.py:85-86`). 설계 영향: 에이전트가 깨어날 때마다 이 확인이 run 생성 전에 와야 한다.
25. **자동화 event_id 를 분에 묶지 않으면 재시도가 run 과 승인 요청을 복제한다. 시각은 서울 기준이다**(`automation_scheduler.py:10-25`).
26. **자율 run 은 서비스 주체가 소유해야 한다.** 점주 actor 로 만든 run 의 승인 요청은 자기 요청이라 검토함에서 제외된다(`automation_scheduler.py:3-8`, `runtime.py:2166-2171`). 설계 영향: 매니저 에이전트 run 의 actor 를 접수자(점주)로 둘지 서비스 주체로 둘지가 승인 가시성을 바꾼다.

### 7.5 관측
27. **LangSmith 환경이 상속되면 두 번째 싱크가 생긴다.** mgr01 모델 호출은 tracing 을 끄고 callbacks 를 비운다(`manager_intelligence.py:240-247`). AGENTS.md 규칙 5(Langfuse 하나)와 같은 이유다.
