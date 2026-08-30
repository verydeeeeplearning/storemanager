# E — 모션(motion) / 체감 성능(perf)

## 확인한 것

- 브라우저: Chromium (Playwright), 뷰포트 **1440×900**, 로그인 세션 `out/owner.json`
- 연 화면(18): `/login` `/today` `/cases/<id>` `/notifications/approvals` `/ops` `/ops/schedule`
  `/ops/attendance` `/store` `/store/margin` `/store/inventory` `/store/incidents` `/store/grants`
  `/store/inquiries` `/onboarding` `/settings` `/settings/policy` `/settings/billing` `/settings/members`
- 조건 주입: `/api/**` 지연 6초·20초 · 이동(문서) 요청 지연 6초 · 웹폰트 차단 ·
  CDP 3G(지연 300ms / 400kbps) · `reducedMotion: 'reduce'` 컨텍스트
- 🔒 **환경 교차 확인**: 내가 돌린 무지연 실행에서도 콘솔 오류 0건 · 4xx/5xx 0건이었고
  (`E-motion.mjs` 마지막 두 줄), 이는 공용 기준선 `out/CTRL-summary.json`
  (`/today`·`/store`·`/settings/policy` 모두 `consoleErrors:0`, `http4xx5xx:[]`)과 일치한다.
  아래 지적들은 **깨진 환경이 아니라 정상 상태에서 나온 것**이다.
- 🔒 레포 소스는 **한 파일도 수정하지 않았다**(`web/app/globals.css` mtime 10:23 — 내 첫 실행은 11:00).
  쓴 파일은 전부 `test-results-designreview/` 안이다.

### 만든 산출물

| 파일 | 무엇 |
|---|---|
| `out/E-transitions.json` | globals.css 의 전환/애니메이션 값 인벤토리 (+`E-transitions-control.json` 양성 대조) |
| `out/E-motion.json` | 화면별 렌더된 모션 요소 · CSSOM 상태 규칙 |
| `out/E-active.json` | 8화면 92개 조작 요소의 rest/hover/press computed style (+양성 대조) |
| `out/E-reduced-motion.json` | 기본 vs reduce 두 컨텍스트 대조 |
| `out/E-progress.json` | 지연 주입 시 화면이 보여 주는 것 (A 클라이언트fetch · B 이동 · C 20초 · D) |
| `out/E-pending.json` | (탐침 실패 기록 — 아래 §확인하지 못한 것) |
| `out/E-cls.json` | 8화면 layout-shift 엔트리 + 블록 좌표 시계열 (+양성 대조) |
| `out/E-jump.json` | 로딩→완료에서 컨트롤이 뷰포트를 벗어나는가 |
| `out/E-perf2.json` | 로딩→완료 기하 · 폰트 · 이미지 |
| `out/E-throttle.json` | 3G 첫 화면 타임라인 |
| `out/E-disabled.json` | 실제 비활성 버튼 렌더 (+이미지 양성 대조) |
| `out/E-loading-lines.json` | 정지한 로딩 한 줄의 실제 개수·위치 (주석 제거 후, 범위 분류 포함) |
| `out/E-panel.json` | `.pos-detail` 전환 탐침(재현 실패 기록) |
| `out/shots/E-*.png` | 스크린샷 30장 (3G 시점 캡처는 실패 — 아래 §확인하지 못한 것) |
| `lib/E-*.mjs` | 위 산출물을 만든 스크립트 |

### 🔒 내 계측기의 양성 대조 (먼저 기록한다)

1. **CSSOM 스캐너가 한 번 통째로 거짓말했다.** 첫 판은 `if (r.cssRules) { walk; continue; }`
   였는데 Chrome 의 `CSSStyleRule` 도 (중첩 지원 때문에) `.cssRules` 를 가진다 —
   그래서 823개 규칙을 전부 삼키고 `total=0 · hover=0 · active=0` 을 냈다.
   양성 대조(`.__probe__:active` 주입 → 스캐너가 세는가)가 이것을 잡았다.
   고친 뒤 `activeBefore=0 · activeAfter=1 · detected=true`.
   증거: `out/E-active.json → positiveControl`
2. **layout-shift 관측기**: `/today` 에서 `body` 맨 앞에 220px 블록을 주입하니
   `shiftsBefore=0 → shiftsAfter=1`(v=0.1528, source `div.pos-shell` 0→220). `detected=true`.
   증거: `out/E-cls.json → positiveControl`
3. **`<img>` 0건**: data URI `<img>` 하나를 주입하니 `before=0 → after=1`, `detected=true`.
   증거: `out/E-disabled.json → imagePositiveControl`
4. **reduce 컨텍스트**: reduce 쪽 `transitionDuration` 이 `1e-05s` 로 떨어진다 —
   그 값은 `globals.css:673` 의 `transition-duration:.01ms !important` 에서만 나온다.
