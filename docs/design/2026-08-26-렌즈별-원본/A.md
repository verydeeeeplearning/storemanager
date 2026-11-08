> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# A — 흐름(flow) · 텍스트(text)

**P0 1 · P1 12 · P2 11 · P3 1 (총 25)**

가장 중요한 셋만 먼저 적는다.

1. **선택 매장이 화면에 안 적혀 있어서, 로그인 직후 운영 화면 5장이 "할 일 없음" 으로 읽힌다** (A-02).
   기본 매장(광안점)에서 "없습니다/0건" 문구가 **25개**인데, 매장을 수성점으로 바꾸면 **5개**로 줄고
   4화면은 0이 된다. 빈 화면의 5분의 4가 *"자료가 없다"* 가 아니라 *"다른 매장을 보고 있다"* 였다.
   그런데 `/ops` 는 그 매장 이름을 **한 글자도 적지 않는다**.
2. **케이스 상세가 어느 매장 일인지 말하지 않고, 화면에 보이는 유일한 매장명이 틀렸다** (A-04).
   브리핑은 `수성점` 이라 하고, 상세 본문에는 매장명이 0건이며, 셸은 `광안점` 을 띄운다.
3. **`/settings/consents` 는 "동의와 철회" 를 이름으로 내걸고 99행을 보여 주는데 철회 조작이 0개다** (A-01).

이전 진단서 §2(번역체)는 **거의 다 해결됐다** — 지적된 24개 문자열 전부 사라졌고,
한글에 걸린 `uppercase`·`letter-spacing` 도 0건이다(양성 대조 통과). 다만 §2.2 가 말한
**"네 층에서 각각 샌다"** 는 구조는 남아서, 이번엔 **검사 목록에 없는 화면 4장**에서 다시 샜다.

---

## 확인한 것

- **뷰포트/브라우저**: 1440×900 · Chromium (Playwright). 로그인 세션 `out/owner.json`.
- **연 화면 (25 + 동적 3)**: `/login`(비로그인) `/today` `/cases/<id>` `/notifications` `/notifications/approvals`
  `/ops` `/ops/checklist-status` `/ops/schedule` `/ops/tasks` `/ops/attendance`
  `/store` `/store/margin` `/store/inventory` `/store/grants` `/store/inquiries` `/store/incidents` `/store/campaigns`
  `/onboarding` `/onboarding/stores/<id>` `/settings` `/settings/policy` `/settings/stores` `/settings/billing`
  `/settings/members` `/settings/consents` `/settings/notifications` `/settings/account` `/support`
- **실제로 조작한 것**: 링크 클릭 이동 23쌍 · `page.reload()` 3회 · `page.goBack()` 6회 ·
  매장 전환기 열기/선택 · 폼 입력 5칸 · 승인 버튼 클릭 1회(**쓰기 요청을 네트워크 층에서 차단한 상태** — 아래 참고).

> 🔒 **실 DB 를 건드리지 않았다.** 승인 버튼을 누를 때는 `page.route()` 로 GET/HEAD 가 아닌 모든 요청을
> `abort` 했다. 확인 단계가 있으면 다이얼로그가 먼저 뜨고 요청이 아예 안 생기며, 없으면 요청이 나가고
> 그 요청이 차단된다 — 어느 쪽이든 관측되고 어느 쪽이든 DB 에 닿지 않는다.
> 실제로 나간 것은 `POST /api/approvals` 1건이고 `abort` 됐다 (`out/A-flow2-approvals.json → blockedWrites`).

### 만든 산출물

| 파일 | 내용 |
|---|---|
| `out/A-text-all.json` | 25화면의 `body.innerText` + 링크/버튼/h1 전량 |
| `out/A-flow1-today-case.json` | `/today` → 케이스 상세 → 새로고침 → 뒤로가기 |
| `out/A-flow2-approvals.json` | 승인 클릭 · 다이얼로그 유무 · 차단된 쓰기 요청 |
| `out/A-flow3-hubs.json` | 오류 안내 기하 · `/store`·`/settings`·`/onboarding` 왕복 23회 |
| `out/A-flow4-state.json` | 새로고침/뒤로가기 입력 보존 · 매장 전환기 · 폼 초기 상태 |
| `out/A-flow5-storescope.json` | 매장 전환 전/후 `/ops` 5화면 전문 비교 |
| `out/A-flow6-contradiction.json` | `/ops` 카드 내 모순의 좌표 · 🚨 배너 분포 · 케이스 작업 폼 |
| `out/A-flow7-misc.json` | 외부 링크 · 결제 화면 · 검증 오류 · 기본 매장 |
| `out/A-flow8-login-lock.json` | 비로그인 리디렉트 · 🔒 글리프 · 폼 필드 배선 |
| `out/A-jargon.json` | 기존 센서와 **같은 정규식**으로 훑은 은어 + 등재 여부 |
| `out/A-text-audit.json` | 날짜 표기 8종 · 용어 변형 · `←` 링크 유무 |
| `out/A-labels.json` | 화면별 조작 요소 이름 · 중복 · 빈 화면 안내 |
| `out/A-naming.json` | 링크 라벨 → 도착 화면 제목 23쌍 |
| `out/A-scroll-restore.json` | 뒤로가기 스크롤 복원 (이동 전 오프셋까지 기록) |
| `out/A-prev-diagnosis.json` | 이전 진단서 §2 대조 |
| `out/A-consents-controls.json` `out/A-lock-glyph.json` `out/A-store-hub-cards.json` `out/A-case-store-scope.json` `out/A-case-to-feature-jump.json` | 개별 확증 |
| `out/A-positive-control.json` | 🔒 **양성 대조** |
| `out/shots/A-*.png` | 캡처 15장 |

### 콘솔·응답

측정 8회를 통틀어 **5xx 0건 · 4xx 0건**이다. 콘솔 오류는 한 종류(`net::ERR_FAILED`)뿐이고
그것은 **내가 승인 요청을 일부러 차단해서 난 것**이다 — 제품 결함이 아니다.
증거: `out/A-console-summary.json` → `fivexx: []`, `badResponses: []`.
페이지 이동 실패(`ECONNRESET` 등)로 재시도한 화면도 없다(`out/A-text-all.json` 의 `err` 전부 빈 문자열).

### 🔒 양성 대조 (0건을 통과로 세지 않았다)

이전 진단서 §2.1(한글에 걸린 `uppercase`·`letter-spacing`)을 재니 **0건**이 나왔다.
0 이 부재인지 계측 고장인지 가르려고 브라우저 안에서만 위반을 심었다.

- **첫 씨앗은 발화하지 않았다** — `.stat-l/.stat-v` 를 겨눴는데 `/today` 에 그 클래스가 없었다.
  `NO SIGNAL` 은 "위반이 없다" 가 아니라 **"씨앗이 대상에 닿지 않았다"** 였다.
- 클래스 이름을 짐작하지 않고 **런타임에 한글 노드를 찾아** 심자 `upper 0→2 · wide 0→2` 로 발화했다.
  → `out/A-positive-control.json → verdict: "INSTRUMENT FIRES"`. 그러므로 §2.1 의 0건은 진짜 부재다.
- 은어 정규식 6종도 씨앗으로 먼저 확인했다 (`out/A-jargon.json → positiveControl`).
  `REF_PREFIX` 의 첫 씨앗(`menu_cost:` — 밑줄이라 이 패턴 대상이 아니다)이 안 물어서
  **화면에서 실제로 본 문자열**로 갈아 끼웠다.

---

### 🔒 자기검증 — 인용한 수치가 전부 파일에 있는가

`lib/a-verify-claims.mjs` 가 이 보고서의 `증거:` 줄을 하나씩 열어 값을 대조한다.
**50/50 통과** (산출물 21개 존재 + 지적 25건의 수치 + §2.1·§3.4 대조 + 내가 **버린** 주장 1건).

