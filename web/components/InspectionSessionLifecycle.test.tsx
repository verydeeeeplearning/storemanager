// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { InspectionSession } from '@/components/InspectionSession';
import { session, STORE } from '@/lib/operation-scheduling.test-data';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function payload(lifecycle='scheduled', settled=false) {
  return { data:{ ...structuredClone(session.data), lifecycle,
    declaration:{ ...structuredClone(session.data.declaration), items:[structuredClone(session.data.declaration.items[0])] },
    items:[{ ...structuredClone(session.data.items[1]), status:settled ? 'done':'missing', dependenciesSatisfied:true }],
  } };
}
function renderSession(canManage:boolean) { return render(<InspectionSession sessionId={session.data.sessionId} storeId={STORE} canManage={canManage} canSubmitEvidence />); }

describe('explicit inspection lifecycle', () => {
  it('scheduled staff sees a start-pending explanation and no evidence or manager action', async () => {
    vi.stubGlobal('fetch',vi.fn(async () => Response.json(payload()))); renderSession(false);
    await screen.findByText('관리자가 점검을 시작하면 확인을 제출할 수 있습니다.');
    expect(screen.queryByRole('button',{ name:'확인했습니다' })).toBeNull();
    expect(screen.queryByRole('button',{ name:'점검 시작' })).toBeNull();
    expect(screen.queryByRole('button',{ name:'점검 종료' })).toBeNull();
    expect(screen.queryByRole('button',{ name:'면제 · 재배정' })).toBeNull();
  });
  it('manager starts, staff submits, then manager closes the collected results', async () => {
    let current=payload(); const posts:string[]=[];
    vi.stubGlobal('fetch',vi.fn<typeof fetch>(async (url,init) => {
      if (init?.method==='POST') {
        const path=String(url); posts.push(path);
        if (path.includes('/open?')) { expect(JSON.parse(String(init.body))).toEqual({}); current=payload('open'); }
        else if (path.includes('/evidence?')) current=payload('collecting',true);
        else if (path.includes('/close?')) { expect(JSON.parse(String(init.body))).toEqual({}); current=payload('closed',true); }
      }
      return Response.json(current);
    }));
    const owner=renderSession(true);
    fireEvent.click(await screen.findByRole('button',{ name:'점검 시작' }));
    await screen.findByText(/진행 중/); owner.unmount();
    const staff=renderSession(false);
    fireEvent.click(await screen.findByRole('button',{ name:'확인했습니다' }));
    await screen.findByText(/증빙 수집 중/); staff.unmount();
    renderSession(true);
    fireEvent.click(await screen.findByRole('button',{ name:'점검 종료' }));
    await screen.findByText(/마감됨/);
    expect(posts).toHaveLength(3);
    expect(screen.queryByRole('button',{ name:'확인했습니다' })).toBeNull();
    expect(screen.queryByRole('button',{ name:'점검 종료' })).toBeNull();
  });
  it.each(['open','collecting','assessing','exception'])('keeps close disabled for incomplete %s', async (phase) => {
    const upstream=vi.fn(async () => Response.json(payload(phase))); vi.stubGlobal('fetch',upstream); renderSession(true);
    expect((await screen.findByRole('button',{ name:'점검 종료' })).hasAttribute('disabled')).toBe(true);
    expect(screen.getByText('모든 항목의 완료 또는 면제와 종료 가능한 단계를 확인해야 종료할 수 있습니다.')).toBeTruthy();
  });
  it('a concurrent incomplete close rejection reloads actual state and never reports closed', async () => {
    let current=payload('assessing',true);
    vi.stubGlobal('fetch',vi.fn<typeof fetch>(async (_url,init) => {
      if(init?.method==='POST') { current=payload('collecting',false); return Response.json({detail:'operation_session_conflict'},{status:409}); }
      return Response.json(current);
    })); renderSession(true);
    fireEvent.click(await screen.findByRole('button',{ name:'점검 종료' }));
    await screen.findByText('종료 조건 또는 점검 상태가 바뀌었습니다. 새로 조회한 항목과 상태를 확인해 주세요.');
    expect(screen.queryByText(/마감됨/)).toBeNull();
    expect(screen.getByRole('button',{ name:'점검 종료' }).hasAttribute('disabled')).toBe(true);
  });
  it.each(['open','close'])('reconciles a lost %s response from GET without repeating the transition', async (action) => {
    let current=action==='open' ? payload() : payload('assessing',true); let posts=0;
    vi.stubGlobal('fetch',vi.fn<typeof fetch>(async (_url,init) => {
      if(init?.method==='POST') { ++posts; current=payload(action==='open'?'open':'closed',true); throw Error('response lost after commit'); }
      return Response.json(current);
    })); renderSession(true);
    fireEvent.click(await screen.findByRole('button',{ name:action==='open'?'점검 시작':'점검 종료' }));
    await screen.findByText(action==='open'?/진행 중/:/마감됨/);
    expect(posts).toBe(1);
    expect(screen.queryByText(/결과를 확인하지 못했습니다/)).toBeNull();
  });
  it.each(['open','close'])('locks mutations while %s response and follow-up GET are unavailable, then recovers by GET', async (action) => {
    let getFails=false; let posts=0; let current=action==='open'?payload():payload('assessing',true);
    vi.stubGlobal('fetch',vi.fn<typeof fetch>(async (_url,init) => {
      if(init?.method==='POST') { ++posts; current=payload(action==='open'?'open':'closed',true); getFails=true; return Response.json({}, {status:503}); }
      if(getFails) throw Error('read unavailable');
      return Response.json(current);
    })); renderSession(true);
    fireEvent.click(await screen.findByRole('button',{ name:action==='open'?'점검 시작':'점검 종료' }));
    await screen.findByText('요청 결과를 확인하지 못했습니다. 상태를 다시 확인하기 전에는 점검을 변경할 수 없습니다.');
    expect(screen.getByRole('button',{ name:action==='open'?'점검 시작':'점검 종료' }).hasAttribute('disabled')).toBe(true);
    getFails=false;
    fireEvent.click(screen.getByRole('button',{ name:'요청 결과 다시 조회' }));
    await screen.findByText(action==='open'?/진행 중/:/마감됨/);
    expect(posts).toBe(1);
  });
  it('unknown lifecycle offers no mutation', async () => {
    vi.stubGlobal('fetch',vi.fn(async () => Response.json(payload('future-state')))); renderSession(true);
    await screen.findByText('현재 점검 상태를 확인할 수 없어 변경 기능을 제공하지 않습니다.');
    expect(screen.queryByRole('button',{name:'확인했습니다'})).toBeNull();
    expect(screen.queryByRole('button',{name:'점검 시작'})).toBeNull();
    expect(screen.queryByRole('button',{name:'점검 종료'})).toBeNull();
  });
});


it('reconciles open409 against the current server state rather than issuing another open', async () => {
  let current=payload(); let posts=0;
  vi.stubGlobal('fetch',vi.fn<typeof fetch>(async (_url,init) => {
    if(init?.method==='POST') { ++posts; current=payload('open'); return Response.json({}, {status:409}); }
    return Response.json(current);
  })); renderSession(true);
  fireEvent.click(await screen.findByRole('button',{name:'점검 시작'}));
  await screen.findByText(/진행 중/);
  expect(posts).toBe(1);
  expect(screen.queryByRole('button',{name:'점검 시작'})).toBeNull();
});

it('a manager cannot close a partial visible result projection', async () => {
  const body={data:{...structuredClone(session.data),lifecycle:'collecting',items:[{...session.data.items[0],status:'done'}]}};
  vi.stubGlobal('fetch',vi.fn(async()=>Response.json(body))); renderSession(true);
  expect((await screen.findByRole('button',{name:'점검 종료'})).hasAttribute('disabled')).toBe(true);
});