5. 전환 인벤토리: `nonEmpty=true` · 없는 값 `9.99s` 는 `found=false`.
   증거: `out/E-transitions-control.json`

---

## 지적

### E-01
- 심각도: **P1**
- 영역: motion
- 위치: 전 화면 · `web/app/globals.css`(적용 규칙 823건 중 `:active` 0건) · 뷰포트 1440px · Chromium
- 현상: **누름 상태(`:active`) 규칙이 제품 전체에 0건이다.** 8개 화면에서 조작 요소 **92개**를
  눌러(`mouse.down`) 눌린 직후와 0.18초 뒤의 computed style 을 rest/hover 와 대조했는데
  `backgroundColor · color · borderColor · transform · opacity · boxShadow · outlineWidth ·
  filter · scale` 중 **변한 것이 0개**였다(92/92). 반면 `:hover` 규칙은 13건 있다 —
  포인터 피드백 전량이 hover 에 얹혀 있고, 누름에는 아무것도 없다.
- 기준: `globals.css:49` — *"🔒 hover 전용 기능을 만들지 않는다 — 터치 패널에는 hover 가 없다."*
  주력 플랫폼이 PoS 터치 패널이라고 토큰이 선언하는데(`--touch-min:48px` `--touch-cta:56px`,
  globals.css:50-51), hover 가 없는 그 패널에서는 버튼을 눌러도 **다음 화면이 그려질 때까지
  화면이 한 픽셀도 변하지 않는다.** E-02 와 겹치면 "안 눌렸나?" 하고 다시 누르게 된다.
- 증거:
  - `out/E-active.json → positiveControl` : `activeBefore:0` · `detected:true`(계측 생존) ·
    `totalRules:823` · `hoverRules` 13건 전문
  - `out/E-active.json → routes[*]` : `noPressFeedback` 이 `probeCount` 와 **전부 동일** —
    `/today` 12/12 · `/notifications/approvals` 12/12 · `/ops` 12/12 · `/store` 12/12 ·
    `/store/margin` 11/11 · `/onboarding` 12/12 · `/settings` 12/12 · `/settings/billing` 9/9
  - `out/E-progress.json → B_serverNav.pressFeedback` : 레일 링크 `/ops` 를 누른 순간 실측 —
    rest `{bg:"rgba(255,255,255,0.62)", color:"rgb(28,24,21)", opacity:"1"}` → pressed **완전 동일**, `changed:false`
- 수정 제안: 조작 요소에 눌린 모양을 준다 — 면을 한 단 어둡게(`--brand-dark` 계열) 하거나
  1~2px 눌러 앉힌다. hover 로만 만든 13개 규칙에는 같은 값의 `:active` 짝을 붙인다.
- 재현 절차:
  1. `node test-results-designreview/lib/E-active.mjs`
  2. 콘솔 첫 줄 `POSITIVE CONTROL … detected:true` 확인(계측이 살아 있다는 뜻)
  3. `out/E-active.json` 의 `routes[*].probes[*].pressChangedSettled` 가 전부 `[]` 인지 확인

### E-02
- 심각도: **P1**
- 영역: perf(체감) / motion
- 위치: `/today` 에서 레일 `/ops` 클릭 · 뷰포트 1440px · Chromium
- 현상: 이 앱은 대부분의 화면을 서버에서 렌더한다(실측: `/today`·`/ops`·`/store/margin` 은
  클라이언트 `/api/*` 호출이 **0건**, 문서 요청 하나뿐). 그 이동 요청에 6초 지연을 주입하고
  레일 링크를 눌렀더니 **클릭 후 200 / 1,500 / 4,000 / 5,800ms 네 시점 모두 화면이 `/today` 그대로**였고
  본문 글자 수도 그대로, **움직이는 요소 0 · `role=status` 0 · `aria-busy` 0 · `progressbar` 0**.
  6초 동안 사용자에게 도착한 신호가 **하나도 없다**(누른 표시조차 없다 — E-01).
  `web/app` 아래 `loading.tsx` **0건** · `Suspense` **0건** · `template.tsx` **0건**이라
  이동에 붙는 로딩 UI 자체가 없다.
- 기준: 확정 기준(§2)에 로딩 UI 규정은 없다. 근거는 **제품 자신의 선언**이다 —
  `globals.css:1602-1604`: *"정지한 회색 한 줄은 '멈췄다'로도 읽히므로 … 진행률을
  지어내지 않으면서 살아 있음만 보인다."* 그 기준이 어시스턴트 패널 한 곳에만 적용돼 있고
  **화면 이동에는 아무 표시가 없다.**