> 🔒 이 검증기가 공허하지 않다는 증거: 첫 실행에서 **2건이 빨갛게 났다**(A-13·A-25).
> 원인은 주장이 틀린 것이 아니라 **내가 읽는 쪽이 틀린 것**이었다 — 기록 헬퍼가
> `{name, ...data}` 로 저장하는데 `data` 가 배열이면 전개가 `{0:…,1:…,name:…}` 이 되어
> `.length`·`.every` 가 없다. 고친 뒤 두 건 다 통과했다.

---

## 지적

> **심각도 근거에 대해.** BRIEF §4 규칙 2 는 P0·P1 에 *토큰 이름 / WCAG 번호 / `globals.css` 선언*
> 중 하나를 요구한다. 아래 P0·P1 12건 중 **6건은 WCAG 번호나 레포 정본 문서를 댄다**
> (A-06 3.3.4 · A-07 3.3.1 · A-12 3.3.2 · A-13 3.3.1 · A-10·A-11 `10_UIUX_진단_개선계획`).
> 나머지 6건(A-01~A-05·A-08·A-09)은 그런 번호가 없고, 대신 **이 제품이 다른 화면에서 이미
> 지키고 있는 규칙**을 근거로 댄다 — 하위 20화면 중 11장이 `←` 를 달았다든지, 하위 4화면이
> 부제에 매장을 적는다든지. 측정값과 비교 대상을 매번 함께 적었으니, 그 근거가 약하다고
> 보시면 P2 로 내려 주시면 된다. 지어낸 수치는 없다(위 자기검증).

### A-01
- 심각도: **P0**
- 영역: flow
- 위치: http://localhost:3200/settings/consents · 뷰포트 1440px · Chromium
- 현상: 화면 부제와 설정 허브 카드가 둘 다 **"수집 목적별 동의와 **철회**"** 라고 적는데,
  이 화면의 조작 가능 요소는 **1개**뿐이고 그것은 전역 질문 버튼(`무엇이든 물어보기`)이다.
  동의 행은 **99행**인데 철회 버튼·토글·체크박스·링크가 **0개**다. 본문에서 `철회` 라는 낱말은
  부제 한 줄에만 나온다. 필터·검색·페이지 나눔도 없어 99행이 한 화면에 통째로 쏟아진다.
- 기준: 화면이 스스로 선언한 목적(`수집 목적별 동의와 철회`) — 그 흐름을 완료할 수 없다.
  BRIEF §6 P0 "흐름을 완료할 수 없음".
  ⚠️ **WCAG 번호도 토큰 이름도 아니다.** 근거는 화면 자신의 문구 하나뿐이므로,
  BRIEF §4 규칙 2 를 엄격히 적용하면 등급이 내려간다. 그래도 P0 로 올린 이유는
  "선호" 가 아니라 **선언된 기능의 부재**를 재현·계측했기 때문이다. 판단은 넘긴다.
- 증거: `out/A-consents-controls.json` → `count: 1`, `items[0].text: "무엇이든 물어보기"`,
  `rowCount: 99`, `withdrawLines: ["수집 목적별 동의와 철회"]` · 캡처 `out/shots/A-consents-1440.png`
- 수정 제안: 철회를 이 화면에서 할 수 없다면 부제에서 "철회" 를 빼고 어디서 할 수 있는지(또는 아직 안 된다는 것을)
  한 줄로 적는다. 할 수 있게 만든다면 행마다 철회 조작을 두고, 99행에는 목적·주체 기준 필터를 얹는다.
- 재현 절차:
  1. `/settings` 를 열고 `동의 관리` 카드를 누른다.
  2. 화면 전체를 훑는다 — 어떤 행에도 조작 요소가 없다.
  3. `document.querySelectorAll('button, a[href], input, select, [role=switch]')` 로 세면 셸 밖에 1개다.

---

### A-02
- 심각도: **P1**
- 영역: flow
- 위치: http://localhost:3200/ops · 뷰포트 1440px · Chromium
- 현상: `/ops` 의 숫자는 **셸에서 선택된 매장 하나**의 것인데, 이 화면 어디에도 그 매장 이름이
  **한 글자도 없다**(`mentions광안: false`). 그런데 같은 화면의 케이스 목록은 **다른 매장**(해운대점·수성점)을
  이름과 함께 보여준다. 즉 한 화면에 두 범위가 섞여 있고 어느 쪽이 어느 매장인지 화면이 말하지 않는다.
  하위 화면 4장은 부제에 매장을 적는데(`광안점 · 2026-08-26`) **허브만 안 적는다.**
  기본 선택 매장은 `광안점`(목록 첫 번째)이고, `/today` 가 "확인할 곳 3곳" 으로 지목하는
  수성점·칠곡점·해운대점에 **광안점은 없다.** 그래서 로그인 직후 운영 5화면의
  "없습니다/0건" 문구가 **25개**다.
- 기준: 같은 제품의 하위 4화면이 이미 지키는 규칙(부제에 매장명) — 허브만 어긴다.
  BRIEF §6 P1 "사용자가 잘못 이해함".
- 증거: `out/A-flow5-storescope.json`
  → `steps[ops.fromBriefing].mentions광안: false`
  → `steps[ops.before]` 합계 빈문구 25 (`/ops` 13 · checklist 4 · tasks 2 · attendance 3 · schedule 3)
  → `steps[ops.after]` 같은 5화면 합계 **5** (checklist·tasks·attendance 는 0)
  → `diff` 5화면 전부 `changed: true`
  캡처 `out/shots/A-ops-default-store-1440.png` vs `out/shots/A-ops-suseong-store-1440.png`
- 수정 제안: `/ops` 부제에 선택 매장을 적고(하위 화면과 같은 형식), 매장 범위 숫자와 전사 케이스 목록을
  시각적으로 갈라 놓는다. 첫 진입 매장은 "확인할 곳" 중 하나로 연다.
- 재현 절차:
  1. 새 세션으로 `/today` 를 연다 → 전환기가 `광안점`, 본문은 수성점·칠곡점·해운대점 카드.
  2. 좌측 `운영` 을 누른다 → 이행률 `아직 없음`, 초안 `0건`, 근태 `0건`.
  3. 전환기에서 `수성점` 을 고르고 `/ops` 를 다시 본다 → 40% · 1건 위반 · 2건.

---

### A-03
- 심각도: **P1**
- 영역: flow
- 위치: http://localhost:3200/ops (수성점 선택 상태) · 뷰포트 1440px · Chromium
- 현상: 근태 카드가 세로로 **74px** 안에서 자기 자신과 모순된다 —
  `확인 필요 2건`(top 333) · `급여 영향 2건` 바로 아래 `지금 확인할 일이 없습니다.`(top 407, 같은 열 left 1046).
  근무표 카드도 같다 — `검토 대기 초안 1건`·`법정 제약 1건 위반`·`공석 1칸` 아래
  `지금 확인할 일이 없습니다.`(top 487, left 640). 두 문장이 같은 카드 안에 있고 둘 다 굵게 읽힌다.
- 기준: BRIEF §6 P1 "사용자가 잘못 이해함". 같은 카드의 두 진술이 반대다.
- 증거: `out/A-flow6-contradiction.json` → `steps[ops.contradiction].empties` 2건의 좌표와
  `counts` 의 `stat-v` 좌표 · 캡처 `out/shots/A-ops-contradiction-1440.png`
- 기존 센서와의 관계: `e2e/demo/tests/06-no-contradiction.spec.ts` 가 이미 모순 7종을 지키지만
  전부 **화면과 화면 사이**(허브↔상세, 과금 수, 지도 상태, `/today`↔알림함)다.
  **한 카드 안의 모순**을 보는 검사는 없고, 그 파일에 `/ops` 를 여는 테스트도 없다.
- 수정 제안: 그 자리의 문장은 목록이 비었다는 뜻이므로 무엇의 목록인지 붙여 적고
  (예: `아직 올라온 정정 요청이 없습니다`), 위 숫자가 0이 아닌 카드에서는 대신 그 항목으로 가는 길을 준다.
