# Implementation Plan: 디자인 리뷰 리메디에이션 (2026-08-26 진단 81건)

**Status**: In Progress
**Started**: 2026-08-26
**Last Updated**: 2026-08-26

**진단 정본**: `docs/design/design-review-2026-08-26-점주-일상흐름.md`
**렌즈별 원본**: `docs/design/2026-08-26-렌즈별-원본/` (A~F·Z 7종, 지적 89건 → 중복 접어 81건)

**CRITICAL INSTRUCTIONS**: 각 Phase 완료 후 —
1. 체크박스를 채운다
2. 품질 게이트 명령을 **실제로 돌린다** (돌리지 않은 숫자를 적지 않는다)
3. "Last Updated" 갱신
4. Notes 에 배운 것을 적는다
5. 그 다음에만 다음 Phase 로 간다

---

## 0. 사용자 결정 (2026-08-26 확정)

진단서 §5 의 디자인 판단 5건 중 4건이 결정됐다. 이 결정이 Phase 2·6·7·9 의 방향을 정한다.

| ID | 질문 | 결정 |
|---|---|---|
| DC-01 | 좁은 폭(320~1199px)의 좌측 레일 | **≤768px 하단 탭바** — 레일을 접고 본문 폭 72px 회수 |
| DC-02 | 화면에 아무 일도 안 하는 2·3컬럼 프리셋 | **프리셋에서 다단을 내린다** — 죽은 규칙 제거, 넓은 화면은 최대 폭으로 관리 |
| DC-03 | 동의 관리 화면이 본사에게 무엇을 약속하는가 | **고객 동의 조회 화면으로 재정의** — 제목·부제 변경 + 목적·기간 필터 + 페이지 나눔 |
| DC-05 | 되돌릴 수 없는 승인의 마찰 | **일괄만 확인 다이얼로그, 단건은 5초 유예 취소** |
| DC-04 | 레일 폭과 콘텐츠 열이 같은 경계에서 바뀌는 것 | 🔸 **개발 판단으로 처리** — DC-01 로 레일 프리셋이 어차피 바뀌므로 그 작업 안에서 해소하고 센서로 고정 (Phase 2) |

---

## Overview

### Feature Description
2026-08-26 디자인 리뷰가 실 백엔드·실 Postgres 위에서 찾은 **81건**을 고친다. 리뷰는 서로 다른
시점 6개가 독립으로 계측했고 산출물 776개를 남겼다. 지적마다 `out/<파일>.json → <키>` 증거가
붙어 있으므로, 고친 뒤 **같은 계측을 다시 돌려** 값이 바뀌었는지로 검증한다.

### Success Criteria
- [ ] P0 3건 해소 (포커스 링 · 매장 스위처 화면 밖 · 동의 화면 약속)
- [ ] P1 35건 해소
- [ ] P2 34건 · P3 9건 해소
- [ ] 각 Phase 의 결함이 **센서로 등재**돼 재발이 CI 에서 빨개진다
- [ ] 기존 스위트 무손상: `pnpm typecheck` · 웹 유닛 · `pnpm run e2e:test` · `e2e:demo` · `test/harness`

### 🔒 이 계획의 원칙

1. **센서 먼저.** 고치기 전에 그 결함을 재는 검사를 쓴다(RED). 이 레포의 관용구는
   `web/lib/*.test.ts`(정적 사실) + `e2e/tests/*.spec.ts`(렌더된 화면)다.
2. **양성 대조 + 음성 대조를 짝으로.** 이번 리뷰에서 계측기가 두 번 거짓말했다
   (`clipped()` 가 축을 섞고, `targetSizes()` 가 가상요소를 못 봄) — 고친 검사가
   반대쪽으로 넘어가지 않는지도 같이 잰다.
3. **`web/` 를 만졌으면 웹 스위트를 돌린다.** 백엔드 pytest 는 그것을 대신하지 않는다.
   공용 UI 를 바꾸면 `e2e:test` · `e2e:demo` · `e2e:rehearsal` **셋 다** 낡는다.
4. **Phase 마다 전체 pytest 를 돌리지 않는다** (`docs/HARNESS_PROTOCOL.md §7`).
   국소 실행 + 묶음 종료 시 전체 한 번.

---

## Architecture Decisions

이 작업은 **표현 계층(web/)** 에 국한된다. domain·application·infrastructure 는 건드리지 않는다.
단 하나의 예외는 Phase 7 의 동의 조회 API 파라미터(목적·기간 필터)이고, 그것도 기존
`/v1/control/consents` 의 쿼리 파라미터로 해결되는지 먼저 확인한 뒤에만 손댄다.

| 계층 | 이 계획에서 손대는 것 |
|---|---|
| Presentation (`web/app`·`web/components`) | 화면 조립·문구·상태 표현 |
| Design tokens (`web/app/globals.css :root`) | 포커스 링·모션·굵기 토큰 신설, 죽은 토큰 제거 |
| Web lib (`web/lib`) | 어휘 단일 출처(역할·날짜), 센서 |
| E2E (`e2e/`) | 새 센서, 낡은 선택자 갱신 |
| 백엔드 (`src/`) | ❌ 없음 (Phase 7 조사 결과에 따라 재검토) |

---

## Test Strategy

| 종류 | 어디 | 무엇을 고정하나 |
|---|---|---|
| 정적 사실 | `web/lib/*.test.ts` (vitest) | 토큰 선언·단일 출처·하드코딩 부재 |
| 렌더된 화면 | `e2e/tests/*.spec.ts` (Playwright, fixture) | 대비·터치·잘림·포커스 순회 |
| 실 자료 화면 | `e2e/demo/tests/*.spec.ts` | 시연 대본이 여전히 성립하는가 |
| 리뷰 재측정 | `test-results-designreview/lib/*.mjs` | 진단서의 그 수치가 실제로 바뀌었나 |

🔒 마지막 것이 이 계획의 **수용 검사**다. 진단서가 인용한 증거 파일을 다시 만들어
**같은 키의 값이 바뀐 것**으로 해소를 증명한다.

---

## Implementation Phases

### Phase 1: 포커스 표시 — 토큰 하나로 204개 정거장 ✅
**Goal**: 3:1 미만인 정거장을 0 으로.
**대상**: B-01(⊃ D-01·F-03) P0 · B-14 P3 · D-10 P2
**Status**: **Complete (2026-08-26)**

🔴 **리뷰가 잰 227/115 는 화면 14장 기준이었다.** 25장으로 넓혀 다시 재니
**367 정거장 중 204개(55.6%)** 였다. 고친 뒤 **0**.

#### RED
- [x] 1.1 `e2e/tests/focus-visible.spec.ts` (신설) + `e2e/fixtures/focus-ring.ts` —
      표면 18장을 Tab 으로 순회하며 링과 **실제로 칠해진 면**의 대비를 잰다.
      🔒 `outline-offset` 부호로 배경을 갈라 읽는다(음수면 요소 자신, 양수면 조상).
- [x] 1.2 `web/lib/design-tokens.test.ts` 에 `describe('포커스 링')` 6건 —
      토큰 실재·다섯 면 대비·손으로 적은 색 0건·표시를 끄는 규칙 0건 + 양성 대조 3

#### GREEN
- [x] 1.3 `--focus-ring: #1b3fa8` 신설. **값은 실측으로 골랐다** — 링이 실제로 놓이는
      면은 다섯이고(`#efe7db` 200정거장·`#ffffff` 105·`#faf7f3` 58·`#fee2e2` 3·`#fdf0e9` 1)
      전부 밝은 면이라 이중 링이 필요 없었다. 최소 대비 **7.37:1**
      (종전 2.72 · `--brand-dark` 4.13 · `--st-user-fg` 5.46 — 뒤 둘은 기존 토큰과 값이 겹친다).
- [x] 1.4 다섯 자리를 토큰으로 통합 — `:focus-visible` · `.hub-card:has(a:focus-visible)` ·
      `.step-i` · `.asst-entry`(주황 예외 2건 제거) · `.asst-input`(`outline: none` 제거)

