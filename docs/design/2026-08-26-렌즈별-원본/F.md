> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# F — 토큰·컴포넌트 (token)

## 확인한 것

**뷰포트 / 브라우저**: 1440×900 · 1680×900 · Chromium (킷 `open()`, 로그인 상태 `out/owner.json`)

**연 화면**: `/today` `/store` `/ops` `/settings/policy` `/settings/members` `/settings/account` `/settings/billing` `/notifications` `/notifications/approvals` `/store/margin` `/ops/tasks` `/ops/attendance` `/onboarding` `/support`
콘솔 오류 0건 · 4xx/5xx 응답 0건 (`out/F-measure.json → console, bad`).

**만든 산출물**

| 파일 | 무엇 |
|---|---|
| `out/F-scale.json` | `:root` 4블록의 선언 64개를 축별로 분류 + 선언되지 않은 축(굵기·전환) |
| `out/F-token-usage.json` | 스케일 토큰별 `var()` 참조 횟수 + 양성 대조 |
| `out/F-components.json` | 공용 컴포넌트 100개 export 와 사용처 |
| `out/F-hardcoded.json` | 하드코딩 색·간격 위치(파일:라인)와 래칫 실제값 대조 |
| `out/F-oneoffs.json` | 프리미티브별 `jsxUsers` vs `handWrittenSites` |
| `out/F-duplicate-vocab.json` | 같은 키가 여러 파일에 있는 라벨 표 |
| `out/F-icon-titles.json` | 스프라이트 `<symbol>` 36개의 `<title>`·사용 여부·원본 대조 |
| `out/F-measure.json` | 그리드 트랙·터치 높이·렌더된 굵기 (라이브) |
| `out/F-button-heights.json` | `.button` A/B (36개 실측) |
| `out/F-focus-role.json` | 포커스 링이 칠해지는 면 · 역할 라벨 문맥 |
| `out/F-contrast.json` | 하드코딩 색의 대비 수치 + 양성 대조 |
| `out/F-dead-css.json` | 소비자 0인 규칙이 래칫 예산을 먹는 양 |

**다크모드 — 지원 안 함으로 확인됨.** `globals.css` 1,685줄에 `prefers-color-scheme` 0건. 지적 없음.

**기존 래칫은 지금 실제로 막고 있다.** `design-tokens.test.ts` 의 상한과 실제값을 **같은 정규식**으로 대조했다 (`out/F-hardcoded.json → ratchet`):

| 축 | 실제 | 상한 | 여유 |
|---|---|---|---|
| `font-size` | 64 | 64 | **0** |
| `border-radius` | 11 | 11 | **0** |
| 간격 | 159 | 161 | 2 |

상한이 실제보다 크지 않으므로 *"센서가 아무것도 막지 않는다"* 는 사실이 아니다. 아래 지적은 전부 **그 세 축 밖**에서 나온 것이다.

**0으로 확인된 것 (양성 대조 포함)**
- tsx 인라인 `style={{…}}` 안의 색·px 리터럴 **0건**. 양성 대조: `style={{` 자체는 11곳 존재하며 전부 `var()`·계산값(`out/F-hardcoded.json → counts.inlineStyleColor / inlineStylePx`).
- 화면에 박아 넣은 일회용 `<svg>` **0건** — `<svg` 는 `BrandMark.tsx`·`Icon.tsx` 두 곳뿐(둘 다 스프라이트 참조용).
- `web/` 의 CSS 파일은 `globals.css` **하나**. CSS 모듈·별도 스타일시트 없음.
- 스케일 토큰 참조 계측 양성 대조: `--no-such-token`=0, `--ink`=44 (`out/F-token-usage.json → positiveControl`).
- 대비 계산기 양성 대조: 검정/흰 21, 흰/흰 1, BI GREEN/흰 3.61 (`out/F-contrast.json → positiveControl`).

**증거 자기검증**: 아래 지적이 가리키는 `out/*.json` 경로와 수치를 프로그램으로 되읽어 대조했다 — `node test-results-designreview/lib/f-selfcheck.mjs` → **36/36 통과** (exit 0). 처음 실행에서 F-10 의 개수가 4가 아니라 5로 나와 본문을 고쳤다.

