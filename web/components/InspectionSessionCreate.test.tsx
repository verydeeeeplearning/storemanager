// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { InspectionSessionCreate } from '@/components/InspectionSessionCreate';
import { InspectionSession } from '@/components/InspectionSession';
import { declaration, effective, members, session, STORE } from '@/lib/operation-scheduling.test-data';

vi.mock('next/link', () => ({ default: ({ href, children, ...props }: React.PropsWithChildren<{ href: string }>) => <a href={href} {...props}>{children}</a> }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function api(post: (body: unknown) => Promise<Response> = async (body) => Response.json({ data: { ...session.data, dueAt: (body as { dueAt:string }).dueAt } }, { status: 201 }), current: unknown = effective) {
  const requests: unknown[] = [];
  vi.stubGlobal('fetch', vi.fn<typeof fetch>(async (url, init) => {
    if (init?.method === 'POST') { const body = JSON.parse(String(init.body)); requests.push(body); return post(body); }
    return Response.json(String(url).includes('assignable-members') ? members : String(url).includes('/sessions/') ? session : current);
  }));
  return requests;
}
async function fill() {
  await screen.findByText('먼저 확인할 본사 기준');
  fireEvent.change(screen.getByLabelText('영업일'), { target: { value: '2026-09-10' } });
  fireEvent.change(screen.getByLabelText('마감 시각 (현재 기기의 시간대)'), { target: { value: '2026-09-10T18:00' } });
  for (const select of screen.getAllByLabelText(/담당자$/)) fireEvent.change(select, { target: { value: 'staff-1' } });
  fireEvent.click(screen.getByLabelText('매장·기준 버전·항목·담당자와 마감 시각을 확인했습니다.'));
}
describe('existing F02 declaration-based session creation', () => {
  it('shows the current brand pin and sends authored item order, exact ref/SHA and selected people', async () => {
    const requests = api(); render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />);
    await fill();
    expect(screen.getByRole('button', { name: '이 기준으로 점검 생성' }).hasAttribute('disabled')).toBe(false);
    expect(screen.getByText('브랜드 공통 기준 · 버전 1')).toBeTruthy();
    expect(screen.queryByRole('option', { name: '박매니저' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '이 기준으로 점검 생성' }));
    const link = await screen.findByRole('link', { name: '생성한 점검 열기' });
    expect(link.getAttribute('href')).toBe(`/ops/sessions/${session.data.sessionId}`);
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({ storeId: STORE, declarationRef: declaration.declarationRef,
      expectedContentSha256: declaration.contentSha256, templateVersion: 1,
      assignments: [{ itemId: 'z-first', assigneeId: 'staff-1' }, { itemId: 'a-second', assigneeId: 'staff-1' }] });
  });
  it('invalidates review when an input changes', async () => {
    api(); render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />); await fill();
    fireEvent.change(screen.getByLabelText('영업일'), { target: { value: '2026-09-11' } });
    expect(screen.getByRole('button', { name: '이 기준으로 점검 생성' }).hasAttribute('disabled')).toBe(true);
  });
  it('preserves the exact command on response loss and blocks editing until retry', async () => {
    let attempt = 0; const requests = api(async (body) => { if (++attempt === 1) throw Error('response lost'); return Response.json({ data: { ...session.data, dueAt: (body as { dueAt:string }).dueAt } }, { status: 201 }); });
    render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />); await fill();
    fireEvent.click(screen.getByRole('button', { name: '이 기준으로 점검 생성' }));
    const retry = await screen.findByRole('button', { name: '같은 요청으로 결과 다시 확인' });
    expect(screen.getByLabelText('영업일').hasAttribute('disabled')).toBe(true);
    fireEvent.click(retry); await screen.findByRole('link', { name: '생성한 점검 열기' });
    expect(requests[0]).toEqual(requests[1]);
  });
  it('409 requires current declaration reload and a new review', async () => {
    api(async () => Response.json({ detail: 'operation_session_conflict' }, { status: 409 }));
    render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />); await fill();
    fireEvent.click(screen.getByRole('button', { name: '이 기준으로 점검 생성' }));
    await screen.findByText(/기준이 바뀌었거나/);
    expect(screen.getByRole('button', { name: '이 기준으로 점검 생성' }).hasAttribute('disabled')).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '현재 기준 다시 확인' }));
    await screen.findByText('먼저 확인할 본사 기준');
    expect((screen.getByLabelText('매장·기준 버전·항목·담당자와 마감 시각을 확인했습니다.') as HTMLInputElement).checked).toBe(false);
  });
  it('explains absent effective criteria without claiming anything is scheduled', async () => {
    api(undefined, { data: { ...effective.data, layer: 'none', declaration: null, effectiveFrom: null, schedulingAvailability: 'no_effective_declaration' } });
    render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />);
    await screen.findByText('현재 적용할 점검 기준이 없습니다.');
    expect(screen.queryByRole('button', { name: '이 기준으로 점검 생성' })).toBeNull();
  });
  it('does not manufacture evaluation for a gated declaration', async () => {
    api(undefined, { data: { ...effective.data, declaration: { ...declaration, gates: [{ gateId: 'g', condition: '평가가 필요한 조건', onViolation: 'block' }] }, schedulingAvailability: 'gate_evaluation_unavailable' } });
    render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />);
    await screen.findByText(/조건 평가가 연결되지 않아/);
    expect(screen.queryByRole('button', { name: '이 기준으로 점검 생성' })).toBeNull();
  });
  it('reloads persisted instructions in authored order and blocks unresolved dependent completion', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ data: { ...session.data, lifecycle: 'open' } })));
    render(<InspectionSession canSubmitEvidence storeId={STORE} sessionId={session.data.sessionId} />);
    const instructions = await screen.findByRole('region', { name: '이 점검에 고정된 기준' });
    expect(within(instructions).getAllByRole('heading', { level: 4 }).map((node) => node.textContent)).toEqual(['첫 번째 지시', '두 번째 지시']);
    expect(within(instructions).getByText('먼저 확인할 본사 기준')).toBeTruthy();
    await waitFor(() => expect(screen.getByText(/선행 항목 완료 후/)).toBeTruthy());
  });
});


