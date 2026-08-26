# D — 접근성 (a11y)

**기준선**: WCAG 2.2 AA · **커밋**: `ace30bc` + 작업트리 미커밋 · **대상**: `http://localhost:3200` (실 Postgres `storeos_dev`)

---

## 확인한 것

**브라우저 / 뷰포트**: Chromium (Playwright) · **1440×900** (전 화면) · **375×812** (8화면)

**연 화면 (26)** — BRIEF §3 전체
`/login` `/today` `/notifications` `/notifications/approvals` `/ops` `/ops/checklist-status`
`/ops/schedule` `/ops/tasks` `/ops/attendance` `/store` `/store/margin` `/store/inventory`
`/store/grants` `/store/inquiries` `/store/incidents` `/store/campaigns` `/onboarding`
`/settings` `/settings/policy` `/settings/stores` `/settings/billing` `/settings/members`
`/settings/consents` `/settings/notifications` `/settings/account` `/support`

**잰 것**
| 항목 | 범위 | 수치 |
|---|---|---|
| 명도 대비 (1.4.3) | 26화면 + 375px 8화면 (파일 34개) | 글자 **2,542건** 실측 |
| 포커스 링 대비 (1.4.11) | Tab 순회 11화면 (1440px 10 + 375px 1) | 포커스 정지 **189회** 실측 |
| 타깃 크기 (2.5.8 / `--touch-min`) | 1440px 26화면 · 375px 8화면 | 예외(Spacing·Inline) 판정 포함 |
| 이름·라벨 (4.1.2 / 3.3.2) | 26화면 | 이름 없는 컨트롤 **0건** |
| 문서 구조 (1.3.1 / 2.4.1) | 26화면 | heading·랜드마크·skip link |
| 포커스 순서 (2.4.3) | 11화면 | 절대좌표 대조 |
| 패널 키보드 계약 | 2종 (어시스턴트·매장 스위처) | 열기·Esc·포커스 복귀 |

**만든 산출물** — `test-results-designreview/out/` 아래 **JSON 144개 · 스크린샷 12장**
`D-contrast-<화면>[-375].json` · `D-targets-<화면>.json` · `D-target258-<화면>-<폭>.json`
`D-labels-<화면>.json` · `D-tab-<화면>.json` · `D-tab-summary-1440.json` · `D-scan-summary-1440.json`
`D-tokens.json` · `D-probe.json` · `D-modal.json` · `D-modal2.json` · `D-order.json` · `D-live.json`
`D-ringcheck.json` · `D-selftest-targets.json` · `D-hub375.json` · `D-final.json` · `D-shots.json`
스크린샷: `out/shots/D-*.png` 12장 (포커스 링 3 · 가림 2 · 화면 7)
스크립트: `test-results-designreview/lib/D-*.mjs` 14개
🔒 내가 **쓴** 파일은 전부 `test-results-designreview/` 안이다. `web/`·`src/`·`e2e/` 는 읽기만 했고
브라우저 DOM 주입(양성 대조)은 세션 안에서만 살았다 — dev 서버도 새로 띄우지 않았고 `pytest` 도 돌리지 않았다.

**양성 대조 (0건이 나온 검사는 전부 대조했다)**
| 검사 | 대조 방법 | 결과 |
|---|---|---|
| WCAG 2.5.8 (위반 0건) | 붙어 있는 16px 버튼 2개 · 혼자 있는 16px · 문장 안 링크를 DOM 에 주입 | **잡았다** — 붙은 쌍만 위반, 나머지 둘은 예외 판정 (`D-selftest-targets.json`) |
| 포커스 링 미표시 (0건) | `:focus{outline:none}` 주입 | **잡았다** — `hasOutline: true → false` (`D-ringcheck.json → controlVerdict`) |
| heading 위계 (건너뜀 0건인 화면) | `h1` 뒤에 `h5` 주입 | **잡았다** — `[] → [[1,5]]`, 제거 후 복원 (`D-tokens.json → headingPositiveControl`) |
| 포커스 순서 역행 (0건) | 마지막 링크를 DOM 맨 앞으로 옮기고 시각 위치는 유지 | **잡았다** — `0 → 1` (`D-order.json → __positiveControl`) |
| `<main>` 랜드마크 0개 | 같은 선택자가 `/login` 에서는 **1** 을 돌려준다 | 선택자는 산다 (`D-labels-login.json → landmarks.main = 1`) |

🔴 **계측 도중 내 판정을 두 번 스스로 뒤집었다.**

**(1) 포커스 순서 "역행 5건" → 0건.** 처음에는 Tab 순회의 `getBoundingClientRect().y`
로 포커스 순서를 판정해 `/store/margin` 에 역행 **5건**이 있다고 봤다. 그런데 `.pos-content` 는
스크롤 컨테이너라 **Tab 이 요소를 화면 안으로 끌어올린다** — 같은 요소가 스텝마다 다른 `y` 를
보고한다. 문서 절대 좌표(컨테이너 `scrollTop` 합산)로 다시 재니 11화면 전부 **0건**이었고,
양성 대조는 통과했다. 그 5건은 **결함이 아니라 내 계측의 산물**이었다 — 지적으로 내지 않는다.

**(2) 375px 허브 카드 "타깃 18px" → 정상.** `elementFromPoint` 는 **뷰포트 밖 좌표에 `null`** 을
돌려준다. 375px 에서 허브 카드 중앙이 접힌 화면 아래에 있으면 되읽기가 실패하고, 그것을
"히트 영역이 안 넓어졌다" 로 읽으면 없는 결함이 생긴다. 카드를 화면 안으로 스크롤해 다시 재니
전부 263×94.6 이었고, 카드 빈 구석을 찔러도 링크로 해소된다. 전 산출물을 훑어 같은 오염 **8행**
(375px `/store` 5 · `/settings` 3)을 찾아 전부 제외했다 (`out/D-hub375.json`).

---

## 이 항목들을 지금 잡는 센서가 없다

BRIEF 가 `readable-surfaces.spec.ts` 목록 밖을 표시하라고 했는데, **a11y 쪽은 목록 문제가 아니라
검사 자체가 없는 쪽이 크다.** `e2e/tests/` 18개 spec 과 `web/lib/*.test.ts` 를 훑은 결과:

