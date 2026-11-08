# Implementation Plan: 첫 진입 단계형 온보딩 안내

**Status**: Complete
**Started**: 2026-10-29
**Last Updated**: 2026-10-29

**CRITICAL INSTRUCTIONS**: 각 Phase를 마칠 때마다 다음을 수행합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 품질 게이트 항목이 모두 통과했는지 확인합니다.
4. "Last Updated" 날짜를 갱신합니다.
5. Notes 절에 배운 점을 기록합니다.
6. 위 조건을 충족한 뒤에만 다음 Phase로 넘어갑니다.

품질 게이트를 건너뛰거나 실패한 검사를 둔 채 다음 Phase로 넘어가지 않습니다.

## Overview

### Feature Description

체험 중이고 매장이 0개인 점주가 처음 로그인하면 `/onboarding/intro`에 도착합니다(`web/lib/entry-routing.ts`, `web/lib/onboarding-bootstrap.ts`). 현재 이 화면은 법적 고지, 결제 후 열리는 기능 목록, 링크 2개로 이루어진 정적 소개 화면입니다. 따라서 점주는 다음에 무엇을 해야 하는지 직접 찾아야 합니다.

이 계획은 같은 주소에 단계형 안내를 구현합니다. 매니저 말풍선이 질문을 1개씩 보여 주고, 점주의 답은 사용자 말풍선으로 쌓입니다. 안내는 다음 5단계로 진행합니다.

1. 인사와 체험 공간 안내
2. 가게 이름 질문
3. 주소와 업종(선택) 질문, 매장 등록
4. 지도 위치 확인
5. 열리는 기능과 다음 할 일

사용자는 2026-10-29에 다음을 결정했습니다.

- 온보딩 방식은 단계형 안내입니다. 모델을 호출하지 않으며, 기존 매장 등록 API를 사용합니다.
- 체험 정책 B의 마진 첫 업무(PLAN73 5단계)는 이번에 넣지 않습니다. 따라서 백엔드를 바꾸지 않고, 안내 문구는 현재 W의 실제 동작에 맞춥니다.
- 5단계는 실제 일을 맡기는 대신, 기능별 실제 잠금 상태와 여는 조건을 서버 값 그대로 보여 줍니다. 현재 W 규칙에서는 결제를 등록해야 매장을 확정할 수 있고, 확정 전에는 사고 현황(F09) 외의 기능이 모두 잠겨 있기 때문입니다(`src/domain/services/feature_gate.py`). 또한 이 방식이면 PLAN73이 체험 중 기능을 열 때 같은 화면이 열린 기능을 자동으로 표시합니다.

### Success Criteria

- [ ] 체험 중이고 매장이 0개인 점주가 `/`로 들어오면 단계형 안내의 1단계를 봅니다. 진입 조건과 로그인·동의 순서는 바뀌지 않습니다.
- [ ] 각 단계는 질문 또는 행동을 1개만 요구합니다. 키보드만으로 모든 단계를 진행할 수 있습니다.
- [ ] 3단계는 기존 BFF `POST /api/onboarding/stores`에 기존 보드와 같은 본문(`name`, `address`, 선택한 경우만 `bizType`)을 보냅니다. 비슷한 매장 응답은 기존 보드와 같은 의미로 1번 확인합니다.
- [ ] 4단계는 지도 후보를 점주가 직접 고르게 합니다. 자동 선택하지 않으며, 검색 대기 조회는 기존 상한(`MAP_POLL_MAX_ATTEMPTS`)을 따릅니다.
- [ ] 5단계의 기능 상태는 `/v1/me/entitlements` 응답에서만 가져옵니다. 응답을 읽지 못하면 '확인할 수 없음'으로 표시하고 열린 것으로 표시하지 않습니다.
- [ ] 중간에 나갔다가 다시 들어오면 서버 상태로 이어서 시작합니다. 브라우저 저장소를 사용하지 않습니다.
- [ ] 법적 고지 '먼저 알려드릴 것'은 모든 단계에서 접히지 않은 상태로 표시합니다([C3-a]).
- [ ] 모든 단계에서 '나중에 할게요'로 오늘 화면에 갈 수 있고, 마지막 단계에서 직원 초대로 갈 수 있습니다([C4]).
- [ ] 390px, 768px, 1440px 너비에서 글자 잘림과 가로 스크롤이 없습니다. 움직임 줄이기 설정에서는 말풍선 전환 효과를 쓰지 않습니다.

