/**
 * labor-correction — F04 근태 예외 검토 · A2 정정 결정 (e2e/specs/labor-correction.md)
 * PLAN_40C §4.11 "web Playwright correction review flow" 표면 센서.
 * append-only 체인·maker-checker·RLS·close 불변식의 정본은 pytest(F04 loop) — 여기서는
 * "사실 서술·A2 결정 기록·fail-closed 게이트가 화면에 보인다"까지만 단언한다.
 * upstream은 서버측 fetch라 E2E_MOCK=1 fixture 훅(web/lib/labor-e2e.ts)이 응답한다.
 */
import { measureReadability } from '../fixtures/readable';
import { expect, test } from '../fixtures/seed-state';
import { rows } from '../fixtures/table';

const INBOX = '근태 예외 검토';
const DETAIL = '정정 요청 상세';

test('근태 예외 inbox는 사실 서술로 표시하고 정상 기록은 접는다', async ({ page, seedTo }) => {
  await seedTo('labor:correction-review');
  await page.goto('/labor');

  const inbox = page.getByRole('region', { name: INBOX });

  await test.step('원본 불변·체인 기록 배지가 보인다', async () => {
    await expect(inbox).toBeVisible();
    await expect(inbox.getByText('원본 기록 불변 · 정정은 체인 기록')).toBeVisible();
  });

  await test.step('지각 후보는 사실과 확인 요청을 분리해 표시한다', async () => {
    // 🔒 카드 → 표 (PLAN_55 Phase C3).
    const late = rows(inbox).filter({ hasText: '지각 후보' });
    await expect(late).toHaveCount(1);
    await expect(late.getByText('예정보다 12분 늦게 기록됐어요 · 확인이 필요해요')).toBeVisible();
    // 🔒 문장 → 열 (PLAN_55 Phase C3). 돈에 닿는다는 사실은 이제 열 머리와 배지가
    //    나눠 진다. 둘 다 단언해야 한쪽이 사라진 것을 알아챈다 — 배지만 보면
    //    `사람 검토(A2)` 로 줄어들어도 통과한다(실제로 한 번 그러했다).
    await expect(inbox.getByRole('columnheader', { name: '급여 영향' })).toBeVisible();
    await expect(late.getByText('있음 · 사람 검토(A2)')).toBeVisible();
  });

  await test.step('기록 누락은 징계성 표현 없이 중립으로 표시한다', async () => {
    const missing = rows(inbox).filter({ hasText: '기록 누락' });
    await expect(missing).toHaveCount(1);
    await expect(missing.getByText('출퇴근 기록이 없어요 · 사실 확인이 필요해요')).toBeVisible();
  });

  await test.step('정상 20건은 접힌 1줄로만 보인다', async () => {
    await expect(inbox.getByText('정상 기록 20건은 접었습니다. 예외만 표시합니다.')).toBeVisible();
    await expect(rows(inbox)).toHaveCount(2); // 예외 2건만 — 정상 기록은 행 0
  });

  await test.step('음성 단언: 확정·무단결근 표현이 없다 (§4.1.1 의미 Gate)', async () => {
    await expect(page.getByText(/지각 확정|무단결근/)).toHaveCount(0);
  });
});

test('A2 정정 결정은 사유와 함께 체인 이벤트로 기록된다', async ({ page, seedTo }) => {
  await seedTo('labor:correction-review');
  await page.goto('/labor');

  const inbox = page.getByRole('region', { name: INBOX });
  await inbox.getByRole('button', { name: /정정 검토 \(pending\)/ }).click();

  const detail = page.getByRole('region', { name: DETAIL });

  /*
    ⚠️ **이 spec 이 `/api/attendance/corrections/[id]` 를 처음 두드린다.** Next dev 는
       라우트를 요청 시점에 컴파일하므로 워커 11개가 동시에 도는 전체 실행에서는
       그 한 번이 기본 5초를 넘긴다(실측 2026-08-25 — 이 파일만 돌리면 통과,
       전체에서만 실패). 스냅샷에는 `정정 검토 (pending)` 버튼이 `[disabled]` 로
       남아 있었다 — `correctionLoading` 이 아직 true, 즉 **fetch 가 끝난 것이 아니라
       아직 돌아오지 않은 것**이다.

    🔒 그래서 단언을 느슨하게 만드는 대신 **문을 여는 한 걸음에만** 긴 대기를 준다.
       아래 내용 단언들은 그대로 5초다 — 화면이 뜨고도 값이 비어 있으면 여전히
       빨개지게 두는 것이 이 센서의 일이다.
  */
  await expect(detail).toBeVisible({ timeout: 30_000 });

  await test.step('원본 불변과 직원 제안이 나란히 보인다', async () => {
    await expect(detail.getByText('원본 기록 (수정되지 않습니다)')).toBeVisible();
    await expect(detail.getByText('원본 불변')).toBeVisible();
    await expect(detail.getByText('사유: 버스 지연으로 실제 출근은 9시였습니다')).toBeVisible();
    await expect(detail.getByText(/A2 사람 검토/)).toBeVisible();
  });

  await test.step('사유 없이 결정은 기록되지 않는다 (A2 사유 필수)', async () => {
    await detail.getByRole('button', { name: '정정 승인 기록' }).click();
    // Next route announcer도 role=alert라 텍스트로 한정한다(strict mode).
    await expect(
      page.getByRole('alert').filter({ hasText: 'A2 결정에는 사유 기록이 필요합니다.' }),
    ).toBeVisible();
  });

  await test.step('사유 입력 후 승인 → 체인 이벤트 추가로 기록', async () => {
    await detail.getByLabel(/결정 사유/).fill('기록과 사유를 확인했습니다');
    await detail.getByRole('button', { name: '정정 승인 기록' }).click();
    await expect(detail.getByRole('status')).toContainText(
      '승인 결정이 기록됐습니다 · 정정 체인 이벤트 2건 · v2',
    );
  });
});

