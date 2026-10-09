# Phase 5 깨우기와 현재 권한 확인

PLAN_70의 5.1, 5.2, 5.4를 구현합니다. 메시지마다 서비스 주체가 소유하는 run을 1개만 만들고, 접수자는 `acting_for`로 기록합니다. 멱등 키는 메시지 ID에만 묶습니다. claim generation이 바뀌어도 같은 run을 복구합니다.

## 현재 진행

개발 프로토콜과 기존 대화 저장소, 메시지 claim, run factory, 서비스 주체 확인 경로를 읽었습니다. `korean-plain-writing`과 `ponytail` 스킬을 적용합니다. 매장 선택은 API가 메시지에 고정한 `selected_store_id`를 읽고 검증합니다. root와 신규 포트 및 migration 0180을 합의했습니다.

신규 도메인 시험을 먼저 작성했습니다. RED 실행과 구현 결과는 아래에 기록합니다. PG 시험은 coordinator가 한 프로세스로 실행합니다.

## 구현과 검증

- `ManagerAgentWakeup`은 메시지, 예정 확인, 원천 영수증, 책임 회차의 순수 멱등 규칙을 둡니다. 메시지는 claim generation을 키에 넣지 않습니다. 원천 영수증은 업무별로, 예정 확인과 회차는 회차별로 구분합니다.
- `PostgresManagerAgentWakeups.ensure_message`는 기존 source loader의 대화 잠금, 현재 권한, claim, 보존 검사를 재사용합니다. 메시지에 저장된 매장 선택을 읽습니다. 진행 중인 대화 run이 있으면 신규 run을 만들지 않습니다.
- 서비스 주체는 기존 `resolve_platform_service_principal_from_cursor`로 확인합니다. 같은 트랜잭션에서 정본 run factory의 canary·artifact·정책 freeze 경로를 호출하고 source binding을 저장합니다. 원문은 복사하지 않습니다.
- `assert_current`와 `load_input`은 현재 접수자 역할·멤버십, 저장된 매장 선택, source hash, 소스 및 대화의 보존 기한, 서비스 주체의 자격·철회 세대, 실제 durable identity를 재확인합니다. source processing lease와 실행 권한을 혼동하지 않으므로 receipt를 재claim해도 원래 run을 유지합니다.
- migration 0180은 메시지별 run 1개와 immutable binding을 DB에서 강제합니다. 후속 Phase의 다른 source는 각 source admission을 붙인 뒤 사용합니다.

RED: `uv run --frozen --no-sync pytest test/unit/domain/test_manager_agent_wakeup.py`는 신규 모듈이 없는 상태에서 수집 실패했습니다. GREEN: 도메인과 frozen identity 변조 차단 시험 24건이 통과했습니다. 소유 소스 4개 파일의 mypy와 소유 파일 ruff가 통과했습니다.

PG 시험은 `test/integration/test_manager_agent_wakeup_pg.py`에 작성했습니다. 실제 canonical run factory, canary, frozen snapshot을 사용하고, 정책 내용만 고정 대역으로 넣습니다. coordinator가 단독 실행할 예정입니다. 전체 품질 게이트와 운영 결선은 root가 실행합니다.

## 이어서 구현할 부분

root가 메시지 pass, 답변 publication, 매장 선택 질문 publication을 같은 담당에게 추가 배정했습니다. run lease와 현재 source를 같은 트랜잭션에서 검증해 결과를 저장하고, 기존 private publication helper를 재사용합니다. 새 publication 원장 번호를 root와 조율합니다.

추가 구현은 `ProcessManagerAgentMessage`, `RunManagerAgentMessages`, `PostgresManagerAgentMessages`, `PostgresManagerAgentMessageProcessingRepository`입니다. 기존 binding이 있으면 메시지 claim을 다시 만들지 않고 graph 상태를 봅니다. 이는 유효한 run이 돌아가는 동안 접수 시도 한도를 써 버리는 문제를 막습니다. 답변은 현재 graph lease, 버전, 중지, 접수자 권한, 원문 hash, 보존 기한을 같은 트랜잭션에서 확인한 뒤 저장합니다. 최초 메시지 lease가 만료되거나 세대가 바뀌었어도 실제 graph run의 결과를 현재 세대에서 완료합니다. 같은 도구 호출의 본문이 바뀌면 거부하고, 이미 답변을 저장한 뒤의 최종 응답은 같은 결과를 재사용합니다.

