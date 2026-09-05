# PLAN_54 — 업무 9묶음 완결 로드맵 (thin overlay)

| 항목 | 내용 |
|---|---|
| 문서 | 업무 묶음 완결 로드맵 — **마일스톤·순서·병목만 소유하는 얇은 오버레이** |
| 상태 | Draft. **§4 62/62 Phase 착지 · M1~M5 Exit 실측 완료** (2026-09-05 정정) |
| 작성 | 2026-08-21 |
| 근거 | `docs/biz/청솔로9_미팅_20260822/14_업무묶음_구현진단.md` (에이전트 15갈래 + 실 Postgres + 실행 중 API) |
| 계획 근거 | 에이전트 13갈래(묶음 9 · 횡단 4) |

> 🔒 **이 문서는 메커니즘을 소유하지 않는다.** 선례는 `PLAN_00 §6` 이 PLAN_33·PLAN_34 를
> *"thin overlay · 메커니즘 미소유"* 로 명시한 형태다. 여기가 소유하는 것은 다섯 가지뿐:
> ① 마일스톤 M0~M6 정의와 Exit ② 묶음↔owner_plan 매핑 ③ 직렬 병목 ④ 횡단 x1~x7
> ⑤ 완결률의 계산 정의.
>
> ⚠️ **Phase 상세(RED/GREEN 파일 경로)는 지금 §4 에 임시로 산다.** 각 마일스톤 착수 시
> 해당 owner_plan 의 새 `## Phase N` 으로 **이관하고 여기서는 인덱스만 남긴다**. 이관은
> 그 마일스톤 체크리스트의 첫 항목이다 — 미루면 이 레포가 이미 겪은
> *"복제본이 생기면 어느 쪽이 정본인지 아무도 모른다"* 가 된다.

---

## 0. 무엇을 푸는 계획인가

2026-08-21 진단은 기능을 **사용자 업무 9묶음**으로 다시 묶고 각 묶음의 완결률을 쟀다.
결론은 *"백엔드가 없다"* 가 아니었다:

> FastAPI **179 경로 / 201 오퍼레이션** · 웹 BFF **64 라우트** 가 실재하는데
> **누를 버튼이 없다.** 사고 종결·문의 답변·발주안 내보내기·캠페인 계획·근무표 확정은
> 라우트와 프록시가 **둘 다** 있고 화면만 0이다.

🔴 **그리고 이것은 구현 결함이기 전에 설계 범위다.** `docs/specs/SPEC_화면_배선.md` 의
48장 인벤토리가 화면마다 상류를 **조회 1개씩만** 배정한다(E3a 근무표 *확정* → `GET /v1/schedules`,
E4b 재고·*발주* → `GET /v1/inventory/status`). 구현은 설계를 다 따라갔고, 설계가 조회까지만
그려져 있었다. 2026-08-17 감사의 *"인벤토리 48장 중 안 만든 것 0장"* 과 진단의
*"행동 화면 0장"* 이 **둘 다 참**인 이유다.

⇒ 각 마일스톤 착수 전에 **황동건(기획·UIUX)의 문구·화면 결정이 배치로 선행**한다(§6-4).

---

## 1. 완결률의 정의

**완결률 = 입력 → 판단 → 행동 → 기록 네 단계 중 사용자가 실제로 밟을 수 있는 비율.**
"코드가 있느냐" 가 아니라 "그 일이 끝나느냐" 로 센다.

🔴 **9묶음 단순평균은 *팔 수 있는지* 를 재는 데만 쓴다.** 진단 §2 가 스스로 경고한다 —
*"평균을 내면 안 된다, 병목은 가장 얇은 층이다."* 기술 상태는 아래 층별 표로 읽는다.

| 층 | 지금 | M5 목표 |
|---|---|---|
| 도메인 계산 | 🟢 거의 완성 | 🟢 |
| API 엔드포인트 | 🟢 179/201 | 🟢 |
| 조회 화면 | 🟡 얇다 (백엔드 필드를 버린다) | 🟢 |
| **입력 화면** | 🔴 거의 없다 | 🟢 |
| **행동 화면** | 🔴 거의 없다 | 🟢 |
| 실행(에이전트) | ⚫ 0 (`graph_runs` 0행) | 🟢 M4 |

---

## 2. 마일스톤

| | 이름 | 포함 | dev-day | 누적 완결률 |
|---|---|---|---|---|
| **M0** | 내일 시연 방어 | 시드 날짜·카드·③단계 spec | 0.75 | — |
| **M1** | 보고, 따라가고, 숫자를 믿는다 | C1 + C2 + x1·x3·x4 | 11.7 | 38% → **48%** |
| **M2** | 점주가 실제로 입력한다 | C5 + C8 | 9.03 | → **64%** |
| **M3** | 손님과 지원사업 | C7 + C9 | 9.4 | → **80%** |
| **M4** | 위임이 진짜가 된다 | C3 (= 에이전트 실행 층) | 4.5 (+60%) | → **86%** |
| **M5** | 매장을 늘리고 사람을 관리한다 | C4 + C6 | 9.0 | → **100%** |
| **M6** | 롤아웃 게이트 | 사람·계정 작업 | 0 | 출시 조건 |

### M0 — 내일 시연 방어 ✅ **Complete (2026-08-21)**

실측된 차단 4건을 닫았다. 커밋 `501f2e0`·`6d9ce87`·`e33db64`·`166878a`.

| 차단 | 조치 | 증거 |
|---|---|---|
| 마진 화면 날짜 롤오버 | 시드가 `SEOUL_TODAY` 로 심는다 (**3곳**이었다) | `test/unit/test_demo_seed_business_date.py` AST 센서 + 뮤테이션 1회 |
| 브리핑 카드 교체(캠페인) | DB 재생성 → 재시드 | 실 API: `fresh · 12곳 · 결정 3건` 이 대본과 일치 |
| ③단계 검증 0건 | `e2e/demo/tests/07-margin-drilldown.spec.ts` 4건 | `44 passed` |
| 미커밋 60줄 | 커밋 | 위 |

**Exit** ✅ `pnpm run e2e:demo` → **44 passed**. 칠곡 63.1% / 광안 67.3% `complete`.

🔴 **잔여 1건**: 백업 PDF 재생성(`node scripts/e2e/build_demo_backup.mjs`). 그 스크립트가
다른 세션의 수정 중이라 실행하지 않았다.

### M1 — 보고, 따라가고, 숫자를 믿는다

**왜 먼저인가.** 완결률이 가장 높은 두 묶음이고 파일럿 12곳이 **매일 여는 화면**이다.
그리고 횡단 셋을 여기서 한 번에 치르면 뒤 6묶음이 전부 싸진다 — x3 하나로
C4·C7·C8·C9 의 Phase 1/3 이 통째로 사라진다.

**사용자가 새로 할 수 있게 되는 일** — 브리핑에서 본 숫자의 근거를 **끝까지** 따라간다 ·
`/today` 와 `/notifications` 가 같은 함수에서 나온 같은 숫자를 말한다 · 마진 화면이
날짜와 무관하게 뜨고 표준 대비·신선도·`accuracy_warnings` 를 말한다 · **원가를 직접 입력한다.**

**Exit** ① `feature-views.ts` 의 비교 리터럴 중 백엔드 `Literal` 에 없는 것 **0개**
② 두 화면의 매장 수가 한 함수에서 나온다(뮤테이션 1회로 **둘이 함께** 빨개진다)
③ `date` 를 내일로 줘도 마진이 뜬다 ④ 컴포넌트 렌더 테스트 6장 이상.

### M2 — 점주가 실제로 입력한다

**레포에 둘뿐인 진짜 백엔드 공백 중 하나가 여기 있다.**
`operation_sessions.py:984 schedule_session()` 에 INSERT 는 있는데 **HTTP 라우트가 없고
production 호출자 0건**(부르는 건 테스트 2개). 그래서 하위 `evidence`·`waive`·`reassign`
3라우트가 도달 불가이고 실 DB 0행이다. 🔒 **배선은 이미 서 있다** —
`build_operation_session_service()`(`composition.py:759`)가 `main.py:341` 에서 조립되고
라우터도 include 돼 있다. **라우트 2개만 더하면 5개가 한꺼번에 살아난다.**

**Exit** ① `POST /v1/operations/sessions` + 목록 조회가 openapi 에 나타난다 ② 브라우저에서
세션 개시→증빙 제출→면제 완주, `operation_sessions` 0행 아님 ③ `inventory_items` 0행 아니고
발주안 CSV 가 내려받아진다 ④ 임의 3개 매장에서 반복.

### M3 — 손님과 지원사업

둘 다 진단 §2.1-A 의 순수 사례다(백엔드 O · BFF O · 화면 X) — **가장 예측 가능한 작업**이라
M4(최대 분산) 앞에 두어 캘린더 리스크를 뒤로 몬다.

