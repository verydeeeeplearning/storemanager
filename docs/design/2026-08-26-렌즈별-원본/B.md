# B — 상태(state)

## 확인한 것

**브라우저/뷰포트**: Chromium(Playwright) · 1440×900 주력, 1280×900 · 375×812 보조.
**세션**: `out/owner.json` (본사 `owner`) · 대상 `http://localhost:3200`.

**만든 상태와 방법**

| 상태 | 만든 방법 | 화면 수 |
|---|---|---|
| 정상 | 기본 매장(광안점) | 25 |
| 비어 있음 | `storeos_store` 쿠키를 자료 없는 매장(해운대점 `a2f6def6…`)으로 교체 | 18 |
| 로딩 중 | `page.route()` 로 해당 BFF 응답을 5~6초 지연 | 11 |
| 오류(일시) | `page.route()` 로 `500 {"code":"manager_upstream_error"}` 주입 | 11 |
| 영구 차단 | `503 {"code":"manager_upstream_feature_disabled","featureFlag":…}` 주입 | 11 |
| 일부만 성공 | `/settings/members` 에서 `/api/members` 만 500, `/api/invitations` 는 통과 | 1 |
| 데이터 극단값 | DOM 텍스트를 90자 / 1자 / 빈 값으로 교체 후 측정(저장 안 함) | 7×3뷰포트 |
| 조작 상태 | 기본·hover·focus·disabled·선택됨 을 `getComputedStyle` 로 되읽기 | 122 컨트롤 |

🔒 **주입 양성 대조 완료.** 33회 주입 전부 `s.bad` 에 해당 상태코드가 찍혔다
(`out/B-inject-*.json` → `rows[].badDelta`). 주입이 안 걸린 채 "오류 처리가 잘 된다"고 적은 항목은 없다.
🔒 **대비 계측기 양성 대조**: `out/B-pixels.json → positiveControl` = 검정/흰 21:1, 흰/흰 1:1.
🔒 **잘림 계측기 양성 대조**: `overflow-x:hidden` 컨테이너를 일부러 심어 잡히는지 확인
(`out/B-reach.json → positiveControl.unreachable = 1`).

**산출물**

```
out/B-summary.json        ← 아래 모든 집계 수치의 정본
out/B-map-routes.json     화면별 BFF 호출 지도 (SSR 13 · 클라이언트 fetch 12)
out/B-empty-haeundae.json 빈 상태 18화면 본문 전문
out/B-inject-delay.json   로딩 상태
out/B-inject-err500.json  오류 상태
out/B-inject-gate503.json 영구 차단 상태
out/B-msgstyle.json       10화면 × 5상태 메시지의 계산된 스타일·live region
out/B-interact.json       hover/focus 실측 122건 + Tab 순회
out/B-disabled.json       비활성 컨트롤 + 포커스 링 대비 227 탭스톱
out/B-pixels.json         **실제 렌더 픽셀** 대비 (opacity 합성 포함)
out/B-extremes.json       긴 값·1자·빈 값 레이아웃
out/B-reach.json          375 에서 밖으로 나간 내용의 도달 가능성
out/B-final.json          일부만 성공 · 오류 뒤 복구 · 375 등록화면 재확인
out/B-hover-scan.json     hover 규칙 13개 전수 판독 (hover 전용 노출 여부)
out/B-stores.json         매장 12곳 목록
out/shots/B-*.png         140장 (빈·로딩·오류·차단·극단값·포커스링)
```

---

## 통과한 것 (0건인데 계측이 실제로 도는지 확인한 항목)

- **hover 전용 기능 0건.** PoS 규칙(`globals.css:49` *"hover 전용 기능을 만들지 않는다"*)이
  지켜진다. `:hover` 규칙 **13개**를 전수 판독했고 바꾸는 속성은 `color`(6)·`background`(6)·
  `border-color`(6)·`box-shadow`(1) 뿐이다 — `display`·`visibility`·`opacity`·`transform`
  으로 숨긴 것을 드러내는 규칙은 없다.
  🔒 **양성 대조**: 같은 판독기에 `.x:hover { display: block; opacity: .5; }` 를 먹여
  `["display","opacity"]` 를 잡는 것을 확인했다 (`out/B-hover-scan.json → positiveControl`).
  ⚠️ 브라우저 안에서 `document.styleSheets` 로 세려던 첫 시도는 **틀렸다** — Turbopack dev 가
  앱 시트를 파싱된 규칙으로 노출하지 않아 10개만 보였다(`out/B-interact.json → routes[].hoverOnly.scanned = 10`).
  그래서 원본 파일을 직접 판독했다.
- **키보드 포커스가 닿지 않는 컨트롤 0건.** 잰 14경로 227 탭스톱 전부에 `outline` 이
  실제로 그려진다(`out/B-disabled.json → ring[]`). 문제는 링의 **유무**가 아니라 **대비**다(B-01).
- **오류 뒤 복구가 실제로 된다.** `/notifications/approvals` 의 "다시 불러오기" 를 눌러
  화면이 정상으로 돌아오는 것을 확인했다(`out/B-final.json → retry.recovered = true`).
  이 형태를 다른 화면이 안 쓰는 것이 B-05 다.

---

## 지적

