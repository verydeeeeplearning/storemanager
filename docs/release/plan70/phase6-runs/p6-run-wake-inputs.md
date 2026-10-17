# Phase 6 운영 입력 구현 기록

작업 위치는 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`입니다.
기본 checkout은 Phase 5 검증을 위해 동결돼 있습니다. 이 기록과 소스는 별도 worktree에서만 수정합니다.

## 계약과 소유 범위

- `ManagerAgentOperationalSourcesPort`는 현재 접수 원천, Case, acting_for와 서비스 주체를 검증합니다. 원문 대화와 메시지의 TTL을 운영 접수의 TTL로 다시 사용하지 않습니다.
- `PostgresManagerAgentOperationalSources`는 `resolve_access`, `assert_current`, `load_input`, 같은 cursor의 `validate_in_transaction`을 제공합니다. `validate_for_finalize_in_transaction`은 자기 terminal receipt의 정확한 마지막 Case 버전만 END 정리에 허용합니다.
- `PostgresManagerAgentCaseWakeups`는 due 약속과 지원되는 원천 영수증을 canonical run factory에 연결합니다. Case 잠금 뒤 약속·영수증·run 순서로 처리합니다. 여러 Case가 받는 영수증은 모든 Case를 정렬해 먼저 잠급니다.
- `ManagerAgentDueAttentionPort`와 `PostgresManagerAgentDueAttention`은 시도 소진의 bounded admission과 실제 현재 접수를 검증한 뒤 root의 같은 cursor canonical control을 호출합니다.
- migration 0187은 운영 wakeup, immutable Case-run 원천 결속과 마감 원천 metadata를 소유합니다. 0186 도구 영수증·활성화는 다른 작업자가, 0188·조립·runner·control·central exports는 root가 소유합니다.

## 확인한 규칙

원천 지원 여부는 대상 조회보다 먼저 확인합니다. 미지원 출처는 `unsupported_source`로 격리하며 run을 만들지 않습니다. 지원 출처도 기존 canonical payload 함수를 사용해 원천 행·매장·날짜·직원 본인 회신·hash를 확인합니다.

처음 고정한 Case 버전에서 현재 버전까지 같은 run의 현재 유효한 도구 영수증이 빠짐없이 연결돼야 합니다. 다른 run의 변경, 버전 공백, 분기, 만료된 영수증과 terminal 이후 변경은 실행 권한이 아닙니다. terminal 영수증은 다음 모델·도구 호출에 쓰지 않습니다.

마감 점검은 기존 D03 알림과 같은 트랜잭션에서 `grant.deadline_alerts` 영수증을 남깁니다. 같은 alert key를 사용하고 외부 알림을 추가하지 않습니다. 특정 grant에 실제 결속된 접수 Case가 있으면 먼저 사용합니다. 원래 native F06 검토의 `store:<id>`만으로 특정 grant를 추정하지 않습니다. 원천만 있는 경우에는 고정 공개 제목 `지원사업 마감 확인`의 informational Case와 goal reference를 사용합니다. 현재 점주 UUID가 가장 작은 사람을 선택하고 점주가 없을 때만 HQ를 사용합니다. 현재 권한자가 없으면 모델 run 없이 원래 단순 알림이 남습니다.

준비 상태는 현재 테넌트·매장·정확한 grant의 retained dossier에서만 읽습니다. 현재 원문 버전, 유효한 목적 동의와 신청 기한도 맞아야 합니다. 공고가 없거나 여러 준비 상태가 충돌하면 `unknown`을 유지합니다.

## TDD와 검증

- 운영 원천 domain 시험: 새 모듈이 없어 collection RED를 실제 실행했습니다. 구현 후 8건이 통과했습니다.
- source intake use case 시험: 새 use case가 없어 collection RED를 실제 실행했습니다. 구현 후 2건이 통과했습니다.
- 위 10건은 원문 대화와 독립인 접수, 현재 점주·매장·TTL·Case, 자기 영수증 체인, terminal finalize 구분과 미지원 원천의 조회 전 격리를 검사합니다.
- worktree 설치본을 `uv run --frozen --no-sync`로 확인했습니다: LangChain 1.3.15, LangGraph 1.2.11, Deep Agents 0.7.5입니다.
- [LangGraph 공식 persistence 문서](https://docs.langchain.com/oss/python/langgraph/persistence)를 라이브로 확인했습니다. 새 체크포인터나 실행 루프를 만들지 않고 기존 runtime/factory의 graph state 보존을 사용합니다.
- PG·migration 적용·브라우저·커밋은 실행하지 않았습니다. PG 증거는 root가 실행한 뒤 별도로 기록합니다.

## 후속 검증과 실행 연결

- 실제 설치본의 `hook_config(can_jump_to=["end"])`와 [공식 custom middleware 문서](https://docs.langchain.com/oss/python/langchain/middleware/custom)를 확인했습니다. 새 `OperationalTerminalMiddleware`는 부모에만 붙고 일반 fresh model guard보다 먼저 실행합니다. framework의 명시적인 END hook을 사용하며 `Command.goto`가 static edge를 없앤다고 가정하지 않습니다.
- 실제 LangChain·Deep Agents 그래프에서 completion, handover와 ask_owner 이후 provider/tool 호출 0회와 `next/tasks=()`를 확인했습니다. own stop은 서버 terminal reader의 `own_run_stop` 증거를 사용하며, CANCELLING인 handover·질문은 outer `cancelled`로 정리합니다.
- 조각 크기 1 시험에서 terminal receipt만 보고 반환하면 END hook이 pending으로 남는 RED를 확인했습니다. 그 exact hook만 기존 `AgentGraphDriver`의 `None`/sync 재개로 끝내도록 고쳐 GREEN이 됐습니다. 다른 모델·도구 node가 pending이면 종료 성공으로 숨기지 않습니다.
- Input TTL이 지난 뒤 자기 terminal receipt의 END 정리를 막는 RED도 확인했습니다. fresh model/tool은 input TTL을 유지하고, finalize-only는 receipt가 원래 입력 창 안에서 쓰였는지와 현재 receipt/operational TTL·Case chain을 확인합니다.
- 공고 원문이 사라졌는데 과거 `ready_for_user_submission`을 보여 주는 RED를 확인했습니다. canonical grant version과 현재 동의·기한을 대조하도록 고쳐 GREEN이 됐습니다.
- 현재 점주/HQ의 tenant-wide 권한을 membership의 단일 store 값으로 좁히지 않습니다. store_manager만 매장에 한정하고 canonical metadata binder가 현재 권한을 다시 검사합니다. 정본 `tenant_memberships.user_id`는 text이므로 UUID 비교에는 `::text`를 씁니다. 마감 owner 선택은 실제 `users.id`와 연결된 UUID만 반환합니다.
- Intake report는 기존 tick과 같은 `outcomes/errors` tuple과 실제 input/subject/run/status의 `details`를 제공합니다. waiting에는 생성하지 않은 run id를 넣지 않습니다.
- 선택한 단위·실제 그래프·기존 메시지 runner/마감/영수증 회귀와 clean architecture 센서 66건이 통과했습니다. 새 application/어댑터/runner/middleware 7개 파일의 mypy가 통과했습니다. 소유 Python 파일의 Ruff도 통과했습니다.

`ManagerAgentOperationalSource.operational_expires_at`은 접수 업무에서 실제 snapshot expiry입니다. Source-only 마감에서는 실제 `agent_manager_deadline_sources.expires_at`입니다. 질문·결과의 보존 기간을 wakeup의 300초 입력 창으로 줄이거나 재발행으로 원천 보존 기간을 연장하지 않습니다.

PG 시험은 `test/integration/test_manager_agent_operational_inputs_pg.py`에 작성했습니다. 실제 native CHECK 접수→원 due 활성화→claim→service run, 원문 만료와 독립인 접수, finance 영수증→정확한 Case, owner/HQ의 tenant-wide 매장 권한, 권한·service·Case 변경 거부, 마감 중복 방지·권한자 없음·source-only 정보 Case, 시도 소진의 실제 canonical 인계를 다룹니다. 아직 실행하지 않았으며 root의 PG 적용·실행 증거를 기다립니다. 기본 checkout의 Phase 5 PG가 도는 동안에는 이 worktree에서 PG·브라우저·migration 적용을 실행하지 않습니다.

Accepted CHECK 활성화는 기존 원래 due를 보존합니다. 새 `schedule_check`의 300초 최소를 옛 검토에 소급하지 않으며, 이미 due가 지난 유효 CHECK도 현재 원 승인·operational TTL로 인수합니다. 기존 review/hash를 바꾸거나 두 번째 승인을 요구하지 않습니다.

## 통합 검토에서 찾은 intake·강제 종료 복구 수리

Inbox가 시도 소진으로 이미 `QUARANTINED`를 반환한 경우, intake가 다시 대상과 run을 찾는 결함을 고쳤습니다. 실제 RED에서는 `ensure_source` 호출이 남았습니다. GREEN에서는 그 행의 실제 상태·오류만 보고하며 대상 조회, run 생성과 재격리 호출이 없습니다.

도구가 Case와 terminal receipt를 커밋한 직후 프로세스가 끊기면, 다음 claim의 일반 guard는 닫힌 Case를 거부합니다. 새 `terminal_graph_factory(context, no_execution_guard, receipt_probe)`와 `recover_terminal_receipt(context)` 경로를 연결했습니다. 최초 복구 시험은 인터페이스 부재로 6건이 실패했습니다. 구현 뒤 실제 LangChain과 Deep Agents 그래프의 8가지 경계가 통과했습니다. 완료·질문별로 도구 결과 checkpoint 전과 END checkpoint 전의 강제 종료를 재현하며, 새 claim에서 provider와 도구를 한 번도 더 부르지 않고 실제 `next/tasks=()`까지 저장합니다.

새 claim의 receipt reader는 현재 tenant·acting_for·서비스·lease/version/status·운영 보존 기간과 정확한 Case 마지막 버전을 확인합니다. 원래 실행의 receipt 버전은 현재 claim보다 작아야 합니다. 일반 resolver와 실행 guard는 완화하지 않았습니다. 현재 terminal proof가 없으면 닫힌 Case의 원래 거부를 유지하는 대조 시험도 통과했습니다.

`tools`가 대기 중이면 저장된 AI 호출이 정확히 한 개여야 합니다. 도구명·call id·서버에 결속된 Case·닫힌 인자와 실제 receipt hash를 대조합니다. `ask_owner`의 생략된 boolean 기본값은 `false`로 정규화합니다. 다른 인자, 여러 호출, 승인 interrupt와 다른 미완료 결과가 있으면 복구를 거부합니다. 확인한 기존 결과만 설치본의 `graph.update_state(..., as_node="tools")`로 반영하고, 부모의 명시적인 END hook만 `None`/sync로 재개합니다. [공식 time travel 문서](https://docs.langchain.com/oss/python/langgraph/use-time-travel)의 node writer·reducer 계약과 설치본 signature를 확인했습니다. 저장된 과거 checkpoint를 invoke해 도구를 다시 실행하지 않습니다.

현재 실제 `ask_owner`·handover는 자기 run을 stop+1로 바꾸므로 outer cancellation이 처리합니다. 새 claim의 복구는 stop marker가 없는 현재 실행에만 허용합니다. 질문의 no-stop typed receipt 그래프 대조는 복구 경계 시험이며, 현재 실제 질문 저장소가 stop을 생략한다는 뜻은 아닙니다.

수리 후 선택한 단위·실제 그래프·operational source·clean architecture 시험 35건이 통과했습니다. runner와 intake 2개 파일의 mypy, 소유 변경 5개 Python 파일의 Ruff와 새 PG 파일의 Python 구문 검사가 통과했습니다. `test/integration/test_manager_agent_operational_recovery_pg.py`에는 실제 접수 CHECK의 terminal commit, 실제 lease 재claim, Postgres checkpoint 연결 재개, 도구 결과 반영, provider/tool 재호출 0회와 END 저장을 검사하는 2건을 작성했습니다. PG는 아직 실행하지 않았습니다.

## 마감 정보 Case의 실제 행위자와 권한 수리

자동 마감 원천의 Case opened 이벤트가 `human`과 선택 점주의 UUID를 기록하는 결함을 찾았습니다. 실제 canonical 서비스 주체를 fallback 전에 해석·검증하고, Case 생성에는 `platform_service_account`와 그 서비스 UUID를 기록하도록 고쳤습니다. 선택 점주의 현재 권한은 별도로 확인하며 acting_for binding에 보존합니다. 서비스가 없으면 소유자 탐색과 Case 생성에 진입하지 않습니다.

대상·점주 metadata 함수는 tenant-worker scope에서만 호출합니다. 서비스 검증을 먼저 하되, 서비스 JWT binding은 탐색 이후 실제 Case 생성 직전에 적용합니다. 기존 metadata 함수의 접근 조건을 넓히지 않았습니다.

Source-only 마감 업무는 실제 알림의 정보조회와 결과 기록이므로 `EffectCapability.READ_ONLY`로 정했습니다. 기존 canonical assessment가 detected→assessing→planned→executing을 진행한 뒤 관측 결과를 기록합니다. 일반 `INTERNAL_WRITE`의 assessment 제한은 그대로이며 반대 대조도 통과했습니다. 기록은 사업 완료나 지원사업 신청 완료를 뜻하지 않습니다. 현재 `complete_case`는 실제 서명된 접수의 CompletionContract를 요구하므로 source-only에서는 계속 거부하며, 없는 snapshot·승인·반복 약속을 만들지 않습니다.

신규 단위 시험은 실제 RED 3 failed(4.81초) 뒤 GREEN 3 passed(2.83초)가 됐습니다. 관련 deadline/source/clean architecture 묶음 17건, 소유 어댑터 mypy 1개 파일, 변경 Python 3개 파일의 Ruff가 통과했습니다. `test/integration/test_manager_agent_deadline_service_pg.py`에는 실제 publisher→receipt→fallback→service Case audit·acting_for 대조, 서비스 철회 시 Case/event/run 생성 0개, source-only READ_ONLY 결과 기록과 snapshot 없는 완료·예약 거부의 3건을 작성했습니다. Collect-only 3건과 구문 검사만 실행했으며 PG 실행·migration 적용·브라우저·커밋은 하지 않았습니다.