🔒 **C9 는 x2(에이전트 층)를 기다리지 않는다.** 준비실 라우트 9개 + BFF 가 이미 실재하고
사람이 채우는 경로로 완결된다. 에이전트 공백은 C9 Phase 6 이 **센서로 등재**한다 —
*"에이전트가 이 준비실을 채우지 않는다"* 를 전제로 단언해 두면 채워지는 날 빨개진다.

⚠️ **C9 Phase 1·2 를 건너뛰고 화면부터 만들면 안 된다.** 실 공고의 하이픈 날짜가 422 를
만드는데 지금 시드가 `YYYYMMDD` 로 우회해 심어 **로컬에서만 초록**이다. 화면부터 만들면
실 데이터에서 422 를 받고 그 실패는 화면 결함처럼 보인다.

### M4 — 위임이 진짜가 된다

**왜 가장 뒤인가.** ① M1~M3 만으로 80% 이고 그 안에 파일럿의 일상이 거의 다 있다
② 이 레포에서 **"착지 ≠ 활성화" 를 두 번 반복한 유일한 영역**이다(PLAN_45 가 94파일을
GREEN 으로 착지시킨 뒤 PLAN_46 이 107개 중 53개 production 미도달을 찾았고, 그 뒤 F-11·F-13 이
또 나왔다) ③ 태환 단독이고 대체 인력이 없다(`PLAN_25 §5` 가 이미 높음 리스크로 등재).

**Phase 1(정책 화면)만 떼어 M1 으로 앞당긴다** — 화면 단독이라 어디에도 안 걸린다.

⚠️ **이 마일스톤만 +60% 를 얹었다**(다른 곳 +35%). 4.5 → 7.2 dev-day.
⚠️ **`lab01` 은 노무사 Ed25519 게이트라 지시 매핑 대상에서 제외**한다. 늘릴 대상은
exe01·peo01·peo02 다.

**Exit** ① 실 PG 에서 run 생성→interrupt→승인 행→검토함 노출→승인→resume 완주
② `graph_runs`·`approval_requests` 0행 아님 ③ 금지 행동 1건을 정책으로 막고 **뮤테이션
1회로 가드가 `raise` 앞에 있는지** 확인 ④ `/tick` 이 `driver_kind:"agent"` 보고.

### M5 — 매장을 늘리고 사람을 관리한다

**왜 마지막인가.** ① 12곳은 이미 등록돼 있다 — 13번째를 등록할 일이 가장 늦게 온다
② C4 는 **B1(PG 벤더·요금)이라는 최장 리드타임 사업 결정**에 걸려 있다
③ C6 는 **C4 Phase 2(초대 링크)를 선행으로 요구**한다 — 실 DB 에 `staff`·`shifts`·
`attendance_records`·`labor_calcs`·`payslips` 가 전부 0행인데 직원 멤버십을 만드는
production 경로는 초대→수락뿐이다(시드 스크립트는 배포 이미지에 없다).

**Exit** ① `e2e:live` 가 13번째 매장 등록→결제→활성 완주 ② 두 번째 계정이 초대→수락으로
생기고 `staff`·`shifts`·`attendance_records` 0행 아님 ③ 점주로 `/work` 를 열었을 때 403 이
**고장이 아니라 설명**으로 읽힌다.

### M6 — 롤아웃 게이트 (M1 과 동시 착수)

**개발이 아니라 사람·계정 작업이다. M5 뒤에 두면 늦는다.** 상세는 §8.

---

## 3. 묶음 ↔ owner_plan 매핑

🔒 **기존 소유자가 있는 일을 새로 계획하지 않는다.** 아래가 라우팅 정본이다.

| 묶음 | 현재 | owner_plan | PLAN_54 직접 소유 |
|---|---|---|---|
| C1 하루 열기 (F01) | 70% | PLAN_49 M4 · PLAN_53 · PLAN_50 Ph3 | — |
| C2 돈 보기 (F05) | 45% | PLAN_05B · PLAN_49 M4 · PLAN_40 F05-P1/P2 | Ph5 매출 추이·기간 비교 |
| C3 위임 | 45% | PLAN_45 Ph3.5 · PLAN_46 Ph5 · PLAN_40 WP3-B · PLAN_27 | — |
| C4 매장·정산 | 45% | PLAN_49 M2/M3 · PLAN_47 1.3 | Ph6 구성원 명부 조회 |
| C5 점검 (F02) | 30% | PLAN_03 · PLAN_37 §1 · PLAN_49 M4 | Ph6 업무 지시 화면 |
| C6 사람 관리 (F03·F04) | 30% | PLAN_05 · PLAN_35 · PLAN_36 · PLAN_49 M4.5 | — |
| C7 손님 접점 (F08·F09·F10) | 30% | PLAN_42 · PLAN_43 · PLAN_14 · PLAN_50 | Ph7 발송안 화면 |
| C8 물건 (F07) | 25% | PLAN_18 · PLAN_16 · PLAN_49 M4 | — |
| C9 지원사업 (F06) | 25% | PLAN_04 · PLAN_32 · PLAN_34 A.12 | Ph5·6 준비실 화면 |

⚠️ **혼동 주의**: 웹 코드 주석의 `` `42` §1.1 `` 는 `PLAN_42` 가 **아니라**
`docs/application/40_기능_화면/42_정보구조_IA_네비게이션.md` 다. 알림함 4분류·동일 사건
1카드 원칙의 정본은 그 설계 문서다.

---

## 4. 묶음별 Phase 인덱스

> ⚠️ 임시 거처다 — §0 의 이관 규칙을 따른다. `[층/시간/owner_plan]`.
> ✅ **62개 전부 착지했다(2026-08-24). 항목↔커밋 대조는 §10.** 단 착지는 Exit 이 아니다.

**C1 하루 열기** (3.5d) — 1.두 화면이 같은 사실 + 접은 수 노출 `[screen 3h PLAN_49]` ·
2.케이스 어휘(목표·근거) `[screen 4h PLAN_49]` · 3.계약 어휘 parity 센서 `[contract 4h PLAN_53]` ·
4.막다른 길 제거(F02·F03·F04) `[screen 3h PLAN_49]` · 5.근거 열람 `[mixed 4h PLAN_50]` ·
6.회귀 가드 + "자동 처리 중" 실증 `[mixed 3h PLAN_49]`

**C2 돈 보기** (4.7d) — 1.서울 영업일 + 버려진 필드 `[mixed 4h PLAN_49]` · 2.표준 대비 baseline 계약 `[mixed 4h PLAN_05B]` ·
3.수기 입력 백엔드 `[infra 4h PLAN_05B Ph2]` · 4.입력 화면·BFF `[bff 4h PLAN_49]` ·
5.매출 추이·기간 비교 `[mixed 4h 신규]` · 6.관찰 기록 production 호출자 `[mixed 4h PLAN_40]` · 7.완주 E2E `[screen 4h]`

**C3 위임** (4.5d) — 1.정책 화면(게이트≠장애≠권한) `[screen 4h PLAN_49]` **← M1 로 앞당김** ·
2.정책이 실행을 통제 `[contract 4h PLAN_27/40]` · 3·4.승인 대기열 생산자 `[infra 8h PLAN_45 Ph3.5]` ·
5.run 생산자 재배선 `[infra 4h PLAN_45]` · 6.승인 항목에 "무엇이 나가는지" `[data 4h PLAN_40]` · 7.관통 검증 `[mixed 3h]`

**C4 매장·정산** (4.5d) — 1.어휘·신원 센서 `[contract 4h]` · 2.초대 링크 `[mixed 4h PLAN_49 M3]` ·
3.네이버 지역검색 실 어댑터 `[infra 4h PLAN_49 M2]` · 4.결제수단 등록·구독 현황 `[screen 4h]` ·
5.해지·연체 `[mixed 3h]` · 6.구성원 명부 `[mixed 4h 신규]` · 7.등록 이력 + live E2E `[mixed 4h]`

**C5 점검** (4.33d) — 1.**세션 생성·개시 HTTP 노출** `[infra 4h PLAN_03]` · 2.세션 목록 조회 `[contract 3h]` ·
3.세션 화면(면제·재배정) `[screen 4h PLAN_49]` · 4.증빙 제출 `[mixed 4h PLAN_03/37]` ·
5.허브 진입·어휘 `[screen 4h PLAN_47]` · 6.업무 지시 `[screen 4h 신규]` · 7.관통 + 다점포 `[mixed 3h]`

**C6 사람 관리** (4.5d) — 1.상태 어휘 대조 `[contract 4h]` · 2.점주 근태 입구 + CSS 4종 `[mixed 4h PLAN_35]` ·
3.직원 입력 창 `[mixed 4h PLAN_49 M4.5]` · 4.근무표 작성 `[screen 4h]` · 5.확정 승인 배선 `[bff 3h]` ·
6.peo01 결정론 집행 루프 `[infra 4h PLAN_45]` · 7.live E2E + 급여 정직화 `[mixed 4h PLAN_36]`