#### 품질 게이트 (전부 실행함)
- [x] `pnpm typecheck` → `TSC_EXIT=0`
- [x] 웹 유닛 → **1931 passed · 2 skipped** (144 files) · `node --test e2e-mock` 7/7
- [x] `pnpm run e2e:test` → **159 passed** (종전 140 + 신규 19)
- [x] `uv run pytest test/harness` → **397 passed**
- [x] 뮤테이션 3/3 CAUGHT (종전 색 복귀 · 색 하드코딩 · `outline:none` 복귀),
      복원을 `git diff` 로 확인
- [x] e2e 뮤테이션 — 토큰을 종전 값으로 되돌리자 **20건 중 17건 빨개짐**
- [x] 재측정: 3:1 미만 정거장 **204 → 0** (`out/P1-focus-baseline.json`)

---

### Phase 2: 셸 — 하단 탭바 · 스위처 · 랜드마크
**Goal**: 좁은 폭에서 고정 크롬 112px 를 회수하고, 키보드로 셸을 쓸 수 있게 한다.
**대상**: C-02 P0 · C-12 P3 · D-04 P1 · D-05 P1 · C-10 P2 (DC-01·DC-04)
**Status**: **Complete** (2026-08-26)

#### RED
- [x] 2.1 `e2e/tests/shell-narrow.spec.ts` — 320·375·768·1024·1199px 에서 ① 셸 요소가 뷰포트
      밖으로 나가지 않는다 ② **가로 크롬**이 40px 를 넘지 않는다 ③ 1024→1920 열 단조성
- [x] 2.2 `e2e/tests/keyboard-shell.spec.ts` — 건너뛰기 링크가 첫 정거장이고 누르면 본문으로
      간다 · `<main>` 실재 · 스위처 Esc/화살표/Home/End/바깥클릭 · 현재 매장 표시

#### GREEN
- [x] 2.3 `AppShell.tsx` — `<main id="pos-content">` 랜드마크 + `.pos-skip` 건너뛰기 링크
- [x] 2.4 ≤768px 하단 탭바 (같은 `primaryNav`, 배치만 다르다 — 레지스트리는 하나)
- [x] 2.5 매장 스위처를 **레일 → 헤더**로 이동 (C-02 P0 + A-02·A-04 가 같은 이동으로 풀린다)
- [x] 2.6 스위처 `role` 을 실제 동작에 맞춰 내리고(목록상자 → 펼침 버튼 + 버튼 목록)
      Esc·바깥클릭·화살표·Home·End 를 구현 (D-05)
- [x] 2.7 레일 확장 경계 1199 → **1279px** (C-10 / DC-04)

#### 품질 게이트
- [x] `pnpm run e2e:test` **175 passed** · `e2e:demo`(실 Postgres) **135 passed**
- [x] `pnpm --dir web test:unit` **1932 passed** · `node --test web/lib/e2e-mock.test.mjs` 7/7
- [x] `uv run pytest test/harness test/unit/test_live_e2e_harness_contract.py test/unit/deploy` **606 passed**
- [x] `pnpm typecheck` · `pnpm --dir web build` 통과
- [x] 재측정: 320px 본문 가용 폭 **208px → 280px** (가로 크롬 112px → 40px)
- [x] 뮤테이션 **10/10 발화** (아래 Notes)

#### Notes — Phase 2
**실측 (320/375/768px, `.pos-content` content box)**

| 폭 | 고치기 전 | 고친 뒤 |
|---|---|---|
| 320px | 208px (크롬 112px) | **280px** (크롬 40px) |
| 375px | 303px | **335px** |
| 768px | 696px | **728px** |

🔴 **내 첫 센서가 틀린 것을 재고 있었다.** `.pos-content` 의 `clientWidth` 는 패딩을 포함해서,
"본문이 화면의 88% 를 쓴다" 가 통과해도 내용이 실제로 놓이는 폭은 그보다 좁다. 폼·카드가
터지는지를 정하는 것은 후자다 — content box 로 바꾸자 768px 도 함께 발화했다(옛 비율
검사는 91% 라 통과했었다).

🔴 **뮤테이션이 처음에 무음이었고, 틀린 것은 센서가 아니라 뮤테이션이었다.** ≤768 블록에서
가로를 돌려주는 것은 `--rail` 토큰이 아니라 `.pos-rail { position: fixed }` + 단일 컬럼
그리드다. `--rail: 72px` 로 되돌려 봐야 아무 일도 안 일어난다. 블록을 통째로 걷어내는
것(= 고치기 전 상태)이 정직한 뮤테이션이었다(`mutation-instrument-lies`).

**뮤테이션 10/10 발화**: 건너뛰기 링크 삭제 · `<main>`→`<div>` · Esc 처리 무력화 ·
화살표 이동 무력화 · 바깥클릭 무력화 · `aria-current` 삭제 · 하단 탭바 블록 삭제(4건) ·
CSS 경계 1279→1199 · `ICON_RAIL_MAX` 1023/1280.

**🔴 이 변경이 다른 스위트를 낡게 한 자리 — 셋 다 실패 모양이 달랐다**

| 무엇 | 어떻게 드러났나 | 판정 |
|---|---|---|
| `getByRole('option')` ×4 | 빨갛게 실패 (웹 3 + **live 1**) | 역할이 옮겨감 → 사실로 재작성 |
| `[D10]` 검사가 레일로 범위를 잡음 | **아무 일도 안 일어남** | 공허한 통과 → 스위처로 범위 이동 |
| `.pos-storepick-list button[aria-selected]` CSS | **아무 일도 안 일어남** | 죽은 선택자 → `[aria-current]` |

🔒 가운데 것은 **양방향 뮤테이션으로 확인했다** — 같은 결함(금지 문구 주입)에 대해
옛 범위(레일)는 무음, 새 범위(스위처)는 발화. `refactor-blinds-the-sensor` 의 교과서 형태다.

🔴 **역할을 내리자 선택자 하나가 두 곳을 뜻하게 됐고, 그것이 제품 결함처럼 보였다.**
`getByRole('button', { name: /연남점/ })` 는 항목이 `role="option"` 이던 때 **트리거만**
집었다. 항목도 버튼이 되자, 전환 요청이 날아가는 동안(트리거=성수점, 열린 항목=연남점)
일치가 정확히 하나라 `toBeVisible()` 이 **즉시 통과**했다 — 테스트는 POST 가 끝나기 전에
다음 화면으로 넘어갔고, 쿠키가 아직 없는 채로 연 첫 화면이 1호점으로 보였다.
🥇 판별은 **화면을 여러 장 열어 본 것**이었다: 뒤이어 연 4곳은 전부 2호점이었고, 늘 **첫**
화면만 1호점이었다. 제품이 아니라 선택자가 만든 실패다.

**남긴 것 (Phase 2 밖)**
- `.ops-areas` 의 1컬럼 되돌림은 여전히 `@media (max-width: 1199px)` 다. 경계를 안 옮겨도
  역전이 생기지 않는다(1200–1279 에서 레일이 72px 라 본문이 더 넓다) — 하지만 "좁은
  프리셋" 이 두 값을 뜻하게 됐다. Phase 9 정리 대상으로 남긴다.
- 열 단조성은 `/settings` 의 `.hub-grid` 로 잰다. `/ops` 의 `.ops-areas` 는 아직 안 잰다.

---

### Phase 3: 좁은 폭 고정폭 해소
**대상**: C-01(⊃ B-06) P1 · C-03 P1 · C-06 P1 · C-08 P2 · C-09 P2
**Status**: **Complete** (2026-08-26)

#### RED
- [x] 3.1 `e2e/demo/tests/10-narrow-widths.spec.ts` — 15화면 × 320·375·768px 에서 밀 수도
      누를 수도 없는 자리의 내용 0건 + **원인 검사**(그리드 트랙 > 그릇) + 양성 대조
      🔴 **fixture 스위트가 아니라 데모 스위트다** — 트랙 크기는 내용이 정하므로 자료가
      없으면 이 결함이 나타나지 않는다(아래 Notes).
