import { expect, test } from '../fixtures/seed-state';
import { cycles, selectionId, storeId, vacancyId } from './data.json';

// 실제 앱과 브라우저를 사용합니다. API는 합성 대역이며 PG·Agent·외부 효과의 인수가 아닙니다.
test('모바일에서 필요 인원 저장을 재시도하고 근무 주기를 바꾸면 처리 선택을 초기화한다', async ({ page, seedTo }, info) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const writes: Record<string, unknown>[] = [];
  let required = 2, version = 1;
  await page.route('**/api/assignable-members?**', (route) => route.fulfill({ json: { status: 'ok', items: [
    { assignee_id: 'staff-a', role: 'staff', is_self: false, name: '합성 직원' },
  ] } }));
  await page.route('**/api/schedules/**', async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (url.pathname.endsWith('/staffing-demand')) {
      if (request.method() === 'PUT') {
        const body = request.postDataJSON(); writes.push(body);
        if (writes.length === 1) { await route.fulfill({ status: 503, json: {} }); return; }
        required = body.slots[0].required; version += 1;
      }
      await route.fulfill({ json: { store_id: storeId, version, slots: [{ weekday: 1, start_minute: 600, end_minute: 840, required }] } });
      return;
    }
    const cycle = cycles.find((item) => url.pathname.includes(item.id));
    if (!cycle) { await route.fulfill({ status: 404, json: {} }); return; }
    if (url.pathname.endsWith('/objections')) {
      await route.fulfill({ json: { items: [{ objection_id: `objection-${cycle.id}`, confirmation_id: `confirmation-${cycle.id}`,
        cycle_id: cycle.id, store_id: storeId, draft_version: 1, staff_id: 'staff-a', assignment_id: null,
        reason: cycle.id === cycles[0].id ? '첫 주기 이견입니다' : '다음 주기 이견입니다',
        created_at: '2026-10-18T01:00:00Z', current: true, state: 'open', response: null }] } });
    } else if (url.pathname.endsWith('/acknowledgements')) {
      await route.fulfill({ json: { confirmation_id: `confirmation-${cycle.id}`, cycle_id: cycle.id, store_id: storeId,
        week_start: cycle.week_start, draft_version: 1, acknowledged_count: 0, pending_count: 1,
        recipients: [{ staff_id: 'staff-a', acknowledged: false, acknowledged_at: null }] } });
    } else {
      await route.fulfill({ json: { data: { cycle: { ...cycle, store_id: storeId }, versions: [{ version: 1, uncovered_slots: [],
        assignments: [{ assignment_id: `assignment-${cycle.id}`, staff_id: 'staff-a', start_at: `${cycle.week_start}T01:00:00Z`,
          end_at: `${cycle.week_start}T05:00:00Z`, break_minutes: 30, role: null }] }] } } });
    }
  });
  await page.goto('/ops/schedule');
  const demand = page.getByTestId('staffing-demand');
  await demand.getByLabel('1번째 필요 인원').fill('3');
  await demand.getByRole('button', { name: '필요 인원 저장' }).click();
  await expect(demand.getByText(/필요 인원을 저장하지 못했습니다/)).toBeVisible();
  await demand.getByRole('button', { name: '필요 인원 저장' }).click();
  await expect(demand.getByText(/필요 인원을 저장했습니다/)).toBeVisible();
  expect(writes).toHaveLength(2); expect(writes[0]).toEqual(writes[1]);
  const objections = page.getByTestId('objections-panel');
  await objections.getByLabel('처리').selectOption('revision_planned');
  await objections.getByLabel('답변 내용').fill('첫 주기의 입력입니다');
  await page.getByLabel('어느 주기의 초안인가요').selectOption(cycles[1].id);
  await expect(objections.getByText('다음 주기 이견입니다')).toBeVisible();
  await expect(objections.getByLabel('처리')).toHaveValue('noted_no_change');
  await expect(objections.getByLabel('답변 내용')).toHaveValue('');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: info.outputPath('schedule-375.png'), fullPage: true });
});

test('모바일 결원 선택의 실패를 재시도하고 개정 초안과 확정 근무를 구분한다', async ({ page, seedTo }, info) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const selections: Record<string, unknown>[] = [];
  let phase = 0;
  await page.route('**/api/vacancies/**', async (route) => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path.endsWith('/coordination')) {
      await route.fulfill({ json: { data: { id: vacancyId, store_id: storeId, shift_start_at: '2026-10-19T10:00:00+09:00',
        shift_end_at: '2026-10-19T14:00:00+09:00', external_effect_count: 0, responses: [{ staff_id: 'staff-a', display_name: '합성 직원',
          response_state: 'available', available_windows: [], response_ref: `state:schedule_vacancy_artifacts:${selectionId}` }] },
        effect_capability: 'PROPOSAL_ONLY', data_source_mode: 'USER_INPUT', projection_as_of: '2026-10-18T01:00:00Z', available_actions: [] } });
    } else if (request.method() === 'POST' && path.endsWith('/selection-proposals')) {
      selections.push(request.postDataJSON());
      if (selections.length === 1) { await route.fulfill({ status: 503, json: {} }); return; }
      phase = 1; await route.fulfill({ status: 201, json: { id: selectionId } });
    } else if (request.method() === 'POST' && path.endsWith('/revision-drafts')) {
      expect(request.postDataJSON()).toEqual({ selection_proposal_id: selectionId });
      phase = 2; await route.fulfill({ status: 201, json: { id: 'draft-1' } });
    } else if (path.endsWith(vacancyId)) {
      await route.fulfill({ json: { data: { vacancy: { id: vacancyId }, selection_proposals: phase ? [{ artifact_kind: 'selection_proposal',
        id: selectionId, subject_staff_id: 'staff-a', created_at: '2026-10-18T01:00:00Z' }] : [],
        revision_draft: phase === 2 ? { draft_id: 'draft-1', cycle_id: cycles[0].id, version: 2, selection_proposal_id: selectionId } : null } } });
    } else await route.fulfill({ status: 404, json: {} });
  });
  await page.goto(`/ops/schedule/vacancies/${vacancyId}`);
  const revision = page.getByTestId('vacancy-revision');
  await revision.getByRole('button', { name: '합성 직원 선택' }).click();
  await expect(revision.getByText(/선택을 저장하지 못했습니다/)).toBeVisible();
  await revision.getByRole('button', { name: '합성 직원 선택' }).click();
  await revision.getByRole('button', { name: '근무표 개정 초안 만들기' }).click();
  await expect(revision.getByText(/개정 초안 2판을 만들었습니다/)).toBeVisible();
  await expect(revision.getByText(/확정 근무표는 아직 바뀌지 않았습니다/)).toBeVisible();
  expect(selections).toHaveLength(2); expect(selections[0]).toEqual(selections[1]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: info.outputPath('vacancy-375.png'), fullPage: true });
});