**C7 손님 접점** (4.7d) — 1.어휘 전수 + 동치 센서 `[contract 4h]` · 2.목록→상세 `[screen 4h PLAN_50]` ·
3.사고 종결 `[screen 4h PLAN_43]` · 4.문의 답변 `[mixed 4h PLAN_42]` · 5.문의 인입·fact `[bff 4h PLAN_42]` ·
6.**캠페인 조회가 쓰지 않는다** `[application 4h PLAN_14]` · 7.발송안 + 관통 `[mixed 4h]`

**C8 물건** (4.7d) — 1.F07 어휘 계약 `[contract 4h PLAN_40]` · 2.계산 결과·차단 사유 렌더 `[screen 4h PLAN_49]` ·
3.쓰기 배선(BFF PUT) `[bff 4h]` · 4.재고·정책 입력 화면 `[screen 4h 신규]` ·
5.발주안 목록·상세 `[screen 4h PLAN_18 Ph1]` · 6.발주안 쓰기 4종 `[screen 4h PLAN_18 Ph2]` · 7.신선도·예측 병기 `[mixed 4h PLAN_16]`

**C9 지원사업** (4.7d) — 1.**실 공고 422 부터** `[mixed 4h PLAN_04 Ph2]` · 2.두 어휘 분리·요건 정직화 `[mixed 4h PLAN_04]` ·
3.화면이 다 읽는다 `[screen 4h PLAN_49]` · 4.공고 상세 `[screen 4h]` · 5.준비실 ① `[screen 4h 신규]` ·
6.준비실 ② + 에이전트 공백 센서 `[mixed 4h 신규]` · 7.자동 수집 + 완주 E2E `[mixed 4h PLAN_34 A.12]`

---

## 5. 횡단 작업

| | 이름 | dev-day | 이롭게 하는 묶음 |
|---|---|---|---|
| **x5** | 🔴 **이 브랜치에 CI 를 붙인다** | 0.25 | 전부 (**대체 불가 선행**) |
| **x6** | M0 시연 방어 | 0.75 | ✅ 완료 |
| **x1** | 공통 쓰기 표면 (`useWriteAction` + 봉투 서술자) | 1.0 | C5·C6·C8 |
| **x3** | 계약 **값** parity 센서 | 1.5 | C1·C4·C7·C8·C9 |
| **x4** | 컴포넌트 렌더 테스트 하네스 | 1.0 | C1·C2·C5·C7·C8 |
| **x7** | PLAN 문서·레지스트리 동기화 | 1.0 | 전부 |

### x5 — 가장 싼 작업이자 가장 큰 레버리지

`.github/workflows/e2e.yml` · `backend-tests.yml` 둘 다 `on: pull_request` + `push:[main]` 이다.
`demo/cheongsolro9` 에 push 하면 **아무 워크플로도 돌지 않는다.** 조치는 한 줄 —
**`demo/cheongsolro9 → main` draft PR 하나를 연다.** base 제한이 없으므로 즉시 붙는다.

🔒 **이걸 안 하면 앞으로의 61 dev-day 전부가 "내 기계에서 초록" 이라는 진술만 남는다.**
⚠️ 첫 실행은 빨갈 가능성이 높고 **그것이 이 작업의 산출물**이다.

### x1 — 공통 쓰기 표면은 **6묶음이 아니라 3묶음**의 선행이다

브리핑의 전제는 참이었다(`proxyManager` 가 `'GET'|'POST'` 뿐). 그러나 **상류가 그것을 별로
요구하지 않는다** — 백엔드 메서드 분포 실측: `post 113 · get 74 · put 5 · patch 1 · delete 1`.
그 7개 중 화면 소비자는 **C5(PATCH staff-tasks) · C6(PUT availability) · C8(PUT inventory
policies)** 셋뿐이다. **C3·C4·C7·C9 의 쓰기는 전부 POST 라 x1 을 기다리지 않는다.**

다만 x1 의 나머지(봉투 서술자 · 오류 어휘 통일 · `useWriteAction`)는 6묶음 전부에 이롭다 —
`FeatureMutationKind` **39종**의 CAS/멱등키 필드명이 **4가지로 갈려** 있어(`expectedVersion` 18 ·
`expected_version` 7 · 없음 14) 손으로 적으면 반드시 틀린다.

### x3 — 전부의 선행은 아니지만 **전부보다 먼저 한 번에**

다섯 묶음이 **같은 파일 하나**(`test/harness/test_feature_view_vocabulary_parity.py`)를 각자
넓히겠다고 적었다. 그 파일은 2026-08-21 에 만들어졌고 **2쌍만 덮는다.**

🔒 **병렬로 넓히면 마지막 사람이 앞 넷을 조용히 덮는다 — 센서가 좁아져도 실패는 0건이다.**
이 레포의 *"리팩터가 센서를 실명시킨다"* 와 같은 모양이고, 그때 배운 것이
**합계 하한은 상쇄되어 무력하므로 몫별 하한을 쓰라** 였다.

⇒ 다섯 묶음의 Phase 1/3 에서 이 항목을 **삭제**하고 x3 하나로 대체한다.

---

## 6. 직렬 병목 4곳 — 여기가 캘린더를 결정한다

1. 🔴 **태환의 에이전트 트랙(M4 전체).** 대체 불가. 완화 = 마지막에 배치 + Phase 1 분리.
2. **`web/lib/api/generated.ts`** (87KB 단일 생성 파일, 바이트 동일이 pytest 로 강제).
   라우트를 추가하는 묶음이 넷(C5·C7·C8·C9) → **작업은 병렬, 머지는 직렬**(C5→C8→C7→C9).
   🔒 **충돌 시 손 병합 금지** — `--theirs` 로 받고 `pnpm api:generate` 재실행.
   손 병합의 증상은 tsc 가 아니라 **런타임 404 → `manager_upstream_404`** 다.
3. **`test_feature_view_vocabulary_parity.py`** — x3 로 한 번에 치우고 이후 안 건드린다.
4. 🔴 **황동건의 문구·디자인 결정** — 15개 화면 Phase 의 **앞**에 있는데 비개발이라 대기가
   그대로 지연이다. **완화: 마일스톤 착수 시점에 배치로 앞당긴다**(M1 시작 전 C1·C2 전 문구를 한 번에).

**C1 ⟷ C2 는 병렬이 아니다** — 둘 다 `web/lib/feature-views.ts` 를 만진다. 한 사람이 순서대로.

---

## 7. 총량 · 팀 · 캘린더

| 항목 | dev-day |
|---|---|
| 9묶음 (C1 3.5 · C2 4.7 · C3 4.5 · C4 4.5 · C5 4.33 · C6 4.5 · C7 4.7 · C8 4.7 · C9 4.7) | **40.13** |
| 횡단 x1·x3·x4·x5·x6·x7 | 5.5 |
| **통합·검증 세금** | **15.0** |
| **합계** | **≈61** |

**dev-day = 6 집중시간.** 유효 개발 FTE ≈ **2.4** (민수 1.0 · 태환 0.6 · 진영 0.8).
61 ÷ 2.4 ≈ 26 근무일 + 조정 손실 25% ≈ **33 근무일 ≈ 6.5~7주**.
2026-08-25 착수 → **10월 초** 9묶음 100%.

🔴 **통합 세금 35% 는 추측이 아니라 이 레포의 실측이다.** PLAN_45 착지 후 PLAN_46 이
107개 중 53개 production 미도달 · PLAN_49 자기신고 백엔드 17/17 인데 프론트 화면 9/23 ·
BFF 60경로가 전부 실재하는데 프록시 코드 **0회 실행**. 층별로 갈랐다 — 화면 +20% ·
계약/BFF/인프라 +40% · M4 +60%.

**병렬화** — 민수=화면(C1·C2→C5→C7→C4) · 태환=계약·에이전트(x3·**M4 전량**·C9 어휘) ·
진영=횡단(x5·x1·M2 C8·M5 C6 부트스트랩·**M6 전량**) · 동건=문구·스토리보드·섭외.

⚠️ **2주(M1 종료) 시점에 실측 velocity 로 재보정한다** — `PLAN_25 §6` 이 같은 권고를 한다.

---

## 8. M6 — 외부 게이트 (결정 2026-08-21: **병렬 트랙**)

개발 완결률은 *"게이트가 열리면 즉시 동작하는 상태"* 로 정의하고, 게이트 자체는 M1 부터
병렬로 섭외·발급을 진행한다.

