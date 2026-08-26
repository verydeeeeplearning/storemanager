# C — 반응형과 콘텐츠 변형 (responsive)

## 확인한 것

**브라우저**: Chromium (Playwright) · 로그인 세션 `out/owner.json` · `http://localhost:3200`
**커밋**: `ace30bc` + 작업트리 미커밋 변경

**뷰포트 14종** (브리프 지정 8종 + `globals.css` 실제 경계 6종):
`320 · 360 · 375 · 520 · 768 · 920 · 1024 · 1199 · 1200 · 1280 · 1440 · 1599 · 1600 · 1920`

> 경계값은 짐작하지 않고 `globals.css` 의 `@media` 블록 14개를 먼저 읽어서 뽑았다:
> `max-width:1199`(160행 — 레일 72·1컬럼) · `min-width:1600`(165행 — 레일 240·3컬럼·16px) ·
> `max-height:800`(171행 — 상단바 52) · `max-width:920`(593행 — **구 `.app-shell` 전용**) ·
> `max-width:520`(661행). 그래서 1199/1200 과 1599/1600 을 **양쪽 다** 쟀다.

**연 화면 27장** (브리프 §3 전체 + `/login` + `/cases/<id>`):
`/login /today /cases/<id> /notifications /notifications/approvals /ops /ops/checklist-status
/ops/schedule /ops/tasks /ops/attendance /store /store/margin /store/inventory /store/grants
/store/inquiries /store/incidents /store/campaigns /onboarding /settings /settings/policy
/settings/stores /settings/billing /settings/members /settings/consents /settings/notifications
/settings/account /support`

**측정 조합**: 격자 350 (25화면 × 14뷰포트) + 새로 연 재검증 19 + 표 셀 격자 56 + 확대 6 + 낮은 뷰포트 7 + 스위처 5 + 줄바꿈 8 + 고정요소 덮음 7 + 추가 12(`/login`·`/cases`)

### 계측 방법 (무엇을 어떻게 갈랐는가)

🔒 **`hscroll:false` 를 통과로 읽지 않았다.** `globals.css:178` 이 `html, body { overflow-x: hidden }`
이라 넘친 내용은 **스크롤바 없이 잘린다**. 350 조합 전부 `hscroll:false` 였지만 그것은
"안 넘쳤다" 가 아니라 "넘쳐도 스크롤바가 안 생긴다" 는 뜻이다. 실제로 `window.scrollTo(2000,0)`
를 시도해 `window.scrollX` 가 **0 에서 안 움직이는 것**을 확인했다
(`out/C-scroll-reachability.json`).

그래서 세 가지를 **따로** 셌다:

| 이름 | 뜻 | 판정 |
|---|---|---|
| `outsideCount` | 뷰포트 밖으로 나간 요소 전부 | 그 자체로는 결함 아님 |
| **`outsideUnreachableCount`** | 그중 **가로 스크롤 조상이 없는** 것 | 되찾을 방법이 없다 = 결함 |
| **`clipped`** | `overflow:hidden` 이 **그 축에서** 먹은 내용 | 스크롤바 없이 사라졌다 = 결함 |
| `unreachableCount` | 표 안에서 `scrollLeft=0` 일 때 밀려난 **조작요소** | 레포 자체 계약 위반 |

`.tbl-wrap`(1422행 `overflow-x:auto`) 안의 요소는 **스크롤로 닿으므로** `outsideUnreachable` 에서
뺐다. 이 구분을 안 하면 표가 있는 화면이 전부 빨개져 진짜 잘림이 묻힌다
(`/store/margin` 1440 은 `outside=19` 인데 `outsideUnreachable=0` 이다 — 설계대로다).

🔴 **코디네이터 정정 반영(2026-08-26).** `clipped()` 가 축을 섞던 결함을 내 계측 함수
(`lib/c-measure.mjs`)에도 **같은 방식으로** 반영했다 — 잃은 축이 **그 축에서 `hidden`** 일 때만
센다. `.pos-content` 는 `overflow: hidden auto`(780행)라 세로는 실제로 스크롤되고
(실측 `scrollTop` 최대 842), 그 세로 손실은 이제 세지 않는다. 이 리뷰의 모든 수치는
정정 **후** 계측기로 다시 잰 값이다.

### 양성 대조 (0건을 통과로 읽지 않기 위해)

`out/C-positive-control.json` — 표가 **실재하는** 화면(`/store/margin`, 셀 84개)에 위반 4종을
심고 계측기가 잡는지 먼저 확인했다. 4/4 발화:

| 심은 것 | 잡혔나 | 기준선 → 심은 뒤 |
|---|---|---|
| 4000px 요소 | ✅ | `outsideCount` 19 → 21, `outsideUnreachable` 0 → 1 |
| `overflow:hidden` 이 먹는 상자 | ✅ | `clipped` 0 → 1 |
| 짓눌린 표 셀(폭 12px) | ✅ | `squashed` 0 → 1 |
| 폼 자손 화면 밖 | ✅ | `formOut` 0 → 1 |

> ⚠️ 처음 두 번 실패했고, 둘 다 **계측기가 아니라 대조군이 틀린** 경우였다.
> ① `/settings/stores` 에서 심었는데 그 화면은 표가 **0개**라 셀 검사가 공허하게 통과했다
> (`out/C-probe-inventory.json` 으로 확인 후 화면을 바꿨다). ② `td` 에 `width:12px` 만 주면
> `.tbl [data-flex='true'] { min-width: 240px }`(**1423행**)가 이겨서 안 눌린다 — `min-width:0` 을
> 함께 줘야 눌린다.

잉크 폭(글자가 상자를 넘는지) 계측기도 따로 양성 대조했다 —
`out/C-cells-tables.json → inkPositiveControl {fired:true, plantedRow:{boxW:40, inkW:311, overflowRight:271.1}}`.

### resize 경로 ↔ 새로 연 경로

격자 350 은 화면을 한 번 열고 뷰포트를 바꿔 가며 쟀다(resize). 그 결론을 그대로 쓰지 않고
**결함이 잡힌 조합 19개를 새 컨텍스트·새 내비게이션으로 다시** 쟀다
(`out/C-verify-fresh.json`). **19/19 가 같은 수치로 재현**됐다 — mount 시점 측정 컴포넌트가
거짓을 만든 흔적은 없다.

### 만든 산출물

