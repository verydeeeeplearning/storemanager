# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: tests\owner-briefing.spec.ts >> pending approval 1건은 briefing 카드 1개로 렌더되고 승인 검토로 이어진다
- Location: e2e\tests\owner-briefing.spec.ts:18:5

# Error details

```
Error: expect(locator).toBeVisible() failed

Locator: getByRole('region', { name: '준비·응답·결과 확인' }).getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중' })
Expected: visible
Error: strict mode violation: getByRole('region', { name: '준비·응답·결과 확인' }).getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중' }) resolved to 2 elements:
    1) <a aria-label="연남점 고객 문의 답변 초안 작성 중 — 연남점" href="/cases/dddddddd-dddd-4ddd-8ddd-dddddddddddd">연남점 고객 문의 답변 초안 작성 중</a> aka getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중 — 연남점', exact: true })
    2) <a class="button secondary" aria-label="연남점 고객 문의 답변 초안 작성 중 — 연남점 — 자세히 보기" href="/cases/dddddddd-dddd-4ddd-8ddd-dddddddddddd">자세히 보기</a> aka getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중 — 연남점 — 자세히 보기' })

Call log:
  - Expect "toBeVisible" with timeout 5000ms
  - waiting for getByRole('region', { name: '준비·응답·결과 확인' }).getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중' })

```

# Page snapshot

