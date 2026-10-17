# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: tests\owner-briefing.spec.ts >> pending approval 1건은 briefing 카드 1개로 렌더되고 승인 검토로 이어진다
- Location: e2e\tests\owner-briefing.spec.ts:18:5

# Error details

```
Error: expect(locator).toContainText(expected) failed

Locator: locator('.stats .stat').filter({ hasText: /^자동 처리 중/ })
Expected pattern: /자동 처리 중\s*1/
Received string:  "자동 처리 중0실행·전송·예약한 재시도를 확인 중"
Timeout: 5000ms

Call log:
  - Expect "toContainText" with timeout 5000ms
  - waiting for locator('.stats .stat').filter({ hasText: /^자동 처리 중/ })
    14 × locator resolved to <div class="stat" data-tone="default">…</div>
       - unexpected value "자동 처리 중0실행·전송·예약한 재시도를 확인 중"

```

```yaml
- text: 자동 처리 중 0 실행·전송·예약한 재시도를 확인 중
```

# Test source

```ts
  1   | /**
  2   |  * owner-briefing — 점주/본사 Manager Briefing 보드 (e2e/specs/owner-briefing.md)
  3   |  * p8e2(2026-10-11, 사용자 결정): `[surface]` 키 `owner` 를 걷어내 시작 경로를 `/hq` 로 옮겼다.
  4   |  * `/hq` 는 같은 `BriefingBoard` 와 같은 서버 로더(`loadManagerBriefing`)를 쓰므로 보드 단언은 그대로다.
  5   |  * ⚠️ Playwright 로 아직 실행하지 않았다(작성만). 통합 담당이 실행해 확인한다.
  6   |  * PLAN_40C §F01-P1 표면 센서: 카드 1개/중복 0/summary 1줄/정직한 비가용까지만 담당.
  7   |  * dedupe·folding projection 불변식의 정본은 pytest(test/integration/test_briefing_projection_pg.py).
  8   |  * briefing upstream은 서버측 fetch라 브라우저 route 인터셉트가 불가 — E2E_MOCK=1 서버 훅
  9   |  * (web/lib/manager-briefing-e2e.ts)이 seed 갈래(briefing:*)별 고정 fixture를 반환한다.
  10  |  */
  11  | import { expect, test } from '../fixtures/seed-state';
  12  | import { nameCell, rows } from '../fixtures/table';
  13  | 
  14  | const BOARD = '오늘 확인할 운영';
  15  | const DECISIONS = '내 결정이 필요한 일';
  16  | const IN_PROGRESS = '자동으로 처리 중';
  17  | 
  18  | test('pending approval 1건은 briefing 카드 1개로 렌더되고 승인 검토로 이어진다', async ({ page, seedTo }) => {
  19  |   await seedTo('briefing:approval-pending');
  20  |   await page.goto('/hq');
  21  | 
  22  |   const board = page.getByRole('region', { name: BOARD });
  23  |   const decisions = page.getByRole('region', { name: DECISIONS });
  24  |   // 🔒 카드 → 표 (PLAN_55 Phase C1). `getByRole('row')` 는 머리 행도 세므로 본문만 집는다.
  25  |   const card = rows(decisions);
  26  | 
  27  |   await test.step('본사 대시보드 제목과 보드 헤더에 신선도 라벨과 기준 시각이 보인다', async () => {
  28  |     await expect(page.getByRole('heading', { name: '본사 운영 대시보드', level: 1 })).toBeVisible();
  29  |     await expect(board).toBeVisible();
  30  |     await expect(board.getByText(/최신 자료 · 기준 /)).toBeVisible();
  31  |   });
  32  | 
  33  |   await test.step('결정 필요 카드가 정확히 1개다', async () => {
  34  |     await expect(card).toHaveCount(1);
  35  |     // 🔒 **이름 칸으로 좁힌다.** 결정 칸의 링크도 접근 이름에 케이스 제목을 담게
  36  |     //    됐으므로(리뷰 A-21) 제목만으로 찾으면 둘이 잡힌다 — 그 실패는 strict mode
  37  |     //    위반이라 *"링크가 안 보인다"* 처럼 읽힌다.
  38  |     await expect(
  39  |       nameCell(card).getByRole('link', { name: '성수점 우유 발주 단가 조정 승인' }),
  40  |     ).toBeVisible();
  41  |     await expect(card.getByText('이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다.')).toBeVisible();
  42  |     // 🔒 `근거 N건` 은 문장 끝에 붙어 있다가 **자기 열**로 나갔다 (PLAN_55 Phase C1).
  43  |     //    12개 매장을 횡으로 훑는 화면에서 문장 속 숫자는 세로로 비교되지 않는다.
  44  |     //    문장과 숫자를 **둘 다** 본다 — 한쪽만 보면 다른 한쪽이 사라져도 초록이다.
  45  |     await expect(card.getByText('Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다')).toBeVisible();
  46  |     await expect(decisions.getByRole('columnheader', { name: '근거' })).toBeVisible();
  47  |     await expect(card.getByRole('cell', { name: '3건' })).toBeVisible();
  48  |   });
  49  | 
  50  |   await test.step('카드 제목은 보드 전체에서 1회만 나타난다 (중복 카드 없음)', async () => {
  51  |     await expect(board.getByText('성수점 우유 발주 단가 조정 승인')).toHaveCount(1);
  52  |   });
  53  | 
  54  |   await test.step('실행 상태·status_basis·승인 검토 액션이 보인다', async () => {
  55  |     // 계약 어휘(ExecutionStatus 'not_executed')를 **사람 말로** 표시한다
  56  |     // (`web/lib/case-labels.ts`). 계약값 자체는 그대로이고 라벨만 붙는다. 매핑에 없는
  57  |     // 값은 원문이 그대로 나오므로 새 enum 이 조용히 숨지 않는다.
  58  |     await expect(card.getByText('아직 실행 안 함')).toBeVisible();
  59  |     // 🔴 `근거: 승인 기록`(StatusBasis)은 **카드 앞면에서 뺐다**. 사용자에게 의미가
  60  |     //    없는 개발자용 감사 정보라 카드가 한 번에 여섯 가지를 말하게 만들고 있었다.
  61  |     //    상세 화면(`ManagerCaseDetailSurface` 의 `상태 근거`)은 계속 표시한다.
  62  |     await expect(card.getByText('근거: 승인 기록')).toHaveCount(0);
  63  |     await expect(card.getByRole('link', { name: '승인 검토' })).toBeVisible();
  64  |   });
  65  | 
  66  |   await test.step('헤더 카운트가 seed 건수와 일치한다 (지금 볼 일 1 · 자동 처리 중 1 · 관리 매장 1)', async () => {
  67  |     // 🔒 셀렉터를 `dl.briefing-counts` 구조에서 `.stat` 으로 옮겼다(PLAN_55 Phase 3).
  68  |     //    구조 이름을 고정하면 프리미티브로 옮길 때마다 **규칙은 지켜지는데 센서만** 빨개진다.
  69  |     const counts = page.locator('.stats .stat');
  70  |     await expect(counts.filter({ hasText: /^지금 볼 일/ })).toContainText(/지금 볼 일\s*1/);
> 71  |     await expect(counts.filter({ hasText: /^자동 처리 중/ })).toContainText(/자동 처리 중\s*1/);
      |                                                          ^ Error: expect(locator).toContainText(expected) failed
  72  |     await expect(counts.filter({ hasText: /^관리 매장/ })).toContainText(/관리 매장\s*1/);
  73  |   });
  74  | 
  75  |   await test.step('승인 검토 클릭 → 새 셸 승인함 이동 (승인 실행은 owner-approval-shell flow 담당)', async () => {
  76  |     await card.getByRole('link', { name: '승인 검토' }).click();
  77  |     // 🔒 (구 셸 `/approvals` 는 PLAN_70 GS 에서 삭제됐다 — 단언은 그대로 둔다.)
  78  |     //    `/\/approvals$/` 로 두면 구 셸 `/approvals` 와 새 셸 `/notifications/approvals` 를
  79  |     //    **둘 다 통과시킨다** — 이동을 검증하지 못하는 단언이다. 경로 전체를 고정한다.
  80  |     await expect(page).toHaveURL(/\/notifications\/approvals$/);
  81  |   });
  82  | });
  83  | 
  84  | test('같은 case의 run+outbox technical event는 카드 1개에 근거로 합산된다', async ({ page, seedTo }) => {
  85  |   await seedTo('briefing:run-outbox-same-case');
  86  |   await page.goto('/hq');
  87  | 
  88  |   const board = page.getByRole('region', { name: BOARD });
  89  | 
  90  |   await test.step('해당 사안 카드가 보드 전체(결정+진행 중)에서 정확히 1개다', async () => {
  91  |     await expect(board.getByText('잠실점 소모품 발주 접수 확인 진행')).toHaveCount(1);
  92  |     await expect(rows(board)).toHaveCount(1);
  93  |   });
  94  | 
  95  |   await test.step('두 event가 근거 건수로 합산 반영된다 (N≥2, 카드 분리 없음)', async () => {
  96  |     // 🔒 열 머리(`근거`)와 칸(`2건`)은 가로로 떨어져 있다 — 합친 문자열로는 잡힐 수 없다.
  97  |     await expect(board.getByRole('columnheader', { name: '근거' })).toBeVisible();
  98  |     await expect(rows(board).getByRole('cell', { name: '2건' })).toBeVisible();
  99  |   });
  100 | 
  101 |   await test.step('technical event 식별자(run:·outbox:)가 노출되지 않는다', async () => {
  102 |     await expect(board.getByText(/run:|outbox:/)).toHaveCount(0);
  103 |   });
  104 | });
  105 | 
  106 | test('정상 20건은 알림 20개가 아니라 summary 1줄로 접힌다', async ({ page, seedTo }) => {
  107 |   await seedTo('briefing:normal-folded');
  108 |   await page.goto('/hq');
  109 | 
  110 |   const board = page.getByRole('region', { name: BOARD });
  111 | 
  112 |   await test.step('결정·진행 섹션은 빈 상태 문구만 보인다', async () => {
  113 |     await expect(
  114 |       page.getByRole('region', { name: DECISIONS }).getByText('지금 결정할 일은 없습니다.'),
  115 |     ).toBeVisible();
  116 |     await expect(
  117 |       page.getByRole('region', { name: IN_PROGRESS }).getByText('지금 처리 중인 일은 없습니다.'),
  118 |     ).toBeVisible();
  119 |   });
  120 | 
  121 |   await test.step('정상 요약이 보드 상단 1줄로 접힌다', async () => {
  122 |     // 🔴 이 문장은 원래 **화면 맨 아래 작은 글씨**였다(`정상 운영은 한 줄로 접었습니다`).
  123 |     //    제품이 파는 주장이라 헤더 바로 아래로 올렸고, 우리 쪽 사정이 아니라 사용자
  124 |     //    쪽 문장으로 바꿨다.
  125 |     await expect(board.getByText(/매장 \d+곳 모두 정상입니다\./)).toBeVisible();
  126 |     // 🔴 **얼마나 줄였는지를 화면이 처음으로 말한다** (PLAN_54 C1 Phase 1).
  127 |     //    종전 문구(`정상 항목은 접어 뒀습니다`)는 *무엇을* 접었는지 말하지 않았다 —
  128 |     //    제품이 파는 주장이 "볼 것을 줄여 준다" 인데 그 크기를 한 번도 보여주지 않았다.
  129 |     await expect(
  130 |       board.getByText(/덜 급한 결정 3건 · 정상 매장 2곳 · 관측 지표 20개를 접어 뒀습니다/),
  131 |     ).toBeVisible();
  132 |   });
  133 | 
  134 |   await test.step('보드 전체 카드 수 = 0 (정상 건이 카드로 펼쳐지지 않음)', async () => {
  135 |     await expect(rows(board)).toHaveCount(0);
  136 |   });
  137 | });
  138 | 
  139 | test('briefing 비가용이면 정직한 비가용 상태만 렌더한다 (음성 단언)', async ({ page, seedTo }) => {
  140 |   await seedTo('briefing:unavailable');
  141 |   await page.goto('/hq');
  142 | 
  143 |   await test.step('비가용 status 섹션이 보인다', async () => {
  144 |     const unavailable = page
  145 |       .getByRole('status')
  146 |       .filter({ hasText: '실시간 운영 브리핑 연결을 기다리고 있어요' });
  147 |     await expect(unavailable).toBeVisible();
  148 |     await expect(
  149 |       unavailable.getByText('정적 예시 수치를 운영 사실처럼 표시하지 않습니다.'),
  150 |     ).toBeVisible();
  151 |   });
  152 | 
  153 |   await test.step('보드·카드·정적 예시 지표가 렌더되지 않는다', async () => {
  154 |     await expect(page.getByRole('region', { name: BOARD })).toHaveCount(0);
  155 |     await expect(rows(page.locator('body'))).toHaveCount(0);
  156 |     // 구 프로토타입 정적 지표가 운영 사실처럼 섞여 나오면 실패 (PLAN_40C).
  157 |     await expect(page.getByRole('region', { name: '핵심 지표' })).toHaveCount(0);
  158 |   });
  159 | });
  160 | 
```