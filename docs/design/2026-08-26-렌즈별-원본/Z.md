> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# Z — 오케스트레이터 독립 대조군

에이전트 보고를 액면가로 받지 않기 위해 **같은 킷으로 직접 잰** 것. 에이전트가 만들지 않은
산출물이므로, 수치가 어긋나면 그 자체가 신호다.

## 확인한 것

- 브라우저: Chromium (Playwright) · 뷰포트 1440×900 · 실 백엔드 `:8200` / 실 Postgres `storeos_dev`
- 화면 6곳: `/today` `/store` `/settings/policy` `/ops/checklist-status` `/onboarding` `/cases/<id>`
- 전 화면 26곳: 이전 진단서 잔여 항목 문자열 스캔
- 산출물: `out/CTRL-summary.json` · `out/CTRL_today.json` · `out/CTRL_store.json` ·
  `out/CTRL_settings_policy.json` · `out/CTRL_ops_checklist-status.json` · `out/CTRL_onboarding.json` ·
  `out/CTRL_case.json` · `out/CTRL-prior-open-items.json`

### 기준선 (정상 상태 · 1440×900)

| 화면 | 글자수 | 대비미달 | 최저비 | under24 | under48 | 가로스크롤 | 잘림 | Tab정거장 | 링없음 | 이름없는 조작 |
|---|---|---|---|---|---|---|---|---|---|---|
| `/today` | 80 | **1** | 4.49 | 4(전부 inline) | 6 | 없음 | 0 | 19 | 0 | 0 |
| `/store` | 51 | 0 | 4.57 | 0 | 11 | 없음 | 0 | 19 | 0 | 0 |
| `/settings/policy` | 129 | 0 | 4.54 | 0 | 5 | 없음 | 0 | 24 | 0 | 0 |
| `/ops/checklist-status` | 32 | 0 | 4.57 | 0 | 1 | 없음 | 0 | 9 | 0 | 0 |
| `/onboarding` | 66 | 0 | 4.57 | **12** | 13 | 없음 | 0 | 23 | 0 | 0 |
| `/cases/<id>` | 48 | 0 | — | 0 | 4 | 없음 | 0 | 13 | 0 | 0 |

콘솔 오류 0건 · 4xx/5xx 0건 (여섯 화면 전부).

## 이전 진단서(`10_UIUX_진단_개선계획.md` §11.5) 잔여 4건의 현재 상태

| 항목 | 판정 | 근거 |
|---|---|---|
| 웹폰트 탑재 | ✅ 해결 | `web/app/layout.tsx:2` `next/font/local` 로 Pretendard 가변폰트 탑재 |
| 케이스 상세 빈 카드 3장 | ✅ 해결 | 26개 화면 문자열 스캔에서 `기록된 항목이 없습니다` **0건** |
| 레일 아이콘이 이모지 | ✅ 해결 | `AppShell.tsx:79` `<Icon name={item.icon} size={20} />` 스프라이트 |
| 잔여 은어 5종 | ⚠️ **1건 살아 있음** | 아래 Z-01 |

또한 §3.4 가 지적한 케이스 제목 `clamp(48px,5.4vw,76px)` 은 **34px 로 내려왔다**(실측
`out/CTRL_case.json → headings[1].size`). 해결로 본다.

## 지적

### Z-01
- 심각도: P1
- 영역: text
- 위치: http://localhost:3200/cases/1b2a7533-452e-5d50-bb6c-0e96f304156f · 뷰포트 1440px · Chromium
- 현상: `확정 사실` 절에 `margin-snapshot:20b00c11-bebd-5c04-8cc7-0e35cc2e5f41` 이 그대로 나온다.
  내부 참조 키(`margin-snapshot`)와 UUID 36자가 사용자 표면에 올라와 있다. 26개 화면을 스캔해
  이 한 자리만 남았다.
- 기준: 이전 진단서 §2.2 "어휘는 네 층에서 각각 샌다" · §11.5 잔여 은어 목록(`snapshot`) ·
  `제거된 고객 자료`
- 증거: out/CTRL-prior-open-items.json → `[0] {route:"/cases/…", word:"snapshot", ctx:"확정 사실 | margin-snapshot:20b00c11-…"}`
- 수정 제안: 확정 사실 항목은 사람이 읽는 한 문장으로 그린다(예: "8월 26일 마진 계산 결과").
  참조 키가 필요하면 접어 두거나 `title` 로 내린다.
- 재현 절차:
  1. `/today` 접속
  2. 브리핑 카드 제목(`직접원가 기준 적자 메뉴 확인 필요`) 클릭
  3. `확정 사실` 절을 읽는다

### Z-02
- 심각도: P2
- 영역: text
- 위치: http://localhost:3200/cases/1b2a7533-452e-5d50-bb6c-0e96f304156f · 뷰포트 1440px · Chromium
- 현상: 같은 화면 안에서 날짜 표기가 두 벌이다. `마지막 변경` 은 `2026. 8. 26. 오전 10:43`
  (JS `toLocaleString` 기본형 — 마침표 3개), 브리핑·다른 화면은 `8월 21일 오전 12:34` 형이다.