| 파일 | 내용 |
|---|---|
| `out/C-grid-resize.json` | 격자 350 조합 전량 (25화면 × 14뷰포트) |
| `out/C-verify-fresh.json` | 새로 열어 다시 잰 19 조합 |
| `out/C-cells-tables.json` | **표 셀 실측 폭** — 7개 표 × 8뷰포트, 셀 1,792개 |
| `out/C-deep.json` | 낮은 뷰포트 7 · 확대 200% 6 · stat 타일 · 매장 스위처 5 |
| `out/C-storepick-list-detail.json` | 스위처 목록을 **열었을 때** 각 칸 실측 |
| `out/C-onboarding-375.json` · `C-onboarding-threshold.json` · `C-onboarding-focus-375.json` · `C-onboarding-typing-375.json` | 등록 폼 잘림 — 원인·임계폭·포커스·**실제 타이핑** 동작 |
| `out/C-floor-_onboarding-375.json` · `C-floor-_notifications-320.json` · `C-login-floor.json` | 최소폭 바닥을 만드는 요소 (제거법) |
| `out/C-inbox-320.json` · `C-login-overflow.json` | 원인 확정 실험 |
| `out/C-scroll-reachability.json` | 잘린 것에 가로로 닿을 수 있는가 |
| `out/C-linebreak.json` | 한국어 어절 중간 꺾임 |
| `out/C-fixed-overlay.json` | 고정 요소가 덮은 내용 |
| `out/C-extra-case-login.json` · `C-store-identity.json` · `C-probe-inventory.json` | 추가 화면 · 매장 식별 · 표/그리드 인벤토리 |
| `out/C-grid-guards.json` | `globals.css` 의 `minmax(` 선언 48줄 — `min(…,100%)` 가드 유무 전수 |
| `out/C-positive-control.json` · `out/C-sweep.log` | 양성 대조 · 격자 실행 로그 |
| `out/C-evidence-audit.txt` | **아래 §증거 자기감사** 실행 결과 |
| `out/shots/C-*.png` (**58장**) | 잘림이 있는 조합 스크린샷 |

### 증거 자기감사 (이 보고서의 숫자를 스스로 대조했다)

🔒 결론이 맞아도 근거가 가짜면 보고서는 못 쓴다. 그래서 이 문서에 적은
**증거 포인터·인용 줄번호·스크린샷 존재를 하나씩 열어 대조하는 스크립트**를 만들어 돌렸다:

```bash
node test-results-designreview/lib/c-audit.mjs
```

**144개 주장 전부 PASS** (`out/C-evidence-audit.txt`). 검사 대상 = JSON 값 대조 · `globals.css`
인용 27줄 · `e2e/fixtures/table-geometry.ts`·`BriefingBoard.tsx`·`MarginMenuBoard.tsx`·
`ApprovalQueue.tsx`·`BrandMark.tsx`·`login/page.tsx` 인용 · 스크린샷 11장 존재 ·
**이 문서가 스스로 센 숫자**(스크린샷 58장 · `@media` 14블록 · `minmax` 48줄 ·
격자 350/19/56 · 심각도 집계가 요약줄과 일치 · 지적 ID C-01~C-12 연속).

🔒 **감사기에도 뮤테이션을 걸었다** — `C-01 clipped[2].lostX` 를 211 → 999 로,
`C-08 gridTemplateColumns` 를 `50px…` → `999px…` 로 일부러 틀리게 적자 **둘 다 FAIL**
(`PASS 135 · FAIL 2`)했다. 137 이 공허하게 통과한 숫자가 아니라는 뜻이다. 되돌려 놨다.

⚠️ **첫 실행에서 5건이 FAIL 했고 전부 내가 틀린 것이었다** — 그대로 고쳤다:
`globals.css:790 → 791`(레일 접힘 블록) · `1424 → 1423`(`data-flex` 하한) ·
`BriefingBoard.tsx:69 → 73`(`act` 열) · stat 타일 "3개" → **9개**(카드 3장 × 3) ·
`/settings/policy` 표 머리를 잘못 적음(실제 `["기능","자동 처리","승인 없이 실행 허용","절대 금지",""]`).
감사기가 실제로 틀린 것을 잡는다는 증거이므로 그 5건을 여기 남긴다.

---

## 지적

### C-01
- 심각도: **P1**  ← 🔴 처음 P0 으로 적었다가 **측정 결과로 내렸다**(사유는 아래 "심각도 판단")
- 영역: responsive
- 위치: `http://localhost:3200/onboarding` · 뷰포트 **320 · 360 · 375 · 414 · 480 · 520 · 560px** · Chromium
- 현상: 매장 등록 폼의 `상호`·`주소` 입력칸이 **460px** 로 렌더되는데 본문에 주어진 폭은
  375px 화면에서 **303px** 이다. 입력칸은 `x=109..569` 에 놓여 **오른쪽 194px(42%)이
  화면 밖**이고, `.pos-content` 가 `overflow-x: hidden`(globals.css:780) 이라 **스크롤바가
  없다**. 320px 에서는 249px(54%)이 나간다.
  - 밀어서 되찾을 수 없다: `window.scrollTo(2000,0)` 후에도 `window.scrollX = 0`.
  - **눌러도 안 된다**: 보이는 왼쪽을 클릭해도 `.pos-content.scrollLeft` 는 **0 그대로**.
    Tab 으로 주소칸에 가면 37px 만 밀리고, 그때도 입력칸은 460px 중 **303px 만** 보인다 —
    **어떤 조작으로도 입력칸 전체를 볼 수 없다**.
  - 같은 이유로 `등록한 매장 / 등록 완료 / 확인 필요` 지표 3개 중 **세 번째가 통째로 화면 밖**이고,
    안내문 `상호와 주소를 알려주시면 지도에서 위치 후보를 찾아 드…` 가 문장 중간에서 끊긴다.
  - 임계 폭: **560px 이하에서 발생**(560 에서 26px, 600 에서 0px).
- 기준: **WCAG 2.2 AA 1.4.10 Reflow** — 320 CSS px 폭에서 2차원 스크롤 없이, 정보와 기능의
  손실 없이 표현돼야 한다. 여기서는 사용자 제스처로는 밀 수 없고 내용이 그냥 잘린다.
  (부수적으로 `_설계브리프` §3.1 *"PoS 에서 가로 스크롤은 결함"* 의 더 나쁜 형태다.)
- **심각도 판단 (P0 → P1 로 내린 이유)**: 등록을 **완료할 수는 있다.**
  실제로 375px 에서 주소를 48자까지 쳐 봤다 — 브라우저가 `.pos-content` 를 대신 밀어
  (`contentScrollLeft` 0 → 70 → **171**) **캐럿은 계속 보인다**. 제출 버튼 `매장 등록` 도
  `x=109..206` 으로 항상 손에 닿는다.
  그런데 그 대신 **입력칸의 왼쪽이 밀려 나간다** — 48자 시점에 입력칸은 `x=-62..398`,
  곧 **내가 방금 친 앞부분이 72px 레일 밑으로 사라진다.** 되돌려 볼 방법은 캐럿을
  Home 으로 옮기는 것뿐이고, 그러면 이번엔 끝이 안 보인다. 어느 순간에도 주소 전체를
  볼 수 없다. 브리프 §6 기준으로 이것은 *"흐름은 완료되지만 사용자가 막히거나 잘못
  이해함"* = **P1** 이다.