## Architecture Decisions (Clean Architecture)

### Layer Mapping for This Feature

| Layer | Components | Responsibility |
|-------|-----------|---------------|
| Domain | 변경 없음 | 기능 게이트와 매장 확정 규칙은 백엔드 `feature_gate.py`, `onboarding.py`가 그대로 소유합니다 |
| Application | 변경 없음 | 기존 `/v1/onboarding/*`, `/v1/me/entitlements` 계약을 그대로 사용합니다 |
| Infrastructure | 변경 없음 | 기존 BFF `web/app/api/onboarding/stores/[[...operation]]/route.ts`를 그대로 사용합니다 |
| Presentation | `web/lib/first-run-guide.ts`(순수 판단), `web/components/FirstRunGuide.tsx`(화면), `web/app/onboarding/intro/page.tsx`(서버 조회와 연결), `web/app/globals.css`(스타일) | 서버가 준 상태를 단계와 문구로 옮깁니다. 기능을 열지 닫을지 판단하지 않습니다 |

### Key Decisions

| Decision | Rationale | Trade-offs |
|----------|-----------|------------|
| 주소 `/onboarding/intro`를 유지하고 화면 내용만 바꿉니다 | 로그인 콜백(`FIRST_RUN_LANDING`)과 진입 분기, 기존 시험이 이 주소를 사용합니다 | 기존 정적 소개 문구는 안내의 일부로 옮깁니다 |
| 단계는 서버 상태에서 계산하고, 매장 등록 전의 1~3단계만 화면 안에서 진행합니다 | 다시 들어온 사용자가 같은 위치에서 이어 가고, 기기마다 다른 진행 기록이 생기지 않습니다 | 1~3단계의 입력 중 내용은 새로고침하면 사라집니다. 등록 전 입력은 2개뿐이라 허용합니다 |
| 기능 상태는 서버 응답만 표시합니다 | `web/lib/entitlements.ts`의 원칙(화면에서 판정하지 않음)을 따릅니다. PLAN73 반영 시 화면을 바꾸지 않아도 됩니다 | 응답 실패 시 기능 목록에 상태 없이 이름과 설명만 보입니다 |
| 이 화면에서 오른쪽 매니저 대화 패널을 끕니다(`disableManagerPanel`) | 안내 화면 안에 매니저가 이미 있으므로, 매니저가 2명 표시되거나 등록 전 사용자가 실제 모델 대화를 시작하는 것을 막습니다 | 안내 중에는 매니저 채팅을 열 수 없습니다. 안내를 마치면 다른 화면에서 열 수 있습니다 |
| 매니저 표현은 기존 정지 그림(`web/public/manager-avatar/*.png`)을 사용합니다 | 3D 렌더러를 첫 화면에 올리면 첫 화면 표시 속도가 늦어집니다(R01 W10 기록). 정지 그림은 이미 움직임 줄이기·그래픽 실패 대체로 쓰입니다 | 3D 동작은 보이지 않습니다 |
| 매장 등록 요청 함수는 보드와 같은 형태로 새 파일에 두고, 보드는 이번에 고치지 않습니다 | 기존 등록 보드의 회귀 위험을 늘리지 않습니다 | 짧은 요청 함수가 2곳에 있습니다. REFACTOR에서 공용화 여부를 다시 판단합니다 |

## Dependencies

### Required Before Starting
- [x] 사용자 결정 3건과 계획 승인(2026-10-29)
- [x] W 작업 트리에서 실행 중인 검사나 개발 서버가 없음을 확인

### External Dependencies
- 새 패키지를 추가하지 않습니다. 기존 Next.js 16.2.10, React 19.2.7, vitest 4.1.10, Playwright를 사용합니다.