- 재현 절차:
  1. 전환기에서 `수성점` 을 고른다.
  2. `/ops` 를 연다 → 오른쪽 근태 카드에서 `확인 필요 2건` 과 `지금 확인할 일이 없습니다.` 를 동시에 본다.

---

### A-04
- 심각도: **P1**
- 영역: flow / text
- 위치: http://localhost:3200/cases/1b2a7533-452e-5d50-bb6c-0e96f304156f · 뷰포트 1440px · Chromium
- 현상: 이 케이스는 `/today` 에서 **`수성점 · 마진 분석`** 으로 소개된다. 그런데 상세 화면 본문에는
  매장명이 **0건**이고, 화면에 보이는 **유일한 매장명은 셸 전환기의 `광안점`** 이다 — 틀린 매장이다.
  앱은 이 케이스가 수성점 것임을 알고 있다(`마진 분석 화면에서 자세히 보기 →` 를 누르면
  전환기가 수성점으로 바뀌며 수성점 마진 화면이 열린다). 아는데 상세 화면에서만 말하지 않는다.
- 기준: BRIEF §6 P1 "사용자가 잘못 이해함". `/notifications` 의 같은 케이스 카드는 `매장 수성점` 을 명시한다 —
  같은 제품 안에서 이미 지켜지는 규칙을 상세 화면만 어긴다.
- 증거: `out/A-case-store-scope.json` → `storeNamesInBody: []`, `shellSwitcherShows: "광안점"`,
  `todayCardSaysStore: "수성점"` · `out/A-case-to-feature-jump.json` → 점프 후 `switcher: "수성점사용 중"`
  · 캡처 `out/shots/A-case-detail-1440.png`
- 수정 제안: 제목 위 eyebrow 를 `마진 분석` 이 아니라 `수성점 · 마진 분석` 으로 적는다(브리핑 카드와 같은 형식).
- 재현 절차:
  1. `/today` 에서 `직접원가 기준 적자 메뉴 확인 필요` 카드가 `수성점` 이라고 적은 것을 확인한다.
  2. 그 행의 `자세히 보기` 를 누른다.
  3. 상세 화면에서 매장명을 찾는다 — 좌상단 전환기의 `광안점` 뿐이다.

---

### A-05
- 심각도: **P1**
- 영역: flow
- 위치: 하위 화면 20장 전체 · 뷰포트 1440px · Chromium
- 현상: 상위로 돌아가는 `←` 링크가 하위 화면 20장 중 **11장에만** 있다.
  **있음**: `/notifications/approvals`(← 알림함) · `/store/*` 6장(← 매장) · `/settings/members`·`/settings/notifications`·`/settings/account`·`/support`(← 설정)
  **없음**: `/ops/checklist-status` `/ops/schedule` `/ops/tasks` `/ops/attendance` `/settings/policy` `/settings/stores` `/settings/billing` `/settings/consents` `/cases/<id>`
  `/settings` 한 허브 안에서만 봐도 8개 항목 중 **4개만** 있고 4개는 없다 — 같은 깊이, 같은 진입 경로인데 다르다.
  가장 자주 밟는 `/cases/<id>` 에도 없고, 브라우저 뒤로가기는 **스크롤 위치를 복원하지 않는다** —
  1440×700 에서 목록을 끝까지(`scrollTop 662/662`) 내리고 상세로 들어갔다 뒤로 오면 **0** 이 된다.
  (스크롤 컨테이너가 `div.pos-content` 라 브라우저 기본 복원이 걸리지 않는다.)
  `/ops/schedule` 은 `/ops` 와 `/store` 두 허브에서 도달하는데 **어느 쪽으로도 돌아가는 링크가 없다.**
- 기준: 제품이 이미 채택한 패턴(`← <상위 이름>`)의 불균일 적용. BRIEF §6 P1 "사용자가 막힘".
- 증거: `out/A-text-audit.json` → `summary.backAffordance.withArrowBack`(11) / `withoutArrowBack`(9)
  · `out/A-flow3-hubs.json` → `steps[settings.roundTrips]` 8행 중 `arrowBack: []` 4행,
  `steps[store.round-trip]` 의 `/ops/schedule` 행 `arrowBack: []`
  · **`out/A-scroll-restore.json`** → `afterManualScroll.top: 662` (max 662) → `afterGoBack.top: 0`, `restored: false`
  · `out/A-flow1-today-case.json` → `steps[back.toToday]` `innerTop: 0`
  ⚠️ 첫 측정은 **이동 전 실제 오프셋을 기록하지 않아서** "정말 스크롤돼 있었나" 를 증명하지 못했다.
  낮은 뷰포트로 다시 재고 전/후를 둘 다 남긴 것이 `A-scroll-restore.json` 이다.
- 수정 제안: 하위 화면 전부에 `← <상위 이름>` 을 단다. 두 허브에서 도달하는 화면은 온 곳을 따라 적는다.
  목록 → 상세 → 뒤로 갈 때 목록의 스크롤 위치를 복원한다.
- 재현 절차:
  1. `/settings` → `업장 관리` → 화면 상단에 `←` 가 없다. 뒤로 → `구성원 · 초대` → `← 설정` 이 있다.
  2. `/today` 를 아래로 내리고 `자세히 보기` → 뒤로가기 → 목록이 맨 위로 돌아가 있다.

---

### A-06
- 심각도: **P1**
- 영역: flow
- 위치: http://localhost:3200/notifications/approvals · 뷰포트 1440px · Chromium
- 현상: `실행 승인 (재개 대기)` 를 **한 번 누르면 곧바로** `POST /api/approvals` 가 나간다.
  확인 다이얼로그가 없고(`dialogNodes: []`, 네이티브 `dialog` 이벤트 0건), 되돌리는 조작도 화면에 없다.
  화면 스스로 이 행동을 *"승인하면 실행이 재개되지만…"* 이라고 설명한다 — 에이전트 실행을 재개시키는,
  이 화면에서 가장 되돌리기 어려운 조작이다. 같은 표의 `제안 채택/반려` 는 스스로
  *"제안 상태만 바꾸며 실제 실행은 하지 않습니다"* 라고 적는데도 **셋 다 확인 단계가 없다** — 위험이 다른데 대우가 같다.
- 기준: WCAG 2.2 AA **3.3.4 Error Prevention (Legal, Financial, Data)** — 데이터를 바꾸는 제출은
  되돌릴 수 있거나(Reversible), 검증되거나(Checked), **확인 단계**(Confirmed)가 있어야 한다. 셋 다 없다.
- 증거: `out/A-flow2-approvals.json` → `steps[approvals.afterClick]`
  `dialogNodes: []` · `nativeDialogs: []` · `writeRequests: [{"method":"POST","url":"/api/approvals"}]`
  · 캡처 `out/shots/A-approvals-before-1440.png`
- 수정 제안: `실행 승인` 에만 확인 단계를 붙이고, 그 단계에서 *무엇이 재개되고 무엇이 외부로 나가는지*
  한 줄로 다시 보여 준다(표의 `안 하면` 문장이 이미 그 재료다).
- 재현 절차:
  1. `/notifications/approvals` 를 연다.
  2. 세 번째 행의 `실행 승인 (재개 대기)` 를 누른다 → 아무것도 묻지 않고 요청이 나간다.
  (⚠️ 이 리뷰에서는 쓰기 요청을 네트워크 층에서 차단한 상태로 눌렀다.)

---

### A-07
- 심각도: **P1**
- 영역: flow / text
- 위치: http://localhost:3200/notifications/approvals · 뷰포트 1440px · Chromium
- 현상: 승인이 실패하면 안내가 **화면 맨 위**(top 120)에 뜨는데 누른 버튼은 top 662 다 —
  세로로 **542px** 떨어져 있다. 게다가 문구가 `네트워크 연결을 확인한 뒤 다시 시도해 주세요.` 한 줄뿐이라
  **검토 대기 3건 중 어느 항목이 실패했는지** 말하지 않는다. 행 쪽에는 아무 표시도 남지 않고
  버튼도 원래 모습 그대로다.