- 증거:
  - `out/C-verify-fresh.json → rows[1] {path:"/onboarding", w:375, formOutCount:6, clipped[2]{sel:"div.pos-content", clientWidth:303, scrollWidth:514, lostX:211, overflowX:"hidden"}}`
  - `out/C-onboarding-375.json → inputs[1] {left:109, right:569, w:460, visibleW:266, pctVisible:58}`
  - `out/C-onboarding-threshold.json → threshold[]` (320~768 임계 곡선: lostX 266→226→211→172→106→66→26→0)
  - `out/C-onboarding-focus-375.json → afterTab {contentScrollLeft:37, inputs[0].visibleW:303, fullyVisible:false}`
  - `out/C-scroll-reachability.json → [0] {windowScrollXAfterTry:0, cutControls[1]{text:"예: 동성로점", hiddenPx:194, hiddenPct:42}}`
  - `out/C-floor-_onboarding-375.json → deep[1] {sel:"div.reg-fields", drop:211}` — 제거법으로 바닥 확정
  - `out/C-onboarding-typing-375.json → [4] {step:"더 길게", len:48, inputLeft:-62, inputRight:398, contentScrollLeft:171, caretX:374, caretVisible:true}` — 캐럿은 보이고 **입력칸 왼쪽이 사라진다**
  - 스크린샷 `out/shots/C-onboarding-375-clipped.png` · `C-onboarding-320.png` · `C-onboarding-375-typed.png`
- 원인 (실험으로 확정, 두 갈래가 같은 답): `.reg-fields`(globals.css:877)의
  `repeat(auto-fit, minmax(min(260px, 100%), 1fr))` 이 375px 에서 **`460px` 단일 트랙**으로
  해소된다. `min(…, 100%)` 가드가 여기서는 바닥을 못 눌렀다 — 입력칸의 기본 고유폭이
  트랙을 밀어 올린다. 페이지 위에서 한 줄씩 눌러 본 결과:
  `.reg-fields input { min-width: 0 }` → lostX 211 → **0** · `.reg-fields { grid-template-columns: 1fr }` → **0**
  (`out/C-onboarding-threshold.json → experiment`).
- 수정 제안: 좁은 화면에서 상호·주소는 한 칸씩 세로로 쌓이고, 입력칸 폭이 본문 폭을
  절대 넘지 않아야 한다 — 화면이 좁아지면 칸이 좁아져야지 밖으로 나가면 안 된다.
- 재현 절차:
  1. 뷰포트 375×667 로 `http://localhost:3200/onboarding` 을 연다.
  2. `상호` 입력칸의 오른쪽 끝을 찾는다 — 화면 오른쪽 가장자리에서 끊겨 있다.
  3. 두 손가락으로 좌우 스크롤을 시도한다 — 아무 일도 일어나지 않는다.
  4. 입력칸을 눌러 포커스를 준 뒤에도 오른쪽 끝은 보이지 않는다.

---

### C-02
- 심각도: **P0**
- 영역: responsive
- 위치: 전 화면 (셸) · 뷰포트 **320 · 360 · 375 · 520 · 768 · 920 · 1024 · 1199px** · Chromium
  (대표: `http://localhost:3200/today` — 검증은 25화면 × 8뷰포트 = **200 조합 전부**)
- 현상: `--rail` 이 72px 로 접히는 프리셋(≤1199px, **PoS 4:3 1024×768 포함**)에서
  **매장 스위처만 접힘 규칙을 못 받았다.**
  - 닫힌 상태: `.pos-storepick` 이 **97px** 로 렌더돼 72px 레일을 넘고, `x=-13..84` 라
    **화면 왼쪽 밖으로 13px** 나간다. `nav.pos-rail` 이 `overflow: hidden auto`(713행)라
    **19px 이 스크롤바 없이 잘린다**. 현재 매장 이름 `광안점` 은 `clientWidth 13px /
    scrollWidth 36px` — **한 글자도 못 들어가는 조각**으로 남는다.
  - **열린 상태가 더 나쁘다**: 목록 12개 각각의 매장 이름 칸이
    **`grid-template-columns: 0.796875px 53.8906px`** 로 계산된다. 즉 이름 칸이 **0.8px** 다.
    이름 글자(잉크 39px)는 그 0.8px 상자를 38px 넘어서고, 넘은 부분은 레일이 잘라 버린다.
    화면에는 `사용 중` 배지와 `모든 기능을 쓸 수 있습니다.` **12줄만 똑같이** 남는다 —
    **어느 것이 어느 매장인지 알 수 없다.**
  - 1280px 에서는 같은 칸이 **79.1px** 로 정상이다(레일 196px).
- 기준: **WCAG 2.2 AA 1.4.10 Reflow**(내용 손실) + 브리프 §6 P0 *"흐름을 완료할 수 없음"* —
  12개 매장 중 원하는 곳을 **이름으로 고를 수 없다**.
  토큰: `--rail: 72px`(globals.css:160행 `@media (max-width:1199px)`).
  같은 조건의 레일 접힘 블록(**791~801행**)은 `.pos-brand-text`·`.pos-rail-who`·`.pos-nav-label` 을
  시각적으로 숨기지만 **`.pos-storepick`(722행)에는 아무 규칙이 없다.**
- 증거:
  - `out/C-storepick-list-detail.json → [0..3] {w:320|375|1024|1199, first.cols:"0.796875px 53.8906px", first.kids[0]{cls:"pos-storepick-name", boxW:0.8, visibleW:1, inkW:39, overflowsBox:38}}` · `[4] {w:1280, boxW:79.1}`
  - `out/C-deep.json → storepick[1] {w:375, closed{buttonLeft:-13, buttonRight:84, railW:72, railScrollW:90, railClientW:71, railOverflowX:"hidden", nameClientW:13, nameScrollW:36, nameLostX:23}, opened{listPresent:true, left:-13, right:84, railClipsIt:true, n:12}}`
  - `out/C-grid-resize.json` — `outsideUnreachable` 에 `div.pos-storepick`·`button.pos-storepick-current`·`span.pos-storepick-name` 이 **25화면 × 8뷰포트 각각 25회** 등장 (`node lib/c-report.mjs shell`)
  - 스크린샷 `out/shots/C-storepick-open-375.png` · **`C-storepick-open-1024.png`** · (정상 대조) `C-storepick-open-1280.png`