```yaml
- generic [active] [ref=e1]:
  - generic [ref=e2]:
    - link "본문으로 건너뛰기" [ref=e3] [cursor=pointer]:
      - /url: "#pos-content"
    - navigation "주요 메뉴" [ref=e4]:
      - link "마이파이소 MY PIE, MY BUSINESS" [ref=e5] [cursor=pointer]:
        - /url: /today
        - img [ref=e6]
        - generic [ref=e8]:
          - text: 마이파이소
          - generic [ref=e9]: MY PIE, MY BUSINESS
      - list [ref=e10]:
        - listitem [ref=e11]:
          - link "오늘" [ref=e12] [cursor=pointer]:
            - /url: /today
            - img [ref=e14]
            - generic [ref=e16]: 오늘
        - listitem [ref=e17]:
          - link "알림함" [ref=e18] [cursor=pointer]:
            - /url: /notifications
            - img [ref=e20]
            - generic [ref=e22]: 알림함
        - listitem [ref=e23]:
          - link "운영" [ref=e24] [cursor=pointer]:
            - /url: /ops
            - img [ref=e26]
            - generic [ref=e28]: 운영
        - listitem [ref=e29]:
          - link "매장" [ref=e30] [cursor=pointer]:
            - /url: /store
            - img [ref=e32]
            - generic [ref=e34]: 매장
        - listitem [ref=e35]:
          - link "등록 진행" [ref=e36] [cursor=pointer]:
            - /url: /onboarding
            - img [ref=e38]
            - generic [ref=e40]: 등록 진행
        - listitem [ref=e41]:
          - link "설정" [ref=e42] [cursor=pointer]:
            - /url: /settings
            - img [ref=e44]
            - generic [ref=e46]: 설정
      - generic [ref=e47]:
        - generic [ref=e48]: E
        - generic [ref=e50]: 본사 관리자
    - generic [ref=e51]:
      - banner [ref=e52]:
        - heading "본사 운영 대시보드" [level=1] [ref=e54]
        - paragraph [ref=e56]: 등록된 매장이 없습니다
      - main [ref=e57]:
        - paragraph [ref=e58]:
          - link "← 오늘" [ref=e59] [cursor=pointer]:
            - /url: /today
        - generic [ref=e60]:
          - paragraph [ref=e61]: 브랜드 전체
          - paragraph [ref=e62]: 매장별 위험·실행·비용을 같은 기준으로 비교합니다.
        - region "오늘 확인할 운영" [ref=e63]:
          - generic [ref=e65]:
            - paragraph [ref=e66]: 오늘의 운영 브리핑
            - heading "오늘 확인할 운영" [level=2] [ref=e67]
            - paragraph [ref=e68]: 최신 자료 · 기준 7월 16일 09:00
          - generic [ref=e70]:
            - generic [ref=e71]:
              - generic [ref=e72]: 지금 볼 일
              - generic [ref=e73]: "1"
            - generic [ref=e74]:
              - generic [ref=e75]: 자동 처리 중
              - generic [ref=e76]: "0"
              - generic [ref=e77]: 실행·전송·예약한 재시도를 확인 중
            - generic [ref=e78]:
              - generic [ref=e79]: 관리 매장
              - generic [ref=e80]: "1"
              - generic [ref=e81]: 확인할 곳 2곳
          - paragraph [ref=e82]:
            - strong [ref=e83]: 매장 1곳 전부 확인이 필요합니다.
            - generic [ref=e84]: 관측 지표 12개를 접어 뒀습니다
          - region "내 결정이 필요한 일" [ref=e85]:
            - heading "내 결정이 필요한 일" [level=3] [ref=e86]
            - table "결정이 필요한 항목" [ref=e89]:
              - caption [ref=e90]: 결정이 필요한 항목
              - rowgroup [ref=e91]:
                - row "항목 매장 기능 분류 근거 갱신 보기" [ref=e92]:
                  - columnheader "항목" [ref=e93]
                  - columnheader "매장" [ref=e94]
                  - columnheader "기능" [ref=e95]
                  - columnheader "분류" [ref=e96]
                  - columnheader "근거" [ref=e97]
                  - columnheader "갱신" [ref=e98]
                  - columnheader "보기" [ref=e99]
              - rowgroup [ref=e100]:
                - row "성수점 우유 발주 단가 조정 승인 — 성수점 이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다. Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다 성수점 마진 분석 확인 필요 아직 실행 안 함 3건 7월 16일 08:55 성수점 우유 발주 단가 조정 승인 — 성수점 — 승인 검토" [ref=e101]:
                  - cell "성수점 우유 발주 단가 조정 승인 — 성수점 이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다. Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다" [ref=e102]:
                    - link "성수점 우유 발주 단가 조정 승인 — 성수점" [ref=e104] [cursor=pointer]:
                      - /url: /cases/cccccccc-cccc-4ccc-8ccc-cccccccccccc
                      - text: 성수점 우유 발주 단가 조정 승인
                    - generic [ref=e105]: 이번 주 마진이 1.2%p 낮아질 수 있어 발주 단가 조정이 필요합니다.
                    - generic [ref=e106]: Agent가 원가 상승을 감지하고 대체 발주안을 준비했습니다
                  - cell "성수점" [ref=e107]
                  - cell "마진 분석" [ref=e108]
                  - cell "확인 필요 아직 실행 안 함" [ref=e109]:
                    - text: 확인 필요
                    - generic [ref=e110]: 아직 실행 안 함
                  - cell "3건" [ref=e111]
                  - cell "7월 16일 08:55" [ref=e112]
                  - cell "성수점 우유 발주 단가 조정 승인 — 성수점 — 승인 검토" [ref=e113]:
                    - link "성수점 우유 발주 단가 조정 승인 — 성수점 — 승인 검토" [ref=e115] [cursor=pointer]:
                      - /url: /notifications/approvals
                      - text: 승인 검토
          - region "자동으로 처리 중" [ref=e116]:
            - heading "자동으로 처리 중" [level=3] [ref=e117]
            - paragraph [ref=e118]: 지금 처리 중인 일은 없습니다.
          - region "준비·응답·결과 확인" [ref=e119]:
            - heading "준비·응답·결과 확인" [level=3] [ref=e120]
            - paragraph [ref=e121]: 아래 일은 실제 실행·완료 여부를 개별 상태에서 확인해 주세요.
            - table "다음 단계 확인이 필요한 항목" [ref=e124]:
              - caption [ref=e125]: 다음 단계 확인이 필요한 항목
              - rowgroup [ref=e126]:
                - row "항목 매장 기능 분류 근거 갱신 보기" [ref=e127]:
                  - columnheader "항목" [ref=e128]
                  - columnheader "매장" [ref=e129]
                  - columnheader "기능" [ref=e130]
                  - columnheader "분류" [ref=e131]
                  - columnheader "근거" [ref=e132]
                  - columnheader "갱신" [ref=e133]
                  - columnheader "보기" [ref=e134]
              - rowgroup [ref=e135]:
                - row "연남점 고객 문의 답변 초안 작성 중 — 연남점 고객 문의 1건에 대한 답변 초안을 준비하고 있습니다. Agent가 문의 내용을 분류하고 초안을 작성하는 중입니다 연남점 고객 문의 요약 아직 실행 안 함 1건 7월 16일 08:40 연남점 고객 문의 답변 초안 작성 중 — 연남점 — 자세히 보기" [ref=e136]:
                  - cell "연남점 고객 문의 답변 초안 작성 중 — 연남점 고객 문의 1건에 대한 답변 초안을 준비하고 있습니다. Agent가 문의 내용을 분류하고 초안을 작성하는 중입니다" [ref=e137]:
                    - link "연남점 고객 문의 답변 초안 작성 중 — 연남점" [ref=e139] [cursor=pointer]:
                      - /url: /cases/dddddddd-dddd-4ddd-8ddd-dddddddddddd
                      - text: 연남점 고객 문의 답변 초안 작성 중
                    - generic [ref=e140]: 고객 문의 1건에 대한 답변 초안을 준비하고 있습니다.
                    - generic [ref=e141]: Agent가 문의 내용을 분류하고 초안을 작성하는 중입니다
                  - cell "연남점" [ref=e142]
                  - cell "고객 문의" [ref=e143]
                  - cell "요약 아직 실행 안 함" [ref=e144]:
                    - text: 요약
                    - generic [ref=e145]: 아직 실행 안 함
                  - cell "1건" [ref=e146]
                  - cell "7월 16일 08:40" [ref=e147]
                  - cell "연남점 고객 문의 답변 초안 작성 중 — 연남점 — 자세히 보기" [ref=e148]:
                    - link "연남점 고객 문의 답변 초안 작성 중 — 연남점 — 자세히 보기" [ref=e150] [cursor=pointer]:
                      - /url: /cases/dddddddd-dddd-4ddd-8ddd-dddddddddddd
                      - text: 자세히 보기
    - link "매니저에게 물어보기" [ref=e151] [cursor=pointer]:
      - /url: /manager
      - img [ref=e153]
      - generic [ref=e155]: 매니저에게 물어보기
  - alert [ref=e156]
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
  66  |   await test.step('미실행 초안은 자동 처리로 세지 않고 별도 확인 영역에 유지한다', async () => {
  67  |     // 🔒 셀렉터를 `dl.briefing-counts` 구조에서 `.stat` 으로 옮겼다(PLAN_55 Phase 3).
  68  |     //    구조 이름을 고정하면 프리미티브로 옮길 때마다 **규칙은 지켜지는데 센서만** 빨개진다.
  69  |     const counts = page.locator('.stats .stat');
  70  |     await expect(counts.filter({ hasText: /^지금 볼 일/ })).toContainText(/지금 볼 일\s*1/);
  71  |     await expect(counts.filter({ hasText: /^자동 처리 중/ })).toContainText(/자동 처리 중\s*0/);
  72  |     await expect(counts.filter({ hasText: /^관리 매장/ })).toContainText(/관리 매장\s*1/);
  73  |     await expect(rows(page.getByRole('region', { name: IN_PROGRESS }))).toHaveCount(0);
  74  |     const waiting = page.getByRole('region', { name: '준비·응답·결과 확인' });
  75  |     await expect(rows(waiting)).toHaveCount(1);
> 76  |     await expect(waiting.getByRole('link', { name: '연남점 고객 문의 답변 초안 작성 중' })).toBeVisible();
      |                                                                               ^ Error: expect(locator).toBeVisible() failed
  77  |     await expect(waiting.getByText('아직 실행 안 함')).toBeVisible();
  78  |   });
  79  | 
  80  |   await test.step('승인 검토 클릭 → 새 셸 승인함 이동 (승인 실행은 owner-approval-shell flow 담당)', async () => {
  81  |     await card.getByRole('link', { name: '승인 검토' }).click();
  82  |     // 🔒 (구 셸 `/approvals` 는 PLAN_70 GS 에서 삭제됐다 — 단언은 그대로 둔다.)
  83  |     //    `/\/approvals$/` 로 두면 구 셸 `/approvals` 와 새 셸 `/notifications/approvals` 를
  84  |     //    **둘 다 통과시킨다** — 이동을 검증하지 못하는 단언이다. 경로 전체를 고정한다.
  85  |     await expect(page).toHaveURL(/\/notifications\/approvals$/);
  86  |   });
  87  | });
  88  | 
  89  | test('같은 case의 run+outbox technical event는 카드 1개에 근거로 합산된다', async ({ page, seedTo }) => {
  90  |   await seedTo('briefing:run-outbox-same-case');
  91  |   await page.goto('/hq');
  92  | 
  93  |   const board = page.getByRole('region', { name: BOARD });
  94  | 
  95  |   await test.step('해당 사안 카드가 보드 전체(결정+진행 중)에서 정확히 1개다', async () => {
  96  |     await expect(board.getByText('잠실점 소모품 발주 접수 확인 진행')).toHaveCount(1);
  97  |     await expect(rows(board)).toHaveCount(1);
  98  |   });
  99  | 
  100 |   await test.step('두 event가 근거 건수로 합산 반영된다 (N≥2, 카드 분리 없음)', async () => {
  101 |     // 🔒 열 머리(`근거`)와 칸(`2건`)은 가로로 떨어져 있다 — 합친 문자열로는 잡힐 수 없다.
  102 |     await expect(board.getByRole('columnheader', { name: '근거' })).toBeVisible();
  103 |     await expect(rows(board).getByRole('cell', { name: '2건' })).toBeVisible();
  104 |   });
  105 | 
  106 |   await test.step('technical event 식별자(run:·outbox:)가 노출되지 않는다', async () => {
  107 |     await expect(board.getByText(/run:|outbox:/)).toHaveCount(0);
  108 |   });
  109 | });
  110 | 
  111 | test('정상 20건은 알림 20개가 아니라 summary 1줄로 접힌다', async ({ page, seedTo }) => {
  112 |   await seedTo('briefing:normal-folded');
  113 |   await page.goto('/hq');
  114 | 
  115 |   const board = page.getByRole('region', { name: BOARD });
  116 | 
  117 |   await test.step('결정·진행 섹션은 빈 상태 문구만 보인다', async () => {
  118 |     await expect(
  119 |       page.getByRole('region', { name: DECISIONS }).getByText('지금 결정할 일은 없습니다.'),
  120 |     ).toBeVisible();
  121 |     await expect(
  122 |       page.getByRole('region', { name: IN_PROGRESS }).getByText('지금 처리 중인 일은 없습니다.'),
  123 |     ).toBeVisible();
  124 |   });
  125 | 
  126 |   await test.step('정상 요약이 보드 상단 1줄로 접힌다', async () => {
  127 |     // 🔴 이 문장은 원래 **화면 맨 아래 작은 글씨**였다(`정상 운영은 한 줄로 접었습니다`).
  128 |     //    제품이 파는 주장이라 헤더 바로 아래로 올렸고, 우리 쪽 사정이 아니라 사용자
  129 |     //    쪽 문장으로 바꿨다.
  130 |     await expect(board.getByText(/매장 \d+곳 모두 정상입니다\./)).toBeVisible();
  131 |     // 🔴 **얼마나 줄였는지를 화면이 처음으로 말한다** (PLAN_54 C1 Phase 1).
  132 |     //    종전 문구(`정상 항목은 접어 뒀습니다`)는 *무엇을* 접었는지 말하지 않았다 —
  133 |     //    제품이 파는 주장이 "볼 것을 줄여 준다" 인데 그 크기를 한 번도 보여주지 않았다.
  134 |     await expect(
  135 |       board.getByText(/덜 급한 결정 3건 · 정상 매장 2곳 · 관측 지표 20개를 접어 뒀습니다/),
  136 |     ).toBeVisible();
  137 |   });
  138 | 
  139 |   await test.step('보드 전체 카드 수 = 0 (정상 건이 카드로 펼쳐지지 않음)', async () => {
  140 |     await expect(rows(board)).toHaveCount(0);
  141 |   });
  142 | });
  143 | 
  144 | test('briefing 비가용이면 정직한 비가용 상태만 렌더한다 (음성 단언)', async ({ page, seedTo }) => {
  145 |   await seedTo('briefing:unavailable');
  146 |   await page.goto('/hq');
  147 | 
  148 |   await test.step('비가용 status 섹션이 보인다', async () => {
  149 |     const unavailable = page
  150 |       .getByRole('status')
  151 |       .filter({ hasText: '실시간 운영 브리핑 연결을 기다리고 있어요' });
  152 |     await expect(unavailable).toBeVisible();
  153 |     await expect(
  154 |       unavailable.getByText('정적 예시 수치를 운영 사실처럼 표시하지 않습니다.'),
  155 |     ).toBeVisible();
  156 |   });
  157 | 
  158 |   await test.step('보드·카드·정적 예시 지표가 렌더되지 않는다', async () => {
  159 |     await expect(page.getByRole('region', { name: BOARD })).toHaveCount(0);
  160 |     await expect(rows(page.locator('body'))).toHaveCount(0);
  161 |     // 구 프로토타입 정적 지표가 운영 사실처럼 섞여 나오면 실패 (PLAN_40C).
  162 |     await expect(page.getByRole('region', { name: '핵심 지표' })).toHaveCount(0);
  163 |   });
  164 | });
  165 | 
```