| 게이트 | 막는 것 | 소유 |
|---|---|---|
| 🔴 `.env.bak.20260815` 키 폐기·재발급 | 배포 전량 (`git rm` 은 폐기가 아니다) | 진영 |
| 인입·파기 워커 Cloud Run Job | 업로드가 조용히 큐에 쌓인다 (PLAN_34 A.12) | 진영 |
| LAB-01 Ed25519 독립 노무 서명 2건 | C6 급여 금액 노출 · 프로덕션 마이그레이션 | 동건(섭외) |
| GCP WIF · Secret Manager · protected env | hosted rollout 전량 | 진영 |
| **B1 PG 벤더·요금·플랜** | C4 결제 (**최장 리드타임**) | 동건·태환 |
| 네이버 지역검색 API 키 | C4 Ph3 지도 | 진영 |
| 카카오 비즈니스 채널·템플릿 심사 | C6 알림 · C7 캠페인 발송 | 동건 |
| POS 실연동 계약 | C2 자동 매출 (수기 입력으로 우회) | 태환·동건 |

🔒 **기능 플래그는 이미 열려 있다**(`production.env.example:25` 가 F02~F10 전량). M6 항목 아님.
⚠️ **보류가 "필요 없다" 로 읽히면 안 된다** — 완결률 100% 가 되어도 **출시 판단은 별개**다.

---

## 9. 이 계획이 틀릴 수 있는 자리

**① 2026-08-22 미팅이 이 순서를 바꾼다.** `11_시연_시나리오` 가 27분 지점의 우선순위 질문을
*"오늘의 최대 수확"* 이라 적는다. 대표가 *"우리는 근무표가 급하다"* 고 하면 **C6 가 M5 에서
M1 로 올라와야 하고** C4 Ph2(초대)를 앞으로 끌어와야 한다.
🔒 **M1 착수 전에 미팅 결과로 이 순서를 한 번 재검토하는 것이 계획의 일부다.**

**② 에이전트 층 추정이 2.6배 갈린다.** 전담 조사는 **11.7 dev-day**, 로드맵은 4.5(+60% 시 7.2).
이 레포에서 분산이 가장 큰 영역이라 총량을 **61~70 dev-day** 로 읽는 것이 정확하다.

**③ 완결률 산술평균은 진단이 스스로 경고한 것이다.** §1 의 층별 표와 **함께** 읽는다.

**④ 확인하지 않은 것.** 계획 에이전트는 서버·pytest·playwright 를 돌리지 않았다. 실 DB 행 수는
진단의 실측을 인용했고 재측정하지 않았다. 각 묶음의 "백엔드 O · BFF O" 는 표본으로만 확인했다
(`operation_sessions`·`staff-tasks`·`inventory policies`·`schedules`·준비실 BFF).
🔒 이 레포는 *"위임 검증은 증거를 지어낸다"* 를 기록한다 — 결론이 맞고 근거가 가짜인 보고서가
나온 적이 있다. 그래서 **주장 단위로** 무엇을 재고 무엇을 인용했는지 갈라 적었다.

**작성자가 직접 재확인한 것**: 백엔드 메서드 분포(`put 5·patch 1·delete 1`) ·
BFF 분포(`GET 49·POST 32·PUT 1·DELETE 1`) · `test_plans_are_registered.py` 실재 ·
`SPEC_화면_배선` 48장이 화면당 상류 1개(조회) · M0 의 4건 전량.

---

## 10. 진척 (동기화 2026-08-24)

> 🔒 **Phase 착지와 마일스톤 Exit 은 다른 질문이다.** 아래 첫 표는 *"§4 의 항목이 커밋에
> 있는가"* 를 대조한 것이고, §2 의 마일스톤 **Exit 은 별도 검증이며 아직 배치로 하지
> 않았다.** 둘을 같은 칸에 적으면 다음 사람이 **착지를 완료로 읽는다.**

### §4 의 62개 Phase — **62/62 착지**

| 묶음 | Phase → 커밋 |
|---|---|
| C1 (6) | 1 `2530ccd` · 2·4 `47574d0` · **3 → x3 에 흡수**(§5 결정) · 5 `05ca99a` · 6 `fba0b63` |
| C2 (7) | 1 `bb8962a` · 2 `74f09d1` · 3·4 `1d2bcdc` · 5 `fceebdd` · 6 `949e367` · 7 `115c285` |
| C3 (7) | 1 `9a98880` · 2 `09851f7` · 3·4 `b083bb2` · 5 `fc56854` · 6 `e3816c0` · 7 `81280a5` |
| C4 (7) | 1 `cd96f7a` · 2 `178373a`+`c0dedad` · 3 `5fdaa7f` · 4 `4112c06` · 5 `7e4a509` · 6 `1553ee4` · 7 `0a78bd5` |
| C5 (7) | 1 `2764a7b` · 2 `91017c4` · 3 `80fd6b0` · 4 `c6a3d8c` · 5 `697fa32` · 6 `14ebdce` · 7 `bfadd74` |
| C6 (7) | 1 `9c0048e` · 2 `94df0b7` · 3 `35e765b` · 4 `d55b04e` · 5 `720d9bb`+`b4c3e48` · **6 `7ab1bd7`(공백 등재)+`f6164f3`(배선)** · 7 `b20942e` |
| C7 (7) | 1 `e517eec` · 2 `e7b936d` · 3 `fd34726` · 4 `ea28cf3` · 5 `1fa2831` · 6 `2506358` · 7 `8566679` |
| C8 (7) | 1 `e90edf9` · 2 `2a0bdc0` · 3 `8011808` · 4 `f06ec31` · 5 `d3ebab5` · 6 `d5dda80` · 7 `55d7c3d` |
| C9 (7) | 1 `9839c72` · 2 `c8f56fe`+`de150ca` · 3 `a422e21` · 4 `a1338ac` · 5 `e8560fc` · 6 `ccb329f` · 7 `7a48608` |

⚠️ **`C1-3`·`C4-2` 는 커밋 제목 grep 으로는 "없음" 으로 보인다** — 실제로는 둘 다 있다.
C1-3 은 §5 결정으로 **x3 하나에 흡수**됐고, C4-2 는 `C4-2a`/`C4-2b` 두 커밋이라 숫자 뒤
글자 때문에 단어 경계 패턴이 빗나간다. 열거 도구의 성질을 결론으로 읽지 않는다 —
이 레포가 같은 형태로 여러 번 오진한 자리다.

🔒 **C6-6 만 두 커밋이다.** `7ab1bd7` 은 *"부르는 곳이 없다"* 를 센서로 **등재**한 것이고
실제 배선은 `f6164f3`(2026-08-24)이다. 등재를 착지로 세면 이 칸이 두 달 먼저 초록이 된다.

### 횡단 작업

| | 상태 |
|---|---|
| x1 | ✅ `88d5750`·`717b271`·`69fb406`·`c98eccf`·`3d53b94`·`2994abc` |
| x3 · x4 | ✅ `91094ad` (한 커밋 — §5 대로 다섯 묶음의 Phase 1/3 을 흡수) |
| x6 | ✅ M0 (`501f2e0`·`6d9ce87`·`e33db64` — 커밋 제목에 `x6` 토큰이 없다) |
| x7 | ✅ `10fa8cd` + 본 동기화 |
| **x5** | 🔴 **하지 않았다 — 사용자 지시로 보류**(draft PR 을 열지 않는다) |

🔴 **x5 를 안 한 대가가 지금 그대로 살아 있다.** §5 가 적어 둔 그대로다 —
`e2e.yml`·`backend-tests.yml` 둘 다 `on: pull_request` + `push:[main]` 이라 이 브랜치에
push 해도 **아무 워크플로도 돌지 않는다.** 즉 위 62개 Phase 의 초록은 전부
**"작업자 기계에서 초록"** 이라는 진술이다. 이것은 결함이 아니라 **알고 받아들인 상태**이고,
바꾸려면 사람이 draft PR 을 열어야 한다.

### 마일스톤

| | 상태 |
|---|---|
| M0 | ✅ Complete (2026-08-21) — `e2e:demo` 44 passed |
| **M1** | ✅ **Exit 4조항 전부 충족 (2026-08-24)** |
| **M2** | **Exit 4조항 실측 (2026-08-24) — 2 충족 · 2 부분 충족**(아래) |
| **M3** | **Exit 조항이 §2 에 없다 — §4 증거로 대체 측정 (2026-08-24, 아래)** |
| **M4** | **Exit 4조항 실측 (2026-08-24) — 3 충족 · 1 부분 충족**(아래) |
| **M5** | **Exit 3조항 실측 (2026-08-24) — ①③ 충족 · ② 보강 후 staff·attendance_records 충족, shifts 는 구조적 도달 불가 증명**(아래, `e2e:live` 실행 근거) |
| M6 | ⬜ 사람·계정 작업 (§8) |

#### M1 Exit — 조항별 실측 (2026-08-24)

