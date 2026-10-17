# Phase 6.3 반복 선택 저장 경계

작업 위치는 `codex/plan70-phase6` worktree입니다. primary와 공용 조립·runner·UI는 이 작업에서 수정하지 않았습니다. 0190은 통합 담당자의 PG 53303에서 정상 적용됐으며 SHA-256 `92B4559EA1662BE55F72440F4CA002E8481EEA7FE76F1D520BBCB11AA8DE052E`로 불변입니다. 이 작업자는 PG·DDL·브라우저를 실행하지 않습니다.

## 실제 선택과 반복 판단

`ManagerAgentActionChoicesPort.choose(context, *, tool_name, selection_id, tool_call_id, arguments)`를 구현했습니다. 반환은 `choice_id`, `handed_over`, 실제 인계의 `result_ref`와 `case_version`입니다. `selection_id`는 저장된 AI 메시지의 서버 ID이고 `tool_call_id`는 실제 ToolRuntime ID입니다. 모델 인자로 받지 않습니다. 통합 담당자가 정책·schema·quota를 허용한 뒤 부모의 읽기 4개와 Case 도구 5개에 연결합니다. 조사 child는 별도 읽기 객체를 사용합니다.

반복의 정본은 `manager_action_repetition.MAX_SAME_ACTION_REPEATS=2`와 `is_repeated_action`입니다. Case별 최근 두 선택이 현재 선택과 같으면 세 번째 선택에서 기존 업무 handler를 실행하지 않습니다. Case lock 아래 선택 증거, 기존 인계 전이, 실제 terminal receipt, own stop, 약속 취소를 같은 transaction에서 저장합니다. Decision, 새 approval, 새 Case를 만들지 않습니다.

동일성은 `tool_name`, 고정 행동 종류, 실제 자료 coverage와 조회일, 정렬된 누락 입력 코드입니다. 행동 종류는 읽기 `READ`, 계산 `COMPUTE`, 예약 `WAIT`, 결과 보고 `REPORT`, 완료 후보 `COMPLETION_CANDIDATE`, 질문 `REQUEST_MISSING_INPUT`, 인계 `ESCALATE`입니다. 기존 ActionSignature의 행동 종류를 이 닫힌 업무 도구 목록에 대응했습니다. Case lifecycle은 동일성에 넣지 않습니다. 첫 결과가 업무를 진행시켰다는 이유로 같은 선택의 연속 횟수가 초기화되면 안 되기 때문입니다. 질문·결과 본문도 동일성에 넣지 않습니다.

파일·기억·대화 답변·업무 초안 도구는 이 Case 업무 카운터에서 제외합니다. 업무 선택에 해당하지 않고 기존 프레임워크 한도와 각 저장 경계를 사용합니다. 메시지 run에 Case를 만들어 붙이지 않습니다.

## 현재 권한과 저장 계약

새 표는 `agent_manager_action_choices`입니다. 원 접수자와 정확한 현재 역할·매장, service identity/credential/epoch, 현재 accepted 또는 deadline source, Case 버전의 own receipt chain, 실행 lease와 frozen policy/control을 확인합니다. frozen control은 `RunContextResolver._control_from_policy`로 실제 저장된 정책에서 재도출합니다. `_to_state.control`의 기본값으로 비교하지 않습니다.

허용 도구 이름 외에 `forbidden_actions`도 application, adapter, SQL에서 거절합니다. 실제 risk는 읽기 3개 R0, `manager_margin_compute` R2, Case 도구 5개 R1입니다. schema ref를 allowed_tools의 값으로 해석하지 않습니다. 잘못된 schema·날짜·예약 상태, 부족한 실제 완료 증거, 현재 권한 거절은 witness를 만들기 전에 차단합니다. `repeated_action`은 같은 cursor의 시스템 인계 helper에서만 사용하며 모델의 공개 인계 reason 목록에 추가하지 않았습니다.

증거에는 본문 대신 닫힌 코드와 해시만 저장합니다. request hash는 같은 selection/call의 인자 변경을 감지합니다. counter의 기한과 retention ref는 accepted/deadline 원천의 정확한 운영 기한을 사용합니다. 짧은 private 질문·결과 보존기간으로 횟수가 초기화되지 않습니다. 새 wakeup에서도 같은 Case의 운영 기한 안에서 이전 선택을 읽습니다.

0190은 signature의 정렬된 compact JSON을 필드별로 조립하여 Python `_digest`와 같은 SHA-256을 검사합니다. 공백이 들어가는 `jsonb::text` 전체를 해시하지 않습니다. DB는 Case별 최근 두 증거와 세 번째 표시를 대조하고, deferred commit에서 실제 receipt·Case·원 producer pin·own stop·약속 0을 확인합니다. 함수는 `CREATE OR REPLACE`이며 내부 함수의 PUBLIC/authenticated 권한을 닫았습니다.

continue 응답 재생은 증거를 늘리지 않습니다. 이미 인계한 같은 선택의 응답 유실은 기존 strict producer terminal 검증을 같은 cursor에서 재사용하여 저장된 결과만 반환합니다. `terminal_receipt_in_transaction`은 기존 검사를 옮긴 helper입니다. 새 model/tool 호출, 다른 call, 만료된 lease, 다른 producer pin의 권한으로 사용하지 않습니다.

## 확인한 결과