- 증거: `out/E-progress.json → B_serverNav`
  (`snaps[0..3].url` 전부 `/today`, `snaps[*].animated:[]`, `snaps[*].progressbars:[]`,
  `snaps[*].ariaBusy:[]`, `pressFeedback.changed:false`, `finalUrl:"/ops"`)
  · 스크린샷 `out/shots/E-slownav-after-click-5800ms.png`
  ⚠️ **그 스크린샷을 읽는 법**: 레일의 `운영` 에 옅은 배경이 있는데 그것은 클릭 인지가 아니라
  마우스가 그 자리에 얹혀 있어서 생긴 `:hover` 다(`.pos-nav a:hover { background: rgba(255,255,255,.62) }`).
  활성 표시(주황 면)는 5.8초 내내 **`오늘`** 에 그대로 있다. 터치라면 그 옅은 배경조차 없다.
  ⚠️ 같은 스냅의 `loadingText` 3건은 **로딩 표시가 아니다** — `/today` 브리핑의 내용 문구
  (`div.stat-k "자동 처리 중"` · `h3 "자동으로 처리 중"` · `p.briefing-empty "지금 처리 중인 일은 없습니다."`)라
  regex 에 걸린 것이다. 그 셋을 빼면 신호는 0 이다.
- 수정 제안: 링크를 누른 즉시 그 레일 항목을 활성/대기 모양으로 바꾸고(자리 유지),
  본문에는 자리를 미리 잡은 뼈대를 띄운다(제목·표 헤더는 그대로, 값 자리만 회색 막대).
- 재현 절차:
  1. `node test-results-designreview/lib/E-progress.mjs`
  2. `[B] 클릭 후 t=5800ms url /today` 가 찍히는지 확인

### E-03
- 심각도: **P1**
- 영역: perf(체감) / flow
- 위치: `http://localhost:3200/settings/policy` · 뷰포트 1440px · Chromium
- 현상: 로딩 중 화면에 **조작 가능한 `<select id="policy-feature">`(기능 선택)** 이 y=147 에 떠 있다
  (`disabled:false`). 데이터가 도착하면 그 위에 `PolicyMatrix` 표가 통째로 삽입되면서
  같은 컨트롤이 **y=1011 로 864px 내려가 뷰포트 밖으로 나간다**(뷰포트 900,
  `.pos-content` clientHeight 836). 로딩 중 그 드롭다운을 향해 손을 뻗던 사용자는
  손가락 아래에서 컨트롤이 사라지고 그 자리에는 표의 `자세히` 버튼과 행이 들어온다.
  🔒 **CLS 는 0 을 보고한다.** 로딩 갈래와 완료 갈래가 `<>` 안 **다른 위치의 다른 타입**으로
  그려져(`DelegationPolicySurface.tsx:263` vs `:283` — 로딩은 `<section className="content-grid">`,
  완료는 `<PolicyMatrix>`) React 가 노드를 버리고 새로 만든다. `layout-shift` 는 **같은 노드가
  움직여야** 엔트리를 내므로 이 점프에 대해 아무 말도 하지 않는다.
- 기준: 확정 기준(§2)의 PoS 터치 규칙 — `--touch-min:48px`(globals.css:50)은 "손가락이 닿는
  자리를 보장한다"는 규칙이다. 3초 뒤 그 자리에 **다른 기능의 컨트롤**이 오면 크기 보장은 의미가 없다.
  같은 화면의 `/notifications/approvals` 는 이 문제가 없다(`dy:0`) — 같은 제품 안의 불일치다.
- 증거: `out/E-jump.json → [0].pairs[0]`
  `{"control":"select#policy-feature …","loadingY":147,"loadingInViewport":true,
    "loadingDisabled":false,"loadedY":1011,"loadedInViewport":false,"dy":864,"leftViewport":true}`
  · 대조군 `out/E-jump.json → [1].pairs[0]` (`/notifications/approvals`, `dy:0`)
  · `out/E-perf2.json → loadingToLoaded[1].movedExisting` (6개 블록 전부 +864)
  · `out/E-perf2.json → loadingToLoaded[1].cls = 0`, `shifts = []` ← 표준 지표가 못 잡는다는 증거
  · 스크린샷 `out/shots/E-loadstate_settings_policy-loading.png` / `-loaded.png`
- 수정 제안: 로딩 중에도 표가 들어갈 자리를 먼저 잡아 두고(뼈대 행 10줄), 기능 선택 패널은
  표 **아래**의 최종 위치에 처음부터 그린다. 지금은 로딩 화면과 완료 화면이 서로 다른 화면이다.
- 재현 절차:
  1. `node test-results-designreview/lib/E-jump.mjs`
  2. `/settings/policy` 행의 `dy` 가 864, `leftViewport` 가 `true` 인지 확인

### E-04
- 심각도: **P2**
- 영역: motion
- 위치: `/notifications/approvals` (20초 지연 주입) · 뷰포트 1440px
- 현상: 20초 지연을 걸고 2 · 8 · 13 · 18초를 재니 **네 번 다 완전히 같은 화면**이었다 —
  `p.reg-hint role="status"` 의 `검토 대기 항목을 불러오는 중입니다.` 한 줄이 전부고,
  `progressbar` 0 · 움직이는 요소 0 · 본문 글자 수 153 고정(`distinctStates: 1`).
  10초를 넘긴 뒤에도 화면이 말하는 것이 2초 때와 **한 글자도 다르지 않다.**
  6초 지연에서도 같다(`/notifications/approvals`·`/settings/policy` 각 3시점 동일).
