# PLAN_70 Phase 5 대화 웹 계약 변경 (2026-10-09)

다매장 대화의 점주 선택과 결정 원장 없는 접수 결과 복원을 기존 대화 화면에 연결합니다. 매니저 셸과 assistant 표면은 바꾸지 않습니다.

## 1. 현재 구현

- 다매장 대화에는 처음에 비어 있는 `이번 메시지의 매장` 선택을 표시합니다. 셸 쿠키나 `stores[0]`의 기본 매장을 명시적 선택으로 사용하지 않습니다. 선택하지 않고 보낸 입력에는 `selected_store_id`를 넣지 않습니다. 서버가 어느 매장인지 다시 확인하는 경로를 사용합니다.
- 선택한 매장은 `PendingMessage.selectedStoreId`에 저장합니다. 응답이 유실된 요청을 다시 보내도 최초 client ID, 멱등 키, 대화 version, 매장 선택을 유지합니다. 선택 UI가 바뀌어도 이전 요청의 매장은 바뀌지 않습니다.
- BFF는 선택한 매장 UUID만 선택 필드로 허용합니다. 역할·tenant·actor 필드는 계속 거부합니다. 공란이나 null 선택은 상류 본문에서 제외합니다.
- 접수 결과의 `acceptance_decision_id`가 null이어도 원래 접수 snapshot을 복원합니다. command receipt, snapshot, 현재 draft version, 단일 Case 참조 검사와 잘못된 값 거부는 유지합니다.
- 초안의 실제 매장 이름은 현재 접근 가능한 매장 목록에서 찾습니다. 이름을 읽지 못하면 임의의 이름을 붙이지 않습니다.

## 2. 실제 검증

| 단계 | 실제 명령 | 결과 |
|---|---|---|
| RED | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts lib/manager-conversation-bff.test.ts components/ManagerConversationSurface.test.tsx -t "explicit store\|multi-store selection\|accepted outcome restoration\|confirmed card after revisiting"` | 5 failed, 7 passed, 81 skipped, 4.56초, 종료 코드 1 |
| GREEN | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts lib/manager-conversation-bff.test.ts components/ManagerConversationSurface.test.tsx app/api/manager/conversations/conversation-routes.test.ts` | 103 passed, 2.01초, 종료 코드 0 |
| BFF 전달 대조와 기억 회귀 | 위 4개 파일과 기억 parser·BFF·Panel 시험 3개 파일을 같은 `vitest run`에서 실행 | 121 passed, 2.04초, 종료 코드 0 |
| 파일별 린트 | 변경한 대화 컴포넌트·BFF·view와 전용 시험에 `pnpm --dir web exec eslint ... --max-warnings 0` | 종료 코드 0 |

RED에서 store 선택을 보내지 못하는 BFF, 명시적 선택 UI 부재, null decision 접수 복원 실패를 각각 확인했습니다. jsdom의 문서 이동 미구현 메시지는 실제 브라우저 이동 시험의 통과를 뜻하지 않습니다.

## 3. 브라우저와 남은 확인

- `agent-intake.spec.ts`의 실제 접수 시험에 새로고침 뒤 복원을 추가했습니다. 상류가 반환한 `acceptance_decision_id=null`, command receipt와 snapshot을 직접 확인한 뒤, 접수 문구·업무 링크·재접수 버튼 부재를 확인합니다. 이 시험은 작성했으며 아직 실행하지 않았습니다.
- 다매장 명시적 선택의 브라우저 시험에는 동일 tenant의 현재 접근 가능한 합성 매장 2개가 필요합니다. 조정 담당이 독립 브라우저 DB와 시드를 준비합니다. 다매장 데이터나 승인 기록을 만들기 위해 실제 운영 DB를 변경하지 않습니다.
- coordinator가 `/manager/page.tsx`에 현재 매장 목록 prop을 전달하고 OpenAPI 타입을 생성합니다. 선택 이름은 그 목록에서만 표시합니다.
- PG와 Playwright 프로세스는 coordinator만 실행합니다. 전체 품질 게이트, 실제 브라우저 통과와 최종 Phase 5 완료는 아직 확인하지 않았습니다.

## 4. 묶음 목표의 실제 검토와 접수