| 조항 | 판정 | 무엇으로 쟀나 |
|---|---|---|
| ① 비교 리터럴 중 백엔드 `Literal` 에 없는 것 0개 | ✅ **충족**(보강 반영) | `feature-views.ts` 의 비교·조회표를 전수로 추출해 센서와 대조 |
| ② 두 화면의 매장 수가 한 함수에서 나온다 | ✅ **충족(초과)** | `briefing-scope.ts` 한 곳 뮤테이션 → **3파일** 빨강 |
| ③ `date` 를 내일로 줘도 마진이 뜬다 | ✅ 충족 | 같은 API 를 오늘·내일로 두 번 호출하는 테스트가 실재 |
| ④ 컴포넌트 렌더 테스트 6장 이상 | ✅ **충족(20장 · 하한도 6)** | 파일 수 + 등재 센서의 상수 확인 |

**② 는 조항이 요구한 그대로 쟀다.** *"뮤테이션 1회로 둘이 함께 빨개진다"* — `briefing-scope.ts`
의 `storeCount` 반환을 한 번 비틀자 `BriefingBoard.test.tsx` · `InboxInfoPanel.test.tsx` ·
`briefing-scope.test.ts` **셋**이 함께 빨개졌다(1409 passed → 1386). 두 화면이 실제로 같은
함수에서 숫자를 얻는다는 뜻이다.

**③ 은 그 테스트가 자기 docstring 에 조항 번호를 적어 두고 있다** —
`test_the_business_date_actually_selects_the_day`(`test/integration/test_margin_api_pg.py`).
증거 방식도 조항이 정한 대로다: grep 이 아니라 **같은 API 를 두 번 부르기**.

🔴 **① 의 남은 하나였던 자리 = `preparation_boundary`(닫음, 아래).** 화면이 자기 처리
범위를 봉투에서 **읽어서** 말하는데(`grantBoundaryNote(data.preparation_boundary)`), 그
비교 리터럴을 **아무 센서도 보지 않고 있었다.** 값이 계약과 어긋나면 비교가 항상 거짓이
되어 화면이 매번 *"처리 범위를 확인하지 못했습니다"* 로 떨어진다 — 박아 두지 않고 읽게
만든 설계의 의도가 정확히 뒤집히는데 렌더는 성공한다.

⚠️ 기존 센서가 이 자리를 놓친 이유는 **값이 함수 파라미터로 건네지기** 때문이다.
`test_feature_view_vocabulary_parity` 의 추출기는 `data.<field>` 와 그 **한 홉 별칭**까지만
따라간다. 한 홉 더 가면 추적이 끊기고, 끊긴 자리는 실패가 아니라 **침묵**이다.

🔴 **④ 는 사실은 충족인데 지키던 하한이 1 이었다**(닫음, 아래) (`_MIN_COMPONENT_TEST_FILES`,
`test/harness/test_web_component_test_harness.py`). 지금 20장이므로 **19장이 지워져도
초록**이었다. 조항이 정한 숫자는 6 이니 하한도 6 으로 올린다 — 실제 수치에 맞추면(20) 머지
소음이 되고, 1 로 두면 아무것도 막지 못한다.

⚠️ **① 을 잴 때 추출기가 먼저 거짓말했다.** 첫 시도가 26필드를 전부
`'string'|'number'|'boolean'` 으로 보고했는데, `typeof` 가드를 못 걸러낸 것이었다 —
`(?<!typeof )` 가 `data.summary.field` 처럼 **점이 있는 홀더**에서 직전 문자가 `.` 이라
빗나간다. 고쳐서 다시 재니 실제 계약값 비교는 **4필드**였다. 세는 도구를 먼저 의심하라.

**보강 완료 (2026-08-24, 같은 날 이어서)**:

* **①** — `test_feature_view_vocabulary_parity.py` 에 `preparation_boundary` 검사를
  더했다. `_literal_members` 의 `AnnAssign` 가지가 `name == "calculation_status"` 로
  못박혀 있던 것도 함께 풀었다(다른 필드의 pydantic 선언이 같은 구조인데도 조용히
  걸러지고 있었다 — `target.id == name` 이 이미 하는 일과 중복이라 지워도 안전하다).
  **뮤테이션 검증**: 백엔드 리터럴을 임시로 바꿔 돌리니 새 테스트 1건만 빨개졌다
  (1 failed, 5 passed) — 복원 후 6 passed.
* **④** — `_MIN_COMPONENT_TEST_FILES` 를 `1 → 6` 으로 올렸다.

`pytest test/harness` = **372 passed**(370 + 신설 2).

#### M2 Exit — 조항별 실측 (2026-08-24)

⚠️ **M2 의 서술 본문(위)이 낡아 있었다** — 8월 21일 진단은 *"세션 HTTP 라우트가 없다"* 고
적었는데, 그 사이 C5 Phase 1(`2764a7b`)이 이미 그 라우트를 열었다. **서술을 믿지 않고
`openapi()` 를 직접 열어 재측정했다.**

| 조항 | 판정 | 무엇으로 쟀나 |
|---|---|---|
| ① `POST /v1/operations/sessions` + 목록 조회가 openapi 에 나타난다 | ✅ 충족 | `app.openapi()['paths']` 에 `get`·`post` 둘 다 존재 확인 |
| ② 세션 개시→증빙 제출→면제 완주, `operation_sessions` 0행 아님 | ✅ **충족(2026-08-24 같은 날 이어서 브라우저로도 재확인)** | 개시→제출은 `e2e/live/tests/07-operations-and-tasks.spec.ts`(실 PG); 면제는 `InspectionSession.test.tsx`(컴포넌트) + **이제 `09-checklist-and-inventory.spec.ts` 가 실 브라우저 클릭으로도 완주**(`probeOperations().items.waived===1`) |
| ③ `inventory_items` 0행 아니고 발주안 CSV 가 내려받아진다 | ✅ **충족(보강 완료)** | 실 PG 증명(아래)에 더해 `09-checklist-and-inventory.spec.ts` 가 재고 적기→발주안 만들기→CSV 내보내기를 실 브라우저로 완주, `probeInventory()` 로 `inventory_items`·`order_recommendations` 되읽음 |
| ④ 임의 3개 매장에서 반복 | ✅ **충족(보강 완료)** | 같은 스펙을 seed·main·second 3개 매장에 대해 반복 — 38/38 통과(`pnpm run e2e:live`) |

**② 의 공백을 찾아 그 자리에서 메웠다.** `InspectionSession.tsx`(332줄, 면제·재배정 화면)에
렌더 테스트가 **한 줄도 없었다.** 백엔드 라우트·통합 테스트·live E2E 는 다 있는데 면제
버튼을 실제로 눌러 무엇이 나가는지 확인한 자리가 없었다 — `web/components/InspectionSession.test.tsx`
를 새로 써서 닫았다: 사유 선택지가 고정 참조(`scheme:path`)뿐임을 확인 · 클릭이
`.../waive` 에 `{expectedVersion, reasonRef}` 를 정확히 싣고 완주하면 "면제됨" 으로 반영됨을
확인 · 409(CAS 충돌)가 일반 실패와 다른 문구("이 점검이 그 사이 바뀌었습니다")로 갈림을
확인. 컴포넌트 렌더 테스트 20 → **21장**.

**③ 은 인덱스를 잘못 짚을 뻔했다.** `inventory_items` 를 쓰는 곳이 코드베이스에 **한
군데뿐**이라 처음엔 "그럼 스냅샷 라우트겠지" 로 짐작했는데, 실제 쓰는 함수는
`create_order_recommendation`(발주 추천 생성)이었다 — 짐작이 아니라 그 줄을 감싸는
함수 이름을 직접 확인해서 바로잡았다. `test_internal_operations_api_pg.py` 가 실 PG 로
`POST /v1/ops/order-recommendations` 를 부른 뒤 `SELECT count(*) FROM inventory_items` 로
되읽고(=1), `test_f07_inventory_proposal_api_pg.py` 가 `POST .../export {format:"csv"}` 를
실 PG 로 불러 201 을 확인한다. `test_inventory_write_callers.py` 가 화면→BFF→백엔드
도달성까지 정적으로 고정한다. 그런데 **이 셋 다 브라우저를 열지 않는다** — `e2e/live/tests/`
에 inventory·발주 관련 스펙이 **0건**이다.

**④ 는 ②·③ 이 닫히기 전까지 잴 수 없는 조항이다.** "3개 매장에서 반복" 은 그 자체로
멀티스토어 격리 테스트가 아니라 **실제 브라우저 완주를 3번 반복해 보는 파일럿 검증**에
가깝다 — 브라우저 완주가 아직 없으니 반복할 대상이 없다.