| 지적 | 지금 이걸 재는 센서 | 상태 |
|---|---|---|
| D-01 포커스 링 대비 | **없음** — `outline`·`focus` 를 재는 테스트가 0건 | 센서 밖 |
| D-02 포커스 가림 (2.4.11) | **없음** | 센서 밖 |
| D-03 포커스 복귀 | `assistant-panel.spec.ts` 는 **소속·좌표**를 보고 포커스는 안 본다 | 센서 밖 |
| D-04 `<main>` · skip link | **없음** | 센서 밖 |
| D-05 스위처 키보드 계약 | `owner-store-switcher.spec.ts` 는 **전환 결과**를 본다 | 센서 밖 |
| D-06·D-07 터치 크기 | `web/lib/pos-layout.test.ts:76` 이 있으나 `tokenValue('--touch-min') === '48px'` 즉 **CSS 에 그 줄이 있는지**만 본다. 렌더된 요소가 그 값을 지키는지는 재지 않는다 | 선언만 검사 |
| D-08 틴트 위 대비 | `readable-surfaces.spec.ts` 에 `/today`·`/notifications`·`/ops` 가 **있고 임계값도 같다**(`e2e/fixtures/readable.ts:28` `AA_NORMAL = 4.5`) | **판단 보류** — 아래 ⚠️ |
| D-09 heading 위계 | **없음** | 센서 밖 |

⚠️ **D-08 이 그 스위트에서 왜 조용한지는 내가 확정하지 못했다.** 임계값(4.5)이 같으니 4.49 는
잡혀야 한다. 그 스위트는 시드 없이 `page.goto(surface)` 만 하는데, `briefing:urgent` fixture 갈래는
실재하므로 **기본 fixture 에서 긴급 카드가 뜨는지 안 뜨는지**가 갈림길이다. 확인하려면
`pnpm run e2e:test` 를 돌려야 하고 그건 dev 서버를 새로 띄우므로 BRIEF §1.1 이 금지한다.
**추측으로 적지 않는다** — 검토자가 그 스위트를 한 번 돌려 보면 바로 갈린다.

⚠️ D-06 이 걸린 화면 중 `/onboarding` · `/settings/notifications` · `/store/inquiries` ·
`/store/incidents` · `/store/campaigns` · `/settings/billing` · `/settings/consents` ·
`/settings/account` · `/support` 는 `readable-surfaces.spec.ts` 목록에도 없다.

---

## 지적

### D-01
- 심각도: **P0**
- 영역: a11y
- 위치: 전 화면 좌측 레일 (예: `http://localhost:3200/today`) · 뷰포트 1440px · Chromium · `web/app/globals.css:189`
- 현상: 전역 포커스 링 색이 `#4e8af7` 로 하드코딩돼 있는데, 이 색이 **레일 면 위에서 2.72:1** 이다. 링이 놓이는 면은 `outline-offset: 3px` 때문에 요소가 아니라 **조상의 칠해진 면**이고, 레일은 `--rail-bg: #efe7db` 다. 화면마다 **레일 항목 8개 전부**가 이 값이다(브랜드·매장 스위처·주요 메뉴 6). 틴트 면 위에서도 같은 문제가 반복된다:

  | 링이 놓이는 면 | 실측 | 판정 | 실제로 걸린 자리 |
  |---|---|---|---|
  | `--rail-bg` `#efe7db` | **2.72:1** | FAIL | 전 화면 레일 8항목 |
  | `--st-error-bg` `#fee2e2` | **2.73:1** | FAIL | `/today` 긴급 카드 링크 |
  | `--st-user-bg` `#dbeafe` | **2.73:1** | FAIL | 사용자행동 틴트 |
  | `--st-policy-bg` `#ede9fe` | **2.81:1** | FAIL | 정책 미결 틴트 |
  | `--brand-bg` `#fdf0e9` | **2.99:1** | FAIL | `/settings/policy` `자세히` 버튼 |
  | `--st-wait-bg` `#fef3c7` | **2.99:1** | FAIL | 대기 틴트 |
  | `--paper` `#faf7f3` | 3.12:1 | PASS | 본문 기본면 |
  | `--panel` `#fff` | 3.33:1 | PASS | 패널 |

  🔒 **통과하는 두 면만 보면 안전해 보인다.** 이 색이 3:1 을 넘는 면은 본문 기본면(`--paper`, 여유 **0.12**)과 흰 패널뿐이다. 그런데 사용자가 Tab 을 누르면 **가장 먼저 8번 연속으로 밟는 곳이 레일**이고, 거기서는 미달이다. 또 `#4e8af7` 은 `:root` 토큰이 아니라 규칙 안의 **날 hex 리터럴**이라, 면이 늘어도 같이 재지지 않는다.

  ⚠️ **레포는 이미 같은 계산을 레일에서 한 번 했다 — 다만 *활성* 상태에 대해서만 했다.** `globals.css:84-87` 이 *"`--brand-bg`(#fdf0e9)와 레일은 **1.03:1** 로 사실상 같은 색이다 — 틴트로 활성을 표시하면 렌더는 성공하고 센서도 통과하는데 **활성이 안 보인다**"* 라고 적고 `--brand`(4.01:1)를 그 자리에서 배제했다. **포커스 상태는 그 검토에 들어가지 않았다.**
- 기준: WCAG 2.2 AA **1.4.11 Non-text Contrast** — 포커스 표시(상태를 식별하는 비텍스트 시각 정보)는 인접 색과 3:1 이상. `globals.css:189` `:focus-visible { outline: 2px solid #4e8af7 }`
- 증거: `out/D-tokens.json` → `focusRing` (11개 면 전량 실측표) · `out/D-tab-today.json` → `seq[4]` `{step:5, text:"운영", outlineColor:"rgb(78, 138, 247)", ringBg:"rgb(239, 231, 219)", ringRatio:2.72, ringPasses:false}` 와 `seq[8]` `{step:9, text:"직접원가 기준 적자 메뉴 확인 필요", ringBg:"rgb(254, 226, 226)", ringRatio:2.73}` · `out/D-tab-settings-policy.json` → `seq[8]` `{step:9, text:"자세히", ringBg:"rgb(253, 240, 233)", ringRatio:2.99}` · `out/D-tab-summary-1440.json` → `summary[*].lowRing` (10화면 전부 8~9건) · `out/D-tab-today-375.json` → `seq[*].ringRatio` (375px 도 동일, lowRing 9) · `out/shots/D-focus-rail-inactive-1440.png` (비활성 항목 `운영` 에 포커스한 화면)
- 수정 제안: 링 색을 면에 따라 갈리지 않는 값으로 바꾼다 — `--ink` `#1c1815` 로 두면 위 8개 면의 **실측 색값**(`D-tokens.json → values`)으로 계산할 때 **14.4~17.6:1** 이 된다(`--rail-bg` 14.38 은 `globals.css:89` 가 `--rail-fg-strong` 값으로 이미 적어 둔 수치와 같다). 지금 색을 유지하고 싶으면 **흰 바깥선 1px + 진한 안선 2px** 이중 링으로 어느 면에서도 3:1 이 서게 한다. 어느 쪽이든 값을 `:root` 토큰으로 올려 다음에 면이 늘 때 같이 재지게 한다.
- 재현 절차:
  1. `http://localhost:3200/today` 를 1440px 로 연다.
  2. 주소창에서 `Tab` 을 5번 눌러 레일의 `운영` 에 포커스를 준다.
  3. 링 색(`#4e8af7`)과 그 바깥 면(`#efe7db`)의 대비를 잰다 → **2.72:1**.

