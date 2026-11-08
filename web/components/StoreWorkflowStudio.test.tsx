import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import Link from 'next/link';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { StoreWorkflowStudio } from './StoreWorkflowStudio';
import { initialWorkflow, type StoreWorkflow, WORKFLOW_BLOCKS } from '@/lib/store-workflow';

const changed = vi.hoisted(() => ({ callback: null as null | (() => void) }));
vi.mock('./ManagerConversationPanel', () => ({
  ManagerPanelLink: ({ children }: { children: React.ReactNode }) => <Link href="/manager">{children}</Link>,
  useManagerWorkflowContext: ({ onChanged }: { onChanged: () => void }) => { changed.callback = onChanged; },
}));
const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ID = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
const catalog = { schema_version: 1, node_types: Object.entries(WORKFLOW_BLOCKS).map(([type, item]) => ({ type, ...item })), unsupported: [], execution_configured: true, scheduling_configured: false };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
function fixture(template = false): StoreWorkflow {
  const content = initialWorkflow(template);
  return { ...content, workflow_id: ID, store_id: STORE, title: content.definition.title, draft_revision: 1, layout_revision: 1,
    control_version: 0, cancellation_epoch: 0, schedule: { next_due_at: null, timezone: null, last_error: null, last_checked_at: null },
    active_revision: null, state: 'draft', semantic_digest: 'digest', updated_at: '2026-10-24T18:00:00+09:00', validation: { valid: false, issues: [] } };
}
function setup(existing?: StoreWorkflow, capabilities: Record<string, unknown> = catalog) {
  let saved = existing; const calls: { url: string; method: string; body: Record<string, unknown> }[] = [];
  const transport = vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://local'); const method = init.method ?? 'GET'; const body = init.body ? JSON.parse(String(init.body)) : {};
    calls.push({ url: url.pathname, method, body });
    if (url.pathname.endsWith('workflow-capabilities')) return json(capabilities);
    if (method === 'GET' && url.pathname.endsWith('workflows')) return json({ workflows: saved ? [saved] : [] });
    if (method === 'GET' && url.pathname.endsWith('/runs')) return json({ runs: [{ run_id: 'run', case_id: ID, status: 'running' }] });
    if (method === 'GET') return json(saved);
    if (method === 'POST' && url.pathname.endsWith('workflows')) {
      saved = { ...fixture(), ...body, title: body.definition.title }; return json(saved, 201);
    }
    if (url.pathname.endsWith('/draft')) {
      saved = { ...saved!, definition: body.definition, title: body.definition.title, draft_revision: saved!.draft_revision + 1 }; return json(saved);
    }
    if (url.pathname.endsWith('/layout')) {
      saved = { ...saved!, layout: body.layout, layout_revision: saved!.layout_revision + 1 }; return json(saved);
    }
    if (url.pathname.endsWith('/validate')) { saved = { ...saved!, validation: { valid: true, issues: [] } }; return json(saved.validation); }
    if (url.pathname.endsWith('/runs')) return json({ run_id: 'run', case_id: ID, status: 'queued' }, 202);
    if (url.pathname.endsWith('/activate')) { saved = { ...saved!, active_revision: saved!.draft_revision, state: 'active' }; return json(saved); }
    throw new Error(`Unexpected ${method} ${url.pathname}`);
  });
  vi.stubGlobal('fetch', transport);
  return { transport, calls, latest: () => saved!, replace: (value: StoreWorkflow) => { saved = value; } };
}
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); changed.callback = null; });
function decisionFixture(): StoreWorkflow {
  const base = fixture(true);
  return { ...base, definition: { ...base.definition, nodes: [...base.definition.nodes,
    { id: 'ask', type: 'decide', label: '바로 알릴까', parameters: { question: '오늘 점주가 바로 확인해야 하나요?' } }] } };
}
const mount = (initialWorkflowId?: string) => render(<StoreWorkflowStudio storeId={STORE} storeName="테스트 가게" initialWorkflowId={initialWorkflowId} />);