- 기준: `globals.css:1602-1604` 가 이 문제를 이미 진단하고 처방까지 적어 놓았다 —
  *"🔒 스피너가 아니라 문장이다 … 다만 정지한 회색 한 줄은 '멈췄다'로도 읽히므로 숨쉬는 점
  세 개를 붙인다 — 진행률을 지어내지 않으면서 살아 있음만 보인다."*
  그 처방(`.asst-pending::before` + `@keyframes asst-breathe`)은 **어시스턴트 패널 한 곳에만** 있다.
  같은 모양의 정지한 로딩 한 줄은 범위 안 화면에 **13곳 / 13개 컴포넌트**(11곳은 `role="status"`)
  있고, 그중 **살아 있음 표시가 붙은 것은 0곳**이다.
  (제품 전체 keyframe 은 `reg-pulse`·`asst-breathe` 둘뿐이고 각각 지도 검색 스켈레톤과
  어시스턴트 점에만 쓰인다 — `out/E-transitions.json → animationsUsed`)
- 증거: `out/E-progress.json → C_over10s`
  (`snaps` 4개 전부 `loadingText[0].text = "검토 대기 항목을 불러오는 중입니다."` ·
  `animatedCount:0` · `progressbars:[]` · `textLen:153` · `distinctStates:1` · `textChangedOverTime:false`)
  · `out/E-progress.json → A_clientFetch[0..1].snaps` (6초 지연, 각 3시점 동일)
  · `out/E-loading-lines.json → E04_loadingLines: 13`, `E04_components: 13`, `withRoleStatus: 11`,
    `hits[*]`(파일:줄 전부) · `excluded`(기능 미개통 안내 3건 · `[surface]` 전용 2건 ·
    직원 표면 5건을 왜 뺐는지) · `positiveControl`(주석 제거 동작 확인 + 없는 문구 0건)
  · 스크린샷 `out/shots/E-slow20s-approvals-18000ms.png`
- 수정 제안: 로딩 한 줄에도 어시스턴트와 같은 "숨쉬는 점"을 붙여 살아 있음을 보이고,
  10초를 넘기면 문장을 한 번 갈아 끼운다(예: *"평소보다 오래 걸리고 있습니다 — 계속 기다립니다"*).
- 재현 절차: `node test-results-designreview/lib/E-progress.mjs` → `[C]` 블록의 네 줄이 같은지 확인

### E-05
- 심각도: **P2**
- 영역: motion / token
- 위치: `web/app/globals.css` 전체
- 현상: **모션만 토큰이 없다.** `--dur*` `--ease*` `--motion*` 류 선언이 **0건**이다
  (색 `--st-*`, 타이포 `--t-*`, 간격 `--s-*`, 라운드 `--r-*` 는 전부 토큰인데 모션만 예외).
  지속시간이 **7종**인데 그중 셋(`.14s` · `.15s` · `.18s`)이 40ms 안에 몰려 있다 —
  스케일이 아니라 그때그때 적은 값이다.
  (나머지 넷은 성격이 다르다: `.01ms` 는 reduced-motion 리셋값, `0.2s` 는 스켈레톤
  `animation-delay`, `1.2s`·`1.4s` 는 반복 애니메이션. 즉 **조작 전환 값이 3종**이다.)
  이징은 `ease`(5) · `ease-in-out`(2) 둘뿐, `cubic-bezier` 는 0건이다.
- 기준: `globals.css:113-119` 가 스케일 규칙을 명시한다 —
  *"⚠️ 새 값이 필요하면 여기 단을 추가하고 이유를 적는다. **화면에 원시값을 쓰지 않는다**"*.
  타이포·간격·라운드는 그 규칙을 지켰고 모션만 지키지 않았다.
- 증거: `out/E-transitions.json`
  (`motionTokensDeclared: []` · `distinctDurations: 7` ·
  `durations` = `.01ms`×1 `.14s`×3 `.15s`×1 `.18s`×1 `0.2s`×1 `1.2s`×1 `1.4s`×1 ·
  `distinctEasings: 2` · `keyframes` = `reg-pulse`,`asst-breathe` ·
  `allTransitionDecls` 5건 · `allAnimationDecls` 5건 — 각 항목에 `web/app/globals.css:<줄>` 이 붙어 있다)
  · 양성 대조 `out/E-transitions-control.json`
- 수정 제안: `--motion-fast`(색·누름) · `--motion-base`(형태) 두 단으로 모아 `.14/.15/.18s` 를
  하나로 줄이고 이징도 한 값으로 고정한다.
- 재현 절차: `node test-results-designreview/lib/E-transitions.mjs`