- **심각도 판단 (P0 을 유지한 이유 · 반대 증거도 적는다)**:
  완화되는 부분 — 매장 범위 화면에서는 부제가 현재 매장을 말해 준다.
  `/store/margin` 1024px 에 `광안점 · 직접원가 기준 · 오늘` 이 온전히 보인다
  (`out/C-store-identity.json → [0].storeMentions`). 그래서 *"지금 어느 매장인가"* 는 알 수 있고,
  이론적으로는 아무 줄이나 눌러 부제를 확인하고 다시 시도하는 것을 **12번** 반복해
  원하는 매장에 닿을 수는 있다.
  그럼에도 P0 으로 둔다 — **선택 화면에 이름이 0.8px 로 렌더돼 어느 줄이 어느 매장인지
  알려 주는 표시가 하나도 없다.** 화면이 안내하지 않는 시행착오는 흐름의 완료로 세지
  않는다. 이 판단이 과하다고 보면 P1 로 내려도 되며, 그때도 **수정 대상은 같다.**
- 수정 제안: 72px 레일에서는 스위처도 아이콘/약칭 한 칸으로 접히고, 목록은 레일 밖으로
  펼쳐져 매장 이름이 온전히 보여야 한다. 이름이 0.8px 로 눌리느니 배지를 접는 편이 낫다.
- 재현 절차:
  1. 뷰포트 1024×768 로 `/today` 를 연다.
  2. 좌상단 흰 알약(현재 매장)을 누른다.
  3. 12줄이 펼쳐지는데 **매장 이름이 한 글자도 없다** — `사용 중` 배지만 12번 반복된다.

---

### C-03
- 심각도: **P1**
- 영역: responsive
- 위치: `http://localhost:3200/notifications` · 뷰포트 **320px** · Chromium
- 현상: 알림 카드가 본문 폭 248px 안에서 **282px** 를 요구해 **34px 이 스크롤바 없이 잘린다**
  (`.pos-content` `overflow-x: hidden`). 뷰포트 밖으로 나가 **되찾을 수 없는 요소가 106개** —
  그중 `자세히 보기` 링크 4개(각 21% 가림), 카드 제목 `오픈 체크 제출이 계속 늦어지고 있습니다`
  등 조작요소·글자 **12개**가 오른쪽 끝에서 끊긴다.
- 기준: **WCAG 2.2 AA 1.4.10 Reflow**(320px 기준선).
  토큰/선언: `.inbox-card-meta, .approval-basis { grid-template-columns: repeat(auto-fill,
  minmax(228px, 1fr)) }`(globals.css:1156) — **`min(…, 100%)` 가드가 없다.**
  같은 파일에서 `min()` 가드를 쓰는 선언은 4개다(`.reg-fields` 877 · `.reg-list` 898 ·
  `.hub-grid` 966 · `.ops-areas` 1179). 가드 없이 **고정 px 바닥을 쓰는 `auto-fit`/`auto-fill`**
  은 6개인데(`.metrics` 274 · `.intro-branch` 855 · `.staff-correction-grid` 1066 ·
  **`.inbox-card-meta` 1156** · `.stats` 1393 · `.kv-list` 1408), 이번 범위 27화면에서
  **실제로 넘친 것은 이것 하나**다 — `.stats`(132px)는 320px 본문 208px 안에 들어가고,
  `.kv-list`(260px)는 범위 안 어느 화면에도 나타나지 않는다(그래서 잠재 위험으로만 적는다).
- 증거:
  - `out/C-verify-fresh.json → rows[3] {path:"/notifications", w:320, outsideUnreachableCount:106, clipped[2]{sel:"div.pos-content", clientWidth:248, scrollWidth:282, lostX:34, overflowX:"hidden"}}`
  - `out/C-inbox-320.json → before {contentScrollW:282, lostX:34, metaCols:"228px", offscreen:103}`
  - `out/C-scroll-reachability.json → [2] {windowScrollXAfterTry:0, cutControlCount:12, cutControls[1]{text:"자세히 보기", hiddenPct:21}}`
  - `out/C-grid-guards.json → guarded[](4개) · unguarded[]` — `globals.css` 의 `minmax(` 선언 48줄을 전수로 갈랐다
  - 스크린샷 `out/shots/C-notifications-320-clipped.png`
- 원인 (실험 2종이 같은 답): 페이지 위에서
  `.inbox-card-meta { grid-template-columns: repeat(auto-fill, minmax(min(228px,100%),1fr)) }` →
  lostX **34 → 0**, 화면 밖 요소 **103 → 0**.
  `grid-template-columns: 1fr` 로 해도 같은 결과 (`out/C-inbox-320.json → afterA_minWrap` · `afterB_singleColumn`).
- 수정 제안: 카드 메타 그리드도 나머지 그리드와 같은 규칙을 따라, 부모가 228px 보다 좁으면
  한 단으로 접혀야 한다.
- 재현 절차:
  1. 뷰포트 320×568 로 `/notifications` 를 연다.
  2. 첫 카드의 `실행 아직 실행 안 함` 줄과 오른쪽 아래 `자세히 보기` 를 본다 — 오른쪽이 잘려 있다.
  3. 가로로 밀어 보려 해도 스크롤바가 없다.

---

### C-04
- 심각도: **P1**
- 영역: responsive
- 위치: `http://localhost:3200/today` · 뷰포트 **320 · 360 · 375 · 520 · 768 · 920 · 1024 · 1200px** · Chromium
- 현상: `결정이 필요한 항목` 표(7열, 표 폭 **932px**)에서 **그 화면의 유일한 행동인
  `자세히 보기` 가 `.tbl-wrap` 의 가로 스크롤 너머**에 있다. `scrollLeft = 0` 기준으로
  4개 전부 밖이다.
  - 375px: 링크가 `x=950..1031`, 보이는 오른쪽 끝은 336 — **100% 가려짐**
  - **1024px**(PoS 4:3 프리셋): 링크 오른쪽 1041 vs 보이는 끝 975 — 66px 밖
  - **1200px**(PoS 기본 프리셋 시작점): 1165 vs 1151 — 14px 밖
  - 1280px 이상에서는 표가 안 밀려 정상(`scrollsHorizontally: false`)
- 기준: 이 레포가 스스로 선언한 계약 — `e2e/fixtures/table-geometry.ts` `unreachableActions`:
  *"숫자 열은 밀려도 된다. **누르는 것이 밀리면 안 된다** — 화면은 멀쩡한데 그 화면의
  요점에 손이 닿지 않는다."* 같은 문제로 `/store/margin`·`/notifications/approvals` 는
  `sticky: 'right'` 를 받았는데(`web/components/MarginMenuBoard.tsx:67`,
  `web/components/ApprovalQueue.tsx:304`), **`BriefingBoard.tsx:73` 의 `act` 열
  (`{ key: 'act', header: '보기', align: 'right', width: '132px' }`)에는 없다** —
  그 파일 전체에 `sticky` 라는 낱말이 0회다.