- lifecycle 변경 때문에 반복이 초기화되는 실제 단위 RED: **1 failed / 11 passed**. 고정 행동 종류로 바꾼 뒤 관련 **37 passed**입니다.
- forbidden 직접 호출과 짧은 private TTL의 counter 초기화 RED: **2 failed / 12 passed**. 각 경계를 고친 뒤 관련 **39 passed**입니다.
- 도구에 다른 고정 행동 종류를 붙이는 domain 반대대조는 **1 failed / 7 passed**로 확인했습니다. 닫힌 semantic map과 값 객체를 일치시켰습니다.
- 최종 변경 및 영향 모듈 단위: **65 passed**입니다. 선택, domain, 기존 followup, 질문 읽기, activity 읽기를 실행했습니다.
- 실제 중앙 포트를 반환하는 TYPE_CHECKING 구조 증명과 함께 mypy **5개 소스**가 통과했습니다. Ruff **9개 파일**이 통과했습니다.
- 항상 켜진 adapter 센서 `no_new_port_is_declared_without_an_adapter`: **1 passed**입니다. 예외를 추가하지 않았습니다.
- 신규 `test_manager_agent_action_choices_pg.py` **16건**과 기존 질문 목록 회귀 **6건**을 **수집만** 했습니다. PG·DDL·브라우저는 실행하지 않았습니다.

작성한 PG는 실제 handler 두 번 후 세 번째 handler 0, 원자 인계와 own stop, continue/terminal 응답 재생, 같은 call의 다른 AI ID 거절, 현재 역할·service·lease·정책·schema·날짜·시스템 reason 거절, 실제 사람 확인 부족, source-only Case, 가짜 인계의 rollback, 짧은 private TTL, 실제 새 source wakeup의 횟수 유지, frozen forbidden의 direct port/DB 반대대조를 포함합니다. 실제 그래프·policy/quota/audit·durable END·outer stop CAS 시험은 통합 담당자의 별도 PG 파일에 있습니다.

기존 focus 27708은 **3 failed / 6 passed, 58.98초**였습니다. 질문/current role/TTL은 해결됐지만 신규 head 시험이 NEEDS_TAKEOVER에서 stop을 불법 호출했습니다. 해당 fixture를 기존 `test_manager_activity_pg.py`의 정본 human resume→Case CAS로 고쳤습니다. 이 fixture 수리의 PG 재실행은 아직 하지 않았습니다.

다음 확인은 통합 담당자의 단독 PG 실행입니다. 0190 첫 적용 이후에는 이 파일을 고치지 않고 필요한 수리를 새 forward migration으로 처리합니다.

## 첫 DB 적용 시도와 문법 수리

통합 담당자의 PG 43757은 **exit 1, 31 errors, 11.83초**였습니다. 0190의 `require_manager_action_choice` 함수가 첫 signature 종류 비교의 `CASE`에서 SyntaxError로 컴파일되지 않아 setup 단계에서 멈췄습니다. 기능 시험은 **0건 실행**됐습니다. 통합 담당자가 전용 k05 DB에서 새 choice 표와 guard 함수가 모두 없음을 조회해 0190 전체 rollback·미적용을 확인했습니다.

미적용 초안 수리 허용 범위에서 세 가지 SQL `CASE` 표현식에 괄호를 넣었습니다. signature 종류, Case 버전 증가, 중첩 SELECT의 실제 risk 비교입니다. PL/pgSQL의 IF delimiter와 SQL CASE를 명확히 구분한 문법 수리이며 권한·hash·인계 조건은 바꾸지 않았습니다. 적용된 0186~0189와 Python 소스·시험은 수정하지 않았습니다. 수리 후 SQL의 세 표현식을 정적으로 대조했습니다. DB 컴파일·기능 확인은 아직 재실행하지 않았고 통합 담당자가 수행합니다.

## 정상 DDL 적용 후 남은 두 소유 실패 수리

통합 담당자의 PG 53303은 **5 failed / 26 passed, 226.39초**입니다. 0190이 정상 적용돼 이후에는 0186~0190을 수정하지 않습니다. 소유 direct PG의 두 실패를 좁게 수리했습니다. 다른 세 실패는 통합 담당자가 처리합니다.

첫 실패는 `obsolete-worker`로 같은 terminal 선택을 재호출할 때입니다. strict terminal reader는 현재 정확한 producer 증거를 찾지 못해 `None`을 반환했으나 소비 adapter가 인자 변조와 같은 `ManagerContractConflict`로 분류했습니다. 현재 receipt가 없거나 정확한 Case·버전·result ref·own stop 증거가 없으면 `PermissionDenied`로 구분했습니다. 실제 현재 proof가 맞는데 request hash가 바뀐 경우는 기존 conflict를 유지합니다. 결과 반환과 거절 조건은 그대로이며 권한을 넓히지 않았습니다.

이 소비 경계 단위 RED는 **6 failed / 1 passed**, 수리 뒤 **7 passed**입니다. 같은 결과 재생, 인자 hash 변조, receipt 없음·다른 receipt·Case·버전·ref·own stop 없음의 거절과 witness 추가 0을 확인합니다. 최종 관련 선택/domain/followup 단위는 **49 passed**입니다. 변경 source mypy **1개**, Ruff **3개 파일**이 통과했습니다.

두 번째 실패는 짧은 private TTL 시험의 조회 fixture가 기본 tuple 행을 dict처럼 읽은 오류입니다. 그 시험의 세 번째 실제 인계는 이미 PG에서 통과했습니다. 조회만 `row_factory=dict_row` cursor로 바꿨습니다. 해당 PG의 재실행은 아직 하지 않았습니다. 신규 forward 0191은 필요하지 않습니다.