### B-01
- 심각도: **P0**
- 영역: a11y
- 위치: 전 화면 좌측 레일 · `http://localhost:3200/today` 외 13경로 · 뷰포트 1440px · Chromium
- 현상: 키보드 포커스 링 `#4e8af7`(globals.css:189)이 레일 배경 `--rail-bg #efe7db` 위에서
  **2.72:1** 이다. 잰 227개 탭스톱 중 **115개(50.7%)가 3:1 미만**이다 — 레일 로고(14),
  매장 스위처(14), 내비 링크 6종(84), 오류 틴트 행 위의 링크(2, 2.73:1),
  `--brand-bg` 위 버튼(1, 2.99:1). 계산값과 **실제 렌더 픽셀**이 일치한다(둘 다 2.72).
  🔴 기존 센서는 이걸 못 본다 — `out/CTRL-summary.json` 은 다섯 화면 전부 `noFocusRing: 0`
  으로 통과시킨다. "링이 있는가"만 묻고 "보이는가"는 묻지 않기 때문이다.
  링 값은 `:root` 밖의 생 hex 라 면 색 토큰이 바뀔 때 따라 움직이지 않는다 —
  `git log -S` 로 보면 그 줄은 **2026-07-13(b08fc71) 이후 손대지 않았고**,
  레일이 밝아진 것(`--rail-bg`, PLAN_55 Phase A · 2026-08-25)은 그 뒤의 일이다.
- 기준: WCAG 2.2 AA **1.4.11 Non-text Contrast** (3:1) / BRIEF §2 "접근성 기준선 … **UI 요소 3:1**"
- 증거: `out/B-disabled.json → routes[].ring[]` (227건 전수, `ringContrast` 필드) ·
  집계는 `out/B-summary.json → focusRing {tabStopsMeasured:227, under3:115}` ·
  픽셀 확인 `out/B-pixels.json → results[4]` (`ringPixel [78,138,247]` / `railPixel [239,231,219]` / `pixelContrast 2.72`) ·
  스크린샷 `out/shots/B-px-focus-ring-rail.png`
- 수정 제안: 레일 위 포커스 링을 밝은 면에서 3:1 이상인 색으로 바꾼다(예: `--ink` 계열 2px
  또는 어두운 파랑). 링 색을 토큰으로 올려 면 색이 바뀔 때 같이 움직이게 한다.
- 재현 절차:
  1. `/today` 를 1440×900 으로 연다.
  2. Tab 을 3번 눌러 레일의 `오늘` 링크에 포커스를 준다.
  3. 링 픽셀(`rgb(78,138,247)`)과 바로 바깥 레일 픽셀(`rgb(239,231,219)`)의 대비를 잰다 → 2.72:1.

---

### B-02
- 심각도: **P1**
- 영역: state
- 위치: `/notifications/approvals` · `/ops/tasks` · `/ops/checklist-status` · `/settings/members` ·
  `/settings/consents` · `/settings/notifications` · `/settings/account` · `/support` · `/ops/schedule` · 뷰포트 1440px