test('급여 마감은 독립 전문가 서명 전 fail-closed로 표시된다', async ({ page, seedTo }) => {
  await seedTo('labor:correction-review');
  await page.goto('/labor');

  // 🔴 **여기는 우리말로 바뀌었다** (C6 Phase 7). 이 spec 은 오래 영문 코드가 보이는지를
  //    확인했는데, 급여는 점주가 가장 불안해하는 화면이라 금액이 가려진 이유를 못 읽으면
  //    남는 인상이 "고장 났다" 하나뿐이다. 그래서 코드를 `payroll-labels.ts` 로 번역했다.
  //    ⚠️ spec 을 같이 안 고쳐서 이 테스트는 그날부터 빨갰다 — 웹 스위트를 안 돌린 탓이다
  //    (AGENTS.md §B 의 그 규칙). 지금은 **번역됐는지**와 **원문이 새지 않는지**를 함께 본다.
  await test.step('상태와 금액 비공개 사유가 우리말로 보인다', async () => {
    await expect(page.getByText('독립 전문가 검수 대기').first()).toBeVisible();
    await expect(page.getByText('독립 전문가 검수 전이라 금액을 공개하지 않습니다')).toBeVisible();
  });

  await test.step('blocker와 미수행 문구가 guardrail로 보인다', async () => {
    await expect(
      page.getByText(/독립 노무 전문가의 서명 검수가 아직 없습니다/),
    ).toBeVisible();
    await expect(page.getByText(/지급·신고·법률 확정은 수행하지 않습니다/)).toBeVisible();
  });

  await test.step('🔒 영문 코드가 화면으로 새지 않는다', async () => {
    // 번역표에 빠진 코드는 대개 **원문 그대로** 그려진다 — 번역됐는지만 보면 그 누락이
    // 안 보인다. 두 방향을 함께 재야 표가 낡은 것을 알아챈다.
    await expect(
      page.getByText(/blocked_pending_independent_review|independent_lab01_ed25519/),
    ).toHaveCount(0);
  });

  await test.step('음성 단언: 금지 표현이 없다 (§4.1 완료 표현 계약)', async () => {
    await expect(page.getByText(/급여 확정|지급 완료|직원 과실 확정/)).toHaveCount(0);
  });
});

test('🔒 근태 화면의 글자가 배경 위에서 읽힌다', async ({ page, seedTo }) => {
  // 🔴 `toBeVisible()` 은 **대비를 보지 않는다.** 밝은 배경 위의 밝은 글자는 존재하고,
  //    DOM 에 텍스트도 있고, Playwright 는 클릭까지 한다 — 사람 눈에만 안 보인다.
  //    이 레포는 어두운 프로토타입 셸에서 밝은 제품 셸로 옮겨 왔고, 그때 규칙 몇 개가
  //    밝은 글자색을 그대로 들고 왔다(실측 2026-08-23).
  await seedTo('labor:correction-review');
  await page.goto('/labor');

  const inbox = page.getByRole('region', { name: INBOX });
  await inbox.getByRole('button', { name: /정정 검토 \(pending\)/ }).click();
  // 결정 폼(`.decision-controls` · `.field small`)과 면책 문구(`.guardrail`)까지 그려진 뒤에 잰다.
  await expect(page.getByRole('region', { name: DETAIL }).getByLabel(/결정 사유/)).toBeVisible();

  const { checked, unreadable } = await measureReadability(page);
  // 🔒 양성 대조 — 0건을 검사하고 "위반 없음" 이라 말하지 않는다.
  expect(checked).toBeGreaterThan(20);
  expect(
    unreadable,
    unreadable
      .map((row) => `${row.selector} "${row.text}" ${row.color} on ${row.background} = ${row.ratio}:1`)
      .join(' | '),
  ).toEqual([]);
});