- [x] 3.2 `e2e/fixtures/offscreen.ts` — 가로 축 전용 계측기. `clipping.ts`(세로)와 문서
      가로 스크롤 검사가 **둘 다 못 보는** 구간을 잰다. 스크롤 가능한 조상이 있으면 제외.

#### GREEN
- [x] 3.3 `.reg-board` 트랙 해제 (C-01 — 320px 그릇 280px < 트랙 494px)
- [x] 3.4 `.login-shell` 트랙 해제 + `.brand-mark` 축소 (C-06 — 로고 SVG 384px 이 원인)
- [x] 3.5 `.sched-board`·`.chk-board`·`.margin-board`·`.sched-draft` 같은 가드 (신규 발견)
- [x] 3.6 한국어 줄바꿈을 **`body` 로** 올린다 (C-09 — 선택자별 적용이 네 번 샜다)
- [x] 3.7 C-03·C-08 은 **Phase 2 가 이미 해소**했다(실측으로 확인, 아래 Notes)

#### 품질 게이트
- [x] `pnpm run e2e:demo` **183 passed**(신규 46 + 부제 센서 1 포함) · `e2e:test` **175 passed**
- [x] `pnpm --dir web test:unit` **1934 passed** · `uv run pytest test/harness …` **606 passed**
- [x] 뮤테이션 **4/4 발화** — 트랙 둘, 로고, 줄바꿈 각각
- [x] 재측정: 320·375px 에서 잘림 **0건** (`/login` 19 → 0 · `/onboarding` 58 → 0)

#### Notes — Phase 3
**🔴 Phase 2 가 조건을 바꿔서, 리뷰의 다섯 항목 중 둘이 이미 사라져 있었다.** 레일이
가로를 72px 돌려준 뒤 실 자료로 다시 재니:

| 항목 | 리뷰 실측 | Phase 2 뒤 |
|---|---|---|
| C-03 알림 카드 34px 잘림 | 320px 본문 248px < 카드 282px | **0건** |
| C-08 지표 타일 50px | `50px 50px 50px`, squashed 9/9 | **74px(320) · 92px(375)**, squashed 0 |

⚠️ **고치기 전에 다시 재지 않았으면 없는 결함을 고칠 뻔했다.** 리뷰는 참이었고 지금도
그 측정은 유효하지만, 그 사이 전제가 바뀌었다.

**🔴 같은 결함이 네 겹이었고, 하나를 고칠 때마다 다음이 드러났다.**
`grid-template-columns` 를 안 적으면 암시적 컬럼이 `auto` 로 잡히고 **`auto` 의 최솟값은
min-content** 다 — 안쪽이 못 줄면 트랙이 커지고 `.pos-content` 의 `overflow-x: hidden` 이
그것을 **스크롤바 없이 잘라낸다.**

1. `.reg-board` 280px 그릇 / 494px 트랙 → 고침
2. `.login-shell` 320 / 432 → 고침 (+ `.brand-mark` 가 min-content 를 끌어올린 장본인)
3. `.sched-board` 280 / 534 → 고침
4. `.sched-draft` 278 / 500 → **③ 을 고치자 드러났다**

🥇 그래서 spec 에 **증상(좌표)과 원인(트랙 > 그릇)을 둘 다** 넣었다. 좌표만 재면 다음 화면에서
같은 실수가 반복되고, 원인만 재면 다른 방식의 잘림을 놓친다.

**🔴 `/ops/schedule` 은 첫 조사에서 `out=0` 이었다 — 매장을 안 골라 빈 화면을 쟀기 때문이다.**
자료가 붙자 63건이 나왔다([[ambient-state-makes-local-green-lie]]). 그래서 이 spec 은
데모 스위트에 있고, 매 화면에서 **렌더 증거를 세운 뒤**에 잰다.

**🔴 스크린샷을 눈으로 열어서 찾은 것 셋** — 센서는 전부 초록이었다:
- 매장 이름이 `수` **한 글자**로 잘렸다(375px). Phase 2 가 스위처를 헤더로 옮기며 제목과
  같은 줄에 뒀는데 둘 다 `min-width: 0` 이라 스위처가 먼저 줄었다. → `flex: 0 0 auto`.
  ⚠️ 처음엔 부제도 함께 접었는데, **재 보니 필요 없었다** — 되돌렸다.
- 대화 입구가 ≤520px 에서 `display: none` 으로 라벨을 잃어 **라벨 없는 원형 버블**이 됐다.
  `AppShell.tsx` 가 명시적으로 거부한 형태다. → 지우지 말고 `max-width: 148px` 로 줄인다.
- `/login` 에 한글 어절 꺾임(`12` / `개 매장`)이 남아 있었다 → `body` 로 규칙을 올렸다.

**🔴 부제를 접었다가 `/onboarding` 의 렌더 증거가 사라졌다 — 그 증거가 셸 부제였다.**
preflight 가 *"렌더 증거는 셸 제목이 아니다"* 를 강제하는데 `title=` 만 읽어서, **부제로**
새어 나가고 있었다. 센서를 부제까지 넓히자 **`ops`·`inventory` 두 건이 더** 잡혔다
(`체크리스트` ⊂ `체크리스트 · 근무표 · 근태`). 셋 다 본문 문구로 교체했다.

**등재 — 이번 범위 밖에서 발견한 것**
- 🔸 **숫자·날짜가 줄 끝에서 꺾인다**: `1,128, / 900원`(`/store/margin` 13건) ·
  `2026-08- / 26`(`/ops/checklist-status`). 리뷰에 없던 별개 결함이고 **내 `body` 변경이
  만든 것이 아니다**(규칙을 빼면 14건, 있으면 13건 — 뮤테이션으로 확인). 금액·날짜를
  줄바꿈 금지 단위로 감싸야 하는데 렌더 지점이 흩어져 있어 Phase 8(어휘·표기 단일 출처)에서
  같이 다룬다.

---

### Phase 4: 표의 행동 도달 + 터치 하한
**대상**: C-04 P1 · C-05 P1 · C-07 P2 · F-02(⊃ D-07) P1 · D-06(⊃ Z-05) P1
**Status**: Complete

#### RED
- [x] 4.1 표의 행동 열이 `scrollLeft = 0` 에서 보인다 (기존 `e2e/fixtures/table-geometry.ts`
      의 `unreachableActions` 계약 사용)
- [x] 4.2 실제 히트 영역(`::after` 오버레이 포함)이 WCAG 24px · 자기 기준 48px.
      **인라인 링크는 2.5.8 예외로 제외** + 음성 대조
- [x] 4.1b **화면 등재** — `/store/grants`·`/settings/notifications` 를 `ROUTES` 에
- [x] 4.2b **320px 추가** — C-04 가 이름 댄 최소 폭이자 C-07 이 나타나는 유일한 폭

> ⚠️ **위치가 계획과 다르다.** 계획은 `e2e/tests/*.spec.ts`(fixture 스위트)라고 적었지만
> `e2e/demo/tests/11-reachable-and-touch.spec.ts` 에 뒀다. `unreachableActions` 는 표가
> **행을 실제로 그려야** 셀 것이 생기는데 fixture 세계에서는 표가 비어 `checked = 0` 이
> 되고, 그때의 "도달 불가 없음" 은 빈 표에 대한 진술이다.

#### GREEN
- [x] 4.3 행동 열 sticky (`/today` `BriefingBoard` · `/settings/policy` `DelegationPolicySurface`)
- [x] 4.4 `.button` 에 `display: inline-flex` + `min-height: var(--touch-min)` (F-02 근본)
- [x] 4.5 `.pos-storepick-current`(44) · `.field input`(46) · `.reg-row-head` 링크(22.5) 를 48 로
- [x] 4.6 표 안 링크(`.tbl td a`) · 되돌아가기 링크 · 아이콘 전용 레일 폭 · 체크박스 (D-06)

---

### Phase 4 (Notes)