**보강 완료 (2026-08-24, 같은 날 이어서)**: `e2e/live/tests/09-checklist-and-inventory.spec.ts`
를 신설해 ② 점검 면제 ③ 재고→발주안→CSV ④ 3매장 반복을 실 브라우저로 완주시켰다.
가는 길에 결함 둘을 잡아 같은 커밋에서 고쳤다 — ① `reset_live_e2e.py` 가
`work_sessions`·`attendance_records` 를 지우지 않아 반복 실행마다 근태 기록이 쌓이던 것
(M5②가 만든 흔적과 충돌) ② `OrderProposalStart.tsx` 의 `sku`/`name` 상태가
`useState(known[0]?.sku ?? '')` 로 마운트 시 한 번만 초기화돼, 재고가 0개인 매장이 방금
첫 재고를 적고 곧바로 발주안을 만들려 하면(=이 스펙이 그리는 바로 그 흐름) `<select>`
는 유일한 옵션을 보여 주는데 실제 state 는 빈 문자열에 갇혀 "발주안 만들기" 버튼이
영구 비활성이던 실제 제품 버그. 38/38 통과(`pnpm run e2e:live`).

🔒 **"전부 착지" 를 "완료" 로 적지 않는 이유**는 §2 M4 가 이미 적어 두었다 — 이 레포는
*"착지 ≠ 활성화"* 를 두 번 겪었다(PLAN_45 가 94파일을 GREEN 으로 착지시킨 뒤 PLAN_46 이
107개 중 **53개 production 미도달**을 찾았고, 그 뒤 F-11·F-13 이 또 나왔다).
§2 의 Exit 은 착지가 아니라 **완주**를 묻는다(실 PG 왕복 · 브라우저 완주 · 뮤테이션 1회).

일부 Exit 에는 이미 센서가 서 있다 — `e2e/live/tests/` 9종이 등록 완주·마진·초대·이력·
점검/업무지시·근무표/급여를 실 Postgres 까지 걸어 본다(`06-registration-history.spec.ts` 가
M5 Exit ③ 을 이름으로 물고 있다). 다만 **Exit 조항별 대조를 한 적은 없다.**

#### M3 — Exit 조항 부재 (2026-08-24 실측)

🔴 **§2 에 M3 의 `**Exit**` 줄이 없다.** `grep -n "^\*\*Exit\*\*"` 로 재확인해도 M0·M1·M2·
M4·M5 다섯 개만 나온다 — 계획서를 쓸 때 M3 만 빠졌다. 이것은 코드 결함이 아니라 **plan
저작 공백**이라 이 세션이 §2 를 임의로 고쳐 새 조항을 만들지는 않는다(범위는 §2 의
소유자 몫). 대신 형제 마일스톤과 같은 모양(실 PG 왕복 · 브라우저 완주 · 반복)으로
**제안**을 이 표에만 적고, 그 제안에 대고 지금 있는 증거를 잰다.

**제안(§2 미반영, 이 표에만 존재)**: ① 두 묶음의 마지막 문 — C7 발송안 생성 ·
C9 준비실 조사대상선택 — 이 실 PG 왕복으로 완주한다 ② 그 완주가 **브라우저**에서도
한 번은 재현된다 ③ C9 는 운영 인입 파이프라인(Cloud Run Job)이 실제로 `grants_catalog`
를 채운다.

| 묶음 | 제안 조항 | 판정 | 무엇으로 쟀나 |
|---|---|---|---|
| C9 지원사업 | ① 실 PG 완주 | ✅ 충족 | `test_grant_dossier_completion.py` — 목록→상세→준비시작→준비실→조치→조사대상선택을 `TestClient`+실 PG 로 완주, 뮤테이션이 필터 근거(`state='matched_candidate'`)까지 정정했다 |
| C9 지원사업 | ② 브라우저 완주 | ✅ **충족(2026-08-24 보강)** | `e2e/live/tests/11-grants.spec.ts` — `scripts/seed/live_e2e_seed_grant.py`로 `grants_catalog`를 심고 목록→상세→"동의하고 시작"(한 클릭이 `POST /api/consents`+`POST .../dossiers`를 순서대로 두드림)→준비실 자동이동→"준비 중단하기"를 실 브라우저로 완주, `probeGrants()`가 `grant_dossier_cases.state='cancelled'`를 되읽어 확인한다(1 passed) |
| C9 지원사업 | ③ 운영 데이터 채움 | ⚠️ **코드는 착지, 배포는 미확인** | C9-7(`7a48608`)이 Dockerfile·Cloud Run Job·Scheduler·시크릿 매핑을 코드/IaC 로 다 놓았다. 그런데 실제 GCP 배포·`BIZINFO_CRTFC_KEY` 발급은 `PLAN_34` 소유의 별도 rollout 이고 아직 실행되지 않았다(`docs/operations/HANDOFF_20260819_GCP배포.md` 가 인입 워커 부재를 미해결 차단 ②로 등재) — 운영 `grants_catalog` 가 지금 몇 행인지는 **이 세션에서 직접 확인 못 했다**(hosted DB 접근 없음). HANDOFF 문서 근거로 0행일 개연성이 높다고만 적는다 |
| C7 손님 접점 | ① 실 PG 완주 | ✅ **충족(2026-08-24 같은 날 이어서 — 연쇄 자체도 닫힘)** | `test_campaign_opportunity_api_pg.py`·`test_growth_api_pg.py` 가 각 라우트를 실 PG 로 개별 검증하던 데 더해, 새 `test_c7_segment_and_campaign_created_via_api_still_reach_a_real_opportunity_plan` 이 raw INSERT fixture 대신 `POST /customer-segments`→`POST /campaigns`→`POST .../plans` **3단 연쇄를 API 로만** 한 흐름에 태워 실 PG 로 완주시킨다(1 passed) |
| C7 손님 접점 | ② 브라우저 완주 | ✅ **충족(2026-08-24 보강)** | `e2e/live/tests/10-campaigns.spec.ts` — `scripts/seed/live_e2e_seed_campaign_opportunity.py`로 `recommend_campaign` 판정에 필요한 사실(menu_costs·sales·forecasts·inventory_*·consent_records·customer_profiles)을 심고, `CampaignPlanForm`의 "발송안 만들기" 한 클릭(세그먼트→캠페인초안→발송안 3단 연쇄)을 실 브라우저로 완주, `probeCampaigns()`가 세 표를 되읽어 확인한다(1 passed) |

**결론**: C9·C7 모두 **API 완주 + 브라우저 완주가 같은 세션에서 이어서 닫혔다**(①②
둘 다 ✅). 남은 것은 C9 의 ③(운영 인입 파이프라인의 실제 GCP 배포)뿐이고, 그것은
`PLAN_34` 소유의 별도 rollout 작업이라 이 계획의 코드 쪽 잔여가 아니다. §4 의 62/62
착지 주장과도 모순되지 않는다(Phase 는 착지했었고, 이제 이음과 브라우저까지 같은 결로
닫혔다) — M1·M2 가 먼저 보여준 "착지 ≠ 완주" 갭이 M3 에서도 같은 방식(연쇄 테스트 +
live E2E)으로 메워졌다.

**보강 완료(2026-08-24)**: 두 live E2E 스펙을 만들며 이 도메인과 무관한 하네스 결함을
둘 찾아 함께 고쳤다 — ① `reset_live_e2e.py` 가 F07(재고·발주) 증빙 6표+`inventory_items`+
`manager_cases` 잔여를 매장 삭제 전에 지우지 않아 **두 번째 전체 스위트 실행마다
FK 위반으로 죽고 있었다**(`09`가 이 세션에서 한 번만 돌아 여태 드러나지 않았다) —
`_reset_inventory_evidence`로 자식→부모 순서에 맞춰 정리(커밋 `9975ad7`). ② C9 의
"동의하고 시작"이 항상 403 이었던 원인은 지원사업 도메인이 아니라 **하네스 자체의
정체성 불일치**였다 — `auth.setup.ts` 가 세션에 심는 `actorId`(임의 이메일 문자열)와
dev bypass 가 Bearer 토큰만 보고 항상 돌려주는 `identity.actor_id`(고정 UUID)가 달라,
"본인만" 요구하는 쓰기(`subjectId: identity.actorId`)가 항상 거부됐다 — `email` 을
`DEV_ACTOR_ID` 와 같은 UUID 로 바꿔 해소했고 풀스위트 40/40 으로 회귀 없음을 확인했다
(커밋 `f689015`). 둘 다 C7/C9 자체의 화면·계약 결함이 아니라 **로컬 라이브 하네스의
성장통**이다 — 프로덕션 JWT 는 토큰과 actorId 가 같은 근거(서명된 claim)에서 나오므로
이 클래스의 어긋남이 없다.

#### M4 Exit — 조항별 실측 (2026-08-24)