- 기준: WCAG 2.2 A **3.3.1 Error Identification** — "오류가 난 **항목**이 식별되고 텍스트로 설명돼야 한다".
  항목 식별이 없다.
- 증거: `out/A-flow3-hubs.json` → `steps[approvals.errorGeometry]`
  `buttonBox.y: 662` · `error.top: 120` · `verticalGapPx: 542` · `error.role: "status"`
  · 캡처 `out/shots/A-approvals-error-1440.png`
- 수정 제안: 실패 안내를 실패한 **행 안에** 두고 항목 이름을 넣는다
  (예: `오픈·마감 점검 … 승인을 보내지 못했습니다 — 다시 시도`). 상단 배너를 유지한다면 항목명을 문장에 넣는다.
- 재현 절차:
  1. 네트워크를 끊거나 쓰기 요청을 차단한 상태로 `/notifications/approvals` 를 연다.
  2. 세 번째 행의 승인 버튼을 누른다 → 안내는 표 위쪽에만 뜬다.

---

### A-08
- 심각도: **P1**
- 영역: flow / text
- 위치: http://localhost:3200/settings/billing · 뷰포트 1440px · Chromium
- 현상: 설정 허브의 `결제 · 구독` 카드는 **"이용 요금과 과금 대상 매장"** 을 약속한다.
  화면에는 **요금이 한 번도 나오지 않고**(`원`·`₩`·요금제·플랜 문자열 0건), 조작 요소도 **0개**다.
  본문 전체가 4줄이다 — `과금 대상 12곳` / `결제 — 결제 등록됨` / `결제가 등록돼 있습니다. 과금 대상 매장 12곳.`
  (같은 문장이 두 번). 결제 수단을 보거나 바꾸거나 청구 내역을 볼 길이 없다.
- 기준: 허브 카드가 선언한 내용과 화면 내용의 불일치. BRIEF §6 P1 "빈 화면/오류 화면 미구현".
- 증거: `out/A-flow7-misc.json` → `steps[billing.promiseVsScreen]`
  `hubCardText: "결제 · 구독"`, `hasPrice: false`, `priceMatches: []`, `controls: ["무엇이든 물어보기"]`,
  `body` 전문 · 캡처 `out/shots/A-billing-1440.png`
- 수정 제안: 요금을 못 보여 준다면 허브 카드 설명에서 "이용 요금" 을 빼고 화면에 *언제·어디서 확인할 수 있는지*
  한 줄을 둔다. 중복된 두 문장은 하나로 합친다.
- 재현 절차: `/settings` → `결제 · 구독` 카드의 설명을 읽고 → 카드를 눌러 화면을 본다.

---

### A-09
- 심각도: **P1**
- 영역: flow / text
- 위치: http://localhost:3200/store → http://localhost:3200/store/incidents · 뷰포트 1440px · Chromium
- 현상: `/store` 허브 카드가 **`사고 접수`** 이고 상태가 `사용 가능` 인데, 눌러서 도착한 화면의 제목은
  **`사고 현황`** 이고 조작 요소가 **0개**다(`← 매장` 링크만 있다). 본문은 `접수된 사고가 없습니다.` 한 줄이고
  **접수하는 방법이 이 화면에도, 다른 어디에도 없다.** 카드가 약속한 동사(접수)를 수행할 수 없다.
  같은 형태가 하나 더 있다 — 카드 `근태·급여`(사용 가능) → 화면 `근태 정정`, 그 화면이 스스로
  *"급여·노무 마감은 노무 전문가 검수 서명 전에는 열리지 않습니다"* 라고 적는다.
- 기준: 링크 라벨과 도착 화면 이름의 불일치. 23쌍 중 5쌍이 어긋난다. BRIEF §6 P1 "사용자가 잘못 이해함".
- 증거: `out/A-naming.json` → 불일치 5행
  (`자동화 범위 바꾸기`→`자동 처리 권한` · `근무표 보기`→`근무표 확정` · `근태·급여`→`근태 정정` ·
  `재고·발주`→`재고 · 발주` · **`사고 접수`→`사고 현황`**)
  · `out/A-labels.json` → `/store/incidents` `controlCount: 1`(← 매장) · 캡처 `out/shots/A-incidents-1440.png`
- 기존 센서와의 관계: `06-no-contradiction.spec.ts:30` 이 *"허브가 `사용 가능` 이라 한 기능은
  눌러도 **잠겨 있지 않다**"* 를 지킨다 — 잠금 상태만 본다. **이름과 동사가 맞는지**는 보지 않아서
  `사고 접수` → `사고 현황` 이 통과한다.
- 수정 제안: 접수 기능이 없으면 카드 이름을 `사고 현황` 으로 맞추고, 빈 화면에
  *"사고는 직원 앱에서 접수됩니다"* 처럼 어디서 생기는지 적는다. `근태·급여` 는 급여가 닫혀 있는 동안
  카드에서 `급여` 를 뺀다.
- 재현 절차: `/store` → `사고 접수` 카드 클릭 → 제목과 조작 요소를 확인한다.

---

### A-10
- 심각도: **P1**
- 영역: text
- 위치: 전 화면 26장의 좌하단 · `/settings/members` 명부 · `/settings/account` · 뷰포트 1440px
- 현상: 영문 역할 원문 **`ADMIN`** 이 셸 하단 계정 배지에 **`ADMIN · 본사`** 로 떠 있다 —
  측정한 26개 화면 **전부**다. 더 나쁜 자리는 `/settings/members` 구성원 명부의 `역할` 열이다.
  같은 열에 `직원`·`매니저` 가 한글로 있는데 내 행만 `ADMIN · 본사` 다.
  `/settings/account` 는 본문에서 이 값을 **문장 안에** 넣는다 —
  *"여기 보이는 것은 **ADMIN · 본사** 역할로 소속된 매장입니다."*
- 기준: `10_UIUX_진단_개선계획` §2.2 ③ "계약 enum 라벨은 표시 계층에서 번역한다" —
  같은 표의 다른 값은 번역돼 있는데 이 값만 원문이다(번역 맵의 fail-open).
  기존 센서 3종 어디에도 안 걸린다: `INTERNAL_CODE` 는 `F\d{2}`·`T[0-3]` 류만,
  `SNAKE_IDENTIFIER` 는 밑줄을 요구, UUID 검사는 형식이 다르다.
- 증거: `out/A-jargon.json` → `byRoute` 의 **26개 라우트 전부**에 `UPPER_ENUM: ["ADMIN"]`,
  `positiveControl.UPPER_ENUM: ["ADMIN"]`(계측 발화 확인)
  · `out/A-text-all.json` → `/settings/members` 명부 행, `/settings/account` 본문
- 수정 제안: 역할 라벨 표에 이 값의 한글 이름을 넣는다(`본사 관리자` 등). 이미 `· 본사` 가 붙어 있으므로
  영문 토큰만 지우면 문장이 그대로 성립한다.
- 재현 절차: 아무 화면이나 열어 좌하단 배지를 본다 → `/settings/members` 명부의 역할 열과 비교한다.

---