- 증거:
  - `out/C-verify-fresh.json → rows[5] {path:"/today", w:1024, unreachableCount:4, unreachable[0]{table:"결정이 필요한 항목", column:"보기", control:"자세히 보기", visibleRight:975, controlRight:1041}}`
  - `out/C-verify-fresh.json → rows[6] {w:1200, unreachableCount:4, unreachable[0]{visibleRight:1151, controlRight:1165}}`
  - `out/C-scroll-reachability.json → [3] {path:"/today", w:375, cutControls[0]{text:"자세히 보기", left:950, right:1031, hiddenPct:100}}`
  - `out/C-cells-tables.json → grid[4] {path:"/today", w:1024, tables[0]{tableW:932, wrapClientW:854, scrollsHorizontally:true}}`
  - 스크린샷 `out/shots/C-verify-_today-1024.png` (마지막 보이는 열이 `갱신` 이고 그것도 잘려 있다)
- 수정 제안: 세 표 중 둘이 이미 하는 것처럼, `보기` 열이 오른쪽에 고정돼 표를 밀지 않아도
  손이 닿아야 한다.
- 재현 절차:
  1. 뷰포트 1024×768 로 `/today` 를 연다.
  2. `내 결정이 필요한 일` 표를 본다 — 오른쪽 끝 열이 `갱신` 이고 그마저 잘려 있다.
  3. 표 안에서 가로로 밀어야 `자세히 보기` 가 나타난다. 미는 손잡이 표시는 없다.

---

### C-05
- 심각도: **P1**
- 영역: responsive
- 위치: `http://localhost:3200/settings/policy` · 뷰포트 **320 · 360 · 375 · 520 · 768 · 920px** · Chromium
- 현상: `기능별 자동 처리 권한` 표(5열, 표 폭 **912px**)의 `자세히` 버튼 **10개 전부**가
  `scrollLeft = 0` 에서 보이는 범위 밖이다. 920px 화면에서 버튼 오른쪽 **992** vs 보이는 끝 **900**.
  375px 에서는 992 vs 355 — 637px 밖. 1024px 이상에서 해소된다.
- 기준: C-04 와 같은 계약 (`e2e/fixtures/table-geometry.ts` `unreachableActions`).
- 증거:
  - `out/C-verify-fresh.json → rows[8] {path:"/settings/policy", w:920, unreachableCount:10, unreachable[0]{table:"기능별 자동 처리 권한", column:"#4", control:"자세히", visibleRight:900, controlRight:992}}`
  - `out/C-verify-fresh.json → rows[9] {w:375, unreachableCount:10}`
  - `out/C-cells-tables.json → grid[40..43]` (320~768 `scrollsHorizontally: true`, 1024 부터 false)
  - 스크린샷 `out/shots/C-verify-_settings_policy-920.png`
- 수정 제안: `자세히` 열도 오른쪽 고정으로 두어 가로 스크롤 없이 눌리게 한다.
- 재현 절차: 뷰포트 920×900 으로 `/settings/policy` 를 열고 표의 오른쪽 끝을 본다 —
  `자세히` 버튼이 보이지 않는다.

---

### C-06
- 심각도: **P1**
- 영역: responsive
- 위치: `http://localhost:3200/login` · 뷰포트 **320 · 375px** · Chromium
- 현상: 로그인 카드가 **392px** 로 렌더돼 375px 화면을 넘는다. 카드는 `x=20..412`,
  `업무 이메일` 입력칸과 **`매직링크 받기` 제출 버튼**은 `x=45..387` 이라 오른쪽이 잘린다.
  - 375px: 버튼 342px 중 **330px 만** 보임 · 320px: **275px 만**(20% 가림)
  - 제목 `다시 만나 반가워요` 도 같은 폭이라 오른쪽이 끊긴다
  - 되찾을 수 없는 요소 **19개**, 폼 요소 **4개**. 414px 부터 정상.
- 기준: **WCAG 2.2 AA 1.4.10 Reflow**(320px 기준선). 흐름 자체는 완료되므로 P0 은 아니다 —
  버튼 라벨은 가운데 정렬이라 읽히고 눌린다.
- 증거:
  - `out/C-extra-case-login.json → rows[7] {path:"/login", w:375, outsideUnreachableCount:19, formOutCount:4, formOut[3]{sel:"button.button.primary", left:45, right:387, text:"매직링크 받기"}}`
  - `out/C-login-overflow.json → 375.before {card:{w:392}, cta:{left:45, right:387, visibleW:330, fully:false}}` · `320.before {cta.visibleW:275}` · `414.before {cta.fully:true}`
  - `out/C-login-floor.json → steps[3] {path:"body > main.login-shell > section.login-story > div.brand > svg", drop:57}` · `experiments {story-hidden:330, shell-minmax0:330, h1-24px:387, oauth-hidden:387}` · `shellCols:"432px"`
- 원인 (제거법 + 실험 2종이 같은 답): 좌측 스토리 패널의 **브랜드 락업 SVG** 가 폭을
  `width` 속성으로 **384px** 고정한다 — `web/components/BrandMark.tsx:45-51`,
  `symbol="lockup"` → `height = MIN.lockup(120)`, `width = 120 × (480/150) = 384`.
  `@media (max-width:920px)`(globals.css:653)에서 `.login-shell` 이 1컬럼이 되면서 그 384px 가
  **폼 패널의 폭까지 결정**해 `grid-template-columns: 432px` 이 된다.
  실험: `.login-story` 를 숨기면 CTA 오른쪽 **387 → 330**(정상) · `.login-shell {
  grid-template-columns: minmax(0,1fr) }` 도 **330**. 반면 `h1` 글자를 24px 로 줄이거나
  OAuth 버튼을 숨기는 것은 **효과 없음(387 그대로)** — 글자가 아니라 로고가 범인이다.
- 수정 제안: 좁은 화면에서 브랜드 락업이 화면 폭에 맞춰 줄어들어야 한다. 로고의 최소
  크기 규약(락업 120px 높이)이 **화면보다 넓은 폭**을 강제하고 있다.
- 재현 절차:
  1. 뷰포트 375×667 로 `/login` 을 연다.
  2. `매직링크 받기` 버튼의 오른쪽 끝과 화면 오른쪽 가장자리를 비교한다 — 버튼이 먼저 끊긴다.
  3. 좌우로 밀어 보아도 스크롤이 없다.

---