**내 계측이 처음에 틀렸다가 정정한 것 — 지적으로 내지 않았다**
- `.hub-card` 안의 `<a>` 가 15~18px 로 측정되지만 `.hub-card a::after { position:absolute; inset:0 }`(globals.css:976) 스트레치 링크라 **실제 타깃은 92px 카드**다. 터치 결함이 아니다.
- 고아 CSS 클래스 첫 계측 10건 중 4건(`state-badge--user`·`deep-state--gated`·`week-cell--*`)은 **조립된 클래스명**(`state-badge--${TONE[x]}`) 오탐이었다. 어간 검사를 더해 6건으로 정정했다.
- 아이콘 사용 첫 계측이 36/36 "안 쓰임" 이었는데 `<use href={`#ic-${name}`}>` 조립 탓이었다. 접두사를 떼고 다시 세어 1건으로 정정했다.

---

## 지적

### F-01
- 심각도: P1
- 영역: token
- 위치: `http://localhost:3200/today` `/store` `/ops` `/settings/policy` `/notifications/approvals` · 뷰포트 1440px·1680px · Chromium
- 현상: `.pos-content` 의 그리드 트랙은 프리셋대로 잡힌다(1440 → 2트랙, 1680 → 3트랙). 그런데 **직계 자식 전부가 `grid-column: 1 / -1`** 이다. 5화면 × 2뷰포트 = 10회 측정에서 `childrenSpanningFullWidth == childCount` 가 10/10. 즉 본문은 어느 프리셋에서도 **1컬럼**이고, 2·3컬럼 프리셋은 화면에 아무 일도 하지 않는다. 원인은 `data-span` 을 내보내는 유일한 생산자인 `Block` 프리미티브의 **JSX 사용처가 0건**이고, 같은 일을 하는 `.pos-cols`(globals.css:786) 도 tsx 소비자가 0건이라는 것이다.
- 기준: `--content-cols: 2` (globals.css:58 · ≤1199 → 1 · ≥1600 → 3), `.pos-content > [data-span='2']` (globals.css:783)
- 증거: `out/F-measure.json → viewports.1440./today.grid {contentColsVar:"2", trackCount:2, childCount:2, childrenSpanningFullWidth:2}` · `viewports.1680./store.grid {trackCount:3, childCount:2, childrenSpanningFullWidth:2}` · `out/F-oneoffs.json → primitives[0] {primitive:"Block", jsxUsers:0}` · `out/F-oneoffs.json → cssClassesWithNoTsxUser` 에 `"pos-cols"`
- 수정 제안: 본문 블록을 `Block`(=`data-span`)으로 감싸 화면마다 몇 칸을 쓸지 선언하게 하거나, 그럴 계획이 없다면 `--content-cols` 를 프리셋에서 내려라 — 지금은 "3컬럼 프리셋" 이라는 문서상 사실만 있고 화면에는 없다.
- 재현 절차:
  1. 1680×900 으로 `/store` 를 연다.
  2. DevTools 에서 `.pos-content` 의 `grid-template-columns` 를 본다 → 3트랙.
  3. 그 직계 자식들의 `grid-column` 을 본다 → 전부 `1 / -1`. 오른쪽 2/3 이 트랙만 있고 내용이 없다.

### F-02
- 심각도: P1
- 영역: token
- 위치: 전 화면 좌측 레일(매장 선택) · `http://localhost:3200/today`(링크 버튼) · `/settings/policy`(폼) · 뷰포트 1440px · Chromium
- 현상: `--touch-min: 48px` 을 선언해 놓고 **공용 조작 요소가 그 아래로 렌더된다.** CTA 36개를 재니 높이가 **40 / 46 / 48 / 56 네 종**이고 4개가 48px 미만이었다.
  - `.button` 기본이 `min-height: 46px` (globals.css:357) → `<button class="button">` 은 46px.
  - **`.button` 이 `display` 를 정하지 않는다.** 그래서 `<a class="button">` 은 기본 `display: inline` 이고 **`min-height` 가 통째로 무시**돼 40px 로 렌더된다 (`/today` 의 `자동화 범위 바꾸기`, 실측 `display:"inline"`·`minHeight:"46px"`·`h:40`).
  - `.pos-storepick-current` (매장 선택 — 모든 화면에 상시) `min-height: 44px` (globals.css:723), 실측 175×44.
  - `.field input / textarea / select` `min-height: 46px` (globals.css:567), 실측 46.
  - `.briefing-state .button` `min-height: 38px` (globals.css:268).
  일부 자리는 `min-height: var(--touch-min)` 으로 48을 지킨다(`.tbl-act .button` globals.css:1466) — 즉 **기본이 기준 미달이고 특정 자리만 덧대어 올리는** 모양이다.