### E-06
- 심각도: **P2**
- 영역: motion
- 위치: `/store`(`.hub-card`) · `/settings`·`/ops`(`.pos-nav a`) · `/notifications/approvals`(`.button`) · 뷰포트 1440px
- 현상: **hover 피드백이 요소마다 즉시/서서히로 갈린다.** `:hover` 규칙 13건 중 전환이 걸린 것은
  `.button` 계열 **3건뿐**(`color/background-color/border-color .14s ease`)이고,
  나머지 10건(`.nav a` · `.pos-nav a` · `.pos-detail-close` · `.pos-storepick-current` ·
  `.hub-card` · `.hub-card[data-unlocked=false]` · `.step-b` · `.asst-entry` · `.asst-close` ·
  `.asst-chips button`)은 **한 프레임에 튄다**.
  렌더된 화면에서 전환이 살아 있는 요소를 세면 `/today` 5개(전부 `a.button.secondary`) ·
  `/notifications/approvals` 6개 · `/store/margin` 7개인데 **`/ops`·`/store`·`/onboarding`·`/settings`
  는 0개**다 — 즉 네 화면에는 모션이 아예 없다.
- 기준: 일관성. 근거는 `globals.css:113-119` 의 스케일 원칙과 같다 — 같은 종류의 조작에
  값이 둘이면 사용자가 두 가지 물건으로 읽는다.
- 증거: `out/E-active.json → positiveControl.hoverRules` (13건 전문, 각 규칙의 `css` 포함)
  · `out/E-motion.json → routes[*].motion.transitioned`
  (`/today` 1종×5 · `/notifications/approvals` 2종 · `/ops` 0 · `/store` 0 · `/store/margin` 1종×7 ·
  `/onboarding` 0 · `/settings` 0)
  · `out/E-reduced-motion.json → live` (같은 목록을 기본/reduce 두 번 재서 교차 확인)
- 수정 제안: hover 로 색이 바뀌는 요소 전부에 같은 전환 값을 걸거나(권장) 전부 즉시로 통일한다.
  지금은 카드는 튀고 버튼은 흐른다.
- 재현 절차: `node test-results-designreview/lib/E-motion.mjs`

### E-07
- 심각도: **P2**
- 영역: motion / token
- 위치: `/settings/policy` 의 `선택한 정책을 다시 적용` · `/onboarding` 의 `매장 등록` · 뷰포트 1440px
  · `web/app/globals.css:358 · 399 · 725 · 862 · 881 · 1492 · 1578`
- 현상: **비활성 표시가 7가지고, 그중 둘은 "지금 처리 중" 커서를 쓴다.**
  실측한 비활성 버튼 둘이 서로 다른 언어를 쓴다 —
  `선택한 정책을 다시 적용` = `opacity 0.48 · cursor **wait**`,
  `매장 등록` = `opacity 0.5 · cursor default`.
  앞의 것은 `disabled={pending || !targetVersion}`(DelegationPolicySurface.tsx:437)이라
  **아무것도 처리 중이 아닐 때도**(이력 버전을 안 고른 상태) 시스템이 바쁘다는 커서를 보인다.
  소스에서 비활성 규칙을 전부 뽑으면 opacity 4종(`.48`/`.5`/`.55`/`.6`)에
  cursor 4종(`wait`/`progress`/`not-allowed`/`default`)이 섞여 있다:

  | 규칙 | opacity | cursor |
  |---|---|---|
  | `.button:disabled` (globals.css:358) | .48 | **wait** |
  | `.case-feature-link button:disabled` (:399) | .55 | default |
  | `.pos-storepick-current:disabled` (:725) | .6 | **progress** |
  | `.oauth-button:disabled` (:862) | .6 | default |
  | `.reg-cta:disabled` (:881) | .5 | default |
  | `.step-b:disabled` (:1492) | .5 | not-allowed |
  | `.asst-send:disabled` (:1578) | (면·글자색 교체) | default |

  게다가 **커서는 터치 패널에 없다.** PoS(globals.css:49 *"터치 패널에는 hover 가 없다"*)에서
  이 네 커서는 전부 사라지고 남는 신호는 흐림 하나뿐이라, "처리 중"과 "조건이 안 됨"이
  같은 모양이 된다.
