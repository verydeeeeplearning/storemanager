# Phase 5 매니저 에이전트 조립 기록

작성일: 2026-10-09. 담당 범위는 5.5, 5.8의 조립 부분, 5.14, 5.15, 5.16, 5.18입니다. 공용 runtime과 도구 서비스 결선은 조정 담당이 진행합니다.

## 인터페이스

`build_manager_agent(container, *, model, tools, profile_loader, checkpointer, extra_middleware=(), max_model_calls=400, subagent_tools=None)`를 제공합니다. `tools`는 같은 run에 결속된 서비스의 `BaseTool` 목록입니다. `profile_loader(StoreId)`는 `menu`, `prices`, `opening_hours`, `staff`, `sources` 키를 가진 매장 읽기 모델을 반환합니다. 누락한 키는 빈 목록으로 표시합니다. 반환값은 원천 자료이고 시스템 지시로 승격하지 않습니다.

첫 그래프 입력은 `manager_agent_initial_input(initial)`을 지납니다. 배포된 `SKILL.md` 3개를 코드가 읽고 프레임워크의 `create_file_data`로 초기 `files` 상태에 넣습니다. 모델의 `read_file`은 `StateBackend`만 읽습니다. 실행 중 서버 파일 읽기를 거부하는 시험에서도 skill 본문을 읽었습니다. 다음 tick의 재개 입력 `None`은 기존 체크포인트의 파일을 쓰므로 다시 주입하지 않습니다. 웹 서버에서 `FilesystemBackend`를 쓰지 않는다는 Deep Agents memory 스킬의 명시 규칙을 적용했습니다.

`protect_manager_checkpointer(saver)`는 같은 saver의 직렬화 경계를 보호합니다. 접속·tenant 결속을 바꾸지 않습니다. 메시지 본문·도구 인자·artifact를 대상으로 기존 D-57 가드를 적용하고 도메인 ID와 멱등 hash는 바꾸지 않습니다. 초기 입력은 `before_model`보다 먼저 저장되므로 middleware만으로 저장 보호를 주장하지 않습니다.

## 구현과 검증