- 현상: 기능 플래그가 꺼져 **영원히 열리지 않는** `503 feature_disabled` 와 **다시 시도하면
  열릴 수 있는** `500` 이 **11개 화면 중 9개에서 글자 하나 다르지 않게** 같은 화면을 낸다.
  가장 나쁜 두 자리:
  - `/settings/consents` — 차단 상태에서 *"동의 기록을 불러오지 못했습니다. **잠시 후 다시 시도해 주세요.**"*
    그 잠시 후는 오지 않는다.
  - `/notifications/approvals` — 차단 상태에서도 **"다시 불러오기" 버튼**을 준다.
    눌러도 플래그가 열릴 때까지 같은 화면이다.

  ⚠️ 9곳 중 `/ops/schedule` 은 **성격이 다르다** — 그 화면은 500·503 어느 쪽에서도
  화면이 정상 상태(443자)와 **글자 하나 다르지 않다.** 즉 문구가 같은 게 아니라
  실패가 아예 표시되지 않는다. 아래 "확인하지 못한 것" 에 따로 적었다.

  구별하는 곳은 두 자리뿐이다 — `/settings/policy`(`DeepSurfaceState`: *"이 기능은 아직
  열리지 않았습니다 — 준비 중입니다"* + `잠긴 이유 확인하기`·`문의하기`) 와 `/ops/attendance`
  의 정정 패널(*"근태 정정 기능은 아직 열리지 않았습니다"*). 즉 **옳은 형태가 이 레포에 이미
  있는데 나머지 9곳이 그것을 쓰지 않는다.**
- 기준: `web/lib/delegation-policy-load.ts:69` — *"재시도로 열리지 않는 실패에 '잠시 후' 를
  붙이지 않는다 — 오지 않을 잠시 후다"* · `web/lib/ops-deep.ts:4` *"'못 불러왔다'와 '아직 안 열렸다'는 다른 사실이다 …
  로드 결과는 2상태가 아니라 3상태"*
- 증거: `out/B-summary.json → gateVsErrIdentical {identical: 9, total: 11}` (화면별 `rows[]`) ·
  원본 대조 `out/B-inject-err500.json` vs `out/B-inject-gate503.json` 의 `rows[].midText` ·
  주입 확인 두 파일 모두 `rows[].badDelta` 에 500/503 기록 ·
  스크린샷 `out/shots/B-err500-consents.png` 와 `out/shots/B-gate503-consents.png` (동일)
- 수정 제안: 게이트 응답을 만난 화면은 전부 `/settings/policy` 와 같은 3상태 문구를 쓴다 —
  "준비 중"이라고 말하고, 재시도 버튼을 **주지 않고**, 잠긴 이유와 문의 출구를 준다.
- 재현 절차:
  1. `/settings/consents` 를 열기 전에 `/api/consents` 를 `503 {"code":"manager_upstream_feature_disabled","featureFlag":"F09_CONSENT_LEDGER"}` 로 가로챈다.
  2. 화면 문구를 읽는다 → "잠시 후 다시 시도해 주세요."
  3. 같은 화면을 `500` 으로 다시 연다 → 문구가 동일하다.

---

### B-03
- 심각도: **P1**
- 영역: a11y
- 위치: `/notifications/approvals` · `/ops/tasks` · `/ops/checklist-status` · `/settings/members` ·
  `/settings/notifications` · `/settings/account` · `/settings/policy` · `/support` · 뷰포트 1440px
- 현상: **로딩은 알리고 실패는 알리지 않는다.** 위 8개 화면은 불러오는 동안 문구를
  `role="status"` 안에 넣어 스크린리더에 읽어 준다("업무를 불러오는 중입니다"). 그런데
  응답이 실패로 돌아오면 그 자리를 `role` 없는 `<p class="shell-warn">` 이 대체한다 —
  **live region 개수가 1 → 0 으로 떨어진다.** 화면을 보지 않는 사용자는 "불러오는 중"을
  들은 뒤 아무 소리도 듣지 못한 채 영원히 기다린다.
  옳게 하는 곳이 하나 있다 — `/ops/attendance` 의 정정 패널은 실패를 `role="alert"`
  (`.toast`)로 알린다. 즉 이것도 형태가 이미 있는데 안 쓰는 경우다.
- 기준: WCAG 2.2 AA **4.1.3 Status Messages**
- 증거: `out/B-summary.json → liveRegionByState` (화면별 `delay` / `err500` / `gate503` 의
  live region 개수) · 원본 `out/B-msgstyle.json → rows[].states.{delay,err500}.liveRegions`
- 수정 제안: 로딩 문구를 담던 컨테이너를 그대로 유지하고 안의 텍스트만 실패 문구로 바꾼다
  (컨테이너가 `role="status"` 를 계속 들고 있게 한다). 실패는 `role="alert"` 가 더 맞다.
- 재현 절차:
  1. `/ops/tasks` 를 열며 `/api/staff-tasks` 를 6초 지연시킨다 → `[role=status]` 1개.
  2. 같은 화면을 500 으로 연다 → `[role=status]`·`[aria-live]`·`[role=alert]` 합계 0개.

---

### B-04
- 심각도: **P1**
- 영역: token
- 위치: `/ops/tasks` · `/ops/attendance` · `/ops/checklist-status` · `/settings/members` ·
  `/settings/notifications` · `/settings/account` · `/support` · 뷰포트 1440px
- 현상: 자료를 **불러오지 못한 실패**를 `.shell-warn` 이 그리는데, 그 클래스의 색이
  `--st-wait-fg #b45309` / `--st-wait-bg #fef3c7`(실측 `rgb(180,83,9)` on `rgb(254,243,199)`) —
  토큰 정의상 **"🟠 대기"** 색이다. 실패에 쓸 색은 `--st-error-*`(🔴 예외)로 선언돼 있다.
  7개 화면이 이 오렌지 틴트로 실패를 말하고, 같은 앱의 `/ops/attendance` 정정 패널만
  `--st-error-*` 로 말한다. 그래서 **같은 사고가 화면에 따라 "기다리는 중"으로도
  "예외"로도 보인다.** `/ops/tasks` 는 화면 전체가 이 노란 띠 한 줄이라
  (스크린샷 참고) 첫인상이 "처리 대기"에 가깝다.
- 기준: `web/app/globals.css:43·45` 상태 의미색 선언 — `--st-wait-*` = 🟠 대기 /
  `--st-error-*` = 🔴 예외 · 위반 위치 `web/app/globals.css:1001` `.shell-warn`
- 증거: `out/B-summary.json → failureTreatments` (`shell-warn | 13px/400 | rgb(180,83,9) on
  rgb(254,243,199)` 7화면) · 원본 `out/B-msgstyle.json → rows[].states.err500.msgs[]` ·
  스크린샷 `out/shots/B-err500-tasks.png`
- 수정 제안: 로드 실패는 `--st-error-*` 로 그린다. `.shell-warn` 은 이름 그대로 "주의가
  필요한 정상 상태"(입력 검증·차단 사유)에만 남긴다.
- 재현 절차:
  1. `/ops/tasks` 를 열며 `/api/staff-tasks` 에 500 을 주입한다.
  2. 메시지 요소의 `color`·`background-color` 를 읽는다 → `rgb(180,83,9)` / `rgb(254,243,199)`.

---

### B-05
- 심각도: **P1**
- 영역: state
- 위치: 위 B-04 의 7화면 + `/notifications/approvals` · `/settings/policy` · `/settings/consents` · 뷰포트 1440px
- 현상: **같은 종류의 실패(HTTP 500)에 시각 처리가 4가지, 사용자가 할 수 있는 일이 3가지다.**

  | 처리 | 클래스 | 글자 | 색 | 화면 |
  |---|---|---|---|---|
  | 오렌지 틴트 띠 | `.shell-warn` | 13px/400 | `rgb(180,83,9)` on `rgb(254,243,199)` | 7곳 |
  | 흰 패널 + 제목 | `.deep-state-title` | 15px/700 | `rgb(28,24,21)` on 투명 | 2곳 |
  | 빨강 토스트 | `.toast[role=alert]` | 13px/650 | `rgb(185,28,28)` on `rgb(254,226,226)` | 1곳 |
  | **"아직 배선 전" 패널** | `.pending-wiring-what` | 15px/700 | `rgb(28,24,21)` on 투명 | 1곳 |

  행동도 갈린다 — `/notifications/approvals` 만 **다시 불러오기** 버튼을 주고(눌러 보니 실제로
  회복된다), `/settings/policy` 는 *"잠시 후 다시 시도해 주세요"* 라고 말하면서 유일한 버튼이
  **홈으로 가기**(= 하려던 일에서 벗어나는 길)이며, 나머지 8곳은 **아무 조작도 없다.**

  🔴 `/settings/consents` 는 실패를 `.pending-wiring`(= *"이 기능은 아직 만들어지지 않았다"*
  를 뜻하는 패널) 안에 그린다. 잠깐 죽은 API 가 미구현으로 읽힌다.
- 기준: `web/lib/error-surface.ts:100` — `retryable` 이 `false` 인데 본문이 "잠시 후 다시"를
  말하면 *"두 신호가 서로 반대를 가리킨다"* / 같은 파일이 `failureCopy` 한 곳에서 판정하도록
  설계돼 있으나 화면 8곳이 이 경로를 타지 않는다
- 증거: `out/B-summary.json → failureTreatments` (4종 분포와 화면 목록) ·
  복구 확인 `out/B-final.json → retry {hasRetryButton:true, recovered:true}` ·
  스크린샷 `out/shots/B-err500-consents.png` · `out/shots/B-err500-tasks.png` · `out/shots/B-err500-policy.png`
- 수정 제안: 실패 화면의 뼈대를 하나로 모은다 — 무슨 일이 일어났는지 한 줄, 재시도가 통하는
  실패에는 **재시도 버튼**, 통하지 않는 실패에는 재시도 대신 출구. `.pending-wiring` 은
  런타임 실패에 쓰지 않는다.
- 재현 절차:
  1. `/settings/consents` · `/notifications/approvals` · `/settings/policy` · `/ops/tasks` 를
     각각 자기 BFF 경로에 500 을 주입한 채 연다.
  2. 네 화면의 메시지 요소 클래스·색·버튼 목록을 비교한다.

---

### B-06
- 심각도: **P1**
- 영역: state / responsive (⚠️ Agent C 영역과 겹칠 수 있음 — 나는 "긴 값" 실험 중에 발견했고 실데이터로도 재현된다)
- 위치: `http://localhost:3200/onboarding` · **뷰포트 375×812** · Chromium
- 현상: 등록 폼이 컨테이너보다 넓어 **오른쪽이 잘리고 사용자가 스크롤로 도달할 수 없다.**
  `.pos-content` 는 `scrollWidth 514 / clientWidth 303`, `overflow-x: hidden` 이라
  **211px 이 잘린다.** 잘린 요소 **58개** — `section.reg-form`(폭 494px, 오른쪽 끝 586px),
  `상호`·`주소` 라벨과 입력칸, "등록한 매장 / 등록 완료" 지표 카드가 모두 포함된다.
  문서 수준 가로 스크롤바는 **없다**(`documentElement.scrollWidth == 375`) — 그래서
  화면은 정상처럼 보이고, 잘렸다는 신호가 어디에도 없다.
  ⚠️ **긴 값을 넣어야 생기는 문제가 아니다** — 실데이터로 그대로 재현된다.
- 기준: WCAG 2.2 AA **1.4.10 Reflow** (320px 폭에서 2차원 스크롤 없이 내용 제공) ·
  BRIEF §0 "주력 플랫폼 = 양쪽 (… + 모바일웹)"
- 증거: `out/B-final.json → onboarding375 {vw:375, overflowX:"hidden", scrollWidth:514,
  clientWidth:303, wideCount:58, wide[]}` · 도달 가능성 판정 `out/B-reach.json →
  routes[3].real {reachable:0, unreachable:58, clippedBy:"div.pos-content"}` ·
  같은 파일 `positiveControl.unreachable = 1`(계측기가 잘림을 실제로 잡는다) ·
  스크린샷 `out/shots/B-onboarding-375-real.png`
- 수정 제안: 375px 에서 `.reg-form` 이 컨테이너 폭 안에 들어오도록 한 줄 배치로 접고,
  매장 스위처 칩도 레일 폭에 맞춘다(지금은 "광"까지만 보인다).
- 재현 절차:
  1. 375×812 로 `/onboarding` 을 연다.
  2. `.pos-content` 의 `scrollWidth`(514) 와 `clientWidth`(303) 를 읽는다.
  3. 마우스 휠·드래그로 가로 스크롤을 시도한다 → 움직이지 않는다.

---

### B-07
- 심각도: **P2**
- 영역: state
- 위치: 앱 전역 — `web/app/globals.css:358` · 확인 화면 `/support` · `/settings/policy` · 뷰포트 1440px
- 현상: `.button:disabled { opacity: .48; **cursor: wait;** }` — 앱의 모든 `.button` 은
  비활성일 때 커서가 **`wait`(처리 중)** 이 된다. 그런데 실제로 잰 두 자리는 처리 중이 아니라
  **입력이 덜 된 상태**다: `/support` 의 "문의 보내기"(제목·내용이 비어 있어서 비활성),
  `/settings/policy` 의 "선택한 정책을 다시 적용"(고른 이력이 없어서 비활성). 페이지를 막
  열었을 뿐인데 커서는 "기다리세요"라고 말한다. PoS 터치 패널에서는 커서가 없으니 무해하지만
  데스크톱 1280~1440 이 주력이라 그대로 드러난다.
- 기준: `web/app/globals.css:358` 선언 자체 · CSS `cursor: wait` 의 정의("the program is busy")
- 증거: `out/B-disabled.json → routes[].disabled[]` 의 `cursor` 필드
  (`/settings/policy` "선택한 정책을 다시 적용" `cursor: "wait"` · `/support` "문의 보내기" `cursor: "wait"`)
- 수정 제안: 비활성은 `cursor: not-allowed`, 제출 중일 때만 `wait` 를 쓴다.
- 재현 절차:
  1. `/support` 를 열고 제목·내용을 비운 채 "문의 보내기" 에 마우스를 올린다.
  2. 커서 모양(또는 `getComputedStyle(btn).cursor`)을 확인한다 → `wait`.

---

### B-08
- 심각도: **P2**
- 영역: state / token
- 위치: `/onboarding` · `/support` · `/store/margin` · 뷰포트 1440px
- 현상: 비활성 버튼의 처리가 **세 가지**이고, 그중 둘은 제품 스타일이 통째로 사라진다.
  **실제 렌더 픽셀**로 잰 라벨 대비:

  | 화면 | 버튼 | 처리 | 렌더 대비 |
  |---|---|---|---|
  | `/onboarding` | 매장 등록 (`.reg-cta`) | `opacity:.5` + `cursor:default` | **2.22:1** (활성일 때 5.06:1) |
  | `/support` | 문의 보내기 (`.button`, 변형 없음) | 브라우저 기본 회색 | **1.34:1** |
  | `/store/margin` | 저장하고 마진 다시 계산 / 고정비 저장 (클래스 없음) | 브라우저 기본 회색 | **1.53:1** |

  `.button` 은 `color`·`background` 를 `.primary`/`.secondary` 변형에만 선언하므로,
  변형 없이 `class="button"` 만 쓴 `/support` 의 CTA 와 클래스가 아예 없는 `/store/margin`
  의 제출 버튼은 UA 기본 스타일로 떨어진다. `/support` 의 그 버튼은 폭 **1170px** 짜리
  화면 전체 CTA 인데 라벨이 1.34:1 로 거의 안 읽힌다.
  ⚠️ 비활성 컨트롤은 WCAG 1.4.3 의 대비 요구에서 **면제**되므로 AA 위반은 아니다 —
  일관성과 판독성 문제로 적는다.
- 기준: `web/app/globals.css:357-362` (`.button` 변형에만 색이 있다) · BRIEF §2 색 토큰 선언
- 증거: `out/B-pixels.json → results[]`
  (`onboarding-cta-disabled` `pixelContrast 2.22` / `onboarding-cta-enabled` `5.06` /
  `support-send-disabled` `1.34` / `margin-save-disabled` `1.53`) ·
  `positiveControl {blackOnWhite:21, whiteOnWhite:1}` ·
  스타일 원본 `out/B-disabled.json` · 스크린샷 `out/shots/B-px-*.png`
- 수정 제안: 비활성 상태를 토큰으로 한 벌 정의하고(면·라벨·테두리), 변형 없는 `.button`
  과 클래스 없는 `<button type=submit>` 도 그 정의를 받게 한다.
- 재현 절차:
  1. `/support` 를 열고 입력을 비운 채 "문의 보내기" 영역을 캡처한다.
  2. 캡처 픽셀에서 가장 흔한 색(배경)과 그 다음 색(라벨)의 대비를 계산한다 → 1.34:1.

---

### B-09
- 심각도: **P2**
- 영역: text / state
- 위치: `/onboarding` · `/support` · `/settings/policy` · `/store/margin` · 뷰포트 1440px
- 현상: 잰 비활성 컨트롤 **6개(화면 4곳)** 중 **왜 못 누르는지 말해 주는 것은 2개
  (`/store/margin` 한 화면)뿐**이다. 그 화면은 버튼 옆에
  *"🔒 월 고정비를 0 이상의 숫자로 적어 주세요."* 를 붙여 준다.
  나머지 4개(`/onboarding` 매장 등록, `/support` 문의 보내기,
  `/settings/policy` 선택한 정책을 다시 적용 + 그 옆 `select`)는 주변 텍스트 어디에도
  사유가 없고 `title`·`aria-describedby` 도 전부 `null` 이다. 사용자는 무엇을 채워야
  버튼이 살아나는지 눌러 보며 추측해야 하는데, 비활성이라 눌러도 아무 반응이 없다.
- 기준: `web/app/globals.css:1221` 이 선언한 원칙 — *"오류 화면의 탈출구가 … 눌리지
  않으면 설계가 요구한 '막다른 곳에 두지 않는다'가 문구로만 성립한다"* (같은 논리가
  비활성에도 적용된다) · WCAG 2.2 AA 3.3.2 Labels or Instructions