---

### D-02
- 심각도: **P1**
- 영역: a11y
- 위치: `http://localhost:3200/settings/policy` · 뷰포트 1440px · Chromium (`/today` · `/store/margin` 에서도 재현)
- 현상: 우하단에 떠 있는 **"무엇이든 물어보기"** 버튼(`.asst-entry`)이, 키보드로 포커스한 버튼을 **완전히 덮는다**. 포커스된 요소의 상자에 5×5 격자를 놓고 `elementFromPoint` 로 되읽으면 `/settings/policy` 의 `자세히` 버튼은 **25/25 지점 전부**가 `.asst-entry` 로 돌아온다. 사용자에게 남는 단서는 요소 밖으로 삐져나온 링 조각뿐이다.

  | 화면 | 포커스된 것 | 좌표 | 덮인 격자점 | 덮은 것 |
  |---|---|---|---|---|
  | `/settings/policy` | `자세히` | (1351, 826) 57×48 | **25/25 (전부)** | `button.asst-entry` 17 · `span.asst-entry-label` 8 |
  | `/store/margin` | `펼치기` | (1351, 823) 57×48 | 24/25 | 동일 |
  | `/today` | `자세히 보기` | (1298, 848) 81×48 | 15/25 | 동일 |

  ⚠️ **375px 에서는 0건**이다 — 라벨이 접혀 버튼 폭이 줄기 때문. 데스크톱 PoS 전용 결함이다.
- 기준: WCAG 2.2 AA **2.4.11 Focus Not Obscured (Minimum)** — 포커스를 받은 컴포넌트가 저작자 콘텐츠에 **완전히 가려지면 안 된다**. (`/store/margin`·`/today` 의 부분 가림은 AA 가 아니라 2.4.12 AAA 범위이므로 참고로만 적었다.)
- 증거: `out/D-probe.json → obscured[3]` `{route:"/settings/policy", step:18, text:"자세히", total:25, covered:25, fullyCovered:true, coverers:{"button.asst-entry":17,"span.asst-entry-label":8}}` · 같은 배열 `[1]`·`[0]` 이 나머지 둘 · 스크린샷 `out/shots/D-obscured-policy-1440.png` · `out/shots/D-obscured-today-1440.png`
- 수정 제안: 본문 컬럼(`.pos-content`)의 아래 여백을 떠 있는 버튼 높이 + 8px 만큼 확보하거나, 포커스가 그 아래 영역에 들어오면 버튼을 임시로 비켜 세운다.
- 재현 절차:
  1. `http://localhost:3200/settings/policy` 를 1440px 로 연다.
  2. `Tab` 을 18번 눌러 정책 카드 맨 아래 `자세히` 버튼에 포커스를 준다.
  3. 그 버튼의 상자 중앙에서 `document.elementFromPoint` 를 부르면 `button.asst-entry` 가 돌아온다.

---

### D-03
- 심각도: **P1**
- 영역: a11y
- 위치: 전 화면 (예: `http://localhost:3200/today`) · 뷰포트 1440px · `web/components/assistant/AssistantPanel.tsx:167-177`
- 현상: "무엇이든 물어보기" 패널을 닫으면 포커스가 **`<body>` 로 사라진다.** 열 때는 입력칸으로 잘 들어간다(`asst-input`). 그런데 `Esc` 로 닫아도, 패널 안 `닫기` 버튼으로 닫아도 포커스가 진입 버튼으로 **돌아오지 않는다** — 두 경로 모두 `document.activeElement === document.body`. 다음 `Tab` 은 문서 맨 앞에서 다시 시작한다.

  이 화면에서 진입 버튼은 **19번째 Tab 정지**(= 마지막)다. 패널을 한 번 여닫으면 사용자는 방금 지나온 18개를 다시 밟아야 그 자리로 돌아온다.
- 기준: WCAG 2.2 A **2.4.3 Focus Order** — 포커스 순서가 의미와 조작 가능성을 보존해야 한다. (닫힘 시 트리거로 포커스를 되돌리는 것이 표준 처리다.)
- 증거: `out/D-modal2.json` → `escFromInput` `{tabsToEntry:19, focusOnOpen:{cls:"asst-input", inAsst:true}, closed:true, focusAfterClose:{body:true, tag:"body"}, returnedToTrigger:false}` · 같은 파일 `closeButton` `{focusedControl:{cls:"asst-close"}, closed:true, focusAfterClose:{body:true}, returnedToTrigger:false}` · 교란됐던 첫 측정은 `out/D-modal.json` → `assistantPanel` 에 그대로 남겨 뒀다(패널 안에서 Tab 을 14번 눌러 이미 밖으로 나간 뒤 Esc 를 눌렀다 — 열자마자 닫는 것으로 다시 쟀고 그 값이 `D-modal2.json` 의 위 둘이다)
- 수정 제안: 닫을 때 포커스를 진입 버튼으로 되돌린다. 그러면 사용자가 있던 자리를 잃지 않는다.
- 재현 절차:
  1. `/today` 를 1440px 로 열고 `Tab` 19번으로 우하단 진입 버튼에 간다.
  2. `Enter` → 패널이 열리고 입력칸에 포커스가 간다.
  3. `Esc` → 패널이 닫힌다. `document.activeElement` 가 `<body>` 다.

---