독립 읽기 검토에서 묶음 목표가 웹에서 접수되지 않고, 선언한 완료 조건과 목표 제목이 검토 응답에서 빠지는 문제를 확인했습니다. 서버 담당이 private 현재 접수자·매장·보존 기한을 확인한 `goal_title`과 `declared_completion_conditions`를 제공하며, 이 웹 변경은 그 값을 그대로 표시합니다. 본문·제목을 접수 권한으로 다시 보내지 않고 원래 ID·버전·hash·대상만 전송합니다.

- 같은 goal의 모든 항목은 제목 아래에서 함께 검토하고 `이 목표 함께 맡기기`로 한 번에 접수합니다. 묶음 안의 항목별 접수 버튼은 표시하지 않습니다. 기존 서버의 전체 goal 원자성 검사는 유지합니다.
- 항목 ID 순서로 정렬한 정확한 검토 요청마다 최초 멱등 키를 컴포넌트 메모리에 고정합니다. 응답 유실 뒤 같은 묶음을 다시 눌러도 본문과 키가 같습니다. browser storage에 비공개 내용을 쓰지 않습니다.
- 일부 항목을 접수하지 않았거나 검토가 해결되지 않으면 묶음 전체 접수를 막습니다. 잘못된 제목·조건·goal ID, 같은 goal의 다른 원천·매장·생산자, 중복 intent를 검토 데이터로 받아들이지 않습니다.
- 새 필드가 없거나 null인 기존 단일 항목은 원래 접수 동작과 키를 유지합니다. 단일 항목에서도 새 선언 조건이 있으면 표시합니다.

| 검사 | 실제 명령 | 결과 |
|---|---|---|
| 묶음 웹 RED | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts components/ManagerConversationSurface.test.tsx -t "native goal review\|every goal item"` | parser/helper·목표 표시 부재로 4 failed·58 skipped, 10.78초, 종료 코드 1 |
| 묶음 웹 GREEN·BFF 회귀 | `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts components/ManagerConversationSurface.test.tsx lib/manager-conversation-bff.test.ts app/api/manager/conversations/conversation-routes.test.ts` | 113 passed, 3.06초, 종료 코드 0 |
| 합성 goal RED | `uv run pytest test/unit/test_manager_plan70_demo.py -k explicit_synthetic_goal` | goal_title 부재로 1 failed·28 deselected, 0.48초, 종료 코드 1 |
| 합성 goal GREEN | 같은 명령 | 1 passed·28 deselected, 0.21초, 종료 코드 0 |
| 합성 demo 회귀 | `uv run pytest test/unit/test_manager_plan70_demo.py` | 29 passed, 5.37초, 종료 코드 0 |
| Python lint | demo module·단위 시험에 `uv run ruff check ...` | 통과 |
| 웹 lint | view·컴포넌트·각 시험에 `pnpm --dir web exec eslint ... --max-warnings 0` | 종료 코드 0 |
| 브라우저 타입 | `pnpm --dir web exec tsc --noEmit -p ../e2e/tsconfig.json` | 종료 코드 0 |

브라우저 시험 `agent-intake.spec.ts`에 원래 목표 제목·완료 조건 표시, 320px, partial goal 409, 전 항목을 담은 한 요청, 같은 키 재생, 같은 command receipt, 고유 Case 2건, 새로고침 뒤 접수 복원을 추가했습니다. 이 시험은 실제 BFF·API·DB 경로를 사용하며 응답을 가로채거나 DB를 직접 수정하지 않습니다. 합성 gateway는 `묶음 목표`와 마진을 명시한 입력에서만 고정 표시가 붙은 두 항목을 제안합니다. E2E는 작성했으며 실행하지 않았습니다.

web ESLint에 바깥 경로의 E2E 파일을 함께 넣은 시도는 base path 밖 파일 경고로 종료 코드 1이었습니다. web 소유 4파일만 다시 lint했고 통과했습니다. E2E 파일은 별도 브라우저 TypeScript 검사로 확인했습니다. PG·seed·tick·Playwright는 이 작업자가 실행하지 않았습니다.

조정 담당의 OpenAPI 재생성 뒤 임시 타입 intersection을 제거했습니다. `IntentDraft`는 생성된 `IntentReviewItemDTO`만 참조합니다. `pnpm --dir web exec vitest run lib/manager-conversation-view.test.ts components/ManagerConversationSurface.test.tsx`에서 64 passed(2.79초, 종료 코드 0), `pnpm --dir web exec tsc --noEmit --incremental false`와 view 파일 ESLint에서 종료 코드 0을 확인했습니다. 이 정리에서는 다른 코드·DB·브라우저를 변경하거나 실행하지 않았습니다.