## Test Strategy

**TDD Principle**: 시험을 먼저 쓰고, 시험이 통과하도록 구현합니다.

| Test Type | Coverage Target | Purpose |
|-----------|-----------------|---------|
| Unit Tests | `first-run-guide.ts` 90% 이상 | 단계 계산, 입력 검사, 기능 상태 변환, 확정 가능 여부 |
| Component Tests | 주요 분기 전부 | 질문 1개씩 표시, 등록 요청 본문, 비슷한 매장 확인, 오류 유지, 건너뛰기, 포커스 이동 |
| E2E Tests | 첫 진입 흐름 1개와 기존 관련 spec | `/` → 안내 → 이름·주소 입력 → 등록 요청까지, 법적 고지와 기존 배너 회귀 |

## Implementation Phases

### Phase 1: 단계 판단 모듈
**Goal**: 서버 상태와 기능 응답을 안내 단계와 표시 값으로 바꾸는 순수 함수
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 1.1: `guideStart` - 상태 없음은 `unavailable`, 매장 없음은 `welcome`, 위치 미확정은 `location`, 위치 확정·미완료는 `unlock`, 전부 등록 완료는 `done`입니다. 여러 매장이면 등록을 마치지 않은 매장을 고릅니다.
  - File(s): `web/lib/first-run-guide.test.ts`
  - Expected: 모듈이 없어 실패합니다
- [x] Test 1.2: `locationView` - 검색 중, 후보 있음, 후보 없음, 검토 중, 확정을 구분합니다. 검색 중 판정은 `mapSearchInProgress`, 확정 판정은 `isMapConfirmed`만 사용합니다.
- [x] Test 1.3: 입력 검사 - 앞뒤 공백을 제거한 이름과 주소가 비어 있으면 안내 문구를 돌려줍니다.
- [x] Test 1.4: `featureRows` - 서버 상태를 이름, 설명, 열림 여부, 여는 조건으로 바꿉니다. 모르는 상태는 잠금으로, 응답 `null`은 '확인할 수 없음'으로 표시합니다.
- [x] Test 1.5: `commitReadiness` - 위치 확정과 결제 상태로 확정 가능 여부와 남은 조건을 돌려줍니다. 기존 보드의 비활성 조건(`!confirmed || !paid`)과 같아야 합니다.
- [x] Test 1.6: `stepProgress` - 단계 번호와 전체 단계 수를 돌려줍니다.

#### GREEN: Implement to Make Tests Pass
- [x] Task 1.7: `web/lib/first-run-guide.ts`를 구현합니다.

#### REFACTOR: Clean Up Code
- [x] Task 1.8: 기존 `onboarding-status.ts`, `entitlements.ts` 함수를 다시 구현한 곳이 없는지 확인합니다.

#### Quality Gate
- [x] `pnpm test:unit -- lib/first-run-guide.test.ts lib/entry-routing.test.ts` 통과
- [x] `pnpm typecheck` 통과, `pnpm lint` 경고 상한(35) 이내

### Phase 2: 질문 화면과 매장 등록
**Goal**: 1~3단계 화면, 등록 요청, 비슷한 매장 확인, 오류와 건너뛰기
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 2.1: 첫 화면에 매니저 질문 1개와 '시작하기', '나중에 할게요'(오늘 화면 링크)가 있습니다.
  - File(s): `web/components/FirstRunGuide.test.tsx`