describe('workflow product editor', () => {
  it('draws every chat-created edge and sizes the canvas before a layout has been saved', async () => {
    const original = { ...fixture(true), layout: { positions: [] } }; const server = setup(original); mount(ID);
    await screen.findByDisplayValue(original.title);
    expect(document.querySelectorAll('.store-workflow-connections g path')).toHaveLength(4);
    expect((screen.getByLabelText('업무 흐름') as HTMLElement).style.minHeight).toBe('822px');
    expect(server.calls.filter((call) => call.method !== 'GET')).toHaveLength(0);
  });
  it('creates an incomplete durable blank and authors three block kinds and both branches without chat', async () => {
    const server = setup(); mount();
    fireEvent.click(await screen.findByRole('button', { name: '직접 만들기' }));
    await screen.findByDisplayValue('새 업무 방식');
    expect(server.calls.find((c) => c.method === 'POST')?.body.definition).toMatchObject({ nodes: [{ type: 'start' }] });
    fireEvent.click(screen.getByRole('button', { name: '자료 확인 추가' }));
    const readId = screen.getByLabelText('단계 이름'); fireEvent.change(readId, { target: { value: '매출 읽기' } });
    fireEvent.click(screen.getByRole('button', { name: '계산·비교 추가' }));
    fireEvent.click(screen.getByRole('button', { name: '조건 나누기 추가' }));
    fireEvent.change(screen.getByLabelText('나눌 조건'), { target: { value: 'amount_below' } });
    fireEvent.change(screen.getByLabelText('기준 금액(원)'), { target: { value: '75000' } });
    const nodes = Array.from(document.querySelectorAll<HTMLElement>('.store-workflow-node'));
    expect(nodes).toHaveLength(4);
    const targets = screen.getByLabelText('조건에 맞으면 연결 대상').querySelectorAll('option');
    const readTarget = Array.from(targets).find((option) => option.textContent === '매출 읽기')!.value;
    const calcTarget = Array.from(targets).find((option) => option.textContent === '계산·비교')!.value;
    fireEvent.change(screen.getByLabelText('조건에 맞으면 연결 대상'), { target: { value: readTarget } });
    fireEvent.change(screen.getByLabelText('그 외에는 연결 대상'), { target: { value: calcTarget } });
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안과 배치를 서버에 저장했습니다. 운영에 적용하는 단계는 별도입니다.');
    expect(server.latest().definition.nodes.at(-1)?.parameters).toEqual({ predicate: 'amount_below', threshold: 75000 });
    expect(server.latest().definition.edges.map((edge) => edge.branch).sort()).toEqual(['no', 'yes']);
    expect(server.calls.filter((call) => call.url.includes('conversation'))).toHaveLength(0);
    expect(server.calls.filter((call) => call.method === 'PATCH').map((call) => call.url.split('/').at(-1))).toEqual(['draft', 'layout']);
  });
  it('saves position-only movement separately and reloads durable positions without changing node IDs', async () => {
    const original = fixture(true); const server = setup(original); const view = mount(ID);
    await screen.findByDisplayValue('매출·직접원가 확인');
    fireEvent.click(screen.getByRole('button', { name: '오른쪽으로 이동' }));
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안과 배치를 서버에 저장했습니다. 운영에 적용하는 단계는 별도입니다.');
    expect(server.calls.filter((call) => call.method === 'PATCH').map((call) => call.url.split('/').at(-1))).toEqual(['layout']);
    expect(server.latest().draft_revision).toBe(1);
    view.unmount(); mount(ID); await screen.findByDisplayValue('매출·직접원가 확인');
    expect(server.latest().definition.nodes.map((node) => node.id)).toEqual(original.definition.nodes.map((node) => node.id));
    const first = document.querySelector<HTMLElement>('.store-workflow-node'); expect(first?.style.left).toBe('72px');
  });
  it('retains unsaved content on CAS failure and only replaces it after the comparison action', async () => {
    const original = fixture(true); const server = setup(original); mount(ID); await screen.findByDisplayValue(original.title);
    const defaultTransport = server.transport.getMockImplementation()!;
    server.transport.mockImplementation(async (url, init = {}) => init.method === 'PATCH' ? json({}, 409) : defaultTransport(url, init));
    fireEvent.change(screen.getByLabelText('업무 이름'), { target: { value: '내 변경' } });
    server.replace({ ...original, title: '서버 최신', draft_revision: 2, definition: { ...original.definition, title: '서버 최신' } });
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByRole('region', { name: '저장 충돌 비교' });
    expect(screen.getByLabelText('업무 이름')).toHaveProperty('value', '내 변경');
    expect(screen.getByRole('button', { name: '초안 저장' })).toHaveProperty('disabled', true);
    fireEvent.click(screen.getByRole('button', { name: '내 변경을 버리고 최신본으로 편집' }));
    expect(screen.getByLabelText('업무 이름')).toHaveProperty('value', '서버 최신');
  });
  it('does not label a queued run as completed and refreshes real server metadata', async () => {
    const server = setup(fixture(true)); mount(ID); await screen.findByDisplayValue('매출·직접원가 확인');
    fireEvent.click(screen.getByRole('button', { name: '저장한 설정 확인' }));
    await screen.findByText('저장한 설정에 구조상 문제가 없습니다. 실제 업무 결과는 실행 기록에서 확인해 주세요.');
    fireEvent.click(screen.getByRole('button', { name: '실제 자료로 실행 요청' }));
    await screen.findByText('실행 접수'); expect(screen.queryByText('완료')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '실행 기록 새로 조회' }));
    await screen.findByText('진행 중');
    expect(server.calls.find((call) => call.url.endsWith('/runs') && call.method === 'POST')?.body.draft_revision).toBe(1);
  });
  it('keeps missing numeric threshold missing and refuses a cycle with a readable error', async () => {
    setup(fixture(true)); mount(ID); await screen.findByDisplayValue('매출·직접원가 확인');
    fireEvent.click(screen.getByRole('button', { name: '조건 나누기 추가' }));
    fireEvent.change(screen.getByLabelText('나눌 조건'), { target: { value: 'amount_below' } });
    fireEvent.change(screen.getByLabelText('기준 금액(원)'), { target: { value: '' } });
    expect(screen.getByLabelText('기준 금액(원)')).toHaveProperty('value', '');
    const verifyButton = screen.getByRole('button', { name: /04 · 결과 확인/ }); fireEvent.click(verifyButton);
    const read = Array.from(screen.getByLabelText('다음 단계 연결 대상').querySelectorAll('option')).find((option) => option.textContent === '자료 확인')!;
    fireEvent.change(screen.getByLabelText('다음 단계 연결 대상'), { target: { value: read.value } });
    expect(screen.getByRole('alert').textContent).toContain('끝없이 반복');
  });
  it('reports unavailable capabilities and never offers local-only creation after an API failure', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({}, 503))); mount();
    await screen.findByRole('alert');
    expect(screen.getByRole('button', { name: '직접 만들기' })).toHaveProperty('disabled', true);
  });
  it('polls a queued run into an actual verified result while the page remains visible', async () => {
    const server = setup(fixture(true)); let submitted = false;
    const fallback = server.transport.getMockImplementation()!;
    server.transport.mockImplementation(async (url, init = {}) => {
      if (url.includes('/runs?')) {
        if (init.method === 'POST') { submitted = true; return json({ run_id: 'actual-run', status: 'queued' }, 202); }
        return json({ runs: submitted ? [{ run_id: 'actual-run', status: 'completed', revision: 1, business_date: '2026-10-25',
          result: { status: 'completed', business_date: '2026-10-25', verified: true, source_refs: ['source:1'],
            margin: { total_sales_krw: 100000, total_direct_ingredient_cost_krw: 30000, total_direct_cost_margin_krw: 70000, direct_cost_margin_rate: 0.7 } } }] : [] });
      }
      return fallback(url, init);
    });
    mount(ID); await screen.findByDisplayValue('매출·직접원가 확인');
    fireEvent.click(screen.getByRole('button', { name: '저장한 설정 확인' }));
    await screen.findByText('저장한 설정에 구조상 문제가 없습니다. 실제 업무 결과는 실행 기록에서 확인해 주세요.');
    fireEvent.click(screen.getByRole('button', { name: '실제 자료로 실행 요청' }));
    await waitFor(() => expect(submitted).toBe(true));
    expect(await screen.findByText('70,000원', {}, { timeout: 5000 })).toBeTruthy();
    expect(screen.queryByText('실행의 진행과 결과를 3초마다 확인합니다.')).toBeNull();
  });
  it('keeps the original edit revision when a control receipt includes a newer concurrent draft', async () => {
    const original = { ...fixture(true), active_revision: 1, state: 'active' as const };
    const server = setup(original); const fallback = server.transport.getMockImplementation()!;
    server.transport.mockImplementation(async (url, init = {}) => url.includes('/control?')
      ? json({ ...original, state: 'paused', draft_revision: 2, definition: { ...original.definition, title: '다른 화면의 수정' }, title: '다른 화면의 수정' }) : fallback(url, init));
    mount(ID); await screen.findByDisplayValue(original.title);
    fireEvent.change(screen.getByLabelText('업무 이름'), { target: { value: '내 미저장 수정' } });
    fireEvent.click(screen.getByRole('button', { name: '잠시 멈추기' }));
    await screen.findByRole('region', { name: '저장 충돌 비교' });
    expect(screen.getByLabelText('업무 이름')).toHaveProperty('value', '내 미저장 수정');
    expect(screen.getByText(/내가 편집한 기준/).nextElementSibling?.textContent).toContain('1차');
    expect(screen.getByRole('button', { name: '초안 저장' })).toHaveProperty('disabled', true);
  });
  it('keeps control versions current during unsaved edits and distinguishes a worker for another workflow', async () => {
    const original = { ...fixture(true), active_revision: 1, state: 'active' as const, control_version: 4 };
    const server = setup(original); const fallback = server.transport.getMockImplementation()!;
    const controls: Record<string, unknown>[] = [];
    server.transport.mockImplementation(async (url, init = {}) => {
      if (url.includes('workflow-capabilities')) return json({ ...catalog, scheduling_configured: true,
        execution_worker: { status: 'running', workflow_ids: [STORE], last_poll_at: '2026-10-25T00:00:00Z' } });
      if (url.includes('/control?')) {
        const body = JSON.parse(String(init.body)); controls.push(body);
        const result = { ...original, state: body.action === 'pause' ? 'paused' as const : 'active' as const, control_version: 4 + controls.length, cancellation_epoch: 1 };
        server.replace(result); return json(result);
      }
      return fallback(url, init);
    });
    mount(ID); await screen.findByText('이 업무의 자동 실행 연결 필요');
    fireEvent.change(screen.getByLabelText('업무 이름'), { target: { value: '저장 전 편집' } });
    fireEvent.click(screen.getByRole('button', { name: '잠시 멈추기' }));
    fireEvent.click(await screen.findByRole('button', { name: '다시 이어가기' }));
    await waitFor(() => expect(controls).toHaveLength(2));
    expect(controls.map((body) => body.expected_control_version)).toEqual([4, 5]);
    expect(controls.every((body) => body.expected_draft_revision === 1)).toBe(true);
    expect(screen.getByLabelText('업무 이름')).toHaveProperty('value', '저장 전 편집');
  });
  it('discovers a scheduled result even when no run was pending at page load', async () => {
    const original = { ...fixture(true), active_revision: 1, state: 'active' as const };
    const server = setup(original); const fallback = server.transport.getMockImplementation()!; let due = false;
    server.transport.mockImplementation(async (url, init = {}) => url.includes('/runs?') ? json({ runs: due ? [{ run_id: 'scheduled', status: 'completed',
      trigger_kind: 'schedule', scheduled_for_at: '2026-10-25T01:00:00Z', revision: 1, business_date: '2026-10-24',
      result: { status: 'completed', business_date: '2026-10-24', verified: true, source_refs: ['source:1'],
        margin: { total_sales_krw: 100000, total_direct_ingredient_cost_krw: 30000, total_direct_cost_margin_krw: 70000, direct_cost_margin_rate: 0.7 } } }] : [] }) : fallback(url, init));
    const view = mount(ID); await screen.findByDisplayValue(original.title);
    await screen.findByText('아직 이 화면에서 조회한 실행 기록이 없습니다. 실행 접수와 실제 결과를 구분해 확인합니다.');
    vi.useFakeTimers(); due = true;
    // Re-entry from a hidden tab must refresh without a prior pending-run response.
    const visible = vi.spyOn(document, 'visibilityState', 'get');
    visible.mockReturnValue('hidden'); act(() => document.dispatchEvent(new Event('visibilitychange')));
    visible.mockReturnValue('visible');
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')); await vi.advanceTimersByTimeAsync(1); });
    expect(screen.getByText('70,000원')).toBeTruthy();
    expect(screen.getByText(/자동 예약 실행/)).toBeTruthy();
    view.unmount(); visible.mockRestore();
  });
  it('preserves a dirty GUI draft when a manager terminal notification reveals a partially committed definition', async () => {
    const original = fixture(true); const server = setup(original); mount(ID);
    await screen.findByDisplayValue(original.title);
    fireEvent.change(screen.getByLabelText('업무 이름'), { target: { value: '내 미저장 편집' } });
    server.replace({ ...original, title: '매니저가 저장한 변경', draft_revision: 2, definition: { ...original.definition, title: '매니저가 저장한 변경' } });
    changed.callback?.();
    await screen.findByRole('region', { name: '저장 충돌 비교' });
    expect(screen.getByLabelText('업무 이름')).toHaveProperty('value', '내 미저장 편집');
    expect(screen.getByText(/2차 · 매니저가 저장한 변경/)).toBeTruthy();
    expect(screen.getByRole('button', { name: '초안 저장' })).toHaveProperty('disabled', true);
  });
  it('runs the server standard check on the saved draft and shows the warning without changing it', async () => {
    const original = fixture(true); const server = setup(original);
    const configured = { ...catalog, checks_configured: true, change_sets_configured: true };
    server.transport.mockImplementation(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, 'http://local'); const method = init.method ?? 'GET'; const body = init.body ? JSON.parse(String(init.body)) : {};
      server.calls.push({ url: url.pathname, method, body });
      if (url.pathname.endsWith('workflow-capabilities')) return json(configured);
      if (method === 'GET' && url.pathname.endsWith('workflows')) return json({ workflows: [original] });
      if (method === 'GET' && url.pathname.endsWith('/runs')) return json({ runs: [] });
      if (method === 'GET' && url.pathname.endsWith('/changes')) return json({ changes: [] });
      if (method === 'GET') return json(original);
      if (url.pathname.endsWith('/check')) return json({ status: 'warning', blocking: [], semantic_digest: 'digest', draft_revision: body.draft_revision,
        warnings: [{ code: 'untested_branch', case_id: null, path: 'nodes.ok.no', message: '표준 점검 자료로 확인하지 못한 조건 경로가 있습니다.' }],
        cases: [{ case_id: 'normal', label: '정상 자료', expected_status: 'completed', passed: true, outcome: { status: 'completed', branches: {}, error_code: null } }] });
      throw new Error(`Unexpected ${method} ${url.pathname}`);
    });
    mount(ID);
    fireEvent.click(await screen.findByRole('button', { name: '표준 사례로 점검' }));
    const report = await screen.findByRole('status', { name: '표준 점검 결과' });
    expect(report.textContent).toContain('표준 사례는 통과했지만 확인할 점이 있습니다.');
    expect(report.textContent).toContain('정상 자료: 예상대로 처리');
    expect(report.textContent).toContain('표준 점검 자료로 확인하지 못한 조건 경로가 있습니다.');
    const check = server.calls.find((call) => call.url.endsWith('/check'));
    expect(check?.body.draft_revision).toBe(1);
    expect(String(check?.body.business_date)).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(server.calls.some((call) => call.url.endsWith('/changes') && call.method === 'GET')).toBe(true);
    expect(server.calls.filter((call) => call.method !== 'GET' && !call.url.endsWith('/check'))).toHaveLength(0);
  });
  it('authors an inventory shortage flow with a count condition and a Decision question', async () => {
    const server = setup(); mount();
    fireEvent.click(await screen.findByRole('button', { name: '직접 만들기' }));
    await screen.findByDisplayValue('새 업무 방식');
    fireEvent.click(screen.getByRole('button', { name: '자료 확인 추가' }));
    fireEvent.change(screen.getByLabelText('확인할 자료'), { target: { value: 'store_inventory' } });
    fireEvent.click(screen.getByRole('button', { name: '계산·비교 추가' }));
    fireEvent.change(screen.getByLabelText('계산 기준'), { target: { value: 'inventory_shortage' } });
    fireEvent.click(screen.getByRole('button', { name: '조건 나누기 추가' }));
    fireEvent.change(screen.getByLabelText('나눌 조건'), { target: { value: 'count_above' } });
    fireEvent.change(screen.getByLabelText('기준 개수(개)'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Decision 분기 추가' }));
    fireEvent.change(screen.getByLabelText('Decision 질문'), { target: { value: '오늘 바로 발주를 검토해야 하나요?' } });
    expect(screen.getByLabelText('Decision이 예라고 하면 연결 대상')).toBeTruthy();
    expect(screen.getByText(/답을 받지 못하거나 확실하지 않으면/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    await screen.findByText('초안과 배치를 서버에 저장했습니다. 운영에 적용하는 단계는 별도입니다.');
    expect(server.latest().definition.nodes.map((node) => node.parameters)).toEqual([
      {}, { source: 'store_inventory' }, { operation: 'inventory_shortage' }, { predicate: 'count_above', threshold: 3 },
      { question: '오늘 바로 발주를 검토해야 하나요?' }]);
  });
  it('tells the owner before and after applying that Decision branches withhold on this server', async () => {
    // PLAN_72 Phase 8: applying stays allowed; the notice follows the server's decision_available.
    const original = decisionFixture(); const server = setup(original, { ...catalog, decision_available: false }); mount(ID);
    await screen.findByDisplayValue(original.title);
    const before = screen.getByRole('note', { name: 'Decision 사용 안내' });
    expect(before.textContent).toContain('지금 이 서버에서는 Decision 판단을 업무 흐름에 쓸 수 없습니다.');
    expect(before.textContent).toContain('운영에 적용할 수는 있지만');
    fireEvent.click(screen.getByRole('button', { name: '저장한 설정 확인' }));
    await screen.findByText(/구조상 문제가 없습니다/);
    fireEvent.click(screen.getByRole('button', { name: '이 방식으로 맡기기' }));
    await waitFor(() => expect(server.latest().state).toBe('active'));
    await waitFor(() => expect(screen.getByRole('note', { name: 'Decision 사용 안내' }).textContent).toContain('적용한 업무를 실행하면 Decision 분기에서 결과가 보류됩니다.'));
  });
  it('shows no Decision notice while Decision is available or the workflow has no Decision branch', async () => {
    setup(decisionFixture(), { ...catalog, decision_available: true }); const first = mount(ID);
    await screen.findByDisplayValue(decisionFixture().title);
    expect(screen.queryByRole('note', { name: 'Decision 사용 안내' })).toBeNull();
    first.unmount();
    setup(fixture(true), { ...catalog, decision_available: false }); mount(ID);
    await screen.findByDisplayValue(fixture(true).title);
    expect(screen.queryByRole('note', { name: 'Decision 사용 안내' })).toBeNull();
  });
  it('refuses to save a count condition without a count or a blank Decision question', async () => {
    setup(fixture(true)); mount(ID); await screen.findByDisplayValue('매출·직접원가 확인');
    fireEvent.click(screen.getByRole('button', { name: '조건 나누기 추가' }));
    fireEvent.change(screen.getByLabelText('나눌 조건'), { target: { value: 'count_above' } });
    fireEvent.change(screen.getByLabelText('기준 개수(개)'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    expect((await screen.findByRole('alert')).textContent).toContain('부족 품목 기준');
    fireEvent.change(screen.getByLabelText('기준 개수(개)'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Decision 분기 추가' }));
    fireEvent.change(screen.getByLabelText('Decision 질문'), { target: { value: '  ' } });
    fireEvent.click(screen.getByRole('button', { name: '초안 저장' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Decision 질문');
  });
});