### D-04
- 심각도: **P1**
- 영역: a11y
- 위치: 로그인 후 전 화면 (25개) · 뷰포트 1440px · `web/components/AppShell.tsx:109` (본문이 `<div className="pos-content">` 다)
- 현상: **건너뛰기 링크도 `<main>` 랜드마크도 없다.** 셸이 매 화면에 같은 레일(브랜드 + 매장 스위처 + 메뉴 6)을 반복하므로, 키보드 사용자는 화면을 열 때마다 **본문에 닿기까지 Tab 을 9~11번** 눌러야 한다. 문서의 첫 포커스 가능 요소는 건너뛰기 링크가 아니라 브랜드 로고 링크다.

  | 화면 | 본문 첫 항목까지 Tab | `<main>` | `<nav>` | skip link |
  |---|---|---|---|---|
  | `/today` | 11 | 0 | 1 | 없음 |
  | `/notifications/approvals` | 11 | 0 | 1 | 없음 |
  | `/store/margin` · `/onboarding` · `/settings/stores` | 10 | 0 | 1 | 없음 |
  | `/ops/checklist-status` · `/store` · `/settings` · `/settings/policy` | 9 | 0 | 1 | 없음 |

  🔒 **선택자가 죽은 것이 아니다** — 같은 검사가 `/login` 에서는 `main: 1` 을 돌려준다. 즉 로그인 화면에만 `<main>` 이 있고 제품 셸에는 없다.
- 기준: WCAG 2.2 A **2.4.1 Bypass Blocks**. 충분 기법 중 G1(건너뛰기 링크)·ARIA11(랜드마크)이 **둘 다 없다.** (`<h1>` 이 있어 H69 기법으로 스크린리더는 우회할 수 있지만, **눈이 보이는 키보드 전용 사용자에게는 우회 수단이 하나도 없다.**)
- 증거: `out/D-scan-summary-1440.json → summary[*].main / .skipLink` (25행 전부 `main:0`, `skipLink:false`) · `out/D-labels-login.json → landmarks.main = 1` (양성 대조) · `out/D-tab-summary-1440.json → summary[*].tabsToContent`
- 수정 제안: 셸 맨 앞에 포커스 시에만 보이는 "본문으로 건너뛰기" 링크를 두고, `.pos-content` 를 `<main>` 으로 바꾼다.
- 재현 절차:
  1. `/today` 를 1440px 로 연다.
  2. 주소창에서 `Tab` 을 누른다 → 첫 정지가 브랜드 로고다(건너뛰기 링크 아님).
  3. 본문 첫 조작 요소(`← …` 또는 표 링크)까지 계속 누르면 11번이다.

---

### D-05
- 심각도: **P1**
- 영역: a11y
- 위치: 전 화면 좌측 레일 상단 매장 스위처 · `http://localhost:3200/today` · 1440px · `web/components/StoreSwitcher.tsx:73-113`
- 현상: 매장 스위처가 `aria-haspopup="listbox"` + `role="listbox"` + `role="option"` **12개**를 선언한다. 스크린리더는 이것을 목록상자로 안내하지만, **그 역할이 약속하는 키보드 조작이 하나도 구현돼 있지 않다.**

  | 눌러 본 키 | 기대 (ARIA listbox) | 실측 |
  |---|---|---|
  | `Enter` (열기) | 포커스가 목록 안으로 | 트리거에 그대로 (`focusMovedIntoList: false`) |
  | `ArrowDown` / `ArrowUp` | 옵션 사이 이동 | **무동작** — `pos-storepick-current` 유지 |
  | `Home` / `End` | 처음/마지막 옵션 | **무동작** |
  | `Esc` | 닫힘 | **안 닫힌다** (`closedByEsc: false`) |

  구조도 어긋난다 — `listbox` 의 직계 자식이 `li[none]` 4개(전부)이고 `option` 은 그 안에 있다. 본사 계정은 매장이 **12곳**이라 이 컨트롤이 일상 동선이다.

  ⚠️ **조작 자체는 막히지 않는다** — 옵션은 `Tab` 으로 닿는다(`optionsReachableByTab: true`). 그래서 2.1.1 위반은 아니고, 안내된 역할과 실제 동작이 어긋나는 문제다.
- 기준: WCAG 2.2 A **4.1.2 Name, Role, Value** — 역할·상태가 사용자 에이전트에 정확히 전달돼야 한다. (ARIA 1.2: `listbox` 는 `option`/`group` 만 소유할 수 있다.)
- 증거: `out/D-modal.json → storeSwitcher` `{focusMovedIntoList:false, arrowMovesWithinList:false, closedByEsc:false, structure:{role:"listbox", childTags:["li[none]","li[none]","li[none]","li[none]"], optionCount:12}}` · `out/D-modal2.json → switcherKeys.keys` (ArrowDown/ArrowUp/Home/End 4키 전부 트리거에 머문다)
- 수정 제안: 역할과 구현 중 하나를 맞춘다 — 화살표·Esc·`aria-activedescendant` 를 넣어 목록상자로 만들거나, `role` 을 떼고 `aria-expanded` 만 남긴 **버튼 + 메뉴**로 안내한다(그러면 Tab 이동이 정상 계약이 된다).
- 재현 절차:
  1. `/today` 를 1440px 로 열고 `Tab` 2번으로 매장 스위처에 간다.
  2. `Enter` → 목록이 열린다. 포커스는 트리거에 남아 있다.
  3. `ArrowDown`·`Esc` 를 눌러도 아무 일도 일어나지 않는다.

---