- 기준: `globals.css:113-119` (원시값 금지·단을 추가하고 이유를 적는다) + `globals.css:49`
  (터치 패널 전제). 상태 의미색 규칙(`globals.css:38-41` — *"상태 의미색은 브랜드와 절대 혼용하지
  않는다 … 여기에 브랜드 값이 들어가면 두 의미가 같아져 둘 다 의미를 잃는다"*)과 같은 논리다.
- 증거: `out/E-disabled.json → disabledButtons`
  (`/settings/policy` → `{"text":"선택한 정책을 다시 적용","disabled":true,"opacity":"0.48","cursor":"wait"}` ·
  `/onboarding` → `{"text":"매장 등록","disabled":true,"opacity":"0.5","cursor":"default"}` ·
  같은 파일의 `enabledSample` 이 `opacity:"1", cursor:"pointer"` 대조군)
- 수정 제안: 비활성을 두 뜻으로 갈라 각각 하나의 모양을 준다 —
  ①처리 중 = 라벨을 진행형으로 바꾼다(이 패턴은 이미 제품 안에 있다:
  `저장 중…` `DelegationPolicySurface.tsx:422` · `ManagerCaseDetailSurface.tsx:518`,
  `보내는 중…` `LoginForm.tsx:43`)
  ②조건 미충족 = 흐림 한 단 + `cursor:default`, 그리고 **왜 못 누르는지 옆에 한 줄**.
  `cursor:wait`/`progress` 는 실제로 요청이 도는 동안에만 쓴다.
- 재현 절차:
  1. `node test-results-designreview/lib/E-disabled.mjs`
  2. `/settings/policy` 를 열고 아무것도 조작하지 않은 상태에서 `선택한 정책을 다시 적용` 위에 커서를 올린다

### E-08
- 심각도: **P2**
- 영역: perf
- 위치: `/today` (웹폰트 차단 vs 정상) · 뷰포트 1440px · `web/app/layout.tsx:26-38`
- 현상: 웹폰트가 **2,057,688 바이트(2.06MB) 단일 woff2** 이고 `unicode-range` 서브셋이 **없다**
  (`@font-face` 의 `unicodeRange` 가 빈 문자열). `display: swap` 이라 폰트가 도착하는 순간
  글자 모양이 한 번 바뀐다 — 실측하면 상단바 `h1`("오늘")과 그 아래 부제 `p` 의 폭이
  **181.5px ↔ 197.2px (+15.7px, +8.7%)** 로 달라진다.
  3G(300ms/400kbps)로 묶으면 **35초까지도 `document.fonts.status` 가 `loading`** 이었다
  (2.06MB ÷ 400kbps ≈ 41초). 그 시간 내내 대체 서체로 읽다가 마지막에 다시 조판된다.
  🔒 완화 요인 두 가지도 실측했다 — ①세로 리플로우는 **없다**(`docH` 900→900,
  `.pos-content` scrollHeight 1169→1169, 모든 요소 `dy:0`) ②대체 서체(Malgun Gothic)로도
  화면은 읽힌다(`out/shots/E-font-blocked-today.png`). 그래서 P1 이 아니라 P2 다.
  ⚠️ Next 가 만든 metric-adjust 대체면은 `local("Arial")` 에 `sizeAdjust:101.55%`·
  `ascentOverride:93.76%` 인데 **Arial 에는 한글이 없다** — 이 제품 글자의 100%가 한글이므로
  그 보정은 실제로 쓰이지 않는다. 위 +15.7px 이 그 증거다(보정이 들었다면 0 에 가까웠을 것).
- 기준: 확정 기준(§2)에 폰트 규정은 없다. 근거는 `layout.tsx:20-22` 의 제품 자신의 선언이다 —
  *"⚠️ 파일은 레포에 커밋한다(2.06MB) … CDN 을 참조하면 시연장 네트워크가 조판을 좌우한다"*.
  파일을 레포에 넣어도 **네트워크로 내려받는 것은 같으므로**, 시연장 회선이 느리면 조판은
  여전히 네트워크가 좌우한다. 근거 기준이 제품 주석이라 P1 을 붙이지 않는다.
- 증거: `out/E-perf2.json → fonts.networkRequests[0]`
  `{"url":"/_next/static/media/PretendardVariable-s.p.…woff2","status":200,"size":"2057688"}`
  · `out/E-perf2.json → fonts.faces` (`display:"swap"`, `unicodeRange:""`,
  `"pretendard Fallback"` = `local("Arial")` + `sizeAdjust 101.55%`)
  · `out/E-perf2.json → fontReflow.rows` (`h1` dw **15.7** / dh 0 / dy 0 · `p` dw **15.7**)
  · `out/E-perf2.json → fontReflow.docH [900,900]`, `contentH [1169,1169]`
  · `out/E-throttle.json → routes[0].timeline[*].fontStatus` = 1s 는 `loaded`
    (같은 스냅의 `cssApplied:false`·`styleSheets:0` — 아직 `@font-face` 자체가 등록되기 전이다),
    **2.5s 부터 35s 까지 전부 `loading`**. `/login` 도 동일하다.
  · 디스크 파일: `web/app/fonts/PretendardVariable.woff2` 2,057,688 바이트
- 수정 제안: 한글 상용 영역과 라틴을 `unicode-range` 로 갈라 두세 조각으로 나눠, 첫 화면에
  필요한 조각만 먼저 오게 한다. 그러면 swap 창이 짧아지고 재조판이 눈에 덜 띈다.
- 재현 절차:
  1. `node test-results-designreview/lib/E-perf2.mjs` → `[b]`·`[b2]` 블록
  2. `node test-results-designreview/lib/E-throttle.mjs` → `폰트 loading` 이 35초까지 유지되는지 확인

### E-09
- 심각도: **P3**
- 영역: token
- 위치: `web/app/globals.css:185`
- 현상: `body` 의 폰트 스택이 **10항목이고 뒤 3개는 도달 불가**다. 실측 계산값:
  `pretendard, "pretendard Fallback", "Noto Sans KR", "Apple SD Gothic Neo", "Malgun Gothic",
  sans-serif, "Noto Sans KR", "Apple SD Gothic Neo", Arial, sans-serif`.
  `--font-pretendard`(next/font 가 만든 값)가 이미 대체 4종 + `sans-serif` 로 끝나는데
  `globals.css:185` 가 그 뒤에 `"Noto Sans KR", "Apple SD Gothic Neo", Arial, sans-serif` 를
  한 번 더 붙였다. 6번째 `sans-serif` 에서 항상 해소되므로 7~10번째는 영원히 안 쓰인다.
  (한글 커버리지 자체는 **문제없다** — `Noto Sans KR`·`Apple SD Gothic Neo`·`Malgun Gothic` 이
  대체 사슬 앞쪽에 있다.)
- 기준: 근거 기준 없음 — 그래서 P3 이다. 실제 렌더 결함이 아니라 중복이다.
- 증거: `out/E-perf2.json → fonts.bodyStack` · `fonts.fontVarSet`
- 수정 제안: `globals.css:185` 를 `font-family: var(--font-pretendard);` 한 항목으로 줄인다
  (대체는 이미 `layout.tsx:36` 의 `fallback` 이 넣는다).
- 재현 절차: `node test-results-designreview/lib/E-perf2.mjs` → `body stack:` 출력 확인

---

## 통과한 것 (지적 아님 — 확인했으므로 기록해 둔다)

### ① `prefers-reduced-motion` 은 실제로 듣는다 ✅
기본/reduce 두 컨텍스트를 각각 열어 7개 화면의 computed style 을 대조했다. **덮이지 않은 모션 0건.**

| 모션 | 기본 | reduce | 덮은 규칙 |
|---|---|---|---|
| `.reg-skeleton-bar` | `reg-pulse 1.4s` | `none` | globals.css:1300 |
| `.asst-pending::before` | `asst-breathe 1.2s` | `none` | globals.css:1610 |
| `.asst-evi-caret` | `0.15s` | `1e-05s` | globals.css:1652 + 673 |
| `.button` | `0.14s ×3` | `1e-05s` | globals.css:673 |
| `.toggle::after` | `0.18s` | `1e-05s` | globals.css:673 |
| `html` `scroll-behavior` | — | `auto` | globals.css:673 |

- 증거: `out/E-reduced-motion.json → injectedUncovered: []` · `liveUncovered: []`
- JS 모션이 **0건**이라 미디어쿼리를 우회하는 경로가 없다
  (`requestAnimationFrame` 0 · `.animate(` 0 · `behavior:'smooth'` 0 — `web/app`·`web/components`·`web/lib` 전수).
- ⚠️ **구조적 위험은 남는다(지적으로 올리지 않는다).** `globals.css:673` 의 전역 블록은
  `transition-duration` 만 리셋하고 **`animation` 은 건드리지 않는다.** 지금 결과가 맞는 이유는
  keyframe 이 2개뿐이고 둘 다 개별 블록으로 따로 막았기 때문이다. keyframe 을 하나 더
  만들면서 개별 블록을 빠뜨리면 조용히 새어 나간다. 지금 화면에서 재현되는 결함이 아니므로
  §4 규칙 1 에 따라 지적으로 세지 않는다.

### ② 레이아웃 시프트는 0 이다 ✅
8개 화면에서 `layout-shift` 엔트리 **0건**, CLS **0**. 250 / 700 / 1,500 / 3,000ms 네 시점의
블록 좌표(`.pos-shell` `.pos-rail` `.pos-content` `.pos-topbar` `main` `h1` `.panel` `table` 등)도
**모두 불변**이고 본문 글자 수도 첫 시점부터 최종값이다(`/today` 887 · `/store/margin` 2394 ·
`/notifications/approvals` 1204 …) — 서버가 완성된 화면을 한 번에 보낸다.
- 증거: `out/E-cls.json → routes[*].cls = 0`, `shiftCount = 0`, `moved = []`
  · 양성 대조 `positiveControl.detected = true` (주입한 220px 블록을 v=0.1528 로 잡았다)
- 🔒 다만 **CLS 0 이 "안 밀렸다"를 뜻하지는 않는다** — E-03 이 정확히 그 사각지대다.

### ③ 이미지 때문에 밀리는 자리는 없다 ✅
`/today` `/store` `/onboarding` `/settings` `/login` 에 `<img>` 가 **0건**이다
(아이콘은 전부 인라인 `<svg>` 10~20개, `background-image` 는 `/login` 에 1건).
자리를 잡아야 할 래스터 이미지 자체가 없다.
- 증거: `out/E-perf2.json → images[*]` (`imgs: []`, `svgCount` 10/20/10/18/3)
  · 양성 대조 `out/E-disabled.json → imagePositiveControl.detected = true`
  (0건이 계측 탓이 아님을 확인했다)

### ④ 3G 에서 흰 화면이 아니다 ✅
3G(300ms/400kbps)에서 **t=1,000ms 에 이미 셸과 본문 텍스트 845자가 DOM 에 있다**
(`shellVisible:true`, 보이는 요소 92개). 서버가 HTML 을 통째로 보내는 구조라
"흰 화면 → 한꺼번에 등장"이 아니라 "글자가 먼저, 스타일이 뒤에" 순서다.
- 증거: `out/E-throttle.json → routes[0].timeline[0]`
- ⚠️ **t=1,000ms 의 무스타일 상태(`cssApplied:false`, `styleSheets:0`, 레일 배경 투명,
  글꼴 Times New Roman)는 dev 전용 아티팩트다** — Next dev 는 CSS 를 JS 청크로 주입하고
  프로덕션은 `<head>` 의 `<link>` 로 렌더 블로킹한다. 그래서 지적으로 세지 않는다.

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| `.pos-detail` 전체화면 상세 패널이 열릴 때의 전환 | `/settings/policy` 와 `/cases/1b2a7533-…` 두 곳에서 `.pos-detail` 이 DOM 에 없었다(`AppShell.tsx:114` 의 `hasDetail` 이 false). CSS 상 `display:none→flex`(globals.css:694)라 전환이 불가능하지만 **재현하지 못했으므로 지적으로 올리지 않는다**. 기록: `out/E-panel.json` | `hasDetail` 이 참이 되는 케이스 id 하나 |
| `/today` 의 `자동으로 처리 중` 이 실제로 도는 동안의 표시 | 지금 `in_progress_items` 가 **0건**이라 빈 상태(`지금 처리 중인 일은 없습니다.`)만 봤다. `BriefingBoard.tsx:222` 는 진행 목록을 그냥 행으로 그린다 — 진행률·단계 표시는 코드에 없다 | 실행 중인 `graph_run` 이 있는 시드 |
| `.reg-skeleton-bar` 가 실제로 도는 화면(지도 검색) | 등록 흐름은 **쓰기**라 누르지 않았다. 대신 클래스를 주입해 CSS 적용 여부만 확인했고 그 사실을 `out/E-reduced-motion.json → injected[*].how` 에 표시했다 | 쓰기를 허용하는 별도 세션 |
| 제출(쓰기) 버튼의 대기 표시 실측 | 승인·반려·저장 버튼은 시연 DB 를 바꾸므로 누르지 않았다. 읽기 전용 대체 버튼(`안전하게 새로고침`)은 범위 안 화면에 렌더되지 않았다(`LiveFeatureSurface` 는 범위 밖 `[surface]` 전용). 실패 기록: `out/E-pending.json` | 롤백 가능한 DB 또는 쓰기 허용 |
| 프로덕션 빌드의 로딩 타이밍·FOUC | dev 서버만 떠 있다(BRIEF §1-1: 새로 띄우지 않는다). 이 보고서의 시간 수치는 전부 **dev 실측**이고 등급 근거로 쓰지 않았다 | `next build` 산출물 |
| 3G 시점 스크린샷 | Playwright 의 `screenshot()` 은 `document.fonts.ready` 를 기다리는데 2.06MB 폰트가 3G 에서 안 끝나 캡처가 매번 타임아웃했다(8초 대기 후 skip). **그 실패 자체가 E-08 의 방증**이라 회피하지 않고 기록만 남겼다 — 수치는 `out/E-throttle.json → timeline` 에 있다 | 폰트를 미리 캐시한 컨텍스트 또는 CDP 직접 캡처 |
| 터치 디바이스 에뮬레이션에서의 `:active` | 킷의 `open()` 이 `hasTouch` 를 노출하지 않는다. 다만 `:active` 규칙이 **0건**이므로 입력 방식과 무관하게 결론은 같다(E-01) | `hasTouch:true` 컨텍스트 옵션 |

## 범위 밖 관찰
- `/work` (직원 표면, 범위 밖): 레일 링크 지연 실험 중 스쳐 지나갔을 뿐 별도로 재지 않았다. 관찰 없음.
- `[surface]` 구 프로토타입(범위 밖): `LiveFeatureSurface` 가 이쪽 전용이라 `안전하게 새로고침`
  버튼이 범위 안 화면에는 없다는 사실만 확인했다. 그 화면 자체는 평가하지 않았다.

---

**요약: P0 0 · P1 3 · P2 5 · P3 1**
