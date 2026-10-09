# PLAN_70 Phase 5 매장 기억 구현 (2026-10-09)

매장 사실과 점주 선호를 `agent_store`에 저장하고, 점주가 읽고 고치고 잊을 수 있도록 구현합니다. 행동 규칙 기억은 기존 `pending_writes`의 `product_proposal` 검토함에서 승인받습니다. 문맥을 읽을 때 현재 승인 기록의 내용·hash·매장·승인자 권한을 다시 확인합니다. 모델이 승인 여부를 입력할 수 없습니다.

## 1. 현재 구현

- `ManagerMemory`와 `ManagerMemoryRepositoryPort`, `ManagerMemoryService`를 추가했습니다. 저장하기 전에 D-57의 `mask_identity_in_model_text`를 적용합니다.
- `PostgresManagerMemoryRepository`가 현재 owner/HQ 멤버십, 매장 소속, version을 확인합니다. 본문·제안·감사·멱등 기록을 한 트랜잭션에서 저장합니다. 승인 제안의 작성자는 예약된 agent proposer이며, 원래 점주는 `acting_for_actor_id`에 기록합니다.
- 행동 규칙을 고치면 새 승인이 필요합니다. category를 바꿔 승인을 우회할 수 없습니다. 잊기와 보존 만료는 본문과 제안 내용을 지우고, 본문 없는 version과 감사·멱등 정보만 남깁니다.
- `memory_write`, `memory_query`, `memory_edit`, `memory_forget` 도구는 원래 점주와 선택 매장을 고정합니다. 쓰기 도구의 멱등 키는 모델 인자가 아니라 고정 run UUID와 프레임워크가 주입한 `ToolRuntime.tool_call_id`에서 만듭니다. 원천 파일 도구는 `ProtectedManagerMemoryStore`의 기억 namespace에 접근할 수 없습니다.
- `/v1/manager/memories` GET/POST/PATCH/DELETE 라우터를 추가했습니다. 읽기·변경에는 매장 지정이 필요하며, 변경에는 현재 version과 멱등 키가 필요합니다.
- 보존 기간과 정책 참조를 서비스 조립 시 명시합니다. `purge_expired_for_tenant`는 모델 도구나 API에 노출되지 않는 내부 파기 경로입니다. 현재 점주 권한이 없어도 기한이 지난 내용만 지울 수 있습니다.

## 2. 실제 검증 기록

| 단계 | 실제 명령 | 결과 |
|---|---|---|
| RED | `uv run pytest test/unit/application/test_manager_memory.py` | 구현 모듈이 없어 수집 오류 1건, 종료 코드 1 |
| GREEN | `uv run pytest test/unit/application/test_manager_memory.py` | 9 passed, 0.07초, 종료 코드 0 |
| 도구·API 추가 | `uv run pytest test/unit/application/test_manager_memory.py test/unit/infrastructure/test_manager_memory_tools.py test/unit/api/test_manager_memory.py` | 20 passed, 5.36초, 종료 코드 0 |
| 정적 수정 후 회귀 | 같은 명령 | 20 passed, 5.72초, 종료 코드 0 |
| 실제 도구 주입 | `uv run pytest test/unit/infrastructure/test_manager_memory_tools.py` | 7 passed, 3.62초, 종료 코드 0. compiled `StateGraph`의 `ToolNode`가 주입한 call ID로 키를 만듭니다 |
| freeze 전 최종 Python 단위 | 전용 application·tool·API 3개 파일의 같은 `uv run pytest` 명령 | 21 passed, 3.97초, 종료 코드 0 |
| authz 직접 재사용 뒤 회귀 | 전용 application·tool·API 3개 파일의 같은 `uv run pytest` 명령 | 21 passed, 4.50초, 종료 코드 0 |
| 재검토 상태 RED | `uv run pytest test/unit/infrastructure/test_manager_memory_tools.py -k review_status_comes` | 5 failed, 7 deselected, 4.72초, 종료 코드 1 |
| 재검토 상태 GREEN | 전용 application·tool·API 3개 파일의 같은 `uv run pytest` 명령 | 26 passed, 4.11초, 종료 코드 0 |
| 웹 RED | `pnpm --dir web exec vitest run lib/manager-memory.test.ts` | parser가 없어 시험 파일 1개 실패, 종료 코드 1 |
| 웹 parser GREEN | 같은 명령 | 9 passed, 0.223초, 종료 코드 0 |
| 웹 API·화면 | `pnpm --dir web exec vitest run lib/manager-memory.test.ts components/ManagerMemoryPanel.test.tsx app/api/manager/memories/memory-routes.test.ts` | 17 passed, 8.53초, 종료 코드 0 |
| generated DTO 연결 뒤 웹 회귀 | 같은 명령 | 17 passed, 1.61초, 종료 코드 0. 타입 검사와 브라우저 실행은 포함하지 않습니다 |
| 재승인 UI | 같은 기억 웹 시험 3개 파일 | 19 passed, 2.07초, 종료 코드 0 |
| 웹 파일별 린트 | 신규 parser·BFF·Panel·전용 시험과 `/manager/page.tsx`에 `pnpm --dir web exec eslint ... --max-warnings 0` | 종료 코드 0 |
| 파일별 린트 | 아래 11개 파일에 `uv run ruff check` | All checks passed, 종료 코드 0 |