- [x] Test 2.2: 이름을 입력하고 Enter를 누르면 이름이 사용자 말풍선으로 남고 주소 질문이 나타나며, 포커스가 주소 입력칸으로 이동합니다. 빈 이름은 다음으로 넘어가지 않고 이유를 표시합니다.
- [x] Test 2.3: 등록 요청 본문은 `{ name, address }`이고, 업종을 고른 경우에만 `bizType`이 들어갑니다.
- [x] Test 2.4: 응답에 `similar`가 있으면 '이미 등록한 매장인가요?'를 묻습니다. 백엔드는 첫 요청에서 매장을 이미 만들므로(`create_store`), 어느 답을 골라도 등록 요청을 다시 보내지 않습니다. '별도 매장입니다'는 질문을 닫고 다음 단계로 갑니다. '같은 매장이에요'는 새 등록을 확정하지 말고 등록 진행 화면에서 기존 매장을 이어 가도록 안내합니다.
- [x] Test 2.5: 요청이 실패하면 오류 문구를 표시하고 입력값을 유지합니다.
- [x] Test 2.6: 이전 답의 '수정'을 누르면 해당 질문으로 돌아갑니다(등록 전에만).

#### GREEN: Implement to Make Tests Pass
- [x] Task 2.7: `web/components/FirstRunGuide.tsx`의 1~3단계를 구현합니다.

#### REFACTOR: Clean Up Code
- [x] Task 2.8: 요청 함수의 중복과 문구의 일관성을 정리합니다. 문구 검사 대상(`web/lib/grace-copy.test.ts`의 `FILES`)에 새 컴포넌트를 추가합니다.

#### Quality Gate
- [x] 새 컴포넌트 시험과 `grace-copy.test.ts`, `brand-shape.test.ts` 통과
- [x] `pnpm typecheck`, `pnpm lint` 통과

### Phase 3: 위치 확인, 기능 상태, 페이지 연결
**Goal**: 4~5단계와 서버 페이지 연결
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 3.1: 검색 중이면 상태 문구를 보이고 기존 간격과 상한으로 다시 조회합니다.
- [x] Test 3.2: 후보의 '여기가 맞아요'는 `map-confirm`에 `{ placeRef }`를 보냅니다. 후보가 없으면 직접 찾기(`map-search`)를 제공합니다. '나중에 확인할게요'는 5단계로 넘어갑니다.
- [x] Test 3.3: 5단계는 위치·결제 조건을 표시하고, 두 조건을 모두 충족할 때만 '등록 확정'(`commit`)을 보여 줍니다. 결제가 없으면 '결제 등록하기'(`/settings/billing`)를 보여 줍니다.
- [x] Test 3.4: 기능 목록은 서버 상태를 그대로 표시하고, 응답이 없으면 '확인할 수 없음'을 표시합니다.

#### GREEN: Implement to Make Tests Pass
- [x] Task 3.5: 4~5단계를 구현합니다.
- [x] Task 3.6: `web/app/onboarding/intro/page.tsx`에서 상태, 업종, 기능 상태를 읽어 안내에 넘기고, 법적 고지를 유지하고, 매니저 대화 패널을 끕니다.
- [x] Task 3.7: `web/app/globals.css`에 기존 토큰(`--panel`, `--st-user-bg`, `--ink`, `--line`, `--mgr-radius`, `--mgr-shadow`)만 사용하는 스타일을 추가합니다.

#### REFACTOR: Clean Up Code
- [x] Task 3.8: 사용하지 않게 된 정적 소개 스타일과 상수를 정리합니다. `.intro-disclaimer`, `.intro-cta`는 결제 안내 화면이 계속 사용하므로 유지합니다.

#### Quality Gate
- [x] 관련 단위·컴포넌트 시험, `pnpm typecheck`, `pnpm lint`, `pnpm build` 통과

### Phase 4: 실제 브라우저 검증
**Goal**: 첫 진입 흐름의 E2E와 반응형·접근성 확인
**Status**: Complete

#### RED: Write Failing Tests First
- [x] Test 4.1: `e2e/tests/first-run-guide.spec.ts` - 체험 중·매장 0개 상태로 `/onboarding/intro`를 열면 1단계가 보이고, 이름·주소 입력 뒤 등록 요청을 보냅니다.
- [x] Test 4.2: 기존 `onboarding-grace.spec.ts`의 법적 고지 시험이 계속 통과합니다.

#### GREEN: Implement to Make Tests Pass
- [x] Task 4.3: 필요한 대역 응답을 기존 E2E 대역 방식(`E2E_MOCK`, seed 갈래)으로 추가합니다.

