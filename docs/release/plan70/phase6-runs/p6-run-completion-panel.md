# Phase 6 점주의 완료 조건 확인 화면

2026-10-09에 Phase 6 워크트리에서 구현했습니다. 원래 작업 폴더는 수정하지 않았습니다.

## 구현

접수된 업무의 상세 화면에 작은 확인 패널을 추가했습니다. 점주가 버튼을 눌렀을 때 기존 세션으로 현재 매장과 업무의 비공개 완료 조건을 조회합니다. 상단 내비게이션과 상세 화면의 셸은 바꾸지 않았습니다. 기존 업무 상세에는 새 조회를 자동으로 보내지 않습니다.

패널은 접수 당시 조건을 보여 주고, 점주가 모두 직접 확인했는지 또는 아직 확인하지 못했는지 선택하게 합니다. 선택 기본값은 비어 있습니다. 제출 본문은 현재 업무 버전, 접수 스냅샷, 완료 계약 해시, 매장과 명시적 boolean만 전달합니다. 행위자, 기록 시각과 근거는 브라우저에서 만들지 않습니다. UI와 parser의 계약 타입은 coordinator가 생성한 OpenAPI 타입을 사용합니다.

응답을 잃으면 본문과 멱등 키를 그대로 유지하며 같은 확인을 재전송합니다. 버전 충돌은 완료 조건을 다시 읽도록 합니다. 현재 권한이 거부되면 비공개 조건을 화면에서 지웁니다. 성공 문구는 점주의 확인이 기록됐다는 사실을 말하며 업무 완료를 선언하지 않습니다.

## 실제 검증

- RED: `pnpm exec vitest run lib/manager-completion.test.ts components/ManagerCompletionPanel.test.tsx`에서 구현 모듈이 없어 시험 파일 2개가 실패했습니다.
- GREEN: `pnpm exec vitest run lib/manager-completion.test.ts components/ManagerCompletionPanel.test.tsx 'app/api/manager/cases/[caseId]/completion-attestation/completion-routes.test.ts' components/ManagerCaseDetailSurface.goal.test.tsx components/ManagerCaseDetailSurface.test.ts`가 5개 파일, 22건 통과했습니다. 새 계약·패널·BFF 시험은 9건이며 기존 상세 회귀를 함께 검사했습니다.
- 첫 GREEN 시도의 실패 3건은 시험에서 Testing Library의 `getByLabel`을 잘못 사용한 결과였습니다. `getByLabelText`로 고친 뒤 실제 상호작용 시험이 통과했습니다.
- 새 parser, panel, BFF와 관련 시험 및 수정한 상세 화면에 scoped ESLint를 실행했습니다.
- `pnpm exec tsc --noEmit`과 `pnpm exec tsc --noEmit -p ../e2e/tsconfig.json`이 통과했습니다.
- 활동·질문 연결 이후 관련 웹 단위 시험 17개 파일을 함께 실행했고 87건이 통과했습니다. 이 결과는 실제 브라우저 검증을 대신하지 않습니다.

`e2e/manager/tests/agent-completion-confirmation.spec.ts`에는 실제 대화 접수, 업무 검토, 조건 조회, 직접 확인, 같은 요청 재전송과 새로고침 복원을 작성했습니다. 확인 API가 업무 버전을 바꾸지 않고 같은 영수증을 반환하는지도 검사합니다. 브라우저, PG, 시드와 마이그레이션은 실행하지 않았습니다. 실제 backend/PG와 브라우저 검증은 coordinator가 수행합니다.