### C-07
- 심각도: **P2**
- 영역: responsive
- 위치: `http://localhost:3200/store/grants` · 뷰포트 **320px** · Chromium
- 현상: `적합 공고` 표(2열, 표 폭 472px)의 `공고 원문 보기` 링크 3개가 보이는 범위 밖이다
  (링크 오른쪽 **320** vs 보이는 끝 **300**). 360px 이상에서는 해소된다.
- 기준: C-04 와 같은 계약 (`e2e/fixtures/table-geometry.ts` `unreachableActions`).
- 증거: `out/C-verify-fresh.json → rows[10] {path:"/store/grants", w:320, unreachableCount:3, unreachable[0]{table:"적합 공고", column:"항목", control:"공고 원문 보기", visibleRight:300, controlRight:320}}`
- 수정 제안: 320px 에서도 링크가 표 안쪽으로 접히거나 오른쪽 고정 열로 들어가야 한다.
- 재현 절차: 뷰포트 320×568 로 `/store/grants` 를 열고 표의 `공고 원문 보기` 를 찾는다.

---

### C-08
- 심각도: **P2**
- 영역: responsive
- 위치: `http://localhost:3200/ops` · 뷰포트 **320px** · Chromium
- 현상: 운영 영역 카드 3장의 지표 타일 **9개 전부**가 **각 50px 폭 · 123~151px 높이**로 선다.
  `grid-template-columns: 50px 50px 50px`. 값 글자는 **24px** 인데 칸이 50px 라
  `아직 없음` 이 `아직 / 없음` 두 줄로, 설명 `오늘 배정된 업무가 없습니다` 는 **4줄**로 접힌다.
  9개 모두 **폭 < 높이** — 이 레포가 표 셀에 대해 "사람이 못 읽는다" 고 정의한 모양이다.
- 기준: `e2e/fixtures/table-geometry.ts` 의 **`MIN_READABLE_CELL_PX = 60`** —
  *"이보다 좁은 본문 셀에 여러 줄 텍스트가 들어가면 사람이 읽지 못한다"*,
  판정 = `폭 < 60 && 높이 > 폭`. 실측 50px 은 그 하한 아래다.
  (표에 쓰는 하한을 지표 타일에 인용하는 것이므로 P1 로 올리지 않았다.)
  선언: `.ops-area .stats { grid-template-columns: repeat(3, minmax(0, 1fr)) }`(globals.css:1183) —
  주석은 *"영역 카드의 지표는 항상 셋이므로 여기서만 셋으로 못박는다"* 라고 적었는데,
  그 판단의 근거였던 **390px 카드**가 320px 화면에서는 **208px** 이다.
- 증거:
  - `out/C-deep.json → statTiles320 {gridTemplateColumns:"50px 50px 50px", tiles[0]{w:50, h:151, key:"오늘 이행률", val:"아직 없음", valFontSize:"24px", squashedLike:true}}` — **타일 9개 전부** `w:50` · `squashedLike:true`
  - `out/C-grid-resize.json → rows[42]` (`/ops` 320) `.stats[0..2] {minW:50, maxW:50}`
  - 스크린샷 `out/shots/C-ops-stats-320.png`
- 수정 제안: 카드가 좁아지면 지표도 한 줄에 셋을 고집하지 말고 두 줄로 접혀야 한다 —
  "셋이 한 줄" 이라는 사실보다 숫자가 읽히는 것이 먼저다.
- 재현 절차: 뷰포트 320×568 로 `/ops` 를 열고 `체크리스트` 카드 안 지표 3개를 본다.

---

### C-09
- 심각도: **P2**
- 영역: text (responsive 로 드러남)
- 위치: `http://localhost:3200/ops` 뷰포트 320 · 375px · `http://localhost:3200/today` 뷰포트 320px · Chromium
- 현상: 좁아진 칸에서 한국어가 **어절 한가운데서** 꺾인다. `word-break: normal` 이라 음절
  단위로 끊긴다.
  | 화면·폭 | 요소 | 칸 폭 | 꺾인 자리 |
  |---|---|---|---|
  | `/ops` 320 | `.stat-k` | 50px | `검토 대기 초` / `안` |
  | `/ops` 320 | `.stat-v` | 50px | `아직 없` / `음` |
  | `/ops` 320 | `.stat-d` | 50px | `아직 만든 초` / `안이 없습` / `니다` |
  | `/ops` 320 | `.stat-d` | 50px | `정상 기록 0` / `건은 접어 ` |
  | `/ops` 375 | `.stat-d` | 68px | `배정된 업무` / `가 없습니다` |
  | `/today` 320 | `.reg-hint` | 158px | `끝낸 일이` / `에요.` · `그대로 보여드` / `려요.` |
- 기준: 이 레포가 같은 문제를 이미 진단하고 고친 자리가 있다 —
  `globals.css:1436` `.tbl td { word-break: keep-all; overflow-wrap: break-word; }`
  주석: *"좁은 열에서 단어가 **한가운데서** 잘렸다 — `고객 캠페` / `인`(실측 2026-08-25).
  한글은 기본값이 음절 단위 줄바꿈이라 부자연스러운 자리에서 꺾인다."*
  같은 짝이 `h1,h2,h3`(214행)·`.chart-pareto-name`(503행)에도 있는데 **`.stat-*` 과
  `.reg-hint` 에는 없다**.
- 증거: `out/C-linebreak.json → [0] {path:"/ops", w:320, midWordCount:5, midWord[]}` ·
  `[1] {w:375, midWordCount:1}` · `[5] {path:"/today", w:320, midWordCount:1}`
  (대조: `/store` 320·375 와 `/onboarding` 375 는 **0건** — 계측기가 아무 데서나 발화하지 않는다)
- 수정 제안: 지표 라벨·값·설명과 안내 문구도 표 셀과 같은 줄바꿈 규칙(어절 경계에서만 끊기)을 따른다.
- 재현 절차: 뷰포트 320×568 로 `/ops` 를 열고 `체크리스트` 카드의 `검토 대기 초안` 라벨을 본다 —
  `초` 와 `안` 이 갈라져 있다.

---

### C-10
- 심각도: **P2**
- 영역: responsive
- 위치: `http://localhost:3200/store` · 뷰포트 **1199px → 1200px** 경계 · Chromium
- 현상: 창을 **넓혔는데 열이 줄어든다.** 기능 허브 카드가
  1199px 에서 **3열(354.3px)**, 1200px 에서 **2열(476px)**, 1280px 에서 다시 **3열(340px)** 이다.
  같은 내용이 1px 넓어졌다고 한 열 사라졌다가 80px 뒤에 돌아온다.
  원인은 프리셋 두 값이 같은 지점에서 함께 바뀌기 때문이다 —
  `--rail` 72 → **196**(+124px 잠식)과 `--content-cols` 1 → 2 가 겹쳐 본문 폭이
  **1087 → 964px 로 오히려 줄어든다**.
  같은 자리에서 `/ops` 의 영역 카드는 반대로 1열 → 3열로 뛴다(1087px 짜리 카드 3장 → 310.7px 3장).