### A-11
- 심각도: **P1**
- 영역: text
- 위치: `/cases/<id>` · `/settings/consents` · `/store/campaigns` · `/store/grants` · 뷰포트 1440px
- 현상: **데모 스위트 `ROUTES` 에 등재되지 않은 화면 4장**에 내부 어휘가 그대로 떠 있다.
  기존 센서(`e2e/demo/tests/05-no-jargon.spec.ts`)의 정규식은 이것들을 **잡을 수 있는데**,
  화면이 목록에 없어서 한 번도 돌지 않았다.

  | 화면 | 화면에 뜬 것 | 기존 센서가 잡는가 |
  |---|---|---|
  | `/cases/<id>` | `margin-snapshot:20b00c11-…` `margin-exception:0fa2d257-…` `menu_cost:c8a5aa00-…` `sales:7270ecb2-…` (UUID 4개) · 변경 이력의 `product_user` | UUID·SNAKE 검사가 **잡는다** — 라우트가 없어 안 돌았다 |
  | `/settings/consents` | `marketing`(다른 행은 `근무 · 업무지시 알림` 처럼 한글) · `kakao_friendtalk` · `주체: 00000000-0000-4000-8000-0000000000a1` · `주체: local-dev-staff` · `주체: cs9-demo-cust-24@광안점` | SNAKE·UUID 가 **잡는다** — 안 돌았다 |
  | `/store/campaigns` | `후보 시간대 — 14:00-17:00 **Asia/Seoul**` | 어느 패턴에도 없다 |
  | `/store/grants` | `출처 **bizinfo**` | 어느 패턴에도 없다 |

  `/cases/<id>` 의 `확정 사실`·`근거` 두 패널은 **내용 전체가 이 참조들**이고, 같은 참조
  (`margin-snapshot:20b00c11…`)가 두 패널에 **중복**해서 나온다. 화면 하단 절반의 주된 시각 요소다.
- 기준: `10_UIUX_진단_개선계획` §11.5 가 허용한 추적 증거는 `delegation-policy:<uuid>:v3`·`sha256:`·
  `goal:`·`decision:` 넷이고 위 값들은 그 목록에 없다. 기존 센서의 `ALLOWED` 도 동일하다.
- 증거: `out/A-jargon.json` → `byRoute["/cases/<id>"]`(`registeredInDemoSuite: false`,
  `SNAKE:["menu_cost","product_user"]`, `UUID` 4개, `REF_PREFIX` 3개) ·
  `byRoute["/settings/consents"]`(`SNAKE:["kakao_friendtalk"]`, `UUID` 1개) ·
  `byRoute["/store/campaigns"].IANA_TZ` · `byRoute["/store/grants"].LOWER_SOURCE_TOKEN`
  · 캡처 `out/shots/A-case-detail-1440.png` `out/shots/A-consents-1440.png`
- 수정 제안: `확정 사실`·`근거` 는 사람이 읽는 이름(`오늘 마진 스냅샷` · `아메리카노 원가 입력`)으로 바꾸고
  원문은 접어 둔다. `Asia/Seoul` 은 지우고(전부 한국 시간이다), `bizinfo` 는 `기업마당` 으로,
  `marketing` 은 `마케팅 수신` 으로 옮긴다.
- 재현 절차:
  1. `/today` → `자세히 보기` → 상세 화면 아래로 스크롤 → `확정 사실`·`근거` 패널.
  2. `/settings/consents` → 네 번째 행부터 `marketing` / `kakao_friendtalk` / `주체: cs9-demo-cust-…`.

---

### A-12
- 심각도: **P1**
- 영역: text / flow
- 위치: http://localhost:3200/support · 뷰포트 1440px · Chromium
- 현상: `문의 보내기` 버튼이 **처음부터 비활성**인데 왜 그런지 화면에 없다. 제목을 채워도 여전히 비활성이고
  그래도 아무 안내가 안 생긴다. 이 화면의 안내 문구 3줄은 전부 다른 얘기다
  (`보낸 문의는 본사 · 고객지원에게 전달됩니다.` / `아직 보낸 문의가 없습니다.` /
  `답변 내용 보기와 회신은 준비 중입니다…`). 사용자는 무엇을 더 채워야 하는지 알 수 없다.
  같은 제품의 `/store/margin` 은 이 자리에 요건 문구를 두고 있어서 — 규칙이 있는데 이 화면만 빠졌다.
- 기준: WCAG 2.2 A **3.3.2 Labels or Instructions** — 입력이 필요할 때 지시를 제공해야 한다.
- 증거: `out/A-flow7-misc.json` → `steps[support.buttonStates].supportStates`
  (`빈 폼` → `disabled: true`, `제목만` → `disabled: true`, `hint` 배열은 두 단계가 동일)
- 수정 제안: 비활성 버튼 옆에 남은 조건을 적는다(`문의 내용을 적어 주세요`).
- 재현 절차: `/settings` → `고객지원 · 문의` → 제목만 적고 버튼을 본다.

---

### A-13
- 심각도: **P1**
- 영역: text / flow
- 위치: http://localhost:3200/store/margin (직접 입력 폼) · 뷰포트 1440px · Chromium
- 현상: 판매가 칸에 **`-100`** 을 넣어도 화면이 **아무것도 바꾸지 않는다** —
  `aria-invalid` 가 붙는 요소 **0개**, 안내 문구 6줄의 색(`rgb(111,104,98)` = `--sub`)도 그대로,
  어느 칸이 문제인지 표시가 없다. 저장 버튼은 계속 비활성이라 "무언가 잘못됐다" 는 것만 알 수 있고
  **무엇이 잘못됐는지는 알 수 없다.** 6줄의 요건 문구는 폼을 열자마자 전부 떠 있으므로
  입력 전후가 구별되지 않는다. 입력 칸 10개 중 `aria-describedby` 가 붙은 것도 **0개**라
  안내와 칸이 연결돼 있지도 않다.
- 기준: WCAG 2.2 A **3.3.1 Error Identification** — 오류가 자동으로 감지되면(저장 버튼이 잠긴다)
  **오류가 난 항목이 식별**되고 텍스트로 설명돼야 한다.
- 증거: `out/A-flow7-misc.json` → `steps[margin.afterBadInput]`
  `after.invalid: []` · `after.saveBtn: [{disabled: true}]` · `after.hints` 6줄이 `before` 와 동일
  · `out/A-flow8-login-lock.json` → `steps[margin.fieldWiring]` 전 칸 `describedby: null`
  · 캡처 `out/shots/A-margin-bad-input-1440.png`
- 수정 제안: 요건 문구를 칸에 `aria-describedby` 로 묶고, 값이 요건을 어겼을 때만 그 칸의 문구를
  오류 색으로 바꾼다. 저장 버튼 옆에 남은 조건 개수를 적는다.
- 재현 절차: `/store/margin` 아래 `직접 입력` → `판매가 (원)` 에 `-100` 입력 → 화면 변화를 본다.

---

### A-14
- 심각도: **P2**
- 영역: text
- 위치: 전 화면 · 뷰포트 1440px
- 현상: 날짜 표기가 **8가지**다. 3개 화면은 **한 화면 안에서 2가지를 섞는다.**

  | 표기 | 예 | 나오는 화면 |
  |---|---|---|
  | `2026-08-26` | 205회 | `/ops/checklist-status` `/ops/schedule` `/store/margin` `/settings/consents` |
  | `2026-08` | 2회 | `/ops/attendance` |
  | `08-26` | 7회 | `/store/margin` (추이 차트) |
  | `8월 26일` | 23회 | `/today` `/notifications` `/notifications/approvals` |
  | `8/26` | 1회 | `/notifications/approvals` (지시 문구 안) |
  | `2026. 8. 26.` | 5회 | `/store/grants` `/cases/<id>` |
  | `8. 26. 오전 08:56` | 4회 | `/store/inventory` `/store/grants` |
  | `2026년 8월 25일` | 8회 | `/settings/members` `/settings/account` |

  섞인 화면: `/notifications/approvals`(`8월 26일` + `8/26`) · `/store/margin`(`2026-08-26` + `08-26`) ·
  `/store/grants`(`2026. 9. 24.` + `8. 26.`).
- 기준: BRIEF §6 P2 "일관성 문제".
- 증거: `out/A-text-audit.json` → `summary.dateFormTotals`(형식별 `occurrences`·`routeList`) ·
  `dateVariantCountPerRoute` 에서 2 이상인 3화면
  ⚠️ 첫 판에서 `14:00-17:00` 의 `00-17` 이 `08-26` 형식으로 잘못 세어졌다 —
  시각 범위를 제외하도록 고친 뒤의 수치다.