- 기준: `--touch-min: 48px` (globals.css:50) — BRIEF §2 의 "24~47px = 자기 기준 위반" 구간이다(WCAG 24px 은 넘는다).
- 증거: `out/F-button-heights.json → summaryByElement {"a.button":{distinct:[40,48]}, "button.button":{distinct:[46,48]}}` · 같은 파일 `rows` 중 `display:"inline"` 항목 · `out/F-measure.json → viewports.1440./today.touchOffenders[0] {cls:"pos-storepick-current", w:175, h:44}` · `positiveControl {measuredElements:36}`
- 수정 제안: `.button` 이 `display: inline-flex; align-items: center; justify-content: center` 를 갖고 높이는 `var(--touch-min)` 을 쓰게 한다. 매장 선택·폼 입력칸도 같은 토큰으로 맞춘다 — 지금은 버튼이 링크냐 버튼이냐에 따라 6px 다르게 보인다.
- 재현 절차:
  1. 1440×900 으로 `/today` 를 연다.
  2. `자동화 범위 바꾸기` 를 검사한다 → `<a class="button secondary">`, 계산된 `display: inline`, `min-height: 46px`, 실제 높이 **40px**.
  3. `/settings/policy` 의 `새 정책 저장`(`<button class="button primary">`)과 나란히 보면 같은 클래스가 6px 다르다.

### F-03
- 심각도: P0
- 영역: token (a11y 결과 · D 와 겹칠 수 있음)
- 위치: 전 화면 좌측 레일 내비 · `http://localhost:3200/settings/policy` 로 확인 · 뷰포트 1440px · Chromium
- 현상: 포커스 링이 **팔레트에 없는 하드코딩 파랑** `#4e8af7` 이고(globals.css:189 · 978), 레일 위에서 대비가 **2.72:1** 이다. 실측: 링 `rgb(78,138,247)`, 그 뒤에 실제로 칠해진 면 `rgb(239,231,219)`(= `--rail-bg #efe7db`). `outline-offset: 3px` 이라 링은 요소 밖 = 레일 면 위에 그려진다. 종이(3.12:1)·패널(3.33:1) 위에서는 간신히 넘지만 **키보드 이동의 첫 구간인 레일에서 미달**이다.
- 기준: WCAG 2.2 AA 1.4.11 비텍스트 대비 3:1. 그리고 이 색은 `:root` 밖 색 리터럴 37건 중 하나로, 웜 뉴트럴 팔레트에 없는 냉색이다.
- 증거: `out/F-focus-role.json → focus["/settings/policy"] {outlineColor:"rgb(78, 138, 247)", outlineOffset:"3px", paintedBehind:{selector:"nav.pos-rail", bg:"rgb(239, 231, 219)"}}` · `out/F-contrast.json → rows[2] {v:2.72, need:3}` · `positiveControl {black_on_white:21, bi_green_on_white:3.61}`
- 수정 제안: 포커스 링 색을 토큰으로 올리고(`--focus-ring`), 레일 틴트 위에서도 3:1 을 넘는 값으로 정한다. 링 색이 한 곳에만 있으면 다음 팔레트 교체에서 같이 움직인다.
- 재현 절차:
  1. 1440×900 으로 `/settings/policy` 를 연다.
  2. Tab 을 눌러 좌측 레일의 `오늘` 항목에 포커스를 준다.
  3. 링 색(`#4e8af7`)과 레일 면(`#efe7db`)의 대비를 잰다 → 2.72:1.