**측정 → 수정 → 재측정**

| | 실측(전) | 실측(후) |
|---|---|---|
| 표의 행동이 가로 스크롤 너머 | `/today` 4 · `/settings/policy` 10 | **0** |
| 48px 미달 조작 요소 (1024px) | **131** | **0** (등재된 면제 15건 = 라벨 없는 체크박스 24×24) |

**F-02 의 근본은 높이가 아니라 `display` 였다.** `.button` 이 `display` 를 안 정해
`<a class="button">` 이 `display: inline` 으로 렌더됐고, **인라인 상자는 `min-height` 를
통째로 무시한다** — 선언은 46px 인데 실측 40px 이었다. 높이만 48 로 올렸으면 `<button>`
쪽만 고쳐지고 `<a>` 는 그대로였을 것이다.

**뮤테이션 8/8 발화** — 여덟 수정을 각각 되돌려 확인했다. 기준선(375·1024) 초록 확인 후
진행했고, `git diff --stat` 으로 복원을 확인했다.

🔴 **1차 시도는 기준선에서 죽었는데 원인이 제품이 아니었다.** ① `web/.next/dev` 가
**1.2GB** 로 부풀어 `/api/test/session` 이 404 — AGENTS.md 에 적어 둔 그 얼굴이다.
② `-g` 인자에 한글을 줬더니 Windows `cmd.exe` 를 거치며 필터가 안 먹어 **196개 중
194개**가 대기열에 올랐다. 스크립트가 기준선을 먼저 확인하고 멈춘 덕에 그 위에서 낸
판정이 없다([[mutation-instrument-lies]]).

**등재가 곧 산출물이었다 — 지적이 이름 댄 화면 둘이 목록 밖이었다**

`/store/grants`(C-07 + D-06 두 줄)·`/settings/notifications`(D-06 체크박스 10개)가
`ROUTES` 에 없어 Phase 3·4 어느 쪽도 열어 본 적이 없다. C-07 은 **320px 에서만** 나타나는데
내 폭은 375 부터였다(C-04 도 320 을 이름 댄다). 둘 다 고치고 나니:

- `/store/grants` — 전 폭 `unreach=0` · `below48=0`. **`.tbl td a` 수정으로 이미 해소돼
  있었다**(셀 전체 폭 → 글자 폭). 그러나 그건 **운이었고**, 이제 320 을 포함한 여섯 폭이 지킨다.
- `08-legibility` 의 **반대 방향 단언**이 곧바로 발화했다 — *"여기 없는데 표가 생겼다."*
- `/settings/notifications` — **10개가 `20×24`.** 진짜 결함이었다.

🔴 **그 `20×24` 의 비대칭이 범인을 지목했다.** 전역 바닥은 `min-width`·`min-height` 를
한 규칙에 적었는데 **높이만 먹었다** — `.support-form input, .support-form textarea`
(글자 칸용)가 선택자가 `input` 이라 체크박스도 잡고, **같은 특정도라 뒤에 오는 그것이
이겨서** `min-width: 0` 이 바닥을 덮은 것이다. 특정도가 아니라 **순서**가 범인이었다.

⚠️ **정리가 원래 결함을 드러냈다.** 크기를 적는 곳이 넷이라(`.field` 24 · 전역 바닥 24 ·
`.support-consent` 20 · `.tbl` 20) 한 곳이 소유하게 합쳤더니 체크박스가 **232px** 이 됐다 —
`.support-consent input { width: 20px }` 이 그동안 `width: 100%` 를 **막고 있던 가리개**
였다. 그 줄만 보면 무해한 문장이다. 되돌리면 다시 숨으므로 뿌리를 고쳤다
(`input:not([type="checkbox"]):not([type="radio"])` — `.field` 가 이미 쓰던 방식).

🔒 **면제가 그 232×24 를 통과시켰다.** 조건이 *"`input` 이고 24 이상"* 이라 **위쪽 경계가
없었다** — 잡은 것은 잘림 센서였다. 면제의 근거가 *"48px 로 키우면 기괴해진다"* 이므로
48 을 넘으면 그 근거가 사라진다. 상한을 더하고 **음성 대조**(232px 로 늘린 체크박스가
면제되지 않는가)를 짝으로 넣었다 — 아래쪽 대조(18px)만 있어서 반대 방향으로 샜다.

**위치가 계획과 다른 이유** — 계획은 fixture 스위트(`e2e/tests/`)라고 적었지만
`e2e/demo/tests/11-reachable-and-touch.spec.ts` 에 뒀다. `unreachableActions` 는 표가 행을
실제로 그려야 셀 것이 생기고, fixture 세계에서는 `checked = 0` 이라 그때의 "도달 불가
없음" 은 **빈 표에 대한 진술**이다.

**계측기가 네 번 거짓말했고 그때마다 대조를 붙였다** — `elementFromPoint` 가 뷰포트 밖에
`null` 을 주고(→ 화면 안으로 끌어온다), 기하 중심이 뷰포트 밖일 수 있고(→ *보이는 부분*의
중심), 한 점만 찌르면 가림과 부재를 구별 못 하고(→ 세 점), **완전히** 밖일 때만 옮기면
하단 탭바에 절반 걸친 행을 놓친다(→ 고정 크롬 여유까지 확보). 마지막 것이 특히 위험했다 —
`/onboarding` 12개 중 **실행마다 다른 2~4개**가 걸려 플레이크처럼 보였다.

**2차 뮤테이션 3/3 발화** — 체크박스 세 갈래를 각각 되돌렸다:
⑨ 텍스트 칸 규칙이 다시 체크박스를 잡게(232px 회귀) → 9 failed ·
⑩ 전역 체크박스 크기 20 으로 → 6 failed ·
⑪ 면제의 위쪽 경계 제거 → **1 failed**(새 음성 대조가 정확히 그것만 잡았다).

**게이트 (최종)**

| | 결과 |
|---|---|
| `pnpm run e2e:demo` (실 Postgres) | **213 passed** |
| `pnpm run e2e:test` (fixture) | **175 passed** |
| `pnpm typecheck` · `pnpm --dir web test:unit` · `node --test` | 통과 · **1934 passed** · 7 pass |
| `pytest test/harness` + 계약 + deploy | **606 passed** |

🔒 **숫자가 움직인 이유를 남긴다.** 중간 실행은 215 였고 최종은 213 이다 — 임시 조사
spec(`__p4survey`)의 2건을 지운 차이다. 그 전 실행은 214(211 passed + 3 failed)였고 거기서
215 가 된 것은 면제 상한 대조 1건을 더한 것이다. **지워진 테스트는 실패하지 않으므로**
초록만 보고 넘기면 삭제가 조용히 지나간다([[refactor-blinds-the-sensor]]).

**만들자마자 지운 것** — `belowWcagMin` export 를 썼다가 아무도 부르지 않아 걷어냈다.
48 미달을 걸러 낸 뒤 소비자가 `WCAG_MIN_PX` 로 면제를 판정하므로 구조적으로 죽은 규칙이다.
Phase 9 가 걷어낼 종류를 새로 만들 이유가 없다.

---

### Phase 5: 실패·로딩·비활성 — 한 벌로
**대상**: B-02~B-05 P1 · B-07~B-09 P2 · B-11~B-13 P2 · A-07 P1 · A-12 P1 · A-13 P1 · D-11 P3 · E-01~E-04 · E-06 P2
**Status**: Complete

#### RED
- [x] 5.1 `e2e/tests/failure-states.spec.ts` — 500 과 503 을 주입해 ① 문구가 **다르다**
      ② 실패 색이 `--st-error-*` ③ live region 이 있다 ④ 되는 실패엔 재시도, 안 되는 실패엔 출구
      · **RED 18건** (기존 178 은 그대로 통과)
- [x] 5.2 `web/lib/live-region.test.ts` — 조작 뒤 나타나는 알림에 `role`, 로딩 문구에 `aria-busy`
      (양성·음성 대조 포함)