- 증거: `out/B-disabled.json → routes[].disabled[]` 의 `nearText` · `title` · `ariaDescribedby`
  (`/onboarding` `title:null, ariaDescribedby:null, nearText:"매장 등록 상호와 주소를 …"` —
  사유 없음 / `/store/margin` `nearText` 에 "🔒 월 고정비를 0 이상의 숫자로 적어 주세요." 포함)
- 수정 제안: 비활성 CTA 아래에 `/store/margin` 과 같은 형식의 한 줄 사유를 붙이고
  `aria-describedby` 로 연결한다.
- 재현 절차:
  1. `/onboarding` 을 연다(상호·주소 비어 있음).
  2. "매장 등록" 버튼 주변 텍스트와 `title`·`aria-describedby` 를 읽는다 → 사유 없음.

---

### B-10
- 심각도: **P2**
- 영역: state
- 위치: `/store/incidents` (해운대점) · 비교 대상 `/store/inquiries` · 뷰포트 1440px
- 현상: 빈 상태의 **깊이가 화면마다 다르다.** 같은 "매장" 탭 안의 두 화면인데:

  | 화면 | 빈 상태 본문 | 글자 수 |
  |---|---|---|
  | `/store/inquiries` | "접수된 문의가 없습니다." + 무엇을 할 수 있는지 2줄 + **문의 등록** 버튼 | 108 |
  | `/store/incidents` | "접수된 사고가 없습니다." **뿐** | 19 |

  `/store/incidents` 의 빈 화면에는 설명도, 다음 행동도, 접수 경로도 없다 —
  흰 카드 하나에 한 문장이고 그 아래 700px 가 비어 있다(스크린샷).
  같은 패턴이 `/ops/checklist-status`(설명 있음)와 `/store/campaigns`(설명 있음)에는
  잘 지켜져 있어서, `/store/incidents` 만 얕다.