### F-04
- 심각도: P1
- 영역: token / text
- 위치: `http://localhost:3200/settings/members` (한 화면 안에서) · `/notifications/approvals` · `/support` · 뷰포트 1440px · Chromium
- 현상: **같은 역할이 화면마다, 심지어 한 화면 안에서 다른 이름으로 불린다.** `/settings/members` 에서 명부 열은 `매니저`(td)인데 같은 화면 초대 폼의 선택지는 `매장 관리자`(option)다 — 둘 다 `store_manager`. `/notifications/approvals` 는 `매장 관리자`(dd), `/support` 는 `본사 · 고객지원`, 셸 좌측 하단은 늘 `ADMIN · 본사`.
  라벨 표가 **네 벌 + 하드코딩 하나**로 흩어져 있다:

  | 출처 | owner | store_manager | hq_admin | staff |
  |---|---|---|---|---|
  | `web/lib/role-label.ts:22` (자칭 단일 출처) | `ADMIN · 본사` | `매니저` | `ADMIN · 본사` | `직원` |
  | `web/lib/support-inquiry.ts:31` | `점주` | `매장 관리자` | `본사 · 고객지원` | `직원` |
  | `web/lib/approval-decision-context.ts:111` | `점주` | `매장 관리자` | `본사 관리자` | — |
  | `web/lib/redacted-summary.ts:63` | `점주가 작성` | `점장이 작성` | — | `직원이 작성` |
  | `web/components/MemberInvites.tsx:209` | — | `매장 관리자`(하드코딩 `<option>`) | — | — |

  `role-label.ts` 의 머리말은 이 브랜치에서 `owner` 를 `점주` 로 적으면 *"12개 매장을 보는 화면과 라벨이 어긋난다"* 고 못박는데, 다른 두 표가 정확히 `점주` 를 쓴다.
- 기준: `web/lib/role-label.ts:2` — *"역할 어휘의 **단일 출처** — 서버·클라이언트 양쪽에서 쓴다"*
- 증거: `out/F-focus-role.json → roles["/settings/members"].hits` (`{word:"매니저", where:"td."}` 와 `{word:"매장 관리자", where:"option."}` 가 같은 화면) · `roles["/notifications/approvals"].hits` (`{word:"매장 관리자", where:"dd."}`) · `roles["/support"].hits` (`{word:"본사 · 고객지원", where:"strong."}`) · `out/F-duplicate-vocab.json → diverged` 의 `owner`·`store_manager`·`hq_admin`·`staff` 항목
  ⚠️ 같은 파일의 `점주` 중 문장 속 표현(`…점주에게 직접 연락해 주세요`)은 역할 라벨이 아니므로 세지 않았다 — `hits[].where` 로 구별한다.
- 수정 제안: `store_manager` 를 부르는 이름 하나를 고르고(`매니저` 또는 `매장 관리자`) 모든 화면이 `ROLE_LABEL` 을 통해 그것만 쓰게 한다. `redacted-summary` 의 "…이 작성" 은 문장이므로 명사만 갈아 끼우면 된다.
- 재현 절차:
  1. `/settings/members` 를 연다.
  2. 명부 표의 역할 열을 본다 → `매니저`.
  3. 같은 화면의 초대 폼 역할 선택을 연다 → `매장 관리자`.