### D-06
- 심각도: **P1**
- 영역: a11y
- 위치: 여러 화면 · 1440px · 375px · `web/app/globals.css:50` (`--touch-min: 48px`)
- 현상: 이 레포가 선언한 PoS 터치 하한 **48px** 에 크게 못 미치는 조작 요소가 있다. 가장 나쁜 것은 **표 안의 링크가 15px 높이**인 자리다.

  | 화면 | 요소 | 실측 히트 영역 | `--touch-min` 대비 |
  |---|---|---|---|
  | `/today` | 결정 표의 케이스 링크 4개 (`table.tbl > tbody > tr > td > b > a`) | 172~262 × **15** | 높이 **-33px** |
  | `/store/grants` | `공고 원문 보기` 3개 | 948 × **18** | **-30px** |
  | `/store/grants` | 지원사업 제목 링크 3개 | 130~169 × **15** | **-33px** |
  | `/onboarding` | 매장 이름 링크 **12개** | 88~120 × **22.5** | **-25.5px** |
  | `/settings/notifications` | 체크박스 **10개** | **20 × 20** | **-28px** |
  | `/notifications/approvals` | 선택 체크박스 3개 | **20 × 20** | **-28px** |
  | 여러 화면 | `← 설정` / `← 매장` / `← 알림함` 되돌아가기 링크 | 35~45 × **14** | **-34px** |
  | 375px 전 화면 | 레일 주요 메뉴 6개 | **26** × 48 | 폭 **-22px** |

  🔒 **WCAG 2.5.8 위반은 아니다.** 24px 미만이지만 전부 **Spacing 예외**(각 타깃 중심의 지름 24px 원이 다른 타깃과 교차하지 않음)에 걸린다 — 예외까지 넣어 판정한 결과가 1440px 26화면 · 375px 8화면에서 **0건**이고, 그 판정기는 양성 대조를 통과했다. 그래서 근거는 WCAG 가 아니라 **이 레포가 스스로 선언한 48px** 이다.
  ⚠️ 같은 `/today` 화면의 **긴급 카드 안** 링크는 `.urgent-body li a { min-height: var(--touch-min) }` 덕분에 **48px 로 정상**이다. 즉 같은 문장이 두 곳에 나오는데 한 곳만 규칙을 지킨다 — 표 쪽에는 그 선언이 없다.
  🔒 **위 표에서 한 줄을 뺐다.** 처음에는 375px 의 `/store` 허브 카드 보조 링크 5개(39~56×18)도 넣었는데, 다시 재니 **거짓 양성**이었다 — `a::after{inset:0}` 로 카드 전체(263×94.6)가 히트 영역이 맞고, 앞 측정에서 안 넓어진 것으로 보인 이유는 **카드 중앙이 접힌 화면 아래라 `elementFromPoint` 가 null 을 돌려준 것**이다. 카드를 화면 안으로 스크롤한 뒤 되읽으면 전부 `expanded` 이고, 카드 오른쪽 아래 빈 구석을 찔러도 링크로 해소된다(`out/D-hub375.json → cornerTest.resolvesToLink: true`). 같은 오염을 전 산출물에서 훑어 **8행**(375px `/store` 5 · `/settings` 3)을 찾았고 전부 이 표에서 제외했다. 위 표에 남은 행은 **전부 `overlay: false`** 라 이 오염과 무관하다.
- 기준: `--touch-min: 48px` (`web/app/globals.css:50`, "조작 요소 최소 48")
- 증거: `out/D-target258-today-1440.json` → `rows[1]` `{text:"직접원가 기준 적자 메뉴 확인 필요", hitW:172.3, hitH:15, under48:true, touchMinViolation:true, spacingExempt:true, wcag258Violation:false}` · `out/D-target258-store-grants-1440.json` → `rows[3]` `{text:"공고 원문 보기", hitW:948, hitH:18}` · `out/D-target258-onboarding-1440.json` → `rows[1..12]` (매장 링크 12개, `hitH:22.5`) · `out/D-target258-settings-notifications-1440.json` → `rows[2..11]` (체크박스 10개, `20x20`) · `out/D-target258-store-375.json` → `rows[4]` `{text:"운영", hitW:26, hitH:48, overlay:false}` · `out/D-target258-summary-1440.json` → `rows[*].touchList` (26화면 집계) · `out/D-selftest-targets.json` → `verdict` `{detectsTightPair:true, exemptsLonely:true, exemptsInline:true}` (2.5.8 판정기 양성 대조) · `out/D-hub375.json` → `rows[*].why` (표에서 제외한 8행의 재측정 근거)
- 수정 제안: 표 셀·목록 안의 링크에도 `.urgent-body li a` 와 같은 `min-height: var(--touch-min)` 을 준다. 체크박스는 48×48 히트 영역을 가진 라벨로 감싼다. 375px 레일은 아이콘 전용 폭을 48px 로 넓힌다.
- 재현 절차:
  1. `/today` 를 1440px 로 연다.
  2. "내 결정이 필요한 일" 표의 제목 링크 상자를 잰다 → 172.3×**15**.
  3. 같은 화면 위쪽 긴급 카드의 같은 문장 링크를 잰다 → 453×**48**.

---

### D-07
- 심각도: **P2**
- 영역: a11y
- 위치: 전 화면 · 1440px · `web/app/globals.css:50`
- 현상: 주요 조작 요소가 **44~46px** 로 선언값 48px 에 2~4px 못 미친다. D-06 과 달리 실사용에 바로 걸리진 않지만, 한 자리가 아니라 **셸과 주요 CTA 전반**이라 값이 어딘가에서 46 으로 굳어 있는 것으로 보인다.

  | 요소 | 실측 | 나오는 곳 |
  |---|---|---|
  | 매장 스위처 `광안점 사용 중` | 175 × **44** | 잰 26화면 중 **25개 전부**(`/login` 은 셸이 없다) |
  | `재고 적기` · `발주 규칙 정하기` · `발주안 만들기` | 1154~1204 × **46** | `/store/inventory` |
  | `문의 등록` | 1154 × **46** | `/store/inquiries` |
  | `초대 링크 만들기` | 1170 × **46** | `/settings/members` |
  | `근무 주기 만들기` | 1170 × **46** | `/ops/schedule` |
  | `새 정책 저장` | 106 × **46** | `/settings/policy` |
  | `로그아웃` | 1170 × **46** | `/settings/account` |
  | `이 계산을 근거로 남기기` | 157 × **28.5** | `/store/margin` (이건 D-06 급) |
- 기준: `--touch-min: 48px` (`web/app/globals.css:50`)
- 증거: `out/D-target258-summary-1440.json → rows[*].touchList` — 26행 중 **25행**에 `광안점사용 중:175x44` 가 있다(빠진 하나는 `/login`) · `out/D-target258-store-inventory-1440.json` · `out/D-target258-settings-policy-1440.json`
- 수정 제안: 버튼 기본 높이를 `--touch-min` 에 직접 묶는다(지금은 46px 상수로 굳어 있다).

---