- 기준: BRIEF §6 P1 판정 조건 *"빈 화면/오류 화면 미구현"* 의 약한 형태 · 같은 앱 안의
  `/store/inquiries` 빈 상태가 사실상의 기준선
- 증거: `out/B-empty-haeundae.json → rows[]`
  (`/store/incidents` `chars:19` · `/store/inquiries` `chars:108` · 본문은 `text` 필드) ·
  스크린샷 `out/shots/B-haeundae-_store_incidents.png` · `out/shots/B-haeundae-_store_inquiries.png`
- 수정 제안: `/store/incidents` 빈 상태에 "사고는 어떻게 접수되는지" 한 줄과 등록 경로를
  더해 `/store/inquiries` 와 같은 깊이로 맞춘다.
- 재현 절차:
  1. `storeos_store` 쿠키를 `a2f6def6-ee85-548d-ba73-f7f04e1d5aa6`(해운대점)로 바꾼다.
  2. `/store/incidents` 와 `/store/inquiries` 를 나란히 연다.

---

### B-11
- 심각도: **P2**
- 영역: state / token
- 위치: `/ops/tasks` · `/notifications/approvals` · `/settings/members` · `/settings/notifications` ·
  `/support` · `/ops/attendance` · 뷰포트 1440px
- 현상: **로딩 상태에 기준이 없다.** 잰 11개 화면 전부에서
  `[aria-busy="true"]` **0건**, `[role=progressbar]`·`<progress>` **0건**,
  스켈레톤/셔머 요소 **0건**이고, 표시는 회색 문장 한 줄뿐이다. 그 문장의 크기가
  화면마다 갈린다 — `.reg-hint` **12px**(`--t-caption`) **8건** /
  `.live-state`·`.pending-wiring-what`·정책 패널 **15px** **3건**.
  `--t-caption` 은 토큰 주석이 *"배지·메타 전용 하한"* 이라고 못박은 단인데,
  `/ops/tasks` 는 **화면 전체가 그 12px 한 줄**이다(1220×830 의 빈 공간 왼쪽 위 모서리에
  글자 하나 — 스크린샷). 반면 같은 화면의 오류 상태는 화면 폭을 꽉 채우는 띠라서,
  **내용이 없는 두 상태 중 로딩이 오류보다 시각적으로 더 약하다.**
  ⚠️ 이 앱에 스켈레톤 패턴이 **없는 것이 아니다** — `.reg-skeleton`(globals.css:1295,
  `prefers-reduced-motion` 대응까지 있음)이 지도 검색에만 쓰이고 자료 로드에는 안 쓰인다.