### F-05
- 심각도: P2
- 영역: token
- 위치: `web/app/globals.css` 전역 · 라이브 확인 `http://localhost:3200/today` 외 4화면 · 1440px
- 현상: 크기·간격·라운드·엘리베이션에는 스케일과 상한이 있는데 **글자 굵기 축만 둘 다 없다.** `globals.css` 의 `font-weight` 원시값이 **9종**(500·560·570·600·650·700·720·750·800)이고 라이브 5화면에서 **8종**이 실제로 렌더된다(가변 폰트 `PretendardVariable`, 축 `45 920` 이라 전부 서로 다르게 그려진다). 특히 `560`(5곳: `.briefing-heading h2`·`.login-card h2`·`.live-overview h2`·`.action-panel h2`·`.briefing-unavailable h2`)과 `570`(3곳: `.briefing-counts dd`·`.metric-value`·`.inspector-kpis dd`)은 28~32px 에서 사람 눈에 구별되지 않는 **두 개의 같은 단**이다. `720` 은 `.button` 한 곳에만 있다.
- 기준: `design-tokens.test.ts` 가 선언한 래칫 원칙 — *"스케일 밖 원시값 개수를 상한으로 못박는다"*. 그 상한은 `font-size`·`border-radius`·간격 셋뿐이고 굵기는 세지 않는다.
- 증거: `out/F-scale.json → undeclaredAxes.fontWeight {declaredToken:false, distinctValues:9, histogram:{500:4,560:5,570:3,600:28,650:7,700:77,720:1,750:4,800:5}}` · `out/F-measure.json → weights {400:436,500:5,560:2,600:86,650:5,700:122,720:23,800:15}` · `out/F-hardcoded.json → ratchet.axesNotRatcheted`
- 수정 제안: 굵기 3~4단(예: 본문 400 · 강조 600 · 제목 700 · 디스플레이 800)을 토큰으로 선언하고 560/570, 650/700, 720/750 처럼 겹치는 단을 합친다. 그리고 그 축을 래칫에 추가한다 — 안 그러면 다음 화면이 또 하나를 더한다.

### F-06
- 심각도: P2
- 영역: token
- 위치: `web/app/globals.css:122` · 소비 지점 `.briefing-heading h2`(:251) `.login-card h2`(:584) 등
- 현상: 선언된 타이포 7단의 **최상단 `--t-h1: 30px` 의 참조가 0건**이다. 그 자리를 원시값 `32px`(2건)·`28px`(6건)이 대신 쓰고 있다. 스케일이 있는데 제일 큰 글자만 스케일 밖에 있다.
  ⚠️ 이것이 조용한 이유: `design-tokens.test.ts` 의 *"스케일이 실제로 쓰인다"* 는 **묶음당 한 개 이상**만 요구한다(`used.length > 0`). 7단 중 6단이 쓰이면 나머지 한 단이 죽어도 초록이다.
- 기준: `design-tokens.test.ts:163` — *"안 쓰는 토큰은 다음 사람에게 **거짓 선택지**를 준다"*
- 증거: `out/F-token-usage.json → usage.typo {"--t-caption":66,"--t-sm":51,"--t-body":22,"--t-lead":9,"--t-h3":5,"--t-h2":3,"--t-h1":0}` · `deadTokens` · `positiveControl {"--no-such-token":0,"--ink":44}` · `out/F-hardcoded.json → histograms.fontSize {"28":6,"32":2}`
- 수정 제안: 28/32px 을 하나로 정해 `--t-h1` 값으로 삼고 그 8곳을 토큰으로 바꾼다. 단이 정말 필요 없으면 스케일에서 뺀다.

### F-07
- 심각도: P2
- 영역: token
- 위치: `web/app/globals.css:360` `:361` (그리고 `:root` 밖 색 리터럴 37건 전체)
- 현상: 브랜드 값이 **`rgba()` 형태로 `:root` 밖에** 있다. `.button.secondary { border-color: rgba(199,63,16,.42) }` 에서 `199,63,16` 은 정확히 `#c73f10` = `--brand-dark` 다. 바로 윗줄 `.button.primary:hover { background: #a1330d }` 은 팔레트에 아예 없는 hover 전용 주황이다. 그 밖에 `#fff` 13건, `#fff9f3` 2건(`.case-notice`·`.login-card .guardrail`), `#9aa19d`·`#775039`·`#0d0f10`·`#aaa`(4건)·`rgba(255,255,255,.05~.82)` 8종이 `:root` 밖에 있다.
  ⚠️ `brand-tokens.test.ts` 의 *"브랜드 hex 리터럴을 `:root` 안에만 둔다"* 는 `css.split('#c73f10')` 로 **hex 문자열만** 센다. 같은 색을 `rgba(199,63,16,…)` 로 적으면 통과한다 — 즉 B10 팔레트 확정 때 *"여기 한 곳만 고치면 된다"* 는 약속이 지금 깨져 있다.
