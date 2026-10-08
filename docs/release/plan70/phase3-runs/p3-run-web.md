# PLAN70 Phase 3 웹 묶음 실행 결과

상태: 완료 (D-28 `f35d066b`, D-30 `5fa32eb7`). 되돌림과 보류 없음.

## D-28

- 커밋: `f35d066b` (fix(plan70): D-28 발주서 만들기 버튼이 exportBody 로 본문을 만들게 연결한다)
- 재확인: HEAD에서 `OrderProposalActions.tsx`의 인라인 본문 3필드와 `order-actions.ts:112-118`의 `exportBody`가 보고서 서술과 같았습니다. 같은 컴포넌트의 나머지 세 문은 이미 `versionBody`, `attestationBody`, `arrivalBody`를 쓰고 있었습니다.
- RED 시험: `web/components/OrderProposalActions.test.tsx`에 'exportBody 가 만든다 (PLAN_70 D-28)' 묶음 4개를 더했습니다.
  - 실패해야 하는 시험 1개: 'exportBody 를 불러서 만든 본문이 그대로 나간다'. `vi.mock('@/lib/order-actions')`로 `exportBody`를 실물 그대로 감싼 스파이로 바꾸고, 호출 횟수, 호출 인자(`ORDER`, `'csv'`, `order-export-<uuid>`), 반환값과 실제 fetch 본문의 일치를 단언합니다.
  - 연결 전 실패 출력: `AssertionError: expected "vi.fn()" to be called 1 times, but got 0 times` (결과 `1 failed | 12 passed (13)`).
  - 특성화 시험 3개(연결 전후 모두 통과): (1) 본문 키가 정확히 `format`, `idempotencyKey`, `proposalVersion`이고 값이 2, `csv`, `order-export-<uuid v4 모양>`이며 `featureMutation('order-export', body)`가 null이 아님, (2) 두 형식(csv, text) 모두 검증기 통과, (3) 두 번 눌렀을 때 멱등 키가 다름(렌더 때 한 번 만들어 재사용하지 않음).
  - 변이 확인: 연결 뒤 컴포넌트를 HEAD의 인라인 본문으로 되돌리면 같은 단언이 `got 0 times`로 다시 실패했습니다(`1 failed | 12 passed`). 그 뒤 복구했습니다.
- 수정: `web/components/OrderProposalActions.tsx`의 import 목록에 `exportBody`를 더하고(`:14` 부근), 발주서 만들기 버튼의 인라인 객체(원래 `:113-121`)를 `exportBody(order, format.value, `order-export-${crypto.randomUUID()}`)` 호출로 바꿨습니다. 서버로 가는 필드 이름, 순서, 값, 멱등 키 모양은 그대로이고 키는 클릭할 때마다 새로 만듭니다.
- 실행한 명령과 결과:
  - `pnpm exec vitest run components/OrderProposalActions.test.tsx lib/bff-seam.test.ts` (web 폴더): 2 파일, 39 시험 통과.
  - `pnpm exec vitest run components lib/bff-seam.test.ts lib/order-actions` (web 폴더): 82 파일, 775 시험 통과.
  - `pnpm run typecheck` (web, archive/mobile, e2e 세 곳): 통과.
  - `pnpm --dir web lint`: error 0, warning 33(상한 35). 바꾼 두 파일만 `eslint`로 돌린 결과는 경고 0.