린트 대상은 신규 domain entity/port, application service, PG repository, API router, memory tools, native store wrapper, 전용 단위 시험 3개와 PG 시험 파일입니다. `ruff format`도 같은 파일에 실행했습니다. 이 작업자는 공유 DB나 Playwright를 실행하지 않습니다. 전체 `verify:full`은 아직 미실행입니다.

정적 수정 중 `Depends`를 함수 내부 `Annotated`로 두면 FastAPI가 점주·서비스를 query 필드로 해석해 API 시험 3건이 실패했습니다. 기존 대화 router와 같은 직접 신원 해석 방식으로 고쳤으며, 마지막 20건 통과는 이 수정 뒤 결과입니다.

조정 담당은 실제 PG에서 기억 시험 11건과 기존 승인 회귀 21건, 합계 32건 통과를 확인해 이 작업자에게 전달했습니다. 승인 guard의 RED 대조는 기억 제안이 store_manager 검토함에 노출되어 `1 failed, 10 passed`였고, 현재 owner/HQ만 읽고 승인·반려하도록 공용 승인 API를 고친 뒤 GREEN이 됐습니다. 이 문단의 PG 결과는 조정 담당이 실행한 결과입니다. 해당 실행 명령과 원출력은 조정 담당의 묶음 게이트 기록에서 관리합니다.

반려된 제안, 철회된 승인자, 사라진 원 승인 기록은 현재 검토함의 대기 항목이 아닙니다. 이 상태에 기존 검토함 링크를 보여주던 간극을 고쳤습니다. 실제 DB에서 파생한 `review_status`를 DTO에 넣고, `pending`일 때만 검토함 링크를 표시합니다. `rejected`와 `stale`에는 `다시 승인 요청`을 표시합니다. 이 동작은 동일 본문과 현재 version을 기존 고치기 경계로 보내 새 version과 preview를 만들며, 승인 전에는 문맥에 넣지 않습니다.

## 3. 남은 작업

- coordinator가 공용 포트 재수출, API 등록과 기능 플래그, 현재 owner/HQ만 승인할 수 있는 검토함 guard와 화면 라벨을 반영했습니다. 도구 정책·실 매니저 문맥·보존 worker 조립을 현재 소스와 최종 게이트에서 확인해야 합니다.
- `test/integration/test_manager_memory_pg.py` 11건은 조정 담당의 단독 실행에서 통과했습니다. authz helper를 원래 `ConversationAccess`로 직접 호출하는 정리 뒤에는 전용 Python 단위 시험만 다시 실행했습니다. 최신 묶음 PG 게이트는 조정 담당이 수행합니다.
- 재승인→새 승인→문맥 적용을 반려·승인자 철회·원 기록 없음 3조건으로 검증하는 PG 시험을 추가해 현재 파일은 14건입니다. 추가 3건은 이 작업자가 실행하지 않았습니다.
- 현재 `/manager` 화면에 매장 기억 목록·수정·잊기 UI를 붙였습니다. 새 BFF는 기존 신원·업스트림 프록시를 쓰며 기억별 store/version/key만 넘깁니다. parser는 다른 매장의 본문이나 승인 근거 없는 행동 규칙을 거부하며, `components['schemas']['ManagerMemoryDTO']`를 직접 사용합니다. OpenAPI 타입 생성은 coordinator가 수행합니다.
- `e2e/manager/tests/agent-memory.spec.ts`를 작성했습니다. 이번 실행의 기억만 실제 BFF로 만들고, 목록·고치기·재방문 복원·320px 가로 넘침·기존 검토함 승인·승인 상태 구별·잊기·재방문 소멸을 확인합니다. 브라우저 응답 mock이나 DB 승인 레코드 직접 생성은 없습니다. 조정 담당의 독립 브라우저 DB 준비와 단독 실행을 기다립니다.
- 전체 품질 게이트와 SPEC 개정은 coordinator가 묶음 끝에 확인합니다. 이 기록은 Phase 5나 A1의 최종 완료 선언이 아닙니다.