- 기준: `globals.css:3` — *"🔒 hex 리터럴은 이 `:root` 안에만 둔다 … B10 정식 팔레트가 확정되면 **여기 한 곳만** 고치면 된다"*
- 증거: `out/F-hardcoded.json → counts.cssColorOutsideRoot: 37` · `colorOutsideRoot` 배열의 `{line:361, value:"rgba(199,63,16,.42)"}` `{line:360, value:"#a1330d"}` · 값별 히스토그램(`#fff`:13, `#aaa`:4, `#4e8af7`:2, `#fff9f3`:2 …)
- 수정 제안: `--brand-dark-hover`·`--brand-line`(반투명) 같은 토큰을 `:root` 에 더하고 그 두 줄을 `var()` 로 바꾼다. 흰색 13건은 `--panel` 로. 그리고 센서가 hex 뿐 아니라 **같은 색의 rgb 표기**도 세게 한다.

### F-08
- 심각도: P2
- 영역: token
- 위치: `web/components/PendingWiring.tsx` (사용 0) vs 29개 파일 50곳 · 예: `web/app/ops/attendance/page.tsx:47` `web/app/onboarding/page.tsx:43` `web/app/notifications/page.tsx:71`
- 현상: 빈/오류 상태 패널을 그리는 공용 컴포넌트 `PendingWiring` 이 있는데 **JSX 사용처가 0건**이고, 같은 3중 구조(`<section className="pending-wiring"><p className="pending-wiring-what">…</p><p className="pending-wiring-owner">…</p></section>`)를 **50곳에서 손으로** 적는다(`pending-wiring-what` 기준 61곳).
  그 결과 `PendingWiring` 만 다는 `data-pending="true"` 의 **생산자가 0건**이고, `.pending-wiring[data-pending='true'] { border-style: dashed }`(globals.css:829) — 즉 *"진짜 미완"* 을 뜻하는 점선 표시가 **제품 어디에도 나타나지 않는다.** 완성된 기능과 미완을 가르려고 만든 구분이 화면에 존재하지 않는다.
  ⚠️ 이것이 조용한 이유: `design-tokens.test.ts:370` 의 *"그 표시를 실제로 다는 곳이 있다"* 는 `PendingWiring.tsx` **파일 내용**에 `data-pending="true"` 문자열이 있는지만 본다 — 그 컴포넌트를 부르는 곳은 세지 않는다.
- 기준: `design-tokens.test.ts:364` — *"🔒 진짜 미완은 여전히 점선이다 — 위 검사가 구별을 통째 없앤 것이 아니다"*
- 증거: `out/F-oneoffs.json → primitives` 의 `{primitive:"PendingWiring", jsxUsers:0, handWrittenSites:50, handWrittenFiles:29}` 와 `handWritten` 배열(파일:라인) · `deadPrimitives`
- 수정 제안: 50곳을 `<PendingWiring what=… owner=… />` 로 바꾸고, 진짜 미완인 자리에만 점선이 나오게 한다. 그러면 "이 화면은 아직 없다" 와 "지금은 볼 것이 없다" 가 눈으로 갈린다.

### F-09
- 심각도: P2
- 영역: token
- 위치: `web/components/ui/charts.tsx:370` vs `web/components/ScheduleApprovalBoard.tsx:23` · 화면 `http://localhost:3200/ops/schedule` · `/settings/policy`
- 현상: **이름이 같은 히트맵 셀 컴포넌트가 둘이고 색 어휘가 다르다.** 공용 `HeatCell`(charts.tsx)은 `.chart-heat[data-tone]` 으로 `--st-*` 6톤을 쓰고(globals.css:491~498), `ScheduleApprovalBoard.tsx` 는 같은 이름의 **로컬** `HeatCell` 을 따로 정의해 `.heat.heat--{work,night,warn,off,vacant}` 5종을 쓴다(globals.css:1249~1255). 근무표는 후자, 위임 정책 화면은 전자다 — 같은 "행렬 안의 셀" 이 두 개의 색 언어로 그려진다. `ScheduleApprovalBoard.tsx` 는 `@/components/ui/charts` 를 import 하지 않으므로 로컬 정의가 조용히 이긴다.
- 기준: `charts.tsx:13` — *"🔒 **새 색을 만들지 않는다.** 톤은 `--st-*` 6쌍이 전부다"*
- 증거: `out/F-oneoffs.json → primitives` 의 `{primitive:"HeatCell", jsxUsers:2, handWrittenSites:6, handWrittenFiles:1}` 와 `handWritten` 6줄(`ScheduleApprovalBoard.tsx:28,72,73,74,75,76`)
- 수정 제안: 근무·야간·주의·휴무·공석을 `--st-*` 톤으로 매핑해 공용 `HeatCell` 하나로 합치거나, 근무표 전용 어휘가 필요하면 이름을 갈라(`ShiftCell`) 두 벌이라는 사실을 코드에서 보이게 한다.