- 기준: `web/app/globals.css:114-115` — `--t-caption: 12px` *"배지·메타 전용 하한"* ·
  같은 파일 `:1295` 에 이미 있는 `.reg-skeleton` 패턴
- 증거: `out/B-inject-delay.json → rows[].busy`
  (`ariaBusy:0`, `skeleton:0`, `progress:0` 전 11화면) ·
  글자 크기 `out/B-msgstyle.json → rows[].states.delay.msgs[].fontSize`
  (`12px` 8건 / `15px` 3건) · 스크린샷 `out/shots/B-delay-tasks.png`(로딩) vs
  `out/shots/B-err500-tasks.png`(오류)
- 수정 제안: 자료 로드에도 `.reg-skeleton` 을 쓰거나, 최소한 로딩 문구를 본문 크기
  (`--t-body`)로 올리고 컨테이너에 `aria-busy="true"` 를 건다.
- 재현 절차:
  1. `/ops/tasks` 를 열며 `/api/staff-tasks` 를 6초 지연시킨다.
  2. 1.6초 시점에 `[aria-busy=true]`·`[role=progressbar]`·`[class*=skeleton]` 개수와
     메시지의 `font-size` 를 읽는다 → 0 / 0 / 0 · 12px.

---

### B-12
- 심각도: **P2**
- 영역: state
- 위치: `/ops/tasks` · `/settings/consents` · 뷰포트 1440px
- 현상: 이 두 화면은 로드가 실패하면 **화면이 통째로 사라진다.** `/ops/tasks` 는 정상일 때
  "업무 지시" 제목·직원 안내·목록을 보여 주는데(78자), 500 을 만나면 본문이
  **43자 한 줄**이 되고 `.pos-content` 안의 버튼·링크가 **0개**가 된다 — 다시 시도할 길도,
  다른 데로 갈 길도 화면 안에 없다(레일로만 나갈 수 있다). `/settings/consents` 는 36자.
  (조작 0개인 화면은 넷이다 — `/ops/attendance`·`/ops/checklist-status` 도 그렇지만
  그 둘은 SSR 로 그려진 나머지 본문이 남아 있어 화면이 사라지지는 않는다.)
  비교하면 `/settings/members` 는 명부만 실패해도 초대 폼과 "초대 링크 만들기" 버튼이
  남아 있어 사용자가 계속 일할 수 있다.