- 수정 제안: 화면에 보이는 날짜는 한 가지 규칙으로 통일한다(예: 올해는 `8월 26일`, 다른 해는 `2026년 8월 26일`,
  차트 축만 `08-26`). 서버가 만든 문장 안의 `8/26` 도 같은 규칙으로 맞춘다.
- 재현 절차: 위 표의 화면들을 차례로 열어 날짜 문자열을 읽는다.

---

### A-15
- 심각도: **P2**
- 영역: text
- 위치: `/ops*` 4장 · `/store/margin` · `/store/campaigns` · 뷰포트 1440px
- 현상: **🔒 글리프 하나가 세 가지 뜻으로 쓰인다.** 뜻이 서로 반대다.

  | 클래스 | 뜻 | 건수 | 예 |
  |---|---|---|---|
  | `.ops-boundary` | **시스템이 마음대로 못 한다**(안심) | 6 | `🔒 근무표 확정은 점주 승인 없이 일어나지 않습니다.` |
  | `.reg-hint` (`/store/margin`) | **당신이 아직 안 적었다**(할 일) | 6 | `🔒 메뉴 코드를 적어 주세요.` |
  | `.reg-hint` (`/store/campaigns`) | **지금은 못 한다**(차단 사유) | 1 | `🔒 재고가 부족합니다` |
- 기준: BRIEF §6 P2 "일관성 문제". 같은 기호가 안심 신호이자 할 일 신호다.
- 증거: `out/A-lock-glyph.json` → `byClass` 두 항목의 전문 목록(총 13건)
- 수정 제안: 🔒 는 정책 경계(`.ops-boundary`) 한 가지에만 남기고, 폼 요건과 차단 사유는 다른 표시로 바꾼다.
- 재현 절차: `/ops` 와 `/store/margin` 을 나란히 열고 🔒 로 시작하는 줄을 비교한다.

---

### A-16
- 심각도: **P2**
- 영역: flow
- 위치: `/support` · `/store/margin` · 뷰포트 1440px · Chromium
- 현상: 사용자가 적은 내용이 **새로고침에도, 뒤로가기에도 아무 경고 없이 사라진다.**
  `/support` 문의 폼에 제목·본문을 채우고 새로고침하면 두 칸 다 빈 문자열이 된다.
  다른 화면으로 갔다가 뒤로가기로 돌아와도 같다. 나가기 전 확인(`beforeunload`)도 없다.
  문의 본문은 자유 서술이라 길게 적은 것을 통째로 잃는다.
- 기준: 인용할 표준 없음 — 브라우저 기본 동작이다. 그래서 P2 로 둔다.
  (BRIEF §4 규칙 2에 따라 P0·P1 을 붙이지 않았다. 디자이너 판단으로는 더 높다.)
- 증거: `out/A-flow4-state.json` → `steps[support.reloadPersistence]`
  `beforeVals: ["리뷰 입력 보존 테스트","두 번째 칸 내용"]` → `afterVals: ["",""]`, `preserved: false`
  · `steps[support.goBackPersistence]` `preserved: false`
- 수정 제안: 문의·직접입력처럼 자유 서술이 있는 폼은 입력 중 임시 보관하고, 돌아왔을 때 복원하거나
  최소한 나가기 전에 한 번 묻는다.
- 재현 절차: `/support` 에 문의를 적고 `F5` → 칸이 비어 있다.

---

### A-17
- 심각도: **P2**
- 영역: flow
- 위치: http://localhost:3200/onboarding/stores/beb1945b-4043-59e2-8717-7da0a909dd0d · 뷰포트 1440px
- 현상: 화면이 `등록 완료` · `위치 확정` · `지도 위치가 확정되었습니다.` 라고 세 번 말하는데
  그 아래 **`여기가 맞아요` 버튼이 그대로 활성**이다(`disabled: false`, 111×48). 이미 끝난 일을
  다시 하라고 권하는 모양이라 누르면 무슨 일이 생기는지 알 수 없다.
  같은 화면이 *"단계별 시각 기록은 아직 제공하지 않습니다"* 라고 적어 이 화면이 상태만 보여 준다고 하면서
  조작을 남겨 둔다.
- 기준: BRIEF §6 P2 "드물게 나오는 상태" — 확정 상태에서 확정 버튼이 남는다.
- 증거: `out/A-flow4-state.json` → `steps[onboarding.confirmButtonOnConfirmedStore]`
  `button.disabled: false`, `stateShown: ["등록 완료","위치 확정","지도 위치가 확정"]`
  · 캡처 `out/shots/A-onboarding-store-1440.png`
- 수정 제안: 확정된 매장에서는 버튼을 감추고 `여기로 확정했습니다 · 8월 25일` 처럼 결과만 남긴다.
  위치를 고칠 수 있다면 라벨을 `위치 다시 고르기` 로 바꾼다.
- 재현 절차: `/onboarding` → 아무 매장 카드 → 상태 문구와 버튼을 함께 본다.

---

### A-18
- 심각도: **P2**
- 영역: flow
- 위치: `/settings/stores` vs `/onboarding` · 뷰포트 1440px
- 현상: **같은 매장 12곳이 두 화면에 나오는데 한쪽만 눌린다.** `/onboarding` 의 12행은 전부
  `/onboarding/stores/<id>` 링크인데 `/settings/stores` 의 12행은 링크가 **0개**다
  (셸 밖 앵커 없음). 그런데 `/settings/stores` 쪽이 더 자세하다 — 각 행이
  `등록 이력이 없습니다 — 이 기능이 생기기 전에 등록된 매장입니다.` 를 12번 반복한다.
  그 문장은 상세로 갈 수 있을 때만 뜻이 있는데 갈 수가 없다.
- 기준: BRIEF §6 P2 "일관성 문제".
- 증거: `out/A-flow4-state.json` → `steps[settings.stores.clickability].anchorHrefs`
  = 셸 6개뿐 · `out/A-text-all.json` → `/onboarding` 의 12개 `/onboarding/stores/<id>` 링크
- 수정 제안: `/settings/stores` 행도 같은 상세로 링크하거나, 두 목록 중 하나로 합친다.
  12번 반복되는 안내는 목록 위에 한 번만 둔다.
- 재현 절차: `/settings/stores` 에서 `수성점` 을 눌러 본다 → 아무 일도 안 일어난다.
  `/onboarding` 에서 같은 행을 누르면 상세가 열린다.

---

### A-19
- 심각도: **P2**
- 영역: flow
- 위치: `/cases/<id>` → `/store/margin` · 뷰포트 1440px
- 현상: 케이스 상세의 `마진 분석 화면에서 자세히 보기 →` 를 누르면 **전역 선택 매장이 조용히 바뀐다** —
  누르기 전 전환기는 `광안점`, 누른 뒤는 `수성점`. 화면은 이 변화를 알리지 않고,
  이후 `운영`·`매장` 탭 전체가 새 매장 기준으로 바뀐 채 남는다. 되돌리려면 전환기를 직접 다시 열어야 한다.
  (기능 화면 자체는 옳은 매장을 연다 — 문제는 **말 없이 바꾼다**는 것이다.)
- 기준: BRIEF §6 P2 "일관성 문제" — 한 화면의 조작이 다른 화면들의 범위를 바꾼다.
- 증거: `out/A-case-to-feature-jump.json` → `switcherAtStart: "광안점사용 중"` →
  `destination.switcher: "수성점사용 중"`, `destination.subtitle: "마진 분석 |  | 수성점 · …"`
- 수정 제안: 점프할 때 `수성점으로 보고 있습니다 · 되돌리기` 같은 한 줄을 남긴다.
- 재현 절차: `/today` → `자세히 보기` → 케이스 상세에서 `마진 분석 화면에서 자세히 보기 →` →
  좌상단 전환기를 확인한다.

---