it('a POST 503 keeps the exact uncertain request and prevents edited retry', async () => {
  let calls = 0;
  const requests = api(async (body) => {
    if (++calls === 1) return Response.json({ detail:'unavailable' }, { status:503 });
    return Response.json({ data:{ ...session.data, dueAt:(body as { dueAt:string }).dueAt } }, { status:201 });
  });
  render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />);
  await fill();
  fireEvent.click(screen.getByRole('button', { name:'이 기준으로 점검 생성' }));
  await screen.findByText(/점검 기능을 현재 사용할 수 없습니다/);
  expect(screen.getByLabelText('영업일').hasAttribute('disabled')).toBe(true);
  fireEvent.click(screen.getByRole('button', { name:'같은 요청으로 결과 다시 확인' }));
  await screen.findByRole('link', { name:'생성한 점검 열기' });
  expect(requests).toHaveLength(2);
  expect(requests[0]).toEqual(requests[1]);
});


it.each([{sessionId:'not-a-uuid'}, {version:0}, {version:1.5}, {version:undefined}])('does not discard uncertain command for malformed successful identity/CAS %s', async (changed) => {
  const requests=api(async (body) => Response.json({data:{...session.data,...changed,dueAt:(body as {dueAt:string}).dueAt}}, {status:201}));
  render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10" />);
  await fill(); fireEvent.click(screen.getByRole('button',{name:'이 기준으로 점검 생성'}));
  await screen.findByRole('button',{name:'같은 요청으로 결과 다시 확인'});
  expect(screen.queryByRole('link',{name:'생성한 점검 열기'})).toBeNull();
  expect(screen.getByLabelText('영업일').hasAttribute('disabled')).toBe(true);
  expect(requests).toHaveLength(1);
});


it('uses only the F02-specific roster for required-role assignment',async()=>{
 const urls:string[]=[];
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(url)=>{
   urls.push(String(url));
   if(String(url).startsWith('/api/operations/assignable-members?'))return Response.json(members);
   if(String(url).startsWith('/api/assignable-members?'))return Response.json({}, {status:403});
   return Response.json(effective);
 }));
 render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10"/>);
 expect((await screen.findAllByRole('option',{name:'김직원'})).length).toBeGreaterThan(0);
 expect(urls.some(url=>url.startsWith('/api/operations/assignable-members?'))).toBe(true);
 expect(urls.some(url=>url.startsWith('/api/assignable-members?'))).toBe(false);
});


it.each(['owner','hq_admin','store_manager','staff'])('uses exact required role %s from the F02 roster, preserving tenant-wide actors',async(requiredRole)=>{
 const roster={items:['owner','hq_admin','store_manager','staff'].map(role=>({assignee_id:`actor-${role}`,name:null,role,is_self:role==='owner'}))};
 const current={data:{...effective.data,declaration:{...declaration,items:[{...declaration.items[0],requiredRole}]}}};
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(url)=>Response.json(String(url).includes('/api/operations/assignable-members?')?roster:current)));
 render(<InspectionSessionCreate storeId={STORE} storeName="1호점" businessDate="2026-09-10"/>);
 const select=await screen.findByLabelText('첫 번째 지시 담당자');
 expect([...select.querySelectorAll('option')].map(option=>option.value)).toEqual(['',`actor-${requiredRole}`]);
});