0182는 답변 원장과 신규 metadata discovery를 추가합니다. 기존 retirement는 메시지 content와 frozen input의 만료, 접수자 역할, 서비스 자격 철회까지 확인하도록 보강합니다. 구형 discovery는 유지하며, 새 discovery는 권한이 없어진 입력도 metadata로 발견해 명시적으로 닫습니다. 다매장 미선택 입력은 실제 대화에 질문을 쓰고 완료하지만, run이나 도구 권한을 만들지 않습니다.

추가 worker 도메인의 RED는 신규 모듈 없는 상태의 수집 실패로 확인했습니다. 소유 단위 시험은 31건 통과했습니다. 실제 PG 시험은 작성만 했습니다. 최초 21건의 수집을 확인했고, retirement PG 3건을 추가했습니다. SQL과 PG 실행 검증은 root가 담당합니다. `_to_state`가 만든 control은 기본값이며 신규 저장소에서는 읽기·처리 완료 metadata용 context에만 씁니다. 실행 context는 root의 `RunContextResolver`가 frozen policy에서 만듭니다.

## PG 첫 실행에서 확인한 권한 결함

root가 공유 PG 5파일 45건을 실행한 결과는 23건 통과, 22건 실패입니다. 22건은 immutable binding을 `FOR UPDATE`로 읽으면서 app의 UPDATE 권한을 요구한 같은 원인입니다. 이 표에는 SELECT와 INSERT만 허용한 것이 맞습니다. 대화 row 잠금이 이미 run 생성의 상호 배제를 보장하므로 binding의 불필요한 잠금을 뺐습니다. 같은 권한 함정이 있는 SELECT 전용 private content의 `FOR SHARE`도 뺐습니다. source와 보존 기한의 현재 검사는 publication 전후에 같은 트랜잭션에서 유지합니다. 권한 grant는 넓히지 않았습니다.

다음 재실행은 소유 PG 2파일 24건이며, 6건 통과와 18건 실패입니다. 실패는 시험 helper가 `make_run_context`에 identity를 잘못 전달한 공통 원인입니다. 이 helper는 identity를 context에 넣지 않고 내부 `make_identity`의 인자로 넘깁니다. 제품 계약은 바꾸지 않았습니다. 시험 context를 실제 `PostgresRunStateStore`와 `RunContextResolver`로 복원하도록 고쳤습니다. fixture의 고정 정책에는 resolver가 요구하는 명시 예산 항목을 넣습니다. 따라서 저장된 identity, policy, 예산 제어를 함께 복원합니다.

수리 뒤 root가 같은 소유 PG 24건을 다시 실행했습니다. 39.77초에 24건이 통과했습니다. 이 결과는 wakeup, publication, store 질문, 현재 권한 철회와 만료 retirement의 PG 검증입니다.

## 답변 도구와 대화의 즉시 이어가기

`ManagerAgentGraphRunner`는 기존 `AgentGraphDriver`와 `piece_recursion_limit`을 그대로 씁니다. 한 조각은 모델 호출 4회 이하이며, 요청 시간에 여유가 있으면 저장된 checkpoint를 `None`으로 바로 이어갑니다. 초기 source는 1회만 읽어 식별번호를 가리고, 배포된 manager skill을 같이 제공합니다. 요청의 다음 호출 창과 안전 여유가 부족하면 `manager.request_window`와 `done=False`로 돌려 다음 tick에서 재개합니다. 정책·예산·중지는 이 시간 대기와 다르게 유지합니다. 이어 갈 checkpoint가 없는 recursion 오류는 실패이며, 모델 호출 총한도는 `budget_exhausted`입니다.