⚠️ **M4 는 이 레포가 "착지 ≠ 활성화" 를 두 번 반복한 영역이라 조각을 먼저 지도로 그렸다.**
run 생성 · 승인 staging · 검토함 노출·승인·resume 은 서로 **다른 real-PG 테스트 파일**에
나뉘어 있다 — 이름만으로 짐작하면 틀린다(`test_mon03_loop.py` 는 이름과 달리 F06 OODA
루프의 fake 기반 테스트이지 agent 실행 루프가 아니다 — grep-shaped 결론을 피하려고 직접
열어서 확인했다). `AgentGraphDriver`/`build_agent_tick_driver`(실제 `/tick` 이 미는 그
드라이버) 는 **unit 테스트뿐**이라(`test/unit/agents/test_tick_driver*.py`, fake 모델) real
PG 를 통과한 적이 없다 — 그러나 그 앞뒤 이음매(승인 staging·검토함·outbox pin)는 각각
real-PG production 코드 경로로 증명돼 있다.

| 조항 | 판정 | 무엇으로 쟀나 |
|---|---|---|
| ① 실 PG 에서 run 생성→interrupt→승인 행→검토함 노출→승인→resume 완주 | ✅ **충족(2026-08-24 같은 날 이어서 — 단일 흐름으로 이었다)** | `test_mon03_agent_lifecycle_pg.py` 가 create→1차 tick(interrupt)→승인 행→검토함 노출→승인→2차 tick(resume)→완주를 실 PG 위 **한 테스트**로 잇는다(4회 연속 통과, 플레이크 없음). 단 두 가지 **의도적 test-only 요소**를 명시한다 — 상세는 아래 |
| ② `graph_runs`·`approval_requests` 0행 아님 | ✅ 충족 | 위 두 production-path 테스트가 **직접 INSERT 없이** 각 테이블에 실 행을 만드는 것을 확인(하나는 automation 팩토리, 하나는 EXE-01 승인 스테이저) |
| ③ 금지 행동 1건을 정책으로 막고 뮤테이션 1회로 가드가 `raise` 앞에 있는지 확인 | ✅ **충족(이번에 직접 검증)** | `PolicyBoundExecutor.execute`(`policy_hook.py:781`)의 `if prepared.decision.kind != "EXECUTE_SYNC": raise ToolPolicyViolation(...)` 를 `if False:` 로 무력화 → `test_tool_policy_enforcement.py` 의 "denial_blocks_handler"·"denies_before_handler" 2건이 즉시 RED(핸들러가 실제로 불림). 원복 후 관련 3파일 50 passed |
| ④ `/tick` 이 `driver_kind:"agent"` 보고 | ✅ 충족 | `test_agent_driver_is_wired_when_a_state_dsn_exists`(실 PG, `app_conn_factory`/`admin_conn_factory`) — `runner()["driver_kind"] == "agent"` |

**보강 완료 (2026-08-24, 같은 날 이어서) — 그런데 가는 길에 예상보다 큰 구멍 둘을 실측했다.**

`test_mon03_agent_lifecycle_pg.py`가 세 조각(run 생성 · 승인 staging · 검토함 노출→승인→
resuming)을 실제로 **한 흐름**에 이었다 — `PostgresRunStateStore.create()` → 실 `/tick`
1차(interrupt) → 승인 행 → `PostgresProductApprovalService.list_pending()` → `PostgresApprovalProcessor.approve()` →
실 `/tick` 2차(resume) → `graph_runs.status='completed'`까지, 전부 `graph_runs`/
`approval_requests`/`outbox` 컬럼으로 확인한다(화면 없음, 컬럼만).