#### REFACTOR: Clean Up Code
- [x] Task 4.4: 390px, 768px, 1440px에서 캡처하고, 키보드 진행, 200% 확대, 움직임 줄이기를 확인합니다.

#### Quality Gate
- [x] 새 spec과 관련 spec(`onboarding-grace`, `consent-terms`, 진입 분기) 통과
- [x] 콘솔 오류 없음

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| W 작업 트리를 다른 세션이 동시에 수정함 | Med | High | 수정 직전 대상 파일의 수정 시각을 확인하고, 바꾸는 파일을 계획에 적은 범위로 제한합니다 |
| 안내 문구가 실제 규칙과 어긋남 | Med | High | 기능 상태를 서버 응답만으로 표시하고, `grace-copy.test.ts`에 새 컴포넌트를 추가합니다 |
| 지도 후보 조회가 끝나지 않음 | Low | Med | 기존 조회 상한을 사용하고, 직접 찾기와 '나중에 확인할게요'를 제공합니다 |
| E2E 환경 오염으로 대량 실패 | Med | Med | `docs/agents/e2e-control.md` §A의 환경 조건을 먼저 확인합니다 |

## Rollback Strategy

### If Phase 1~2 Fails
- 새 파일 `web/lib/first-run-guide.ts`, `web/lib/first-run-guide.test.ts`, `web/components/FirstRunGuide.tsx`, `web/components/FirstRunGuide.test.tsx`를 삭제합니다.

### If Phase 3~4 Fails
- `web/app/onboarding/intro/page.tsx`를 착수 전 사본 `docs/release/plan74/intro-page.before.tsx.txt`로 되돌립니다.
- `web/app/globals.css`에서 `.frg-` 접두어 규칙을 제거합니다.
- `web/lib/grace-copy.test.ts`의 `FILES`에서 새 항목을 제거합니다.

## Progress Tracking
- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100%
- Phase 4: 100%

Overall: 100%