- 기준: `web/lib/error-surface.ts:152` 가 선언한 원칙 — *"403 을 맞은 사용자는 스스로 풀 방법이
  없고, **출구가 없으면 앱 안에서 할 수 있는 일이 하나도 없다**"* (같은 논리가 500 에도 적용된다)
- 증거: `out/B-msgstyle.json → rows[].states.err500.actions`
  (`/ops/tasks` `[]` · `/settings/consents` `[]` · 대조군 `/settings/members` `["← 설정","초대 링크 만들기"]`) ·
  본문 길이 `out/B-inject-err500.json → rows[].midChars` (43 · 36) ·
  스크린샷 `out/shots/B-err500-tasks.png`
- 수정 제안: 실패한 것은 목록뿐이므로 화면의 나머지(제목·작성 폼·이동 링크)는 남기고,
  실패 영역 안에 "다시 불러오기"를 둔다 — `/notifications/approvals` 가 이미 그렇게 하고
  실제로 회복된다(`out/B-final.json → retry.recovered: true`).
- 재현 절차:
  1. `/ops/tasks` 를 `/api/staff-tasks` 500 주입 상태로 연다.
  2. `.pos-content` 안의 `button`·`a[href]` 개수를 센다 → 0.

---

### B-13
- 심각도: **P2**
- 영역: state
- 위치: `/settings/members` · 뷰포트 1440px (일부만 성공)
- 현상: 한 화면이 두 API 를 부르는데 하나만 실패하면 **성공한 쪽의 "없음"과 실패한 쪽의
  "못 읽음"이 같은 회색 톤으로 나란히 선다.** 실측 화면:
  *"보낸 초대 / **아직 보낸 초대가 없습니다.**(`.reg-hint` 12px 회색) / 구성원 명부 /
  **구성원을 불러오지 못했습니다.**(`.shell-warn` 13px 오렌지 틴트)"*.
  두 줄의 사실이 정반대(0건 확인 vs 확인 못 함)인데, 문구를 읽지 않고 훑으면 둘 다
  "비어 있다"로 보인다. 문구 자체는 잘 쓰여 있으므로("아무도 없는 것이 아니라 확인하지
  못한 것입니다") 남은 문제는 **시각적 서열**이다 — 실패가 성공보다 눈에 덜 띈다.
- 기준: `web/lib/ops-deep.ts:54` — *"파싱 실패는 빈 화면이 아니라 비가용이다.
  빈 배열로 그리면 '할 일이 없다'가 된다"*
- 증거: `out/B-final.json → partial {injected:["500 /api/members"], text, marks[]}`
  (`marks` 에 두 요소의 클래스·색이 나란히 기록돼 있다) · 스크린샷 `out/shots/B-partial-members.png`
- 수정 제안: 실패 영역에는 제목 옆에 상태 배지(`--st-error-*`)를 붙여 "이 구획은 확인되지
  않았다"를 훑어도 보이게 한다.
- 재현 절차:
  1. `/api/members` 만 500 으로 가로채고 `/api/invitations` 는 통과시킨다.
  2. `/settings/members` 를 연다.

---

### B-14
- 심각도: **P3**
- 영역: token
- 위치: 전 화면 · 뷰포트 1440px
- 현상: 포커스 링 색이 두 가지다 — 전역 규칙은 `#4e8af7`(파랑, globals.css:189)인데
  우하단 어시스턴트 버튼(`.asst-entry`)과 등록 스텝(`.step-i`)만 `--brand`(주황) 링을 쓴다.
  실측: `/today` 의 마지막 탭스톱만 `outline-color: rgb(228,72,18)`, 나머지 18개는
  `rgb(78,138,247)`. 사용자가 Tab 을 누르며 이동할 때 링 색이 한 번 바뀐다.
  ⚠️ 이 두 자리는 대비는 통과한다(주황 링이 `--paper` 위 3.76:1).
- 기준: `web/app/globals.css:189` 가 전역 포커스 표시를 한 값으로 선언하고 있다는 사실
  (그 외에 "링은 한 색이어야 한다"는 명문 규정은 없어서 P3 로 둔다)
- 증거: `out/B-interact.json → routes[].controls[].focusChanged`
  (`.asst-entry` = `outline: none -> 2px solid rgb(228, 72, 18)`, 그 외 = `rgb(78, 138, 247)`) ·
  `out/B-disabled.json → routes[].ring[].outlineColor`
- 수정 제안: 링 색을 토큰 하나로 모으고 예외를 없앤다(B-01 을 고칠 때 함께).
- 재현 절차:
  1. `/today` 에서 Tab 을 19번 눌러 마지막 스톱(어시스턴트 버튼)까지 간다.
  2. 각 스톱의 `outline-color` 를 기록한다.

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| SSR 13화면(`/today`·`/store/*`·`/settings/stores` 등)의 **오류·차단 상태** | 이 화면들은 서버 컴포넌트가 백엔드를 직접 부른다(`out/B-map-routes.json` 의 `apiReqs: []`). 브라우저의 `page.route()` 로는 그 호출에 닿을 수 없다 | 백엔드(127.0.0.1:8200)를 잠깐 내리거나 특정 엔드포인트만 500 을 내는 프록시를 세워 다시 열기. 그때 `app/error.tsx`(`.error-boundary`)가 실제로 뜨는지도 함께 확인해야 한다 |
| **라우트 전환 중 로딩 표시** | `web/app/` 에 `loading.tsx` 가 **0개**, `<Suspense>` 사용도 **0건**이라 확인할 대상이 없다. RSC 요청(`?_rsc=`)을 지연시키면 이전 화면이 그대로 멈춰 있는 것까지는 봤으나, "얼마나 오래 멈춰 있으면 문제인가"의 기준이 없어 지적으로 올리지 않았다 | 전환 지연 허용치에 대한 합의 |
| `app/error.tsx` · `not-found.tsx` · `global-error.tsx` 렌더 | 사용자 조작으로 도달시키지 못했다(잘못된 id 로 접근해도 서버가 정상 응답을 준다) | 실제 예외를 던지는 경로 또는 존재하지 않는 라우트 목록 |
| **자료가 1건뿐인 목록** | 시연 시드가 대부분 0건 아니면 3건 이상이라 "정확히 1건"을 만들지 못했다 | 시드에 1건짜리 매장 하나 |
| `/store/margin`·`/store/inventory` 등 **SSR 화면의 빈 상태** | 매장을 바꿔도 12개 매장 전부에 자료가 있어 0건을 만들지 못했다(`/store/margin` 은 해운대점도 2,251자) | 자료가 전혀 없는 매장 하나 또는 날짜 파라미터. ⚠️ BRIEF 의 힌트와 달리 이 화면들은 `searchParams` 를 **읽지 않는다** — 매장은 `storeos_store` 쿠키, 날짜는 서버가 정한다 |
| `/ops/schedule` 의 `/api/assignable-members` **500 이 아무 신호도 내지 않는 것**이 결함인지 | 주입은 확실히 걸렸는데(`out/B-inject-err500.json → rows[2].badDelta = ["500 /api/assignable-members?…"]`) 본문이 정상과 **443자로 동일**하다. 이 API 가 먹이는 것은 "초안 배정" 단계인데, 그 단계는 근무 주기가 있어야 도달하므로 지금은 화면에 없다 — 그래서 "조용히 삼킨다"인지 "지금은 안 쓰는 자료라 표시할 것이 없다"인지 가르지 못했다 | 근무 주기가 있는 매장(초안 단계가 보이는 상태)에서 같은 주입을 반복 |
| 실제 터치 기기에서의 조작 상태 | Chromium 데스크톱만 사용 | PoS 패널 실기 |

---

## 범위 밖 관찰

- `/work`(직원 표면, 범위 밖)은 `out/warm.json` 기준 200 이지만 상태 실험 대상에 넣지 않았다.
- `.pos-content` 는 `overflow-x: hidden` + `overflow-y: auto` 다. **세로**로 잃는 양은
  정상적으로 스크롤되므로 결함이 아니다(계측기에서 제외했다). 잘림으로 센 것은 **가로**뿐이다.
- `/settings/consents` 는 정상 상태 본문이 8,194자로 잰 화면 중 가장 길다. 주체 식별자가
  `주체: 00000000-0000-4000-8000-0000000000a1` 처럼 원본 UUID 로 노출된다 —
  상태 문제는 아니라 지적으로 올리지 않았으나 text 담당이 볼 만하다
  (`out/B-msgstyle.json → rows[4].states.delay.…` 이후 본문, `out/B-inject-delay.json` 의 `finalText`).