- 기준: `--rail`(72/196/240)·`--content-cols`(1/2/3) 프리셋 — globals.css:57~58, 160행·165행.
  두 토큰 값 자체는 **선언대로 정확히 적용된다**(아래 "확인해서 문제 없던 것" 참조).
  프리셋 경계에서 열 수가 단조롭지 않아도 된다는 선언은 없으므로 P2 로 둔다.
- 증거: `out/C-grid-resize.json → rows[119] {path:"/store", w:1199, grids[0]{sel:".hub-grid", minW:354.3, rowCounts:[3,3,3,1]}}` ·
  `rows[120] {w:1200, grids[0]{minW:476, rowCounts:[2,2,2,2,2]}}` ·
  `rows[121] {w:1280, grids[0]{minW:340, rowCounts:[3,3,3,1]}}`
  (새로 열어 재확인: `out/C-verify-fresh.json → rows[13],[14],[15]`)
- 수정 제안: 1200~1279 구간에서만 카드가 커졌다 작아지는 것이 눈에 띈다 — 레일이 넓어지는
  지점과 본문 단이 늘어나는 지점을 같은 값에 두지 않는 편이 낫다.
- 재현 절차: `/store` 를 열고 창 폭을 1199 → 1200 으로 1px 넓힌다. 카드가 3열에서 2열이 된다.

---

### C-11
- 심각도: **P2**
- 영역: responsive
- 위치: `http://localhost:3200/today` 뷰포트 1024×768 · 1280×800 · `http://localhost:3200/settings/policy` 뷰포트 1024×768 · Chromium
- 현상: 우하단 고정 어시스턴트 진입점(`button.asst-entry`, 1024 에서 **193×48**)이 표의
  **조작요소를 덮는다.** 9점 격자로 그 아래를 확인한 결과:
  | 화면·뷰포트 | 덮인 것 |
  |---|---|
  | `/today` 1024×768 | `자세히 보기`(표 링크) · `8월 26일 오전 10:43`(갱신 칸) |
  | `/today` 1280×800 | `자세히 보기` |
  | `/settings/policy` 1024×768 | **`자세히` 버튼** · 권한 요약 셀 2개 |
  세로로 스크롤하면 피할 수 있으므로 영구 차단은 아니다.
  375·320px 에서는 라벨이 접혀 56×48 이 되고 덮는 것이 **0종**이다(`max-width:520px` 규칙, 1675행).
- 기준: 덮음 자체를 금지하는 선언은 없으므로 P1 로 올리지 않는다. 다만 C-04·C-05 와
  **같은 조작요소**를 덮으므로 함께 본다 — 하나는 스크롤 밖으로 밀고 하나는 위를 가린다.
- 증거: `out/C-fixed-overlay.json → [0] {path:"/today", w:1024, fixed[0]{sel:"button.asst-entry", w:193, h:48, coveredCount:2, covered:["td|8월 26일 오전 10:43|조작요소","td|자세히 보기|조작요소"]}}` ·
  `[5] {path:"/settings/policy", w:1024, fixed[0].covered:["...","td|자세히|조작요소","button|자세히|조작요소"]}` ·
  `[2],[3]` (375·320 에서 `coveredCount:0`)
- 수정 제안: 진입점이 표의 마지막 행 위에 겹치지 않도록 본문 아래 여백을 진입점 높이만큼 둔다.
- 재현 절차: 뷰포트 1024×768 로 `/settings/policy` 를 열고 표를 아래로 스크롤한다 —
  어느 행의 `자세히` 는 어시스턴트 버튼 아래로 들어간다.

---

### C-12
- 심각도: **P3**
- 영역: responsive
- 위치: 전 화면 · 뷰포트 **320px** · Chromium
- 현상: 좌측 레일이 **모든 폭에서 살아 있다** — 320px 에서도 72px 를 차지한다.
  본문 좌우 여백 20px 씩을 더하면 고정 크롬이 **112px**, 곧 320px 화면의 **35%** 다.
  내용에 남는 폭은 **208px**. 이것이 C-01·C-03·C-08 이 320px 에서 터지는 공통 조건이다.
  (`@media (max-width:920px)` 의 `.sidebar { display:none }` + `.mobile-appbar` 규칙(593행)은
  **구 `.app-shell` 전용**이라 현재 `.pos-shell` 에는 적용되지 않는다.)
- 기준: 기준 문서에 근거가 없다 — 오히려 `globals.css:1675` 주석이 *"모바일의 이동 경로는
  하단 탭이 아니라 좌측 레일"* 이라고 **명시적으로 결정**했다. 그래서 P3(선호)로 둔다.
  다만 위 세 지적의 여유 폭을 결정하는 값이므로 숫자를 남긴다.
- 증거: `out/C-grid-resize.json` — 320px 14개 화면 전부 `railToken:"72px"`, `railActualW:72`,
  `railNavLabelsVisible:0` (`node lib/c-report.mjs rails`)
  · `out/C-inbox-320.json → before.contentClientW: 248` (320 − 72)
- 수정 제안: 없음(결정 사항). 320px 지원이 목표라면 레일 폭이 그 결정의 비용으로 기록될 값이다.

---

## 확인해서 **문제 없던 것** (0건을 근거와 함께 남긴다)

> ⚠️ 아래 0건은 전부 **양성 대조를 먼저 통과한 계측기**로 잰 값이다.