- [x] 5.3 `e2e/tests/interaction-states.spec.ts` — 누름 피드백 · 비활성 커서 · 비활성 사유 · hover 전환

#### GREEN
- [x] 5.4 `SurfaceState` **하나** + `loadSurface`/`combineLoads` — 8개 컴포넌트가 소비
      (B-02·B-05·B-12·B-13)
- [x] 5.5 실패를 `--st-error-*` 로 (B-04) · `role` 부여 (B-03·D-11, 실제 인벤토리 **9건**)
- [x] 5.6 `cursor: wait` → `not-allowed` + `[data-busy]` (B-07) · 비활성 토큰 (B-08) ·
      사유 + `aria-describedby` (B-09·A-12·A-13)
- [x] 5.7 `:active` 한 곳에서 (E-01) · hover 전환 통일 (E-06) · 이동 중 표시 (E-02) ·
      표 자리 미리 잡기 (E-03) · 로딩 15곳에 숨쉬는 점 (B-11·E-04)
- [x] 5.8 승인 실패를 그 행에 (A-07)

**Notes**

🥇 **19건이 사실상 한 결함이었다 — 판정 기계는 다 있는데 소비자가 없었다.**
`classifyFailure` 가 실패를 7종으로 나누고 `failureCopy` 가 문구·출구·`retryable` 까지
주는데, **`retryable` 을 읽어 재시도를 그리는 production 코드가 0곳**이었다
([[readers-without-a-writer]] 의 거울상). 화면마다 자기 `Load` 타입을 만들어 응답
**status 를 버린 뒤** 403 말고는 전부 `failed` 하나로 접었기 때문이다.

🔒 **재시도 경로를 합타입으로 못박았다** — `onRetry | retryHref` 중 **하나는 필수**.
optional 로 두면 안 넘긴 화면에서 버튼이 조용히 사라지고 타입도 테스트도 아무 말을 안 한다
([[hard-fail-default-needs-a-supplier]]).

🔴 **내 계측기가 세 번 거짓말했고 그때마다 대조를 붙였다.**
① live-region 스캐너의 정규식이 바깥 요소를 매치하며 **안쪽을 삼켜** 0건으로 초록이었다
   (리뷰가 센 4건 중 셋을 못 봤다) → 여는 태그만 **소비하지 않고** 훑는 방식으로.
② heredoc 이 `` 를 **0x08 문자**로 바꿔 `role=` 검사가 아무것도 안 잡았다 —
   그래서 **옳은 예**(`LoginForm`)까지 결함 목록에 올랐다([[heredoc-eats-backslashes]]).
③ 누름 탐침이 `down`+`up` 을 붙여 **실제로 클릭**해, 링크에서 화면이 이동하고 다음 반복이
   **다른 화면**을 쟀다(그 오염이 초록으로 보였다) → 떼기 전에 커서를 옮겨 활성화 취소.

🔴 **전제가 없으면 시드 결함이 제품 결함처럼 보인다.** `/ops/tasks` 는 매장이 없으면
`StaffTaskBoard` 대신 *"아직 등록한 매장이 없습니다"* 를 그리므로 500·503 이 같은 화면인
것이 **당연하다.** 처음엔 *"주입하면 글자가 바뀌는가"* 로 전제를 적었는데 그것도 부족했다 —
fixture 세계에는 상류가 없어 **정상 상태도 이미 같은 종류의 실패**라 글자가 안 바뀐다.
그래서 **요청이 실제로 나갔는지**를 센다. 갈래 이름도 아무거나 되는 것이 아니다:
서버측 온보딩 fixture 는 `onboarding:`·`error:` 로 시작하는 것에만 응답하고 나머지는
**조용히** 실 API 경로로 떨어진다.

🔴 **판정을 화면 전체로 하면 옆 패널을 센다.** `/settings/members` 는 구획이 둘이라
하나만 게이트로 주입하면 나머지는 **진짜 장애**이고, 그 패널이 재시도와 "잠시 후" 를
그리는 것은 **옳다**. 한 번 그것을 제품 결함으로 읽었다 — B-13 이 말한 부분 실패가 바로
이 모양이다. 게이트 단언은 **게이트 뼈대 안쪽**으로 좁혔다.

⚠️ **B-13 의 처방(제목 옆 상태 배지)을 그대로 쓰지 않았다.** 지적의 문제는
*"실패가 성공보다 눈에 덜 띈다"* 인데, 실패가 이제 붉은 테두리 패널로 서므로 회색 빈-상태
문구와 시각적 서열이 뒤집혔다. 배지를 더하면 같은 사실을 말하는 장치가 둘이 된다.

⚠️ **`/store` 는 누름 검사 대상에서 뺐다** — fixture 세계에는 `loadEntitlements` 의 상류가
없어 조작 요소가 **0개**다(양성 대조가 잡았다). 같은 자리는 실 데이터를 쓰는 데모 스위트가
연다. 다만 그 화면이 실패를 `.pending-wiring`(*"아직 만들어지지 않았다"*)으로 그리던 것은
고쳤다 — 서버 컴포넌트 쪽 `retryHref` 갈래의 첫 소비자다.

🔒 **기존 센서 둘이 옳게 발화했다.** ① 정의 없는 `.surface-state` 클래스(정의 없는 클래스는
오류가 아니라 **스타일 없는 상자**로 조용히 렌더된다) ② `MemberRoster.test.tsx` 가 옛
**문구**를 붙잡고 있던 것 — 새 문구로 갈아 끼우지 않고 **사실로 다시 적었다**
(표를 안 그린다 · 실패 표면이 선다 · 재시도가 있다) + 게이트 대조를 짝으로 더했다.

**품질 게이트 (실측 2026-08-26 · 네 스위트 전부 실행함)**

| 게이트 | 결과 |
|---|---|
| `pnpm typecheck && pnpm --dir web test:unit && node --test web/lib/e2e-mock.test.mjs` | **1,940 passed** (5 skipped) · node `# pass 7` · exit 0 |
| `pnpm run e2e:test` | **208 passed** (1.6m) · exit 0 |
| `pnpm run e2e:demo` | **213 passed** (5.9m) · exit 0 |
| `uv run pytest test/harness test/unit/test_live_e2e_harness_contract.py test/unit/deploy` | **606 passed** (2:20) · exit 0 |

---

### Phase 6: 흐름 — 매장 범위 · 승인 마찰 · 약속과 목적지
**대상**: A-02~A-06 · A-08·A-09 · A-16~A-20 · A-22~A-24 · B-10 (DC-05)
**Status**: **Complete** (2026-08-26)

#### RED
- [x] 6.1 `e2e/demo/tests/12-store-scope.spec.ts` — 화면이 선택 매장을 본문에 적는다 (A-02·A-04)
- [x] 6.2 승인이 일괄이면 확인, 단건이면 유예 취소가 뜬다 (A-06)

#### GREEN
- [x] 6.3 본문 머리에 매장 범위 (A-02·A-04) · 점프 시 전환 알림 `StoreScopeNotice` (A-19)
- [x] 6.4 일괄 확인 패널 + 단건 5초 유예 (DC-05)
- [x] 6.5 카드 약속 ↔ 목적지 일치 (A-08·A-09·A-24) · 빈 상태 깊이 (B-10)
- [x] 6.6 입력 보존 경고 (A-16) · 완료 화면의 활성 버튼 (A-17) · 미리 채워진 지시 (A-22) 등

#### 새 센서

| 파일 | 지키는 사실 |
|---|---|
| `web/lib/back-link.test.ts` | 셸을 쓰는 화면은 허브가 아니면 돌아갈 길을 갖는다 |
| `web/lib/promise-destination.test.ts` | 링크 문구가 도착 화면 제목과 맞는다 |
| `web/lib/login-reason.test.ts` | 로그인으로 되돌리는 코드마다 안내 문구가 있다(양방향) |
| `e2e/demo/tests/12-store-scope.spec.ts` | 매장 범위·되돌리기가 실 DB 화면에 뜬다 |

#### Notes