### F-10
- 심각도: P3
- 영역: token
- 위치: `web/components/BrandSprite.tsx` 의 `brand-thumbsup`·`brand-shrug`·`brand-today`·`brand-store`·`brand-ops` `<title>`
- 현상: 브랜드 스프라이트의 `<title>` **5개**가 영문 디자인툴 설명이고 브랜드명도 다르다 — `"마이파이소 dashboard service icon"`, `"마이파이소 inventory service icon"`, `"마이파이소 schedule service icon"`, `"마이파이소 dimensional deadpan thumbs-up mascot with round glasses"`, `"마이파이소 dimensional side-eye shrug mascot with round glasses"`. 같은 파일의 `brand-mark`·`brand-lockup` 은 `"종료 고객 …"` 라 한 스프라이트 안에서 브랜드명이 갈린다. 게다가 뜻도 어긋난다 — `brand-store` 는 내비 `매장` 에 쓰이는데 title 은 `inventory`, `brand-ops` 는 `운영` 에 쓰이는데 `schedule` 이다.
- 기준: 이 레포가 이미 고친 같은 실패 형태(AGENTS.md — 은퇴한 화면 이름이 `ic-shield` `<title>` 에 남아 있었다)
- 증거: `out/F-icon-titles.json → rows` 중 `source:"BrandSprite.tsx"` 8줄
- ⚠️ **P3 인 이유**: 오늘은 사용자에게 도달하지 않는다. 두 스프라이트 래퍼가 모두 `aria-hidden="true"`(IconSprite.tsx:200 · BrandSprite.tsx:209)이고, `<use>` 자리도 `aria-hidden` 이거나 `aria-label` 이 이긴다. 즉 잠재 표면이다 — 누가 `aria-hidden` 을 떼는 순간 영문·구브랜드 문구가 그대로 읽힌다.
- 수정 제안: 원본 `design/캐릭터/svg/` 의 `<title>` 을 한국어 제품 어휘로 고치고 `node scripts/build-icon-sprite.mjs` 로 다시 만든다(스프라이트는 **생성물**이라 직접 고치면 되돌아온다).

### F-11
- 심각도: P3
- 영역: token
- 위치: `web/lib/settings-nav.ts:113`(`/settings/billing`) · `web/lib/nav.ts:46`(`/onboarding`) · `web/lib/settings-nav.ts:150`(`/settings/account`)
- 현상: 아이콘이 뜻하는 것과 항목이 뜻하는 것이 어긋난 자리가 셋이다.
  - `결제 · 구독` → `ic-key`, 그 `<title>` 은 `"로그인 · 인증"`
  - `등록 진행` → `ic-grant`, 그 `<title>` 은 `"지원사업 공고"` — 실제 지원사업 화면은 `/store/grants` 로 따로 있다(같은 글리프가 두 뜻)
  - `계정` → `ic-settings`, 부모 내비 `설정` 과 **같은 글리프**
  28종 어휘에 카드·결제 글리프가 없는 것이 근인이다(`out/F-icon-titles.json → rows` 28개 title 목록).
