// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InspectionSession } from '@/components/InspectionSession';
import { session, STORE } from '@/lib/operation-scheduling.test-data';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it.each([
  {canManage:false,canSubmitEvidence:false,label:'auditor'},
  {canManage:false,canSubmitEvidence:true,label:'staff'},
  {canManage:true,canSubmitEvidence:true,label:'manager direct confirmation'},
  {canManage:true,canSubmitEvidence:undefined,label:'missing explicit evidence grant'},
])('separates evidence controls for $label',async({canManage,canSubmitEvidence})=>{
  vi.stubGlobal('fetch',vi.fn(async()=>Response.json({data:{...session.data,lifecycle:'open'}})));
  render(<InspectionSession sessionId={session.data.sessionId} storeId={STORE} canManage={canManage} canSubmitEvidence={canSubmitEvidence}/>);
  await screen.findByRole('region',{name:'이 점검에 고정된 기준'});
  expect(screen.queryAllByRole('button',{name:'확인했습니다'}).length>0).toBe(canSubmitEvidence===true);
  expect(screen.queryAllByRole('button',{name:'면제 · 재배정'}).length>0).toBe(canManage);
});

it('authorized manager confirmation uses the existing server-owned submitter contract',async()=>{
  const posts:Record<string,unknown>[]=[];
  vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(_url,init)=>{
    if(init?.method==='POST')posts.push(JSON.parse(String(init.body)));
    return Response.json({data:{...session.data,lifecycle:'open'}});
  }));
  render(<InspectionSession sessionId={session.data.sessionId} storeId={STORE} canManage canSubmitEvidence/>);
  fireEvent.click(await screen.findByRole('button',{name:'확인했습니다'}));
  await waitFor(()=>expect(posts).toHaveLength(1));
  expect(posts[0]).toMatchObject({kind:'acknowledgment',targetStatus:'done',expectedVersion:1});
  expect(posts[0]).not.toHaveProperty('submittedBy');
  expect(posts[0]).not.toHaveProperty('actorId');
  expect(posts[0]).not.toHaveProperty('assigneeId');
});