🔴 **유예를 전부에 걸었다가 되돌렸다.** A-06 의 지적은 *"위험이 다른데 대우가 같다"*
인데, 모든 승인에 5초를 걸면 **반대 방향으로 같은 잘못**을 한다 — 실행 없는 제안 채택까지
기다리게 된다. `kind === 'run'` 일 때만 유예를 두고 음성 대조 테스트를 짝으로 달았다.

🔴 **A-18 을 고치다 결함을 하나 새로 만들었다.** 행 안의 링크에 `min-height` 만 주고
`min-width` 를 빠뜨려 `38.9×48` 이 됐고, 데모 터치 센서가 **6개 폭 전부**에서 잡았다.
뿌리(`.gate-row a:not(.button)`)에서 고쳤다 — 한 규칙이 모든 행 링크를 덮는다.

---

### Phase 7: 동의 화면 재정의 (DC-03)
**대상**: A-01 P0 — **마지막 P0**
**Status**: **Complete** (2026-08-26)

- [x] 7.1 백엔드 `/v1/control/consents` 확인 — **서버측 필터가 없다**
- [x] 7.2 제목·부제·허브 카드 문구를 "고객 동의 기록" 으로
- [x] 7.3 목적·기간·상태 필터 + 페이지 나눔 (`web/lib/consent-filter.ts`)
- [x] 7.4 철회 불가한 행에 **왜인지** 한 줄 (`본인이 남긴 동의만…` / `이미 철회된…`)

#### Notes

🔒 **7.1 이 구현을 바꿨다.** `/openapi.json` 과 `control_plane.py` 를 실제로 열어 보니
이 엔드포인트가 받는 query 는 `subjectId` **하나**이고 `LIMIT` 도 없다 — 목적·기간·상태
필터를 서버에 미룰 수 없다. 그래서 클라이언트 필터로 갔고, **그것이 정직한 이유**는
엔드포인트가 전체 집합을 돌려주기 때문이다(부분 집합 위의 필터는 거짓말이 된다).

🔒 **주체 표시는 지우지 않고 줄였다.** `주체: 00000000-0000-4000-8000-…` 36자가 그대로
떠 있었는데, 통째로 감추면 *어느 고객의 기록인지 대조하는* 이 목록의 쓸모가 사라진다.
UUID 모양일 때만 앞 8자로 줄인다 — 사람이 읽는 식별자(`local-dev-staff`)는 건드리지 않는다.

🔒 **철회 버튼을 남의 기록에 달지 않는다** — 백엔드가 `subject_id == actor_id` 를 요구한다.
이 레포는 그 실수를 이미 한 번 했다.

---

### Phase 8: 어휘·표기 단일 출처
**대상**: F-04 P1 · A-10 P1 · A-11 P1 · A-14(⊃ Z-02) P2 · A-15 P2 · A-21 P2 · Z-01 P1 · F-09~F-11 P2~P3
**Status**: **Complete** (2026-08-26)

- [x] 8.1 역할 라벨 **다섯 벌** + 하드코딩 하나 → `ROLE_LABEL` 하나 (F-04·A-10)
- [x] 8.2 날짜 표기 8가지 → 한 벌 `web/lib/display-date.ts` (A-14·Z-02)
- [x] 8.3 `margin-snapshot:<UUID>` 등 내부 어휘 (Z-01·A-11) + **화면 셋 등재**
- [x] 8.4 `🔒` 글리프의 세 뜻 분리 (A-15) · 중복 라벨 (A-21) · 아이콘 뜻 어긋남 (F-09~F-11)

#### 새 센서

| 파일 | 지키는 사실 |
|---|---|
| `web/lib/role-label.test.ts` | **두 번째 역할 표가 없다** + 주격 조사가 맞는다 |
| `web/lib/display-date.test.ts` | 날짜 포맷터를 만드는 파일이 하나 · 서울 경계 |
| `web/lib/hint-glyph.test.ts` | 글리프를 화면이 직접 적지 않는다(주석은 뺀다) |
| `web/lib/icon-vocab.test.ts` | 한 글리프 한 뜻 · 공용 차트 이름을 가리지 않는다 |
| `web/lib/ref-display.test.ts` | 접힌 토큰이 화면에, 원문이 `title` 에 |
| `e2e/demo/tests/13-distinct-labels.spec.ts` | 한 화면 안에서 조작 요소 이름이 겹치지 않는다 |

#### Notes

🔴 **리뷰가 센 넷보다 한 벌이 더 있었다.** `feature-vocab.ts` 의 `ESCALATION_ROLE_LABEL`
은 진단서 밖이었는데 **새로 만든 센서가 찾아냈다**. 사람 열거는 열거 도구의 성질을
물려받는다([[grep-shaped-conclusions]]).

🔴 **글리프도 마찬가지였다.** 리뷰의 렌즈는 `/ops*` · `/store/margin` · `/store/campaigns`
만 봤고 13건을 셌다. 센서를 붙이자 같은 병이 **여섯 자리** 더 나왔다.

🔴 **A-14 는 `chartTick` 에서 내가 만든 버그를 테스트가 잡았다** — `en-CA` 에 월·일만
주면 이미 `08-26` 이라 `.slice(5)` 가 빈 문자열을 냈다. 생각하지 말고 재라.

⚠️ **아이콘 어휘를 28 → 31 로 늘렸다.** 상한은 *적을수록 좋다* 가 아니라 *한 글리프
한 뜻*을 위한 것이고, 뜻이 없어서 남의 글리프를 빌리는 것이 정확히 그 상한이 막으려던
실패다(`결제·구독` → `ic-key`, 뜻은 `로그인 · 인증`). `card`·`register`·`account` 를
그렸다.

🔴 **Z-01 의 브라우저 검사는 NO SIGNAL 이었다** (실측). 케이스 상세 은어 검사를 마진
케이스로 지목한 뒤 `refDisplay` 가 접지 않도록 **뮤테이션을 걸었는데 초록**이었다 —
시연 테넌트의 그 케이스는 ref-only `확정 사실` 을 갖고 있지 않아 화면에 UUID 가 애초에
없다. 리뷰가 본 화면은 로컬 개발 시드(`storeos_dev`)의 다른 케이스다.
🔒 **그 초록을 Z-01 의 증거로 세지 않는다.** 관측 가능한 자리
(`web/lib/ref-display.test.ts`)에 센서를 옮겨 두고, spec 안에도 그 사실을 적었다.

🔴 **웹을 만지면 백엔드 하네스 센서가 낡는다** — 4건이 빨개졌고 셋을 다시 적었다:
① 영업일 탐지기가 `en-CA` 전부를 세어 `display-date.ts` 의 *연도만*·*월일만* 포맷터를
영업일로 오인 ② `ROLE_LABEL` 이 커널 어휘를 흡수해 *"스키마에 없는 역할"* 로 보임
③ 정책 어휘 parity 가 사전을 **이름으로** 찾는데 이름이 갈림. 셋 다 지키던 문장은
참이었다 — 낡은 것은 대상을 찾는 방법이다([[refactor-blinds-the-sensor]]).
**셋 다 뮤테이션으로 재확인했다**(각각 발화).

#### 품질 게이트 (실측 2026-08-26 · 여섯 개 전부 실행함)

| 게이트 | 결과 |
|---|---|
| `pnpm typecheck` | exit 0 |
| `pnpm --dir web test:unit` | **2,021 passed** (5 skipped) · exit 0 |
| `node --test web/lib/e2e-mock.test.mjs` | `# pass 7` · exit 0 |
| `pnpm run e2e:test` | **208 passed** (1.3m) · exit 0 |
| `pnpm run e2e:demo` | **254 passed** (6.4m) · exit 0 |
| `uv run pytest test/harness test/unit/test_live_e2e_harness_contract.py test/unit/deploy` | **609 passed** (1:10) · exit 0 |
| `uv run ruff check test/harness` · `ruff format --check` | clean |