### D-08
- 심각도: **P1**
- 영역: a11y
- 위치: `http://localhost:3200/today` · `/notifications` · `/ops` (긴급 카드는 셸 상단에 공통으로 뜬다) · 1440px · 375px · `web/components/UrgentInterrupt.tsx:32` + `web/app/globals.css:1100`
- 현상: 긴급 카드 안의 보조 문구(`수성점 · 마진 분석`)가 `--sub` `#6f6862` 로 칠해지는데, 배경이 `--paper` 가 아니라 `--st-error-bg` `#fee2e2` 라 **`#6f6862 on #fee2e2 = 4.49:1`** 이다. AA 본문 기준 4.5:1 에 **0.01 모자란다**(12px/400 이라 큰 글자 예외도 못 받는다).

  🔒 **선언된 값과 실측이 다른 자리다.** `globals.css:32` 가 `--sub`(`:34`)를 두고 *"대비는 오히려 좋아진다(--sub: 4.53 → 5.13:1)"* 라고 적어 놨는데, **5.13:1 은 `--paper` 위에서만** 참이다. 면을 바꾸면 이렇게 갈린다:

  | `--sub` 가 놓인 면 | 실측 | |
  |---|---|---|
  | `--paper` `#faf7f3` | 5.13:1 | 주석이 말한 값 |
  | `--panel` `#fff` | 5.48:1 | PASS |
  | `--st-error-bg` `#fee2e2` | **4.49:1** | **FAIL — 실제로 렌더된다** |
  | `--st-user-bg` `#dbeafe` | **4.49:1** | FAIL (17화면 훑어 렌더 사례는 못 찾았다) |
  | `--rail-bg` `#efe7db` | **4.47:1** | FAIL (레일 글자는 `--rail-fg` 라 실제 사례 없음) |

  17개 화면의 상태 틴트 위 글자를 전수로 훑어 **실제로 렌더되는 미달은 이 한 종류**였다(3화면에 같은 컴포넌트).
  ⚠️ 이 화면들은 `e2e/tests/readable-surfaces.spec.ts` 목록에 **들어 있고 임계값도 같다**(`e2e/fixtures/readable.ts:28`). 그런데도 조용한 이유는 확정하지 못했다 — 위 "센서가 없다" 절의 ⚠️ 를 보라. **추측을 쓰지 않는다.**
