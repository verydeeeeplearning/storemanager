# Phase 6 비공개 점주 질문 화면

2026-10-09에 Phase 6 워크트리에서 작성했습니다. 원래 작업 폴더와 운영 DB는 수정하지 않았습니다.

## 구현

대화 화면에 현재 매장의 점주 질문 패널을 연결했습니다. 실제 질문 조회 API가 확인한 현재 질문 본문을 그대로 읽으며, 질문을 대화 메시지로 만들어 넣지 않습니다. 본문은 React 텍스트로 표시하고 검증된 업무 ID로 상세 화면의 링크를 만듭니다. 업무가 점주의 판단을 기다린다는 설명과 별도 대화는 새 요청으로 접수된다는 설명을 함께 표시합니다.

매장을 바꾸면 패널 인스턴스를 교체해 지난 매장의 본문을 즉시 지웁니다. 지난 요청의 늦은 응답도 반영하지 않습니다. 현재 조회가 401, 403, 404 또는 503으로 실패하면 이전 본문을 지우고 상태에 맞는 고정 안내를 표시합니다. 새 메시지 본문에는 질문 ID나 지난 업무의 재개 명령을 넣지 않습니다. BFF는 읽기 GET만 제공합니다.

parser의 계약은 coordinator가 생성한 `ManagerAgentQuestionDTO`입니다. 현재 매장, 질문 종류, 정확한 `manager-agent-case-question:<note_id>` 참조, 고유 ID, 본문 바이트 상한과 시각을 검사합니다. 반환된 행에 행위자 등 새 필드가 섞이면 표시하지 않습니다. 원래 점주, 현재 업무 head와 양쪽 TTL 검사는 backend의 실제 private reader가 소유합니다.

## 실제 실행

- RED: `pnpm exec vitest run lib/manager-questions.test.ts components/ManagerQuestionsPanel.test.tsx`에서 구현 모듈이 없어 시험 파일 2개가 실패했습니다.
- GREEN: `pnpm exec vitest run lib/manager-questions.test.ts components/ManagerQuestionsPanel.test.tsx components/ManagerConversationSurface.questions.test.tsx app/api/manager/questions/question-routes.test.ts components/ManagerConversationSurface.test.tsx components/ManagerConversationSurface.review.test.tsx components/ManagerConversationSurface.restore.test.tsx components/ManagerConversationSurface.recurring.test.tsx components/ManagerConversationSurface.dismiss.test.tsx`가 9개 파일, 55건 통과했습니다. 새 질문 계약·패널·BFF·대화 연결 시험은 17건입니다.
- 기존 대화 폴링 시험이 새 질문 GET까지 메시지 페이지로 세어 실패한 1건을 확인했습니다. 기존 대화 fixture에 실제 빈 질문 응답을 추가했고, 별도 연결 시험에서 질문 GET과 새 메시지 POST를 함께 검사했습니다.
- scoped ESLint를 실행했습니다. 첫 web 타입 검사에서 Testing Library `getByRole`의 지원하지 않는 `exact` 옵션을 찾아 제거했습니다.
- 수정 후 `pnpm exec tsc --noEmit`, `pnpm exec tsc --noEmit -p ../e2e/tsconfig.json`과 scoped ESLint가 통과했습니다.
- 활동 포트의 구조 증명 함수를 실제 어댑터에 추가하고 `uv run --frozen --no-sync mypy src/infrastructure/persistence/manager_activity.py src/application/use_cases/manager_activity.py`가 통과했습니다. `uv run --frozen --no-sync pytest test/harness/test_declared_surface_has_a_runtime_path.py -k no_new_port_is_declared_without_an_adapter --tb=short`도 1건 통과했습니다. 센서 예외는 추가하지 않았습니다.
- 마지막으로 활동·완료 확인·질문과 기존 대화·상세 시험을 함께 실행해 17개 파일, 87건이 통과했습니다. 실제 브라우저나 PG 게이트를 실행한 결과가 아닙니다.

## 작성만 한 브라우저 흐름

`e2e/manager/tests/agent-owner-question.spec.ts`는 `[owner-question ${RUN_TAG}]` 합성 시나리오를 사용합니다. 접수 때 서명된 CHECK의 실제 due를 읽고 그 시각을 기다린 뒤 tick을 실행합니다. 실제 `ask_owner`가 만든 현재 질문을 읽으며, 별도 메시지를 보낸 뒤에도 같은 질문이 판단 대기로 남는지 검사합니다. coordinator가 제공할 합성 gateway와 실제 운영 입력 그래프 조립에 의존합니다. 질문·영수증 행을 직접 만들지 않았으며 이 E2E를 실행하거나 통과로 기록하지 않았습니다.

PG, Playwright, 시드와 마이그레이션은 실행하지 않았습니다. 해당 게이트는 coordinator가 단독으로 수행합니다.