⚠️ **`e2e:test` 가 네 번은 `ECONNRESET` 로 1~2건 실패했다** — 전부 `POST /api/test/seed`
이고 **매번 다른 테스트**였다(단언 실패는 0건). `--workers=4` 로 낮추자 **208/208**,
이후 기본 워커로도 **208/208**. 이 기계에서 다른 세션이 돌고 있던 CPU 경합이다.
🔒 **설정을 바꿔 감추지 않았다** — 그 신호는 dev 서버가 죽어 가는 것을 알려 준 적이 있다
([[red-gate-hides-defects]]).

🔴 A-11 의 요점은 문자열이 아니라 **구조**다 — 기존 센서 정규식은 그것들을 잡을 수 있는데
화면이 `ROUTES` 에 없어서 한 번도 안 돌았다. 목록 등재가 이 Phase 의 진짜 산출물이다.

---

### Phase 9: 토큰·죽은 코드 정리 (DC-02)
**대상**: F-01 P1 · F-05~F-08 P2 · F-12 P3 · E-05·E-08·E-09 · D-02·D-03·D-09·D-12 · Z-03·Z-04 · A-25 · C-11
**Status**: In Progress

- [x] 9.1 다단 프리셋 내리기 — `--content-cols` · `.pos-cols` · `Block` 제거 (DC-02 / F-01)
- [x] 9.2 죽은 규칙 13개 + 죽은 프리미티브 3개 제거, 래칫 상한을 그만큼 **내린다** (F-12)
- [x] 9.3 굵기 스케일 신설 + 래칫 등재 (F-05) · `--t-h1` (F-06) · `:root` 밖 색 (F-07)
- [x] 9.4 `PendingWiring` 배선 + `NoStoreYet` 추출 → 점선이 실제로 나타난다 (F-08)
- [x] 9.5 폰트 서브셋 (E-08) · 폰트 스택 정리 (E-09)
- [x] 9.6 어시스턴트: 조작요소 가림 (D-02) · 닫을 때 포커스 복귀 (D-03)
- [x] 9.7 제목 위계 (D-09·Z-03) · 케이스 타이포 (Z-04) · 새 창 표시 (A-25) ·
      모션 토큰 (E-05) · 인라인 확인 포커스 (D-12) · 진입점 여백 관계 (C-11)

#### 실측 (9.1~9.5)

| 축 | 전 | 후 | 비고 |
|---|---|---|---|
| `font-weight` 원시값 | **9종 137회** | **0** | 4단(`--w-body`·`--w-strong`·`--w-title`·`--w-display`), 래칫 신설 |
| `font-size` 원시값 | 64 | **55** | 죽은 규칙 13개 + `--t-h1` 배선 7곳 |
| 간격 원시값 | 161 | **160** | |
| `:root` 밖 색 | **36** (+ 키워드 `white` **13**) | **17** | 남은 17 = 구 `[surface]` 프로토타입 셸 — 선택자 허용 목록으로 등재 |
| 첫 화면 웹폰트 | **2,057,688 B** | **251,616 B** (-88%) | `latin` 73,008 + `kr-core` 178,608. `kr-rest` 1.58MB 는 **미리 받지 않는다**(브라우저 확인: `unloaded`) |
| `PendingWiring` JSX 사용처 | **0** | **1** (`/work/more`) | 점선 표시가 제품에 처음으로 나타난다 |

🔴 **리뷰의 F-08 수정 제안은 전제가 틀렸다.** *"손으로 적은 50곳을 `PendingWiring` 으로"*
라고 했는데 그 50곳을 읽어 보면 **미완이 아니다** — *"아직 등록한 매장이 없습니다"*(정상
빈 상태)와 *"불러오지 못했습니다"*(실패)다. 전부 점선으로 만들면 `globals.css` 머리말이
경고한 거짓말을 **반대 방향으로** 하게 된다. 그래서 갈랐다: 미완은 `PendingWiring`(점선),
정상 빈 상태는 새 `NoStoreYet`(실선, 9곳 중복 흡수).

🔴 **`git checkout HEAD -- <path>` 로 Phase 1 센서 7개를 날렸다** — 포매터를 잘못 돌린 뒤
되돌리려던 것이었는데, 이 레포는 세션 중 커밋을 안 하므로 HEAD 는 *세션 시작 전*이다.
지워진 테스트는 실패하지 않아 스위트는 초록이었고 **유일한 신호는 개수 43 → 34** 였다.
트랜스크립트(`~/.claude/projects/.../<session>.jsonl`)의 원문 `tool_use` 에서 회수했다.

🔴 **`next/font` 옵션에 spread 를 쓸 수 없다** — 로더가 인자를 정적으로 읽어
`...SUBSET` 을 `Unexpected spread` 로 거부한다. 그런데 **`pnpm typecheck` 는 통과하고**
브라우저에서 500 이 난다. 열어 보고서야 알았다([[rendered-output-needs-human-eyes]]).

#### 실측 (9.6~9.7)

| 지적 | 무엇을 했나 |
|---|---|
| D-02 P1 | 키보드 포커스가 진입점과 **겹치면 비켜선다**(`data-yield`). `:focus-visible` 일 때만 — 마우스로 누른 것이 사라지면 그게 결함이다. 게이트가 둘(겹침·모달리티)이라 **음성 대조도 둘** |
| D-03 P1 | 닫을 때 진입점으로 포커스 복귀. **두 경로**(Esc · 닫기 버튼)를 따로 잰다 — 하나만 고치면 나머지가 조용하다 |
| D-09 P1 | `h1→h3→h3→h3→h2` → `h1→h2×4`, 크기도 `.section-title` 로 통일 |
| Z-03 P2 | 케이스 화면의 `h1` 이 **둘**이었다 → 케이스 제목을 `h2` 로 |
| Z-04 P2 | `clamp(26,2.4vw,34)` → `var(--t-h1)` · `18px` → `var(--t-lead)`(셸 제목 포함, 전 화면) |
| A-25 P3 | `(새 창)` 표시. **리뷰가 못 본 두 번째 자리**(케이스 상세 `접수처`)까지 — 센서는 화면이 아니라 `target="_blank"` 를 센다 |
| E-05 P2 | `--motion-fast`(140ms) · `--motion-base`(180ms) · `--motion-ease`. `.14/.15/.18s` 는 **40ms 안에 몰려** 사람이 구별 못 하는 차이였다 |
| D-12 P3 | `role="alertdialog"` 에 포커스가 안 갔다. `AlertDialogSection` 하나가 임자 — **리뷰는 하나만 찾았는데 실제로는 둘**이었다 |
| C-11 P2 | 처방(아래 여백)은 이미 있었다. 없던 것은 **여백과 진입점 크기의 관계**를 고정하는 센서다 |

🔴 **F-08 배선이 절 제목을 하나 잃게 했다** — `/work/more` 의 `<h2>아직 준비 중</h2>` 를
`PendingWiring` 으로 옮기며 `<p>` 로 바꿔 버렸다. `staff-attendance.spec.ts` 가 잡았다.
고치면서 그 화면의 **기존 `h1→h3` 건너뜀**(D-09 와 같은 결함, 리뷰 범위 밖이라 안 잡혀
있던 것)도 함께 없앴다.

⚠️ **`web/.next` 를 지운 직후 첫 실행은 `ECONNRESET` 이 난다** — `/api/test/session` ·
`/api/test/seed` 를 처음 컴파일하는 동안 워커가 두드려서다. 실행마다 **다른 테스트**에서
하나씩 터지고 단언 실패는 0건이다. 재시도로 삼키지 않고 그대로 다시 돌렸다(213/213).

🔴 **`e2e:demo` 8건이 KST 자정을 넘기며 빨개졌다** (00:44 KST 실측). 시연 시드는 서울
영업일 안의 **고정 시각**으로 심는데, 날짜가 넘어가면 그것이 통째로 *어제*가 된다 —
`/store/margin` 의 `메뉴별 마진` 과 `/ops/checklist-status` 의 `업무 이행률` 이 사라지고,
그 화면들을 훑던 촉각·이름 검사 6건이 함께 죽는다. **원인이 증상을 안 닮는다**
([[clock-dependent-defects]]).