- 기준: 확정 기준 문서 없음 → **P2 로 둔다**. 다만 같은 제품 안에서 두 표기가 공존하는 것은
  이전 진단서 §2.2 가 지적한 "층마다 새는 어휘" 와 같은 형태다.
- 증거: out/CTRL-prior-open-items.json → `[0].ctx` 에 `2026. 8. 26. 오전 10:43` 이 원문으로 들어 있다
- 수정 제안: 날짜·시각 표기를 한 벌로 고정한다(제품 다른 화면이 쓰는 `M월 D일 오전 H:MM`).
- 재현 절차: Z-01 과 동일. `마지막 변경` 줄을 본다.

### Z-03
- 심각도: P2
- 영역: a11y
- 위치: http://localhost:3200/cases/1b2a7533-452e-5d50-bb6c-0e96f304156f · 뷰포트 1440px · Chromium
- 현상: 한 문서에 `<h1>` 이 **두 개**다 — 셸 제목 `운영 케이스`(18px/700)와 케이스 제목
  `직접원가 기준 적자 메뉴 확인 필요`(34px/700). 스크린리더 사용자에게 "이 문서의 제목" 이
  둘로 보인다.
- 기준: WCAG 2.2 AA 1.3.1 Info and Relationships (제목 구조는 문서 구조를 나타내야 한다)
- 증거: out/CTRL_case.json → `headings[0] {tag:"H1", size:"18px", text:"운영 케이스"}` ·
  `headings[1] {tag:"H1", size:"34px", text:"직접원가 기준 적자 메뉴 확인 필요"}`
- 수정 제안: 셸 제목은 `<p>` 또는 `<h1>` 하나만 남기고 나머지를 `<h2>` 로 내린다. 화면에서
  보이는 크기는 그대로 둘 수 있다.
- 재현 절차: Z-01 과 동일. `document.querySelectorAll('h1')` 이 2건이다.

### Z-04
- 심각도: P2
- 영역: token
- 위치: http://localhost:3200/cases/1b2a7533-452e-5d50-bb6c-0e96f304156f · 뷰포트 1440px · Chromium
- 현상: 이 화면의 제목 크기가 **선언된 타이포 스케일에 없는 값**이다 — `34px`(케이스 제목),
  `18px`(셸 제목 + `h2` 5개). 스케일은 `--t-caption:12 / --t-sm:13 / --t-body:15 /
  --t-lead:17 / --t-h3:20 / …` 이다.
- 기준: `web/app/globals.css` `:root` 타이포 7단 선언 —
  *"화면에 원시값을 쓰지 않는다 — `design-tokens.test.ts` 의 래칫이 개수 상한으로 막는다"*
- 증거: out/CTRL_case.json → `headings[*].size` = `["18px","34px","18px","18px","18px","18px","18px"]`
- 수정 제안: 34·18 을 스케일 단으로 옮기거나(가장 가까운 단은 `--t-h3:20px`),
  이 화면에 필요한 큰 단을 `:root` 에 **이유와 함께** 추가한다.
- 재현 절차: Z-01 과 동일. 제목들의 `getComputedStyle().fontSize` 를 읽는다.

### Z-05
- 심각도: P2
- 영역: a11y
- 위치: http://localhost:3200/onboarding · 뷰포트 1440px · Chromium
- 현상: 매장 이름 링크 12개가 **높이 22.5px** 다(예: `광안점` 104.4×22.5). 오버레이로 넓어지지
  않아 실제 히트 영역이 그대로 22.5px 다 — WCAG 2.5.8 최소 24×24 에 **1.5px 모자란다**.
  같은 레포의 `/store` 허브 카드는 `a::after{inset:0}` 오버레이로 393×94.6 을 확보한다.
- 기준: WCAG 2.2 AA 2.5.8 Target Size (Minimum) 24×24 CSS px · 이 레포 자기 기준 `--touch-min: 48px`
- 증거: out/CTRL_onboarding.json → `targets[*]` 중 `under24:true` 12건
  (예: `{text:"광안점", w:104.4, h:22.5, hitW:104.4, hitH:22.5, overlay:false}`).
  오버레이가 없다는 것을 **되읽어 확인**했다 — out/CTRL-onboarding-hitprobe.json →
  `afterContent:"none"` · 링크 글자 오른쪽 60px 를 눌렀을 때 `probeIsThisLink:false`
  (잡히는 것은 `div.reg-row-head`). 즉 `/store` 와 달리 행 전체가 눌리지 않는다.
- 수정 제안: `/store` 와 같은 관용구(카드 전체를 히트 영역으로 넓히는 `::after` 오버레이)를
  등록 진행 목록에도 적용한다. 같은 제품 안에서 목록 항목을 누르는 방식이 두 가지일 이유가 없다.
- 재현 절차:
  1. `/onboarding` 접속 (1440×900)
  2. 매장 이름 링크의 `getBoundingClientRect()` 높이를 읽는다 → 22.5px

## 확인하지 못한 것

| 항목 | 사유 | 확인에 필요한 것 |
|---|---|---|
| 프로덕션 빌드에서의 값 | dev 서버를 잰다 | `next build` + `next start` 로 같은 계측 반복 |
| 실제 사용자 기기·브라우저 | Chromium 한 종만 확인 | Safari/Firefox 실행 환경 |

## 범위 밖 관찰

없음.