### A-20
- 심각도: **P2**
- 영역: flow
- 위치: 17화면 측정 · 뷰포트 1440px
- 현상: `🚨 긴급 — 지금 확인이 필요합니다 (1건)` 배너가 **17화면 중 3장**에만 뜬다
  (`/today` `/notifications` `/ops`). `/store` `/settings` `/onboarding` `/notifications/approvals` 를 비롯한
  14장에서는 사라진다. 긴급하다고 선언한 항목이 화면을 옮기면 없어지므로, 그 긴급함이
  화면의 속성인지 매장의 속성인지 알 수 없다. 119 면책 문구도 함께 사라진다.
- 기준: BRIEF §6 P2 "일관성 문제".
- 증거: `out/A-flow6-contradiction.json` → `steps[banner.presence]`
  `withBanner`(3) / `withoutBanner`(14)
- 수정 제안: 셸에 두고 전 화면에 유지하거나, 브리핑 전용임을 이름으로 드러낸다.
- 재현 절차: `/ops` 에서 배너를 확인하고 `/store` 로 이동한다.

---

### A-21
- 심각도: **P2**
- 영역: text
- 위치: `/settings/policy` · `/store/margin` · `/today` · 뷰포트 1440px
- 현상: 한 화면 안에 **같은 이름의 조작 요소가 여러 개**다.
  `/settings/policy` `자세히` **×10**(기능 10줄, 각각 다른 기능) ·
  `/store/margin` `펼치기` **×7**(메뉴 7줄) · `/today` `자세히 보기` **×4**(서로 다른 케이스 4건) ·
  `/notifications` `자세히 보기` **×4** · `/store/grants` `공고 원문 보기` **×3**(서로 다른 외부 URL 3개) ·
  `/notifications/approvals` `제안 채택 (실행 없음)` **×2**.
  전부 `aria-label` 이 없어 접근 이름이 보이는 글자 그대로다.
- 기준: WCAG 2.2 A **2.4.4 Link Purpose (In Context)** — 표 행의 맥락에 기대면 통과하지만
  요소 목록만 훑는 사용법(스크린리더의 링크/버튼 목록)에서는 열 개가 구별되지 않는다.
  그래서 P0·P1 이 아니라 P2 다.
- 증거: `out/A-labels.json` → 화면별 `duplicated` 배열(이름·개수·목적지 수)
  ⚠️ 첫 판은 `main` 안만 셌는데 **이 앱에는 `<main>` 이 없어서** 전 화면 0개로 나왔다 —
  셸(`nav`·`header`)만 제외하고 문서 전체를 세도록 고친 뒤의 수치다.
- 수정 제안: 접근 이름에 대상을 넣는다(`체크리스트 자동 처리 권한 자세히`).
- 재현 절차: `/settings/policy` 에서 표 오른쪽 끝 버튼 10개를 본다.

---

### A-22
- 심각도: **P2**
- 영역: text / flow
- 위치: http://localhost:3200/cases/&lt;id&gt; · 뷰포트 1440px
- 현상: `다음 작업` 폼의 `지시 내용` 칸이 **`케이스 상태를 확인하고 요청한 작업을 기록합니다.`** 라는
  값으로 **미리 채워져 있다**(placeholder 가 아니라 `value`). 그 문장은 지시가 아니라 **화면 설명**이고,
  바로 아래 `내가 확인함` 버튼이 활성이라 그대로 누르면 그 문장이 지시 내용으로 기록된다.
  이전 진단서 §2.2 ②가 지적한 *"내용이 없는 문장"* 과 같은 모양이 폼 기본값으로 남아 있다.
  같은 폼의 `작업` 선택지 `중지` 도 **무엇을 중지하는지** 화면에 없다.
- 기준: `10_UIUX_진단_개선계획` §2.2 ② — "무슨 일이 일어났는지는 말하지 않고 우리가 상태를 표시하는
  방식을 설명한다".
- 증거: `out/A-flow6-contradiction.json` → `steps[case.actionForm]`
  `textareaValue: "케이스 상태를 확인하고 요청한 작업을 기록합니다."`, `textareaPlaceholder: null`,
  `selectOptions: [acknowledge/assign/stop]`, `submit: [{t:"내가 확인함", disabled:false}]`
  · 캡처 `out/shots/A-case-detail-1440.png`
- 수정 제안: 그 문장은 placeholder 로 내리고 값은 비운다. `중지` 는 무엇이 멈추는지 라벨에 넣는다.
- 재현 절차: `/today` → `자세히 보기` → 오른쪽 `다음 작업` 카드의 `지시 내용` 칸.

---

### A-23
- 심각도: **P2**
- 영역: text / flow
- 위치: http://localhost:3200/login?reason=auth_not_configured · 뷰포트 1440px
- 현상: 로그인 없이 `/today` 를 열면 `/login?reason=**auth_not_configured**` 로 튕기는데
  화면에는 **왜 튕겼는지 한 줄도 없다**. 화면 문구는 `다시 만나 반가워요` /
  `이미 초대받으셨나요? 이메일로 일회용 로그인 링크를 보내드릴게요.` 뿐이다.
  이유는 주소창에만 있고, 그 값은 사용자에게 뜻이 없는 내부 진단 코드다
  (게다가 "로그인이 필요하다" 가 아니라 "서버에 인증이 설정되지 않았다" 는 뜻이다).
- 기준: BRIEF §6 P2. 주소창도 사용자 표면이고, 화면은 원인·다음 행동을 말해야 한다.
- 증거: `out/A-flow8-login-lock.json` → `steps[anon.today]`
  `url: "/login?reason=auth_not_configured"`, `text` 전문(안내 문구 없음)
  · 캡처 `out/shots/A-login-1440.png`
- 수정 제안: 리디렉트 이유를 화면 문구로 옮긴다(`로그인이 필요합니다 — 아래로 링크를 받아 주세요`).
  주소창 파라미터는 내부 코드 대신 사람 말이거나, 아예 없앤다.
- 재현 절차: 시크릿 창에서 `http://localhost:3200/today` 를 연다.

---

### A-24
- 심각도: **P2**
- 영역: flow / text
- 위치: http://localhost:3200/ops/tasks (구성원이 없는 매장) · 뷰포트 1440px
- 현상: 빈 화면이 다음 행동을 **말은 하는데 길은 주지 않는다** —
  `아직 이 매장에 업무를 받을 사람이 없습니다. **구성원을 먼저 초대해 주세요.**` 라고 적고
  조작 요소는 **0개**다(초대 화면 `/settings/members` 로 가는 링크 없음).
  같은 형태가 더 있다: `/ops/checklist-status` 의 `아직 만들어진 점검이 없습니다. 점검은 템플릿을 만든 뒤
  영업일마다 생성됩니다.`(템플릿 만드는 길 없음) · `/store/incidents` 는 아예 다음 행동이 없다.
  반대로 잘 된 예도 있다 — `/store/inquiries` 는 `문의 등록` 버튼을, `/ops/schedule` 은
  `근무 주기 만들기` 버튼을 함께 준다. **규칙이 있는데 절반만 지켜진다.**
- 기준: BRIEF §6 P2 "일관성 문제". 같은 제품 안에서 빈 화면 처리가 갈린다.
- 증거: `out/A-labels.json` → `/ops/tasks` `controlCount: 0` + `emptyLines` 에 초대 문구,
  `/store/inquiries` `controlCount: 2`(문의 등록 포함), `/ops/checklist-status` `controlCount: 0`
- 수정 제안: 다음 행동을 문장으로 적었으면 그 자리에 그리로 가는 버튼을 함께 둔다.
- 재현 절차: 구성원이 없는 매장(광안점)을 고르고 `/ops` → `업무 지시하기` 를 누른다.

---

### A-25
- 심각도: **P3**
- 영역: text
- 위치: http://localhost:3200/store/grants · 뷰포트 1440px
- 현상: `공고 원문 보기` 링크 3개가 `target="_blank"` 로 **새 창에서 열리는데 그 표시가 없다**
  (아이콘·`aria-label`·"새 창" 문구 전부 없음). `rel="noopener noreferrer"` 는 올바르게 붙어 있다.