| 항목 | 결과 | 증거 |
|---|---|---|
| **표 셀 짓눌림** (한글이 한 글자 폭으로 세로로 흐르는 결함) | **1,792 셀 검사 · 0건.** 가장 좁은 셀이 **72px**(`/today` `근거` 열)로 하한 60px 위. 표는 짓눌리는 대신 `.tbl-wrap` 안에서 가로로 스크롤한다 — 설계대로다 | `out/C-cells-tables.json → grid[]` (7표 × 8뷰포트=56). 계측기 발화 확인: `out/C-positive-control.json → {squashed:true}` |
| **카드 그리드 폭 균일성** | **350 조합 전부 편차 ≤ 1px.** `auto-fill minmax(min(320px,100%),1fr)` 이 모든 프리셋에서 균일한 트랙을 만든다. 마지막 줄이 한 장인 경우(`rows:[3,3,3,1]`)도 카드 폭이 앞 줄과 같다 — `auto-fill` 이 트랙을 남기는 의도대로다 | `out/C-grid-resize.json → rows[].grids[].spread` (최댓값 0.1px, `/ops` 1599 `.stats`) |
| **`--rail` 3단 · `--content-cols` 3단 경계** | **선언대로 정확.** 72px(≤1199) / 196px(1200~1599) / 240px(≥1600), 실측 `.pos-rail` 폭이 토큰과 1px 오차 없이 일치. `--content-cols` 1/2/3 도 같은 경계. `--topbar-h` 는 64 기본 · 52(높이 ≤800) · 68(≥1600), `--font-base` 15 → 16(≥1600) | `node lib/c-report.mjs rails` · `out/C-grid-resize.json → rows[].railToken / railActualW / contentCols / topbarH / fontBase` |
| **`/today` 브리핑 보드 잘림** (이 화면의 전력) | **재현되지 않음.** 1280×520 · 1280×800 · 1366×768 · 1440×900 에서 `clipped` **0건**. `.pos-content` 는 `overflow: hidden auto` 라 세로가 실제로 스크롤된다(1280×520 에서 `scrollTop` 최대 **842**). 1024×600 의 `clip 2` 는 보드가 아니라 **C-02 의 레일·스위처**다 | `out/C-deep.json → lowViewport[0..6]` |
| **브라우저 확대 200%** | **폭 축소로 생기는 결함과 동일할 뿐, 새 결함 없음.** 방법 = `document.body.style.zoom` 이 아니라 **CSS 픽셀 뷰포트를 절반으로**(1280→640, 1440→720). 640px 에서 `/today` 는 C-04(표 행동 4건), `/settings/policy` 는 C-05(10건), 전부 C-02(레일 스위처 3건)를 보인다. `/onboarding` 은 640px 이 임계 560px 위라 **정상**(`formOut: 0`) | `out/C-deep.json → zoom200[0..5]` · 스크린샷 `out/shots/C-zoom200-*.png` |
| **표가 페이지를 미는가** | **아니오 — 표는 자기 안에서 스크롤한다.** 350 조합 전부 `hscroll: false` 이고 `.tbl-wrap { overflow-x: auto }` 가 실제로 동작한다(`scrollsHorizontally: true`). 🔒 다만 **`hscroll:false` 자체는 통과 신호가 아니다** — `html,body{overflow-x:hidden}` 때문이며, 그것이 C-01·C-03·C-06 의 잘림을 **스크롤바 없이** 만드는 장치다 | `out/C-cells-tables.json → grid[].tables[].scrollsHorizontally` · `out/C-scroll-reachability.json → windowScrollXAfterTry: 0` |
| **`/cases/<id>` 상세** | 320~1920 **전부 정상** — 잘림·짓눌림·표 행동 밀림 0건. ≤1199 에서 나오는 3건은 C-02 의 레일 스위처뿐 | `out/C-extra-case-login.json → rows[0..5]` |
| **`/store` 허브 카드** (2026-08-26 카드 그리드 전환) | 320~1920 **전부 정상.** 카드 폭 균일, 마지막 줄 어색함 없음, 잘림 0건 | `out/C-grid-resize.json → rows[112..125]` |
| **`.approval-basis` 가 320~375 에서 뷰포트를 넘음** | **결함 아님** — `.tbl-wrap` 안에 있어 가로 스크롤로 닿는다(`scroller` 가 잡혔다). 같은 228px 바닥인데 `/notifications`(C-03)만 결함인 이유가 이것이다 | `out/C-grid-resize.json → rows[28..30].grids[].maxRight` vs `outsideUnreachable` |

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| `/ops/checklist-status` · `/settings/stores` 의 **표** | 브리프가 "표가 있는 화면" 으로 지목했으나 **1440px 에서 `table.tbl` 이 0개**였다(본문 길이 474 · 852자). 빈 상태이거나 게이트로 보인다 — 상태 판단은 B(state) 영역이라 결함으로 세지 않았다 | 표가 렌더되는 시드/역할로 다시 열어 셀 기하 재측정 |
| 실제 터치 기기의 가로 스크롤 제스처 | Chromium 데스크톱에서만 쟀다. `overflow:hidden` 상자는 데스크톱에서 스크립트로만 밀린다 — 터치에서도 같은지는 실기 확인이 필요하다. (다만 C-01 은 **포커스로도** 전체가 안 보이므로 결론은 안 바뀐다) | 실 PoS 터치 패널 1대 |
| 브라우저 확대의 **네이티브** 200% | CSS 픽셀 뷰포트 절반으로 근사했다(브리프가 정확한 근사라고 지정한 방법). Chromium `Page.setDeviceMetricsOverride` 의 실제 `zoom` 경로는 안 썼다 | 실기 Ctrl+ 2회 |
| `--content-cols: 3` 이 실제로 3단으로 쓰이는 화면 | 1600px 이상에서 토큰은 3이지만, 본문 자식 대부분이 `grid-column: 1/-1`(781행)이라 3단 배치를 **직접 쓰는 화면을 못 찾았다**. `.pos-cols` 는 786행 주석대로 현재 본문에서 쓰이지 않는다 | `data-span` 을 쓰는 화면 목록 |
| Firefox · Safari | Chromium 만 썼다. `minmax(min(…,100%),1fr)` 의 내재 크기 해소는 엔진마다 다를 수 있어 C-01 의 임계 폭이 달라질 수 있다 | 다른 엔진 1회 |

---

## 범위 밖 관찰

- **`/work`**(직원 표면, 범위 밖): 인벤토리 확인만 했다 — 200 응답, 본문 짧음. 측정하지 않았다.
- **`/settings/policy` 표의 5번째 열 머리(`<th>`)가 비어 있다** — 내 계측기가 `#4` 로 표기한 이유다.
  머리 없는 열에 `자세히` 버튼이 들어 있다. 반응형 결함은 아니고 표 의미(a11y/text) 쪽이라
  D 담당 영역에 남긴다. 증거: `out/C-cells-tables.json → grid[40].tables[0].headers`
  = `["기능","자동 처리","승인 없이 실행 허용","절대 금지",""]`.
- 콘솔 오류·5xx: 측정한 19개 조합 전부 **5xx 0건**(`out/C-verify-fresh.json → rows[].bad5xx`).

---

**요약: P0 1 · P1 5 · P2 5 · P3 1 (총 12건)**

> 🔴 C-01 은 처음 P0 으로 적었다가 **측정 결과로 P1 로 내렸다** — 375px 에서 주소를 48자
> 쳐 보니 브라우저가 컨테이너를 대신 밀어 캐럿이 계속 보였고 제출 버튼도 닿았다.
> 등급을 내렸다고 결함이 작아진 것은 아니다(입력칸 전체를 볼 수 있는 순간이 없다).
> 반대로 C-02 는 P0 을 유지한 근거와 **반대 증거를 함께** 적어 뒀다.
