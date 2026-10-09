# PLAN_70 Phase 5.9 실제 실행 상태 표시 (2026-10-09)

답변을 먼저 저장한 매니저 실행이 초안을 계속 만들고 있어도 대화 화면이 상태 확인을 이어가도록 보강했습니다. 답변 저장을 뜻하는 원래 처리 영수증의 `completed` 기록은 바꾸지 않습니다.

## 1. 구현한 경계

- 신규 `ManagerMessageRunReadPort.running_message_ids(conversation_id, access, message_ids, now)`가 현재 권한을 확인한 사용자 메시지 ID만 반환합니다. 본문, run ID, 내부 상태 코드는 웹에 반환하지 않습니다.
- 신규 `PostgresManagerMessageRunRead`는 기존 대화 저장소의 RLS 세션과 현재 점주·매장 인가를 재사용합니다. 사용자 원천, private content 해시·만료, 선택 매장, wakeup, 실제 graph run, 현재 서비스 자격을 메타데이터로 결속합니다. 본문은 SELECT하지 않습니다. 원천 또는 실행 연결이 없는 옛 경로와 원천 수명이 끝난 경로는 빈 집합입니다.
- 실제 run이 nonterminal일 때 메시지의 `agent_running`을 참으로 읽습니다. 종료 상태는 거짓입니다. 인가 실패는 기존 대화 조회처럼 거부합니다. 서비스 자격 조회가 잠금 대기를 했을 수 있어 반환 전에 DB 시계와 대화 인가를 다시 확인합니다.
- 조정 담당이 서비스·API·중앙 port export·parts 조립과 OpenAPI 타입을 연결했습니다. API의 지연 판단은 처리 영수증 대기와 실제 agent 실행 중 상태를 함께 봅니다.
- 웹은 영수증 상태를 보존하면서 `매니저가 계속 확인하고 있어요.`를 표시합니다. 답변이 도착해도 3초 폴링과 서버의 처리 지연 안내를 유지합니다. 실제 실행이 끝나면 폴링을 멈춥니다. 필드가 없던 옛 응답과 잘못된 truthy 값은 실행 중으로 취급하지 않습니다.

## 2. 실제 확인한 결과

| 검사 | 실제 명령 | 결과 |
|---|---|---|
| 어댑터 RED | `uv run pytest test/unit/infrastructure/test_manager_message_run_read.py` | 구현 모듈 부재로 수집 오류 1건, 0.67초, 종료 코드 1 |
| 어댑터 GREEN | 같은 명령 | 21 passed, 0.66초, 종료 코드 0 |
| 웹 RED | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts` | `messageIsWorking` 부재로 2 failed·36 passed, 0.362초, 종료 코드 1 |
| 웹 GREEN·실제 폴링 시험 | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts components/ManagerConversationSurface.test.tsx` | 58 passed, 2.70초, 종료 코드 0 |
| Python 정적 검사 | 신규 port·adapter·단위/PG 시험에 `uv run ruff check ...` | 통과 |
| Python 타입 검사 | `uv run mypy src/domain/interfaces/ports/manager_message_run_read.py src/infrastructure/persistence/manager_message_run_read.py` | 2개 소스 파일 문제 없음, 종료 코드 0 |
| 웹 린트 | view·컴포넌트·해당 시험에 `pnpm --dir web exec eslint ... --max-warnings 0` | 종료 코드 0 |
| 웹 타입 | `pnpm --dir web exec tsc --noEmit --incremental false` | 종료 코드 0 |

웹 폴링 시험은 실제 컴포넌트와 가상 시계를 사용합니다. 첫 답변 뒤에도 `agent_running=true`인 두 번째 조회가 이어지는지, 다음 조회에서 false가 되면 완료 문구로 바뀌고 더 조회하지 않는지 확인했습니다. PostgreSQL과 실제 브라우저를 통과했다는 뜻은 아닙니다.

## 3. 작성했으나 아직 실행하지 않은 시험

`test/integration/test_manager_message_run_read_pg.py`에 실제 PG 시험 9건을 작성했습니다. 연결 없는 옛 메시지, 답변 영수증 완료 뒤 진행 중 실행과 실제 종료, 영수증 불변, 다른 점주·tenant·빈 scope·멤버십 철회·서비스 자격 변경, RLS 우회 역할 거부, 원천 만료를 확인합니다. 조정 담당만 PG 프로세스를 실행합니다.

초기 단위 시험 작성 중 구문 오류 1건을 고친 뒤 구현 부재 RED를 확인했습니다. GREEN 작성 과정에서는 만료 시험이 잘못된 `prepared_at >= expires_at` 행을 만들던 문제를 실제로 유효한 과거 만료 구간으로 고쳤습니다. 위 표는 구문 오류를 제외한 계약 RED와 마지막 검증 결과입니다.