매 모델·도구 호출 전에는 실제 resolver, 접수자 권한·source 보존, graph lease의 owner·version·expiry·stop을 다시 확인합니다. graph factory는 같은 확인 함수를 기존 `RunAuthorityMiddleware`에 주입합니다. 이름 있는 하위 에이전트는 그 함수를 상속합니다. 최종 AI 답변이 있고 도구가 답변을 저장하지 않았다면 기존 `publish_answer`로 저장합니다. 이미 저장한 답변은 재사용하고, 저장된 답변도 최종 문장도 없으면 완료라고 하지 않습니다.

`build_manager_answer_tool`의 모델 인자는 `text` 1개입니다. run과 source는 서버 context로 묶고 호출 ID는 `ToolRuntime.tool_call_id`에서 받습니다. 임의 호출 ID나 다른 매장 runtime은 거부합니다. 생태계 스킬과 [공식 ToolRuntime 문서](https://docs.langchain.com/oss/python/langchain/tools), [공식 checkpoint 문서](https://docs.langchain.com/oss/python/langgraph/persistence)를 확인했으며, 이 PC의 설치본에서 signature와 실제 tool injection을 검증했습니다. 관측 설정은 기존 self-host Langfuse 규칙을 유지합니다.

이 추가 작업의 RED는 신규 runner 모듈이 없는 상태의 수집 실패로 확인했습니다. 기존 소유 시험과 새 runner·tool 시험을 함께 실행한 결과는 45건 통과입니다. 실제 LangChain 그래프가 조각마다 모델 호출 4회 이하로 즉시 이어 가고, 요청 창이 닫힌 노드를 다음 요청에서 다시 시드하지 않고 재개한다는 검증을 포함합니다. 현재 중지, 모델 호출 총한도, 복구점 없는 recursion 오류, 빈 완료 문장도 구분합니다. 소유 ruff와 신규 경로 mypy 4파일이 통과했습니다. 추가 PG 시험은 `test/integration/test_manager_agent_runner_pg.py`의 4건이며 수집만 확인했습니다. 실제 실행은 root가 담당합니다.

## 보존 정리 조사와 checkpoint 만료 보강

현재의 `PostgresCheckpointSweeper`는 종료된 run의 LangGraph checkpoint를 기본 30일 뒤 삭제합니다. `graph_runs` 자체를 삭제하지 않습니다. `src`와 `scripts`의 실제 DELETE 호출처를 조사했지만, `agent_conversation_contents/messages`를 물리 삭제하는 운영 Python 경로는 찾지 못했습니다. 기존 migration의 K15 purge 주석은 실행 코드가 아닙니다. 이번 보강을 개인 원문의 전체 물리 파기라고 표시하지 않습니다.

[자율형 매니저 계약](../../../specs/autonomous_manager_contract.md)의 2절은 접수된 업무 참조를 초안 TTL·대화창과 독립해 유지합니다. 7절의 6번은 원문 삭제 뒤의 최소 참조를 governance 계약으로 정합니다. migration 0182의 publication은 source와 result message를 모두 참조하고, 0180의 wakeup은 source message와 graph run을 참조합니다. 따라서 향후 원문 row 파기는 publication, wakeup, processing과 message, content 순서를 검토해야 합니다. 기존 accepted Intent/Decision/snapshot의 추가 FK와 최소 감사 기록도 확인해야 합니다. checkpoint 삭제만으로 이 원장들을 지우거나 비공개 답변을 별도의 공개 링크로 복사할 근거는 없습니다.

신규 mgr01 agent의 checkpoint는 frozen `manager_input_expires_at`에 먼저 닿으면 30일을 기다리지 않고 정리하도록 고쳤습니다. 이 값은 source binding과 같은 값임을 0180 trigger가 검증합니다. tenant-only app 연결로 private binding을 직접 조회하면 RLS로 0행이므로 graph run의 실제 저장 메타데이터를 씁니다. 입력 만료는 worker clock 대신 DB `clock_timestamp()`로 확인합니다. 종료 상태와 lease 없음 조건은 유지합니다. wakeup, publication, source, run, 접수 업무 참조는 삭제하지 않습니다. 유효하지 않은 신규 agent 만료 메타데이터는 보존 작업 오류로 드러납니다.

RED는 신규 source 만료 조건이 없던 실제 단위 시험의 1 failed/8 passed입니다. GREEN은 보존 소유 시험과 기존 composition 시험 10건 통과이며 mypy 소스 1개도 통과했습니다. 새 PG는 `test/security/test_manager_checkpoint_retention_pg.py`의 4건입니다. 만료된 terminal checkpoint 조기 삭제, running/leased 보존, 미만료 보존, 다른 테넌트 격리, worker의 미래 시각으로 입력 만료를 꾸미지 못하는 조건을 작성했습니다. root가 기존 `test/security/test_checkpoint_retention_pg.py`와 함께 단독 실행합니다.

root의 첫 PG 실행에서 신규 보존 4건이 모두 fixture의 `saver.put` 단계에서 실패했습니다. fresh schema에 LangGraph의 `checkpoint_blobs`가 없었습니다. 기존 보존 PG와 같은 explicit admin `run_setup=True` 준비를 fixture에 추가하고 연결을 닫도록 고쳤습니다. 이 준비는 private intake보다 먼저 실행합니다. app의 tenant-bound saver에서는 DDL을 실행하지 않으며 기존 runtime DDL 금지 가드는 유지합니다. 제품 보존 판정은 바꾸지 않았습니다.

fixture 수리 뒤 root의 재실행에서 신규 보존 PG 4건이 모두 통과했습니다. 같은 전체 실행은 다른 native 접수 시험을 포함해 22건 통과·2건 실패, 48.32초입니다. 2건은 다른 담당의 반복 책임 접수 수리 대상이며 이 보존 결과와 구분합니다. 보존 4건의 성공을 Phase 5 전체 성공으로 사용하지 않습니다.

## 실제 manager service 도구의 정책 경계

신규 `ManagerServiceToolMiddleware(ctx=context, gateway=tool_policy)`가 native 도구 6개를 기존 `PolicyBoundExecutor`로 감쌉니다. 도구는 `manager_answer`, `manager_propose_intents`, `memory_query`, `memory_write`, `memory_edit`, `memory_forget`입니다. frozen allowlist, 등록 schema/hash, quota, 승인 종류와 결과 감사를 통과한 뒤 실제 handler를 호출합니다. 별도 stub을 실행하거나 기존 커널 handler로 돌리지 않습니다. 이미 경계가 있는 읽기 도구 4개와 transient 파일·task 도구는 통과시킵니다.

호출 ID는 injected runtime에서 읽고 tool request와 같은지 확인합니다. 모델의 actor/store/policy 입력은 닫힌 등록 schema로 거부합니다. 설치되지 않은 service 이름은 인가하지 않으므로 readonly child의 write 호출도 거절됩니다. `goal_title=null`은 선택 string 계약에 맞춰 생략합니다. handler의 실제 반환은 그대로 전달하며, 감사에는 입력 hash와 출력 hash/ref 및 상태만 기록합니다. private 본문이나 예외 원문을 감사 JSON에 넣지 않습니다. async도 같은 executor를 사용하고 실제 handler는 원래 event loop에서 실행합니다.

조립은 manager 부모의 `extra_middleware=[ManagerServiceToolMiddleware(ctx=context, gateway=tool_policy)]`로 합니다. 클래스의 `parent_only` 표식은 설명용이며 실제 하위 에이전트 제외는 공용 `PARENT_ONLY_MIDDLEWARE` tuple에 이 클래스를 넣어야 합니다. 공용 파일은 root 소유이므로 root에 반영을 요청했습니다. 현재 권한·lease·deadline 가드는 바깥의 기존 RunAuthority 경계가 계속 소유합니다.

RED는 신규 middleware 모듈이 없는 상태의 수집 실패입니다. GREEN은 전용 단위 20건 통과입니다. 실제 LangChain sync/async 그래프의 ToolRuntime 주입, 6개 service의 quota 1회·감사 1회, allowlist/schema/quota 거부, private 감사 누출 없음, 기존 read 경계 비중복을 확인했습니다. 소유 ruff와 mypy 소스 1개도 통과했습니다. 공용 runtime 결선과 PG는 root가 검증합니다.