- 기준: WCAG 2.2 AA **1.4.3 Contrast (Minimum)** · `--sub`/`--st-error-bg` (`web/app/globals.css:34` `--sub` · `:45` `--st-error-bg`)
- 증거: `out/D-contrast-today.json → fail[0]` (= `rows[17]`) `{selector:"div.urgent-body > ul > li > span.reg-hint", text:"수성점 · 마진 분석", color:"rgb(111, 104, 98)", background:"rgb(254, 226, 226)", ratio:4.49, fontSize:12, need:4.5, pass:false}` · 같은 항목이 `out/D-contrast-notifications.json` · `out/D-contrast-ops.json` · `out/D-contrast-today-375.json` 에도 있다 · 면별 전량표는 `out/D-tokens.json → pairs` · 17화면 전수 훑기는 `out/D-final.json → tintText` (미달 3건, 전부 같은 선택자)
- 수정 제안: 틴트 위 보조 문구는 `--sub` 대신 해당 상태의 진한 색(`--st-error-fg` #b91c1c = 5.3:1) 계열을 쓰거나, `--sub` 를 한 단 어둡게 해 모든 틴트 위에서 4.5:1 이 서게 한다.
- 재현 절차:
  1. `/today` 를 연다(실 데이터라 긴급 카드가 뜬다).
  2. 붉은 카드 안 `수성점 · 마진 분석` 의 글자색과 실제 칠해진 배경을 잰다 → `#6f6862 on #fee2e2 = 4.49:1`.

> ⚠️ BRIEF §6 을 문자 그대로 적용하면 "명도 대비 기준 미달" 은 P0 이다. 미달 폭이 **0.01** 이고 대상이 보조 문구 한 줄이라 P1 로 냈다 — 상향은 검토자 판단에 맡긴다.

---

### D-09
- 심각도: **P1**
- 영역: a11y
- 위치: `http://localhost:3200/ops/checklist-status` · 뷰포트 1440px
- 현상: 제목 위계가 **`h1 → h3 → h3 → h3 → h2`** 다. `h1` 다음에 `h2` 없이 `h3` 이 오고(한 단 건너뜀), 마지막에 `h2` 가 뒤늦게 나온다. 시각 크기도 위계와 반대다 — **`h2` 가 14px 로 `h3`(15px)보다 작다.**

  | 순서 | 태그 | 글자 | 렌더 크기 |
  |---|---|---|---|
  | 1 | `h1` | 체크리스트 현황 | 18px |
  | 2 | `h3` | 확인이 필요한 것 | 15px |
  | 3 | `h3` | 체크 판정 | 15px |
  | 4 | `h3` | 기한이 지난 업무 | 15px |
  | 5 | `h2` | 점검 세션 | **14px** |

  스크린리더로 제목을 훑으면 "레벨 3 셋 → 레벨 2 하나" 로 들려 `점검 세션` 이 앞 셋을 **품는 상위 절**처럼 읽힌다. 화면에서는 맨 아래 별개 블록이다.
  🔒 나머지 25화면은 건너뜀 0건이고, 그 판정기는 양성 대조를 통과했다 — 이 화면 하나만의 문제다.
- 기준: WCAG 2.2 A **1.3.1 Info and Relationships** (제목 레벨이 실제 구조를 반영해야 한다)
- 증거: `out/D-tokens.json → headings["/ops/checklist-status"]` (5개 전량, 태그·글자·렌더 크기) · `out/D-labels-ops-checklist-status.json → headingSkips` `[{from:1, to:3, fromText:"체크리스트 현황", toText:"확인이 필요한 것"}]` · `out/D-scan-summary-1440.json` (26행 중 `headingSkips:1` 인 유일한 행) · 양성 대조 `out/D-tokens.json → headingPositiveControl` `{before:[], after:[[1,5]], detected:true}` · 스크린샷 `out/shots/D-checklist-status-1440.png`
- 수정 제안: 네 개의 절 제목을 전부 `h2` 로 맞추고, `점검 세션` 이 앞 셋과 같은 층이면 크기도 같게 준다.
- 재현 절차:
  1. `/ops/checklist-status` 를 1440px 로 연다.
  2. `h1`~`h6` 를 DOM 순서대로 뽑는다 → `h1, h3, h3, h3, h2`.

---

### D-10
- 심각도: **P2**
- 영역: a11y
- 위치: "무엇이든 물어보기" 패널의 입력칸 · 전 화면 · `web/app/globals.css:1572`
- 현상: `.asst-input:focus { border-color: var(--brand-dark); outline: none; }` 이 **전역 포커스 링을 이 컨트롤에서만 끈다.** 포커스했을 때 실측하면 `outlineStyle: none` · `boxShadow: none` 이고, 남는 표시는 1px 테두리 색이 `#e9e3db → #c73f10` 으로 바뀌는 것뿐이다.

  🔒 **WCAG 위반은 아니다** — 바뀐 테두리는 흰 패널 위에서 **5.06:1** 이라 1.4.11 을 통과하고, 표시가 있으니 2.4.7 도 통과한다. 문제는 **앱 안에서 이것 하나만 다르다**는 것이다: Tab 순회로 잰 **189회는 전부** 2px 오프셋 링이었다. (이 입력칸은 패널을 열어야 나오므로 그 순회에 안 들어간다 — 따로 열어서 쟀다.)
  ⚠️ 앞의 D-01 을 고쳐 링 색을 바꾸면 이 자리만 옛 표시로 남는다.
- 기준: `web/app/globals.css:189` 의 전역 `:focus-visible` 선언과 `:1572` 의 `outline: none` 이 어긋난다
- 증거: `out/D-ringcheck.json → asstInputFocus` `{cls:"asst-input", hasOutline:false, hasShadow:false, outline:"rgb(28, 24, 21) none 3px", borderColor:"rgb(199, 63, 16)", borderWidth:"1px", borderVsPage:5.06}` · 비교용 blur 상태 `asstInputBlur` `{borderColor:"rgb(233, 227, 219)"}` · 양성 대조 `controlVerdict.detectsMissingRing: true`
- 수정 제안: 이 자리에서도 전역 링을 살린다(테두리 색 변화는 그대로 둬도 무방하다).

---

### D-11
- 심각도: **P3**
- 영역: a11y
- 위치: `web/components/InspectionSession.tsx:329` · `web/components/CustomerReplyForm.tsx:269` · `web/components/AvailabilityForm.tsx:179` · `web/components/CampaignPlanForm.tsx:229`
- 현상: 사용자 조작 **뒤에 나타나는** 경고·오류 문구 일부가 live 영역 밖에 있다 — `{error ? <p className="shell-warn">{error}</p> : null}` 형태라 `role`·`aria-live` 가 없고 포커스도 받지 않는다. 화면 낭독기 사용자는 그 문구가 생긴 것을 알 수 없다. 같은 레포 안에 옳은 형태가 이미 있다(`LoginForm.tsx:48` 은 오류에 `role="alert"`, 성공에 `role="status"` 를 갈라 쓴다).
- 기준: WCAG 2.2 AA **4.1.3 Status Messages**
- 증거: `out/D-liveregions.json` → `citedSourceLines[0..3]` 이 지목한 네 줄을 파일에서 그대로 떠 온 것이고 넷 다 `hasRole:false`·`hasAriaLive:false` 다(대조군 `citedSourceLines[4]` `LoginForm.tsx:48` 과 `[5]` `ApprovalQueue.tsx:198` 은 `hasRole:true`) · 같은 파일 `summary.verdict` 와 `summary.dynamicMessageElementsRendered: 0` — **범위 25화면을 전부 열어도 `.shell-warn`/`.shell-notice`/`.toast` 가 한 건도 렌더되지 않는다**(`summary.byClass` 는 잡힌 319건이 전부 정적 `reg-hint` 310 + `state-badge` 9 임을 보인다). 즉 이 자리는 읽기 전용 상태에서 **도달 불가**라 화면으로 재현하지 못했고, 그래서 BRIEF §4 규칙 1 에 따라 **P3** 이다 · live 판정기 양성 대조는 같은 파일 `positiveControl` `{detectsOutsideLive:true, detectsInsideLive:true, cleanedUp:true}`
- 수정 제안: 조작 결과로 나타나는 문구는 예외 없이 `role="alert"`(오류) 또는 `role="status"`(정상)로 감싼다.

---

### D-12
- 심각도: **P3**
- 영역: a11y
- 위치: `web/components/StoreRegistrationBoard.tsx:157` (`/onboarding` 의 "이미 등록한 매장인가요?" 확인)
- 현상: `role="alertdialog"` 를 선언한 `<section>` 인데 `aria-modal` 도, 나타날 때 포커스를 받는 코드도, `Esc` 처리도, 닫은 뒤 포커스 복귀도 없다. `alertdialog` 은 `alert` 과 달리 **암묵적 live 영역이 아니라 "포커스를 받는다"는 전제로 안내되는 역할**이라, 포커스가 안 가면 화면 낭독기에는 아무 일도 일어나지 않은 것이 된다. 폼 바로 뒤에 인라인으로 렌더되므로 사용자는 앞으로 Tab 을 눌러야 그것이 떴다는 걸 알게 된다.
- 기준: WCAG 2.2 A **4.1.2 Name, Role, Value**
- 증거: 없음 — **재현하지 못했다.** 이 블록은 매장 등록을 **실제로 시도해야** 나타나고 그것은 실 DB 쓰기다(주석: *"예를 고르면 방금 만든 것을 정리하고"*). 계측으로 확인한 것은 "지금 `/onboarding` 에 dialog 가 0개"라는 사실뿐이다 — `out/D-modal.json → onboardingDialogs` `{alertdialogs:0, dialogs:0, ariaModal:0}`. BRIEF §4 규칙 1 에 따라 **P3**.
- 수정 제안: 나타날 때 제목으로 포커스를 옮기고 `Esc` 로 닫히게 하거나, 역할을 `role="alert"` 로 바꿔 그 자리에서 낭독되게 한다.

---

## 위반이 아니라고 판정한 것 (재서 확인했다)

지적 개수를 부풀리지 않기 위해, **재 봤지만 위반이 아닌 것**도 적는다.

| 의심한 것 | 실측 | 판정 |
|---|---|---|
| WCAG 2.5.8 타깃 24px 미만 | 1440px 26화면 · 375px 8화면 전수, 예외(Spacing·Inline) 판정 포함 | **위반 0건.** 24px 미달은 있으나 전부 Spacing 예외. 판정기는 양성 대조 통과 (`D-selftest-targets.json`) |
| `/store`·`/settings` 허브 카드 링크 18px | 히트 영역은 `a::after{inset:0}` 로 **1440px 393×95 · 375px 263×95** | 위반 아님 — 요소 상자가 아니라 히트 영역으로 재야 한다. 375px 에서 안 넓어진 것처럼 보인 8행은 **되읽기 좌표가 접힌 화면 아래**였던 것 (`D-hub375.json`) |
| 비활성 버튼 `1.99:1` (`/store/margin` 2건 · `/support` 1건) | `disabled` 속성 실재 확인 | **1.4.3 면제** (Incidental — 비활성 컴포넌트). `D-probe.json → perScreen[*].disabled` |
| 상태 배지 6종이 색으로만 구별되나 | `/today`·`/store/margin`·`/notifications/approvals` 등 8화면, 배지 **55개** | 텍스트 없는 **8개는 전부 `asst-entry-icon`**(화면당 1개, 떠 있는 버튼 안 아이콘)이고 그 버튼에는 `aria-label` 이 있다. 나머지 **47개는 전부 텍스트 동반** → **1.4.1 통과** |
| 차트가 색으로만 정보를 전달하나 | `/store/margin` 의 `chart-composition`·`chart-legend`·`chart-delta`·`chart-quadrant` | 범례에 `직접 재료비 499,500원 32.7%` 처럼 값이 텍스트로 있고, `chart-delta` 는 `role="img"` + `aria-label="다른 매장 중앙값 대비 — −0.0%p"`, `chart-quadrant` 는 `role="group"` + 설명 → **1.4.1 통과** (`D-live.json → charts`) |
| 이름 없는 버튼·링크 | 26화면 | **0건** (`D-labels-*.json → nameless`) |
| `alt` 없는 `<img>` | 26화면 | **0건** |
| 입력 필드 라벨 연결 | `/store/margin` 10개 · `/login` 1개 · `/settings/policy` 5개 등 | 전부 `<label for>` 연결. placeholder 로 때운 곳 **0건** (`D-live.json → marginInputs`) |
| `lang` 속성 | 26화면 | 전부 `lang="ko"` |
| 포커스 표시가 없는 요소 | Tab 순회 189회 | **0건** — 양성 대조 통과 (`D-ringcheck.json`) |
| 포커스 순서 역행 | 11화면, 문서 절대 좌표로 대조 | **0건** — 양성 대조 통과 (`D-order.json`). 앞서 본 "역행 5건" 은 내 계측의 스크롤 산물이었다 |
| `tabindex > 0` (순서 강제 안티패턴) | 11화면 | **0건** |
| 상태색 자기 짝 (`--st-*-fg` on `--st-*-bg`) | 6쌍 | 4.51 ~ 9.37:1 — 전부 통과. 다만 `wait`(4.51)·`done`(4.57)은 여유가 0.01~0.07 이다 |
| `Esc` 로 패널이 닫히는가 | 어시스턴트 패널 | **닫힌다** (매장 스위처는 안 닫힌다 → D-05) |
| 5xx 응답·콘솔 오류 | 전 화면 순회 | **0건** |

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| `/onboarding` 유사매장 `role="alertdialog"` 의 실제 포커스 거동 (D-12) | 뜨게 하려면 매장 등록을 실제로 시도해야 하고 그것은 실 DB 쓰기다 | 격리된 DB 또는 픽스처로 이 분기를 띄운 상태 |
| 조작 결과 오류 문구의 live 전달 (D-11) | 점검 제출·답변 기록·근무 가능 저장이 전부 쓰기다 | 위와 동일 |
| 승인·반려 확정 다이얼로그 | `/notifications/approvals` 에서 실제 승인을 누르면 실행이 걸린다 — BRIEF 지시대로 확정하지 않았다 | 리뷰 전용 테넌트 |
| `/cases/<id>` 상세 | BRIEF §3 에 있으나 케이스 id 를 링크에서 따라가면 실 데이터에 의존해 매 실행마다 달라진다 — 셸은 공통이라 D-01·D-04 가 그대로 적용될 것으로 보이나 **재지 않았다** | 고정 케이스 id |
| 실제 화면 낭독기(NVDA·VoiceOver) 낭독 결과 | 이 환경에 없다. 위 지적은 전부 **DOM·계산된 스타일 실측**이고 낭독 자체를 들은 것은 아니다 | 스크린리더 수동 검증 1회 |
| 고대비 모드(Windows HCM)·확대 200% | 이번 범위 밖으로 뒀다 | 별도 회차 |

---

## 범위 밖 관찰

- **`web/components/AppNav.tsx:27` 의 `<dialog className="mobile-menu">`** 는 `showModal()` 을 쓰므로 브라우저 기본 포커스 트랩과 `Esc` 를 얻는다 — 즉 **이 레포에서 모달을 옳게 다루는 예가 이미 있다.** 다만 이 컴포넌트는 `app/[surface]/page.tsx` 에서만 쓰이는 **구 프로토타입 셸**이라 BRIEF §3 범위 밖이다. 제품 셸(`AppShell.tsx`)에는 그 처리가 없다(D-03·D-05).
- **`readable-surfaces.spec.ts` 는 *화면*을 세지 *상태*를 세지 않는다.** D-08 의 4.49:1 은 긴급 카드가 떠 있을 때만 나타나는데, 그 스위트는 시드 없이 화면만 연다. 그 결함이 그 스위트에서 실제로 잡히는지 안 잡히는지는 **내가 확정하지 못했다**(스위트를 돌리려면 dev 서버를 새로 띄워야 해서 BRIEF §1.1 에 걸린다). 다만 목록 방식 자체의 사각지대는 그대로다 — 목록에 화면을 더해도 그 화면의 *어떤 상태*가 검사되는지는 시드가 정한다. (센서 설계 문제라 a11y 지적으로 세지 않았다.)
- **`--t-*` 스케일 밖 글자**: 레일의 `ANYONE · ANYTIME · ANYWHERE` 가 **10px** 이다(`nav.pos-rail > a.pos-brand > small`). WCAG 는 최소 글자 크기를 두지 않아 a11y 위반은 아니지만, BRIEF §2 가 *"9·10·11px 은 스케일에 없다"* 고 못박은 자리라 토큰 담당에게 넘긴다. 대비는 5.7:1 로 통과한다.

---

## 한 줄 요약

**P0 1 · P1 7 · P2 2 · P3 2** (총 12건, D-01~D-12) — 가장 큰 것은 포커스 링 `#4e8af7` 이 좌측 레일 위에서 **2.72:1** 이라 전 화면·전 키보드 사용자에게 걸린다는 것(D-01).