- 기준: WCAG 2.2 는 이것을 AAA(3.2.5)로 둔다 — AA 위반이 아니므로 P3.
- 증거: `out/A-flow7-misc.json` → `steps[grants.externalLinks]`
  3건 전부 `target: "_blank"`, `hasExternalHint: false`, `ariaLabel: null`
- 수정 제안: 라벨에 `(새 창)` 또는 외부 링크 아이콘을 붙인다.
- 재현 절차: `/store/grants` 의 `공고 원문 보기` 를 누른다.

---

## 이전 진단서 §2(번역체) 대조

`제거된 고객 자료` §2 의 지적을 지금 화면에서 다시 쟀다.

### §2.1 기계적 원인 — **해결됨** (0건, 양성 대조 통과)

| 지적 | 지금 |
|---|---|
| 한글 문자열에 `text-transform: uppercase` (`Agent가` → `AGENT가`) | **0건** / 10화면 |
| 한글에 `letter-spacing: .04~.12em` | **0건** / 10화면 |

> 🔒 0건을 그대로 믿지 않았다. 브라우저 안에서 위반을 심자 `0→2 · 0→2` 로 발화했다
> (`out/A-positive-control.json`). 첫 씨앗(`.stat-l/.stat-v`)은 그 클래스가 없어 발화하지 않았고,
> 그 `NO SIGNAL` 은 "위반 없음" 이 아니라 "씨앗이 안 닿았다" 였다.
> 브랜드 태그라인 `ANYONE · ANYTIME · ANYWHERE` 는 CSS 변환이 아니라 **리터럴 대문자**다
> (`textTransform: "none"`) — §2.1 이 말한 결함이 아니다.

### §2.2 · §2.3 어휘 — **지적된 24개 문자열 전부 사라졌다**

`담당자 식별자` `작업 의도` `근거: 내부 상태` `내부 상태` `매장 범위` `예외 업무`
`Agent가 진행 중인 일` `아직 충족되지 않음` `사람이 이어받아야 함` `실행 전` `새 version 저장`
`제안 검토함 열기` `Manager briefing` `Live control plane` `LIVE BFF` `Version` `마이파이소`
`Owner · HQ control` `Agent 위임 정책` `정책 · 위임` `goal:daily-store-operations`
`근거에 따라 상태를 표시합니다` `브랜드 전체 · 3개 매장` `성수점` — **25화면 + 케이스 상세에서 0건.**
(`out/A-prev-diagnosis.json → stillPresent`)

제안 문구는 7/10 이 채택됐다 — `지시 내용` `관리 매장` `처리 중인 일` `자동으로 처리 중` `아직 안 끝남`
`아직 실행 안 함` `새 정책 저장`. 미채택 3개는 **더 나은 말로 바뀌었다**:
`담당 직원` 대신 `담당자`, `사람이 처리해야 함` 대신 `실패 · 사람 개입 필요`,
`검토함 열기` 대신 `승인 검토함 — 제안 채택·반려 · 실행 승인 →`. 문제 없다.

§3.4 가 지적한 케이스 상세 `h1 clamp(48px, 5.4vw, 76px)` 도 **34px** 로 내려왔다
(`out/A-prev-diagnosis.json → typo["/cases/<id>"].h1FontSize`).

### 새로 생긴 것 — **§2.2 의 ①③④ 층이 다시 샜다, 다른 자리에서**

| 층 | 새로 새는 곳 | 본 보고서 |
|---|---|---|
| ③ 계약 enum 라벨 | `ADMIN` (26화면) · `marketing`(`/settings/consents`) | A-10 · A-11 |
| ④ 컴포넌트 직접 문자열 | `margin-snapshot:<uuid>` · `menu_cost:<uuid>` · `product_user` (`/cases/<id>`) | A-11 |
| ② 백엔드 placeholder | `케이스 상태를 확인하고 요청한 작업을 기록합니다.` 가 폼 **기본값**으로 | A-22 |
| — (새 종류) | `Asia/Seoul` · `bizinfo` · `kakao_friendtalk` · `local-dev-staff` | A-11 |

**공통 원인은 하나다** — 이 화면 4장이 데모 스위트 `ROUTES`(`e2e/demo/harness.ts:114`)에 없다.
기존 정규식은 `menu_cost` 도 UUID 도 **잡을 수 있는데** 그 화면에서 한 번도 돌지 않았다.
그 파일 자신이 같은 일을 두 번 겪고 주석으로 남겨 뒀다(`checklist` · `inventory` 를 뒤늦게 등재하며).
`ADMIN` 은 그것과 다르다 — **등재된 화면에도 떠 있는데 어느 패턴에도 안 걸린다**
(대문자 enum 을 보는 규칙이 없다).

---

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| 승인·반려를 **끝까지** 눌렀을 때의 성공 화면·되돌리기 경로 | 실 DB 라 쓰기를 차단하고 눌렀다(BRIEF §1.3) | 되돌릴 수 있는 시연 DB, 또는 승인 후 상태의 스펙 |
| 매장 등록 **신규** 흐름(`/onboarding` 폼 제출 → 지도 → 결제) | 같은 이유 — 제출이 쓰기다. 12곳이 이미 `등록 완료` 라 미완 상태를 볼 수 없었다 | `e2e:live` 하네스(별도 DB `storeos_live`) |
| 초대 링크 발급 후의 수락 화면 | 범위 밖(`/invite/*`) + 쓰기 | — |
| 모바일(≤768px)에서의 흐름·되돌아가는 길 | 담당 영역(responsive)이 따로 있어 1440px 만 쟀다 | — |
| 구성원이 있는 매장에서의 `/ops/tasks` 빈 화면 문구 | 수성점에는 구성원이 있어 A-24 의 문구가 안 뜬다 — 광안점에서만 관측했다 | 구성원 0명 매장 유지 |
| `/settings/consents` 의 99행이 **점주에게 보여도 되는 자료인가** | 디자인 판단 밖(개인정보 범위) | 법무/정책 확인 |

---

## 범위 밖 관찰

- **`<main>` 랜드마크가 없다** (`document.querySelectorAll('main').length === 0`), 건너뛰기 링크도 없고
  `<header>` 가 2개다. 키보드·스크린리더 사용자가 반복되는 셸을 건너뛸 방법이 없다.
  a11y 담당 영역이라 지적으로 세지 않았지만, 내 계측을 한 번 실명시켰으므로 적어 둔다
  (`main …` 셀렉터로 센 첫 판이 전 화면 "조작 요소 0개" 를 냈다).
- **브랜드 태그라인이 10px** (`ANYONE · ANYTIME · ANYWHERE`, `fontSize: "10px"`).
  BRIEF §2 는 타이포 7단의 최소가 `--t-caption: 12px` 이고 *"그 아래 9·10·11px 은 스케일에 없다"* 고 적는다.
  토큰 담당 영역이라 지적으로 세지 않는다. 증거: `out/A-positive-control.json → tagline`.
- `/store` 허브 카드의 부제가 **기능이 무엇인지가 아니라 어디에 있는지**를 말한다
  (`오늘 탭에서 봅니다` · `운영 탭 · 체크리스트` · `매장 탭에서 엽니다` ×6). 카드 자체가 링크라
  안내가 필요 없다. P3 급이라 지적으로 올리지 않았다.
  ⚠️ 처음에 *"10개 카드 중 오늘 브리핑만 링크가 아니다"* 로 적을 뻔했는데,
  나중에 세어 보니 **11개 앵커 전부 링크**였다(내 첫 열거가 `/today` 를 셸 링크로 걸러냈다).
  버렸다 — `out/A-store-hub-cards.json` 이 그 확인이다.
- `/support` 의 `급한 건은 **점주에게** 직접 연락해 주세요.` — 지금 세션은 `ADMIN · 본사` 다.
  본사에게 점주에게 연락하라는 안내는 방향이 뒤집혀 있다. 역할별 문구 분기가 없어 보인다.