## Notes & Learnings
- 2026-10-29 Phase 1: 단위 시험 23개를 먼저 작성해 모듈 부재로 실패하는 것을 확인했고, 구현 뒤 진입 분기 시험과 함께 29개가 통과했습니다. `tsc --noEmit`과 eslint도 통과했습니다. 커버리지 도구(`@vitest/coverage-*`)가 설치되어 있지 않아 비율은 측정하지 않았습니다. 대신 공개 함수의 분기마다 시험을 두었습니다.
- 2026-10-29 기존 결함 발견(이번 범위 밖): 백엔드 `create_store`는 비슷한 매장이 있어도 첫 요청에서 매장을 만들고 `similar`를 돌려줍니다. 그런데 `StoreRegistrationBoard`의 '아니요 — 별도 매장입니다'는 `confirmedDistinct: true`로 등록 요청을 한 번 더 보냅니다. 따라서 이 버튼을 누르면 초안 매장이 2개 생깁니다. 또한 '네 — 같은 매장이에요'는 질문만 닫으므로 방금 만든 초안이 남습니다. 매장 삭제 API는 없습니다. 이번 안내는 다시 요청하지 않도록 설계했고, 보드 수정은 사용자에게 따로 확인합니다.
- 이 계획이 끝나면 첫 진입 화면 묶음(로그인, 동의, 새 안내, 등록 진행, 매장 상세, 결제 안내, 초대 중 5개)을 webapp-upgrade 실행으로 개선합니다. 대상 5개는 그 실행의 진단 뒤에 사용자에게 확인받습니다.
- 2026-10-29 Phase 2~3: 컴포넌트 시험 24개를 단계별로 먼저 작성해 실패를 확인한 뒤 구현했습니다. 단계 제목이 입력칸 이름과 같으면 섹션과 입력칸의 접근성 이름이 같아져 구분되지 않았으므로, 단계 제목을 질문과 다른 문장으로 바꿨습니다. 업종 설명을 `label` 안에 두면 설명 전체가 선택칸 이름이 되므로 밖으로 뺐습니다.
- 2026-10-29 CSS 예산 센서(`design-tokens.test.ts`)가 글자 크기 원시값 57개(상한 55), 간격 원시값 162개(상한 160)로 실패했습니다. 상한을 올리지 않고 `--t-h3`, `--t-lead`, `--s-1` 토큰으로 바꿔 통과시켰습니다.
- 2026-10-29 lint 경고 상한이 35개이고 기존 경고가 35개라서, `<img>` 경고 1개가 lint 실패가 됩니다. `ManagerAvatar`와 같은 방식(이유를 적은 비활성 주석)으로 처리했습니다.
- 2026-10-29 Phase 4: 첫 캡처에서 휴대폰의 첫 질문이 법적 고지와 독립 화면용 위쪽 여백(`.intro`) 때문에 첫 화면 아래로 밀려났습니다. 또한 데스크톱에서 대화가 1,100px 넘게 퍼졌습니다. 공통 셸 규칙(`.workspace-shell .pos-content > *`의 최대 너비 해제)은 그대로 두고, 안쪽 열(`.frg-column`)만 48rem으로 가운데 정렬했습니다. 법적 고지는 안내 바로 아래로 옮겼고 접지 않습니다. 1440px 캡처의 흐린 부분은 160ms 전환 도중에 찍힌 것이었으므로, 캡처 옵션에서 전환을 끄고 다시 확인했습니다.
- 2026-10-29 Phase 4 결과: 새 spec 11개와 기존 `onboarding-grace.spec.ts` 8개가 2회 모두 통과했습니다(대역 모드). 등록 성공 갈래는 브라우저 요청을 가로채 본문만 확인한 것이며, 실제 백엔드 등록은 검증하지 않았습니다. 캡처는 W의 `test-results/first-run-guide/`에 있습니다.
- 2026-10-29 웹 단위 전체 실행(`npx vitest run`): 4,548개 중 4,541개 통과, 6개 기존 건너뜀, 1개 실패였습니다. 실패는 `lib/font-subset.test.ts`의 서브셋 일치 검사였고, 새 한국어 문구(주석 포함)에 기존 서브셋에 없는 글자가 있었기 때문입니다. `node scripts/build-font-subsets.mjs`로 서브셋을 다시 만든 뒤 그 파일의 5개가 통과했습니다. 전체 실행을 다시 하지는 않았습니다.
- 2026-10-29 `test/harness/test_plans_are_registered.py`가 PLAN_74의 §1.1 표 행이 없다는 이유로 실패했습니다. 표에 행을 추가한 뒤 이 하네스와 `test_tracked_binary_assets_stay_bounded.py`가 통과했습니다.
- 2026-10-31 webapp-upgrade 실행 `20261029-060319-0002`가 부분 완료로 끝났습니다. 첫 진입 5개 화면(로그인, 약관 동의, 첫 안내, 등록 진행, 업장 상세)을 고쳤고, 매장을 만드는 동작은 '매장 추가'로 바꿔 '등록'은 확정 단계에만 씁니다. 따라서 이 계획의 버튼 이름 '같은 매장이에요'는 '네, 같은 매장입니다'로, 첫 안내 제목은 '가게 운영, 여기서부터 함께 시작합니다'로 바뀌었습니다. 판정 이유와 남은 문제(R4, R5, R11, R16, R41, R42)는 `web/.webapp-upgrade/runs/20261029-060319-0002/report.html`에 있습니다. 위의 기존 결함(유사 매장 질문의 어느 답도 중복 초안을 정리하지 못함)은 그대로 남아 있습니다.
- 2026-10-31 위의 유사 매장 결함은 PLAN_75에서 해결했습니다. 비슷한 매장이 있으면 서버는 매장을 만들지 않고 묻기만 하며, 첫 안내의 '아니요, 별도 매장입니다'는 이제 `confirmedDistinct: true`로 다시 요청해 그때 매장을 추가합니다. 따라서 위 Test 2.4의 '어느 답을 골라도 다시 보내지 않는다'는 더 이상 맞지 않습니다.