설치본은 `uv run --frozen --no-sync`로 Deep Agents 0.7.5, LangChain 1.3.15, LangGraph 1.2.11을 확인했습니다. [공식 skill 문서](https://docs.langchain.com/oss/python/deepagents/skills), [하위 에이전트 문서](https://docs.langchain.com/oss/python/deepagents/subagents), [체크포인트 문서](https://docs.langchain.com/oss/python/langgraph/persistence)를 확인했습니다. API 사용은 설치본의 시그니처와 실제 그래프로 검증합니다.

실패 시험을 먼저 작성했습니다. 매니저 모듈이 없는 상태의 수집 실패를 확인한 뒤 구현했고, 실제 그래프에서 드러난 실패를 고쳤습니다. 실프로필 어댑터도 모듈이 없는 상태의 수집 실패를 먼저 확인했습니다.

| 검사 | 실행 결과 |
|---|---|
| `uv run --frozen --no-sync pytest test/unit/agents/test_manager_agent.py test/unit/agents/test_manager_agent_profile.py` | 30 passed, 6.58초 |
| 소유 Python 파일 8개의 `ruff check`와 `ruff format --check` | 통과, 8개 파일의 서식 확인 |
| 소유 소스 파일 4개의 `mypy` | 통과 |
| `test/integration/test_manager_agent_checkpoint_pg.py` | 조정 담당의 PG 통합 실행에서 4개 통과 |
| `test/integration/test_manager_agent_profile_pg.py` | 조정 담당의 PG 통합 실행에서 4개 통과 |

PG 시험은 조정 담당이 단독으로 실행합니다. 전체 품질 게이트는 조정 담당이 실행합니다. 따라서 위 국소 검사를 Phase 5 전체 완료로 세지 않습니다.

실제 그래프 시험은 질문 답변과 업무 초안, skill 3개의 발견과 본문 읽기, 부모와 조사 에이전트의 동일 게이트웨이 run 문맥, 조사 20회 상한, 조사 중 접수자 권한 철회, 조사 파일 쓰기 거절을 확인합니다. 매니저는 등록된 효과 `NONE` 도구만 받습니다. 미등록 도구와 직접 게시·발송 도구를 자율도 레벨로 열 수 없습니다.

Privacy 시험은 초기 `input` 체크포인트를 포함해 메시지 상태와 pending writes의 실제 저장 바이트를 확인합니다. AI 메시지의 도구 인자, ToolMessage 본문과 artifact, 모델 최종 문장도 가립니다. 메시지·도구 호출 ID, 업무 참조, 검토 hash를 유지합니다. 동기와 비동기 실행을 확인했습니다. 기존 D-57 함수의 은행 계좌번호 탐지 공백은 이 작업에서 임의로 새 규칙을 만들지 않고 유지합니다.

## 실제 매장 프로필

`PostgresManagerAgentProfile(conn_factory, *, access: ConversationAccess).load(StoreId)`를 제공합니다. 매번 테넌트 GUC와 접수자 claim을 적용하고 기존 `require_store_in_scope`로 현재 활성 멤버십과 매장 소속을 확인합니다. 역할은 점주·본사 관리자·매장 관리자로 한정합니다.

이 adapter의 StoreId는 정본 `src.domain.value_objects.identifiers.StoreId`입니다.
에이전트 donor 타입을 persistence에서 직접 import하지 않습니다. composition의 profile_loader
한 곳에서 실제 donor StoreId.value를 정본 StoreId로 검증·변환하여 주입합니다.

| 반환 키 | 내용과 정본 |
|---|---|
| `menu` | `{menu_key, name}` 목록입니다. 기존 재무 서비스의 최신 적용 이력 읽기 규칙을 사용합니다 |
| `prices` | `{menu_key, sell_price_krw}` 목록입니다. 가격이 입력된 메뉴만 싣습니다 |
| `staff` | `{alias: "직원 1", display_name: "김**", role: "cashier"}` 목록입니다. 해당 매장의 활성 직원 멤버십과 재직 상태만 확인합니다. 개인 ID·전화·급여·동의 참조는 모델에 전달하지 않습니다 |
| `opening_hours` | 실제 `agent_store`의 `/profile/store.json`에 있는 `attributes.영업시간` 또는 `attributes.opening_hours`만 읽습니다 |
| `sources` | `{kind, provider, status}` 목록입니다. 활성 POS 연결과 동의된 활성 리뷰 연결입니다. merchant·credential·webhook 참조는 읽지 않습니다 |
| `availability` | 값이 있으면 `available`, 자료가 없으면 `unknown`입니다 |
| `provenance` | 각 구획의 실제 정본 테이블과 프로필 경로를 표시합니다. 영업시간 자료가 없으면 출처는 `null`입니다 |

직원 별칭은 개인정보를 줄인 문맥 표시입니다. 직원 연락 도구의 대상 인가 키가 아닙니다. 직원 연락과 업무 대상 선택은 각각의 서비스가 현재 저장소에서 정본 대상을 다시 확인합니다.

현재 생산 투영기는 지역과 근로자 수만 만들고 영업시간 writer는 없습니다. 사용자 승인 범위에 따라 새 영업시간 입력 기능은 추가하지 않습니다. 원천에 영업시간이 없는 경우를 `unknown`으로 보여 주는 대조 시험을 붙였습니다.

## 실제 읽기 도구

`build_manager_read_tools(ctx, access, sources, gateway, scope, assert_runnable)`를 키워드 인자로 조립합니다. 현재 run과 접수자 `acting_for`가 같은지 확인하고 매장을 서버에서 고정합니다. 모델은 매장·테넌트·원천 권한을 고를 수 없습니다. 날짜를 쓰는 읽기 3개는 선택적인 `business_date` 조회 조건만 받습니다. 지원사업 읽기는 날짜 인자를 받지 않습니다.

각 도구는 `PolicyBoundExecutor`로 허용 도구·정본 스키마·quota·승인 감사·결과 감사를 거친 다음 실제 `PostgresManagerWorkSources`를 읽습니다. 읽기 주체는 접수자이지만 감사 주체는 원래 서비스 run으로 유지합니다. frozen identity나 policy를 고치지 않습니다. legacy plan 단계의 결정이나 권위를 만들지 않습니다.

부모는 `manager_schedule_context`, `manager_margin_evidence`, `manager_margin_compute`, `manager_grant_context`를 쓸 수 있습니다. 조사에는 R0 읽기 도구만 줍니다. `manager_margin_compute`는 기존 R2/domain 봉인 기준 때문에 조사에 내려가지 않지만, `manager_margin_evidence`에도 같은 정본 재무 서비스의 계산 결과가 들어갑니다. 모델이 산술을 새로 하지 않습니다.

이 도구들은 실행 가능한 본문이 있어 부모 전용 `KernelToolMiddleware`를 받지 않는 조사 에이전트에서도 동작합니다. 새 부모 조립에서 기존 kernel middleware가 같은 이름을 가로채지 않게 해야 합니다. 명시 조회 날짜는 canonical YYYY-MM-DD로 검증한 뒤 읽기용 identity 사본에만 반영합니다. 원본 identity·policy·acting_for 권한과 감사 주체는 유지합니다. null은 정책 봉투에서 생략하며, 날짜가 없으면 기존 원천 reader의 `unknown`과 `input:date`를 그대로 반환합니다. 임의 오늘 날짜를 쓰지 않습니다.

읽기 도구와 프로필 앞 실행 확인을 추가한 뒤 국소 47개 시험이 통과했습니다(7.31초). 소유 소스 3개의 mypy도 통과했습니다. `test/integration/test_manager_read_tools_pg.py`에 실제 재무 계산, 실제 근무·지원사업 원천, 현재 멤버십 철회, durable 감사 시험 4개를 작성했습니다. 이 새 PG 파일은 아직 직접 실행하지 않았으며 조정 담당이 실행합니다.

`build_manager_agent(assert_runnable=...)`는 `before_agent`의 프로필 조회보다 먼저 실행 확인을 합니다. 만료된 입력이나 철회된 권한으로 프로필을 먼저 읽지 않는 대조 시험이 통과했습니다.

## 현재 국소 회귀와 조립

날짜 인자를 무시하던 RED 10건을 실제 실행한 뒤 adapter를 고쳤습니다. 읽기 도구 26건이
통과했습니다(4.04초). 부모와 margin 조사 에이전트가 날짜를 전달하는 실제 graph 시험도
포함합니다. 잘못된 날짜, compact/ISO-week 날짜, 상대 날짜는 원천에 도달하지 않습니다.

설치본 `langgraph/prebuilt/tool_node.py`의 `_get_all_injected_args`도 확인했습니다.
입력 schema와 실제 함수 annotation을 함께 읽어 ToolRuntime을 찾습니다. 정본 JSON dict
schema를 쓰는 도구도 실제 graph의 부모·조사 호출이 실행되어 source를 두 번 읽었고
authorize/record_result 감사 네 개를 남겼습니다. 모델 schema에는 runtime이 없습니다.
이는 adapter.call만 호출한 시험과 구분한 실제 ToolNode 주입 검증입니다.

조립·프로필·읽기·초안 도구·도메인·서비스 소유 회귀 6개 파일을 함께 실행한 최종 결과는
**76 passed in 9.02s**입니다. 변경한 소스 2개의 mypy와 소스/시험 5개 파일의 ruff도 통과했습니다.
실PG 읽기 파일은 명시 날짜로 실제 과거 재무 계산을 조회하고 원본 권한을 유지하는 시험으로
개정했습니다. 날짜를 쓰는 실제 근무 cycle과 잘못된 날짜의 durable 감사 시험도 추가하여 6건입니다.
이 변경 후 PG 실행은 조정 담당에게 맡깁니다.

조정 담당이 shared 조립의 system_prompt/skills, 실제 답변·초안·기억 도구, driver와
`manager_agent_initial_input`을 결선했습니다. 생산 조립 시험의 답변 경로 진단과
최종 통합 게이트는 조정 담당이 진행합니다. 이 문서의 국소 통과를 Phase 5 전체 완료로
표시하지 않습니다.

## donor 의존 경계 수리

전체 harness에서 profile adapter의 donor 직접 import가 확인되어 실패한 sensor를 직접
재현했습니다(1 failed). 타입을 TYPE_CHECKING으로 숨기거나 sensor 예외를 넣지 않고 실제
domain StoreId 계약으로 바꿨습니다. profile unit/PG fixture도 같은 계약을 쓰고 composition의
profile_loader 결선에서만 donor 변환을 합니다. 공유 파일의 다른 provider-window 변경은
수정하지 않았습니다.

수리 뒤 profile/agent/current private source TTL/donor harness 국소 회귀는
**40 passed in 8.96s**입니다. 실제 profile adapter와 composition mypy 소스 2개가 통과했고,
변경 소스/시험 4개의 ruff와 format 검사도 통과했습니다. profile PG 4건은 collect-only로
확인했으며 이 수리 뒤 실제 PG 실행은 조정 담당이 맡습니다.