- 기준: `web/lib/icons.ts:13` — *"여기 28종은 길찾기·상태를 뜻하는 24px 단색 스트로크"* (한 글리프 = 한 뜻)
- 증거: `out/F-icon-titles.json → rows` 의 `ic-key {title:"로그인 · 인증"}`·`ic-grant {title:"지원사업 공고"}`·`ic-settings {title:"설정"}`
- 수정 제안: 결제용 글리프를 어휘에 하나 더하고, `등록 진행`·`계정` 에 각자의 글리프를 준다.

### F-12
- 심각도: P3
- 영역: token
- 위치: `web/app/globals.css` 253·254·255·256·260·412·621·786·1229·1230·1231·1232·1242
- 현상: **tsx 소비자가 0인 CSS 규칙이 13개**(클래스 6종: `.briefing-counts` `.briefing-rows` `.case-empty` `.pos-cols` `.sched-summary` `.sched-counts`)다. 브리핑·근무표를 카드에서 표로 옮긴 재설계의 잔해로 보인다. 함께 죽은 컴포넌트가 넷(`Block`·`AlertBanner`·`Sparkline`·`BriefingRows`, JSX 사용 0).
  이것이 단순 정리 문제가 아닌 이유: **`font-size` 래칫이 64/64 로 여유가 0인데 그중 2건이 이 죽은 규칙 안에 있다**(`.briefing-counts dt` 11px · `.briefing-counts dd` 28px). 화면에 아무 일도 안 하면서 다음 사람의 예산을 먹고 있다.
- 기준: `design-tokens.test.ts:90` — *"🔒 여유를 두지 않는다 … 예산은 반드시 쓰인다"*
- 증거: `out/F-dead-css.json → ruleCount:13, budgetConsumedByDeadRules {fontSize:2, radius:0, spacing:1}, positiveControl {deadRulesFound:13, aliveClassNotCounted:true}` · `out/F-oneoffs.json → deadPrimitives`
- 수정 제안: 13개 규칙과 죽은 프리미티브 넷을 지우고 래칫 상한을 그만큼 내린다.

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| 모바일 폭(<768)에서의 토큰 적용 | 내 영역이 코드 대조라 1440·1680 만 실측했다 | C(responsive) 의 측정 |
| `--dw: 392px`(≥1600 우측 상세 패널 폭) | 참조 1건이지만 그 패널이 열린 상태를 만들지 못했다 | 상세 패널이 상주하는 화면에서 1680 이상 실측 |
| 스프라이트 `<title>` 의 실제 스크린리더 노출 | 래퍼가 `aria-hidden` 이라 AX 트리에서 제외된다고 판단했으나 보조기기로 직접 듣지는 않았다 | NVDA/VoiceOver 실사용 확인 |
| `.field input[type=checkbox]` 18×18(globals.css:570) 과 승인 검토함의 20×20 체크박스 | 라벨 래퍼(`min-height:44px`, :569)가 타깃을 키우는 자리와 아닌 자리가 갈린다 | D(a11y) 의 타깃 크기 판정 |
| 상태 어휘(`cancelled`·`failed`) 의 화면 간 차이 | 표는 갈라져 있으나(`out/F-duplicate-vocab.json → diverged`) 같은 백엔드 값이 두 화면에 동시에 뜨는 경우를 재현하지 못했다 | 같은 케이스를 두 화면에서 여는 시나리오 |

## 범위 밖 관찰

- `.toggle::before` 의 off 상태 노브가 `#9aa19d`(globals.css:572)라 흰 트랙 위에서 **2.64:1** — WCAG 2.2 1.4.11 의 3:1 미달이다. 다만 `.toggle` 의 유일한 소비자가 `web/components/SurfaceClient.tsx:533`(구 `[surface]` 프로토타입)이라 BRIEF §3 범위 밖이다. 그 표면을 제품으로 승격하면 그때 결함이 된다. 증거: `out/F-contrast.json → rows[7]`
- 구 프로토타입 셸(`.sidebar`·`.nav a`·`.mobile-*`)이 `rgba(255,255,255,.05~.82)` 와 `#aaa` 를 쓰는 것이 `:root` 밖 색 37건의 절반 가까이다. `design-tokens.test.ts` 의 어두운 면 허용 목록에 이미 등재돼 있어 의도된 잔존이다.