- 영향받는 e2e spec(실행하지 않음): `e2e/live/tests/09-checklist-and-inventory.spec.ts:186`이 '발주서 만들기 — 표 파일 (CSV)' 버튼을 누르고 '발주서를 만들었습니다.' 문구만 확인합니다. 서버로 가는 본문이 같아 동작은 같습니다. 다른 e2e에서 `OrderProposalActions`, `order-export`, `exportBody`를 읽는 곳은 없습니다.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-28은 '가'(판단 없는 코드 결함)로 처리했고 `f35d066b`로 닫혔습니다. 서버로 가는 본문은 바뀌지 않았습니다.
- 배운 점: 이 레포의 vitest 4에서는 `restoreMocks: true`여도 `vi.fn(구현)`의 호출 기록이 시험 사이에 지워지지 않아, 같은 파일의 앞 시험 클릭이 호출 횟수를 오염시켰습니다(첫 GREEN 시도에서 '1번 불려야 하는데 7번'). 묶음 시작에 `beforeEach(() => vi.mocked(exportBody).mockClear())`를 두어 고쳤습니다.
- 남은 문제: 커밋 본문에 시험 묶음 이름을 'PLAN70 D-28'로 적었으나 실제 이름은 'PLAN_70 D-28'입니다(밑줄 차이). 내용에는 영향이 없습니다.

## D-30

- 커밋: `5fa32eb7` (fix(plan70): D-30 E2E 가독성 측정기가 대비 기준을 정본에서 가져오게 하고 복제를 막는 시험을 둔다)
- 재확인: HEAD에서 `e2e/fixtures/readable.ts`가 `const AA_NORMAL = 4.5;`, `const AA_LARGE = 3;`을 자체 선언하고 `page.evaluate` 인자(`aaNormal`, `aaLarge`)로 넘기는 것을 확인했습니다. 정본은 `web/lib/contrast.ts`의 `AA_BODY = 4.5`, `AA_LARGE = 3`입니다. 보고서대로 e2e에서 `web/`로 가는 실제 import는 한 건도 없었습니다(이번이 첫 사례).
- RED 시험: `web/lib/contrast.test.ts`(새 파일, 5개). `readable.ts`의 소스 글자를 읽어 검사합니다.
  - 양성 대조 2개(수정 전에도 통과): 정본 상수가 4.5와 3이고 `contrast.ts`에 두 선언이 있으며 `readable.ts`가 실제로 읽힘(`measureReadability` 포함).
  - 실패해야 하는 시험 3개: (1) `AA_NORMAL|AA_LARGE|AA_BODY` 상수를 자체 선언하지 않음, (2) `from '../../web/lib/contrast'`에서 `AA_BODY`, `AA_LARGE`를 import함, (3) 주석을 뺀 코드에 `4.5`가 없음(이름만 바꾼 사본 차단).
  - 수정 전 출력: `3 failed | 50 passed (53)`(contrast.test.ts 5개 중 3개 실패, design-tokens.test.ts 48개 통과). 핵심 줄은 `AssertionError: expected 'const AA_NORMAL = 4.5;' to be undefined`와 `readable.ts 에 from '../../web/lib/contrast' import 가 없다: expected null not to be null`입니다.
  - 변이 3종(되돌림 완료): 이름만 바꾼 `const THRESH = 4.5` 추가는 (3)만, import를 `'@/lib/contrast'`로 바꾸면 (2)만, `const AA_LARGE = 3` 재선언은 (1)만 실패했습니다.
- 수정: `e2e/fixtures/readable.ts` 상단(`:3-7`)에 `import { AA_BODY, AA_LARGE } from '../../web/lib/contrast';`와 단일 출처 주석을 더하고, 자체 선언 두 줄과 그 주석을 지웠습니다. `page.evaluate` 인자는 `{ rootSelector: root, aaNormal: AA_BODY, aaLarge: AA_LARGE }`로 바꿨습니다(넘기는 값 4.5, 3은 그대로).
- e2e 실행기가 상대 import를 처리하는지: e2e 안에는 `web/`로 가는 사례가 없어서 직접 확인했습니다. e2e 트리에 임시 spec을 만들어 `../../web/lib/contrast`와 `../fixtures/readable`을 import하고, 제목에 값을 넣게 한 뒤 `E2E_NO_SERVER=1 pnpm exec playwright test --list --project=chromium <spec>`을 돌렸습니다. 이 명령은 파일만 수집하며 서버와 브라우저를 띄우지 않습니다. 출력 제목이 `d30 probe AA_BODY=4.5 AA_LARGE=3 measureReadability=function`이어서 Playwright 실행기가 `web/lib/contrast.ts`를 변환해 실제로 평가하는 것을 확인했습니다. 임시 spec은 지웠고 `git status`에 남지 않았습니다. `e2e/tests/readable-surfaces.spec.ts`도 같은 방식으로 수집되어 46개가 나열됐습니다. 따라서 보고서의 대안(값 일치 시험)은 쓰지 않았습니다.
- 실행한 명령과 결과:
  - `pnpm exec vitest run lib/contrast.test.ts lib/design-tokens.test.ts`(web 폴더): 2 파일, 53 시험 통과.
  - `pnpm run typecheck`(web, archive/mobile, e2e 세 곳 `typecheck:e2e` 포함): 통과.
  - `pnpm --dir web lint`: error 0, warning 33(상한 35). 새 시험 파일만 `eslint`로 돌린 결과도 경고 0.