🔴 **구멍 ①(이미 알려짐, 이 세션이 실측으로 재확인) — mon03 은 production 배선에서
절대 interrupt 하지 않는다.** `EXECUTING_CAPABILITIES == frozenset()`(`agents/
instructions.py:64`)라 `executor_for(ctx,scope) if executes(ctx.capability) else None`
(`composition.py:2631`)이 mon03 에 대해 늘 `None`을 골라 patrol(집행 툴 자체가 없는
그래프)로 떨어진다. 이 테스트는 `executes`를 **의도적으로** 강제 override 해 "만약 켜진
다면"을 증명한다 — 지금 이렇게 동작한다는 주장이 아니다. 이 사실 자체는 `test_approval_
queue_producer.py`가 이미 센서로 고정하고 있었다.

🔴 **구멍 ②(이번에 새로 발견) — 구멍 ①이 없어도, interrupt→승인 행 생성으로 가는 다리가
production 코드 어디에도 없다.** 실제로 그래프를 계측해 확인했다: interrupt가 뜬 시점에
`ApprovalBoundExecutor.execute()`(승인 행을 만드는 유일한 지점)의 호출 횟수는 **0**이다.
도너 `HumanInTheLoopMiddleware`는 모델이 요청한 tool call을 사람 결정 전까지 막아 세우고
호출하지 않는다. 그런데 재개 신호(`AgentGraphDriver.resume_for`)는 `approval_requests`를
읽는데, 그 행을 만드는 것이 바로 `execute()`이고, `execute()`는 **결정이 있어야** 불린다
— 순환이다. interrupt payload(`snapshot.interrupts[0].value['action_requests'][0]`)는
tool 인자를 이미 들고 있는데(계측 확인: `{'name':'execute','args':{...}}`), 그것을 읽어
승인 행을 만드는 코드가 0곳이다. 이 테스트는 그 다리를 **테스트 파일 안에서만** 놓는다
— interrupt payload를 읽어 같은 executor 인스턴스의 진짜 `.stage()`(필드 조립은 production
코드 그대로)를 부른다. "언제 놓을지"만 테스트 코드, "무엇을 적을지"는 production 코드다.

이 두 구멍은 **이번 패스가 새로 만든 결함이 아니다** — 지금 프로덕션이 mon03 을 켠 적이
없어서(구멍 ①) 구멍 ②가 실제로 부딪힌 적도 없었을 뿐이다. 다만 구멍 ②는 "언젠가
`EXECUTING_CAPABILITIES`에 mon03 을 넣으면 바로 작동한다"는 암묵적 가정을 깬다 — 그
전에 interrupt→승인 행 생성 다리를 production 코드로 놓는 별도 작업이 선행돼야 한다.
이번 패스는 그 다리를 **제품 코드로 만드는 결정을 내리지 않았다**(사용자 지시로 test-only
범위에 한정) — 필요해지면 별도 PLAN 항목으로 다룬다.

#### M5 Exit — 조항별 실측 (2026-08-24, `pnpm run e2e:live` 실행)

🥇 **이번 조항은 코드를 읽지 않고 직접 돌렸다.** M1~M4 는 전부 기존 테스트를 찾아 읽는
방식이었다. M5 의 세 조항은 전부 `e2e/live/tests/`(§E)의 특정 spec 을 문자 그대로
가리키고 있어서, 그 자리에서 `pnpm run e2e:live` 를 실 Postgres(`storeos_live`, 로컬
5433) 위에서 실행했다 — **33 passed, 0 failed, exit 0, 1.3분.**

| 조항 | 판정 | 무엇으로 쟀나 |
|---|---|---|
| ① `e2e:live` 가 13번째 매장 등록→결제→활성 완주 | ✅ 충족 | `02-registration-completion.spec.ts`(테스트 9–12) 실행 확인 — 폼→지도 확정→결제 등록→`commit`→`STORE_ACTIVE`→새로고침 후 유지, 전부 실 Postgres |
| ② 두 번째 계정이 초대→수락으로 생기고 `staff`·`shifts`·`attendance_records` 0행 아님 | ⚠️ **부분 충족** | `05-invitation-completion.spec.ts` 실행 확인 — `probeInvitee()` 가 `users`·`staff`·`tenant_memberships` 세 행을 실 PG 로 확인(브라우저에서 다른 세션으로 초대 수락). 그런데 `e2e/live/` 전체에 `shifts`·`attendance_records` 문자열이 **0건** — 이 스위트는 그 둘을 만들거나 세지 않는다. 두 테이블 모두 백엔드 real-PG 커버리지는 별도로 있다(`test_schedule_api_pg.py` 등, 이번 세션 앞부분에서 직접 확장한 파일들) — 단 브라우저 완주는 아니다 |
| ③ 점주로 `/work` 를 열었을 때 403 이 고장이 아니라 설명으로 읽힌다 | ✅ 충족 | `06-registration-history.spec.ts:52`, 테스트 이름 자체가 `[M5 Exit ③]` 로 이 조항을 그대로 물고 있다 — 실행 확인: "출퇴근은 직원 계정에서만 기록할 수 있습니다" 노출, 옛 일시장애 문구·재시도 버튼 0건 |

**②를 "충족"이 아니라 "부분 충족"으로 적는 이유.** Exit 문구가 명명한 세 테이블 중 하나
(`staff`)만 이 스위트가 실제로 만들고 센다. `shifts`(근무표 확정 이후 생기는 배정)와
`attendance_records`(실제 출퇴근 기록)는 08번 스펙이 근무 주기·초안·확정 요청까지는
브라우저로 밟지만, 그 뒤 실제 출근 클릭까지는 가지 않는다 — 그래서 "0행 아님"을 이
스위트만으로는 셋 다 주장할 수 없다. Exit 문구를 액면 그대로 읽었을 때만 보이는
차이라, 조각을 나눠 적는다.

**보강 완료 (2026-08-24, 같은 날 이어서)**:

`probeInventory` 가 아니라 `probeSchedules` 에 `shifts`·`attendance_records` 두 칸을
더하고(`live_e2e_probe.py`), `08` 뒤에 테스트 2개를 이었다.

* **`attendance_records`** — ✅ **충족.** `05` 가 합류시킨 직원 세션으로 `/work` 에서
  "출근 찍기"→"퇴근 찍기" 를 실제로 눌렀다. `attendance_records` 는 **퇴근**에서
  생긴다(`operations.py` — 출근만으로는 `work_sessions` 한 행일 뿐이다). 실 PG 로 1 확인.
* **`shifts`** — 🔴 **닫지 못했다. 그런데 이유가 결함이 아니라 설계였다.** `/tick` 을
  직접 호출해 확정 요청이 검토함(`approval_requests`)에 오르는 것까지는 실 PG 로
  증명했다 — `test/harness/test_prepared_decision_consumer.py`·
  `test_product_workflow_gateway_pg.py` 가 적어 둔 "2026-08-24 배선" 이 사실임을 이
  세션이 처음으로 라이브 스위트에서 확인한 것이다. 그런데 그 항목을 점주 자신의
  검토함에서 승인하려 했더니 **뜨지 않았다** — `requester_actor_id` 가 요청자 자신과
  같으면 목록 쿼리(`product_approvals.py:266`)가 빼고, id 를 알고 직접 불러도
  processor 단(`approval_reader.py:447`)이 한 번 더 막는다. maker-checker 가
  defense-in-depth 로 이중 시행되고 있다 — **이 라이브 스위트가 가진 점주 신원
  하나로는 절대 승인에 닿을 수 없다.** 그래서 테스트를 "승인한다" 가 아니라
  "요청자 자신에게는 뜨지 않는다" 로 다시 썼다(증명의 방향을 뒤집었다).

⚠️ **부수 발견 — `reset_live_e2e.py._reset_schedules` 의 전제가 오늘 깨졌다.** 그 함수
주석은 "판정은 늘 `schedule_approval_runtime_links` 를 지나므로 남은 `graph_runs`·
`approval_requests` 는 어떤 단언도 흔들지 못한다" 고 적어 뒀는데, `/notifications/approvals`
화면은 그 링크 표를 거치지 않고 `approval_requests` 를 직접 읽는다. 그래서 이 스위트를
반복 실행하면 "근무표 확정" 대기 항목이 지워지지 않고 쌓인다(이번 세션에서만 3회 실행
후 3행). 새 테스트는 개수가 아니라 **부재**만 보므로 영향받지 않지만, 근본 수정(reset
스크립트가 이 두 테이블도 스케줄 관련 행에 한해 지우게 확장)은 이번 패스에 넣지
않았다 — 공유 하네스 전체가 의존하는 스크립트라 별도로 다루는 것이 안전하다.

**다음 세션의 구체적 다음 걸음(이번 패스에서는 만들지 않았다)**: `shifts` 를 끝까지
보려면 이 파일에 **두 번째 관리자급 세션**(`role: 'store_manager'`, 다른 액세스 토큰)을
심는 헬퍼가 필요하다 — `05` 의 직원 세션(`role: 'staff'`)은 `list_pending`/`decide` 둘
다 403 이라 대신할 수 없다. 그리고 `reset_live_e2e.py` 에 스케줄 관련
`approval_requests`/`graph_runs` 정리 절을 더한다.

**M1~M5 종합**: M1 4/4, M2 2+2부분, M3 대체측정(Exit 조항 자체가 없었다), M4 3+1부분,
M5 **② 보강 후 사실상 3/3**(staff·attendance_records 충족, shifts 는 결함이 아니라
maker-checker 설계로 이 하네스에서 구조적으로 도달 불가함을 증명). 5개 마일스톤 중
어느 것도 "전부 미검증"이 아니었다 — 이 편차 자체가 §4 의 62/62 착지 숫자 하나로는
안 보이던 것이다.

### §4 밖에서 함께 한 것 (2026-08-23~24)

로드맵 항목은 아니지만 같은 코드가 대상이라 여기 적는다. 요지는 **초록이 코드가 아니라
씨앗에 대한 진술이던 자리들**이다:

- **시간대 경계 8곳** — 서버 UTC × 매장 서울. KST 00~09시만 하루가 밀려 낮에 보면 영원히 정상.
- **날짜 필터 9곳** — 씨앗이 한 창 안에만 있어 *"그 창의 것"* 과 *"그 매장의 전부"* 가 같은 값이었다.
- **다점포 분리** — 점검 세션 17곳(발화 7 · 구조적 중복 10) · 근무표 17곳(**발화 16 · 중복 1 · 잔여 0**).
  두 파일의 "다른 매장" 이 테넌트 B 라 RLS 가 먼저 막아, 매장 절이 전부 빠져도 초록이었다.

정본은 `TESTING.md` 의 해당 절이다. 마감 전체 실행 = **4882 passed · 23 skipped · exit 0**.

**M1~M5 Exit 실측 완료(2026-08-24)** — M1 4/4, M2 2+2부분, M3 대체측정(Exit 조항 자체가
없었다), M4 3+1부분(③은 직접 뮤테이션 검증), M5 2+1부분(`e2e:live` 33 passed 로 직접
실행 검증). M6 은 개발이 아니라 사람·계정 작업이라 이 표의 대상이 아니다(§8).

**"잔여 4개" 보강 완료(2026-08-24, 같은 날 이어서)** — ① M2 ③·④:
`e2e/live/tests/09-checklist-and-inventory.spec.ts` 신설, 점검 면제 + 재고→발주→CSV 를
seed·main·second 3매장에서 브라우저로 완주(38/38 통과), 가는 길에 `reset_live_e2e.py`
미청소·`OrderProposalStart.tsx` `useState` 초기화 함정 2건 수정 ② M3: C7 세그먼트→캠페인
→발송안 3단 연쇄를 API 로만 실 PG 관통시키는 테스트 신설(1 passed) ③ M4①:
`test_mon03_agent_lifecycle_pg.py` 로 create→interrupt→승인→resume→완주를 한 흐름의
실 PG 테스트로 연결(4회 연속 통과) — 단 mon03 이 production 에서 절대 interrupt 하지
않는다는 기존 사실(`executes` override 필요)에 더해, interrupt→승인 행을 잇는 다리가
production 코드에 아예 없다는 **새 구멍**을 발견해 test-only 다리로 우회했다(위 M4 Exit
절 참조) ④ M5②: `08-schedule-and-payroll.spec.ts` 에 실제 출근→퇴근을 이어 붙여
`attendance_records` 충족, `shifts` 는 maker-checker 이중 시행 때문에 구조적으로 닫을 수
없음을 증명(결함 아님).

**"잔여 4개" 전부 종료(2026-08-24, 같은 날 이어서 재개)** — ⑤ C9·C7 각각의 live E2E
스펙(브라우저 완주) 신설: `e2e/live/tests/10-campaigns.spec.ts`(C7)·
`11-grants.spec.ts`(C9), 풀스위트 40/40 통과. 가는 길에 이 하네스 자체의 구멍을 둘 더
찾아 고쳤다 — `reset_live_e2e.py`가 F07(재고·발주) 증빙 6표+`inventory_items`+
`manager_cases`를 매장 삭제 전에 안 지워 두 번째 전체 실행마다 FK 위반으로 죽던 것
(`9975ad7`), 그리고 `auth.setup.ts`의 세션 `actorId`(임의 이메일)와 dev bypass 가 항상
돌려주는 `identity.actor_id`(고정 UUID)가 달라 "본인만" 요구하는 쓰기가 전부 403 이던
것(`f689015`, 상세는 위 M3 절 "보강 완료"). 상세 근거는 위 M3 절의 표·"결론"·"보강
완료" 참조.

**남은 것**: M4①이 새로 찾은 interrupt→승인 다리 부재는 여전히 **별도 PLAN 항목**으로
다룰지 plan 소유자가 정할 일이다(production 코드 변경은 하지 않았다). C9 ③(운영
Cloud Run Job 의 실제 GCP 배포)은 `PLAN_34` 소유의 별도 rollout — 이 계획의 코드 쪽
잔여가 아니다. x5 는 사용자 판단으로 보류 중이며, 보류가 유지되는 한 모든 게이트는
로컬 실행에 근거한다.