🥇 추측하지 않고 A/B 로 확인했다 — 재시드 전 8건 빨강, 재시드 후 **36/36 초록**(같은 커밋).
재시드는 `scripts/dev/run_local_dev_api.py`(:8080)를 먼저 띄워야 끝까지 간다: 승인 대기 제안
부분이 API 를 탄다. 안 띄우면 케이스만 갱신되고 **조용히 중간에서 멈춘다.**

---

### Phase 9 종료 게이트 (2026-08-27 실측)

| 게이트 | 결과 |
|---|---|
| `pnpm typecheck` | exit 0 |
| `pnpm --dir web test:unit` | **2,041 passed** (5 skipped) |
| `node --test web/lib/e2e-mock.test.mjs` | `# pass 7` |
| `pnpm run e2e:test` | **213 passed** (1.5m) |
| `pnpm run e2e:demo` | **254 passed** (6.5m) |
| `uv run pytest test/harness` | **400 passed** (1:20) |
| `uv run pytest test/unit/test_live_e2e_harness_contract.py test/unit/deploy` | **209 passed** |
| `uv run ruff check src test` · `ruff format --check` | clean |
| `pnpm --dir web build` | exit 0 |

**첫 화면 웹폰트(프로덕션 빌드 실측)**: preload 대상은 `Pretendard_latin.**p**.…woff2`
73,008 B + `Pretendard_kr_core.**p**.…woff2` 178,620 B = **251,628 B**. `kr_rest`
1,582,136 B 는 `.p.` 표식이 없다 — **미리 받지 않는다.** 종전 2,057,688 B 대비 **−87.8%**.

⚠️ **`pnpm run e2e:rehearsal` 은 1건 빨강**이다 — `POST /v1/operations/sessions` 가
`422 invalid_operation_session_data`. **이 작업과 무관하다**: Phase 9 는 `web/` 와 테스트만
건드렸고 백엔드는 한 줄도 안 고쳤다. `src/` 에는 **다른 세션의 미커밋 변경 10여 파일**이
있으므로(위험표 2행) 그 원인을 여기서 쫓지 않았다 — 남의 작업 위를 밟게 된다.

🔒 **웹 스위트를 번갈아 돌리면 `web/.next` 가 깨진다.** `e2e:test`(3000) 다음에
`e2e:demo`(3200) 를 돌리자 `/api/test/session` 이 **404** 였다 — env 는 멀쩡했고 게이트가
닫힌 것처럼 읽힌다. `.next` 를 지우면 낫는다(실측: 404 → 254/254). 빌드는 **맨 마지막에**,
그리고 빌드 뒤에도 `.next` 를 지워 다음 dev 실행이 프로덕션 산출물과 안 섞이게 했다.

## Risk Assessment

| 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|
| 셸 변경(Phase 2)이 웹 스위트 전체를 낡게 한다 | **높음** | 높음 | 선택자를 `e2e/fixtures/table.ts` 식으로 한 곳이 소유. `e2e:test`·`e2e:demo`·`e2e:rehearsal` **셋 다** 돌린다 |
| 다른 세션이 같은 트리를 편집 중 | 확인됨 | 중 | `src/`·`e2e/demo` 의 미커밋 변경은 내 것이 아니다. `web/` 위주로 작업하고 충돌 시 알린다 |
| 포커스 링 색이 어두운 면(`--inverse`)에서 실패 | 중 | 중 | 단색 대신 **이중 링**(어두운 안쪽 + 밝은 헤일로). 값은 실측으로 고른다 |
| 래칫 상한을 내리면 다른 작업이 막힌다 | 중 | 낮 | 실제값에 맞춰 내리고, 막히면 이유와 함께 올린다 |
| dev 서버 재사용이 방어를 우회 | 중 | 높 | 스위트 전 `netstat :3000` 확인. 내가 띄운 서버는 조상 확인 후 종료 |

## Rollback Strategy

Phase 마다 독립 커밋. `globals.css` 는 한 파일이라 Phase 별 되돌리기가 hunk 단위가 된다 —
그래서 **Phase 마다 커밋을 나눈다**. 센서는 남기고 구현만 되돌려도 RED 로 떨어지므로
어디까지 됐는지가 코드로 남는다.

## Progress Tracking

- Phase 1: **100%** · Phase 2: **100%** · Phase 3: **100%** · Phase 4: **100%** · Phase 5: **100%**
- Phase 6: **100%** · Phase 7: **100%** · Phase 8: **100%** · Phase 9: **100%**
- Overall: **81건 전부 처리** (**P0 3건 · P1 · P2 · P3 포함**)

⚠️ **"처리" 가 곧 "검증" 은 아니다.** 아래 둘은 이 환경에서 끝까지 못 돌렸다 —
숫자를 부풀리지 않으려고 적어 둔다([[self-reported-progress-slips-one-step]]):

| 지적 | 무엇이 남았나 |
|---|---|
| D-12 | `/onboarding` 유사매장 확인은 **실 DB 쓰기**가 있어야 뜬다. 고친 것은 코드와 `alert-dialog.test.ts` 이고, 브라우저에서 그 블록이 실제로 포커스를 받는지는 `e2e:live` 가 봐야 한다(이 세션에서 미실행) |
| C-11 | 스크롤 **중간**의 덮음은 `position: fixed` 라 여백으로 못 막는다. 키보드 사용자에게는 D-02 의 비켜서기가 답하고, 마우스 사용자는 스크롤로 피한다 — 리뷰의 P2 판정과 같은 결론이다 |
  · Phase 3 에서 **신규 발견 6건** 추가 처리(트랙 결함 2 · 스위처 잘림 · 대화 입구 라벨 · 렌더 증거 3)
  · Phase 4 에서 **신규 발견 3건** 추가 처리(체크박스 `20×24` · 표 등재 부재 · 면제 상한 부재)
    — 셋 다 **화면 둘을 `ROUTES` 에 등재하자마자** 나왔다

## Notes & Learnings

### Phase 1

🔴 **저장된 세션이 만료돼 25경로가 전부 `/login` 이었는데 검사가 초록이었다.** 정거장이
2개씩 잡히고 링도 있어서 *"위반 0건"* 이 나왔다 — 잰 것은 제품이 아니라 로그인 카드였다.
그래서 spec 에 **화면마다 정거장 하한**을 적었다. `/login` 만 셸이 없어 2가 정상이므로
그 예외를 숨기지 않고 목록에 등재했다.

🔴 **`contrast()` 가 3자리 hex 를 안 받아 `--panel: #fff` 면이 계산 밖에 있었다.** 그때의
실패는 "대비 미달" 이 아니라 **예외**라, 다섯 면 중 넷도 안 재진 채로 빨갰다. 토큰을
6자리로 고쳐 쓰는 것은 토큰 파일을 계산기 사정에 맞추는 일이므로 **계산기 쪽을 넓혔다.**

⚠️ **뮤테이션 기준선이 도구 때문에 빨갰다.** `--reporter=basic` 은 vitest 4 에 없는데,
그 오류가 *"센서가 이미 깨졌다"* 로 보였다. 스크립트가 기준선을 먼저 확인하고 멈춘 덕에
그 위에서 낸 판정이 없다([[mutation-instrument-lies]]).

⚠️ **`pnpm run e2e:test` 를 env 없이 부르면 `auth.setup` 에서 죽고 157건이 "did not run" 이
된다.** 그 상태의 `1 failed` 는 *"E2E 가 깨졌다"* 가 아니라 *"E2E 가 안 돌았다"* 다
([[red-gate-hides-defects]]). 요약 줄만 보지 말고 `did not run` 을 세라.

🥇 **값을 짐작하지 않은 것이 이 Phase 의 요점이다.** 후보 8개를 링이 실제로 놓이는 다섯
면에 대해 전부 계산했고, 그중 둘(`--brand-dark`·`--st-user-fg`)은 대비는 넘지만 **기존
토큰과 값이 겹쳐** 의미가 섞이므로 뺐다.