- 실행하지 않은 것: `pnpm e2e:selftest`는 공개 데모 사이트(demo.playwright.dev)에 접속해 브라우저를 띄우고 `readable.ts`를 import하지도 않아서 이 변경의 확인이 되지 못하고, 지침(Playwright 실행 금지)에도 걸려 돌리지 않았습니다. `measureReadability`를 쓰는 spec 본체도 서버가 필요해 돌리지 않았습니다.
- 영향받는 e2e spec(실행하지 않음): `measureReadability`를 import하는 10개입니다. `e2e/hq/data-return.spec.ts`, `hq-document-revision.spec.ts`, `hq-revision.spec.ts`, `hq-standard-authoring.spec.ts`, `hq02-distribution-inbox.spec.ts`, `hq03-execution.spec.ts`, `e2e/tests/labor-correction.spec.ts`, `provisional-standard.spec.ts`, `readable-surfaces.spec.ts`, `support-intake.spec.ts`. 측정기에 넘기는 값이 같아서 동작은 같고, 로드(수집)는 `readable-surfaces.spec.ts`로 확인했습니다. 서버가 있는 환경에서 `e2e/hq/hq-revision.spec.ts` 등 하나를 실제로 돌려 보는 것이 남은 확인입니다.
- PG 재실행 필요: 없음. Python 시험도 돌리지 않았습니다. `e2e/`를 읽는 Python 센서(`test/harness/test_e2e_kit_liveness_guard.py`, `test/unit/test_live_e2e_harness_contract.py`, `test/unit/test_manager_e2e_harness_contract.py`, `test/harness/test_e2e_env_keys_have_a_template.py`)는 `readable.ts`나 `web/` import 규칙을 읽지 않는 것을 소스에서 확인했습니다(실행은 하지 않았습니다).
- 계획서에 반영할 내용: D-30은 '가 유지(저우선)'대로 `5fa32eb7`로 닫혔습니다. 복제 상수 제거와 단일 출처 시험(`web/lib/contrast.test.ts`)이 들어갔고, e2e에서 `web/lib`를 상대 경로로 import하는 첫 사례가 되었으며 Playwright 실행기가 이를 처리함을 `--list`로 확인했습니다. 새 vitest 파일 1개(5 시험)가 `web/lib`에 늘었습니다(웹 단위 시험 수 기준선이 있다면 +5, 파일 +1, 단 이 기준선을 어디에 적는지는 확인하지 못했습니다).
- 남은 문제: 없음. 앞으로 e2e에서 `web/lib`의 다른 모듈을 상대 import하려면 그 모듈도 의존 0이어야 합니다(`contrast.ts` 머리말의 조건이며, 의존이 있으면 Playwright가 `@/` 별칭을 풀지 못합니다).

## 계획서 반영 요약

- D-28: `f35d066b`, '가'로 재분류한 대로 연결로 처리. 서버로 가는 본문 불변. 새 컴포넌트 시험 4개(연결 단언 1, 특성화 3).
- D-30: `5fa32eb7`, 단일 출처 연결과 복제 방지 시험.
- 두 항목 모두 PG 재실행 필요 목록 없음. Playwright e2e는 실행하지 않았고 영향받는 spec은 각 절에 적었습니다.
