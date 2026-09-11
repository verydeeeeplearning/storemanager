// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { StaffInspections } from '@/components/StaffInspections';
import { SESSION_ID, STORE, session } from '@/lib/operation-scheduling.test-data';
import { STORE_COOKIE } from '@/lib/store-context';
vi.mock('next/link',()=>({default:({href,children}:React.PropsWithChildren<{href:string}>)=><a href={href}>{children}</a>}));
const FOREIGN='eeeeeeee-1111-4111-8111-111111111111';
const stores={items:[{id:STORE,name:'내 매장'}],default_store_id:STORE};
const list={data:{sessions:[{sessionId:SESSION_ID,storeId:STORE,businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',attentionRequired:false,itemCounts:{total:1,missing:1}}]}};
afterEach(()=>{cleanup();vi.unstubAllGlobals();document.cookie=`${STORE_COOKIE}=; Max-Age=0; path=/`;});

it('ignores the owner store cookie and discovers a staff detail link from its permitted list',async()=>{
 document.cookie=`${STORE_COOKIE}=${FOREIGN}; path=/`;const requests:string[]=[];
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(url)=>{requests.push(String(url));return Response.json(String(url)==='/api/stores'?stores:list);}));
 render(<StaffInspections role="staff"/>);
 expect((await screen.findByRole('link',{name:'2026-09-10 개점 점검'})).getAttribute('href')).toBe(`/work/inspections/${SESSION_ID}?storeId=${STORE}`);
 expect(requests.some(url=>url.includes(FOREIGN))).toBe(false);
 expect(screen.queryAllByRole('link').some(link=>link.getAttribute('href')?.startsWith('/ops'))).toBe(false);
});
it('binds detail and persisted re-entry to the same permitted store and staff-only actions',async()=>{
 let completed=false;
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(url,init)=>{
   if(String(url)==='/api/stores')return Response.json(stores);
   if(init?.method==='POST')completed=true;
   return Response.json({data:{...session.data,lifecycle:'open',items:session.data.items.map(item=>({...item,status:completed?'done':item.status}))}});
 }));
 const detail=render(<StaffInspections role="staff" initialStoreId={STORE} sessionId={SESSION_ID}/>);
 fireEvent.click(await screen.findByRole('button',{name:'확인했습니다'}));
 await waitFor(()=>expect(screen.queryByRole('button',{name:'확인했습니다'})).toBeNull());
 expect(screen.queryByRole('button',{name:'면제 · 재배정'})).toBeNull();
 expect(screen.queryByRole('button',{name:'점검 종료'})).toBeNull();
 detail.unmount();render(<StaffInspections role="staff" initialStoreId={STORE} sessionId={SESSION_ID}/>);
 await screen.findByRole('region',{name:'이 점검에 고정된 기준'});
 expect(screen.queryByRole('button',{name:'확인했습니다'})).toBeNull();
});
it('does not request any session when an explicit foreign store is not in the permitted set',async()=>{
 const fetcher=vi.fn(async()=>Response.json(stores));vi.stubGlobal('fetch',fetcher);
 render(<StaffInspections role="staff" initialStoreId={FOREIGN} sessionId={SESSION_ID}/>);
 await screen.findByText('이 매장의 점검을 볼 권한이 없습니다.');
 expect(fetcher).toHaveBeenCalledTimes(1);
});
it.each(['owner','store_manager','auditor','unknown',null])('does not fetch staff inspection data for role %s',async(role)=>{
 const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);render(<StaffInspections role={role}/>);
 expect(await screen.findByText('직원 계정에서 내 점검을 확인할 수 있습니다.')).toBeTruthy();
 expect(fetcher).not.toHaveBeenCalled();
});
it('distinguishes no assigned store from a failed store lookup',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({items:[],default_store_id:null})));
 const view=render(<StaffInspections role="staff"/>);await screen.findByText('배정된 매장이 없습니다.');view.unmount();
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({}, {status:503})));
 render(<StaffInspections role="staff"/>);await screen.findByText('매장 범위를 확인하지 못했습니다. 매장이 없는 것으로 처리하지 않습니다.');
 expect(screen.queryByText('배정된 매장이 없습니다.')).toBeNull();
});
it('rejects malformed store responses instead of showing no work',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({status:'ok'})));
 render(<StaffInspections role="staff"/>);await screen.findByText('매장 범위를 확인하지 못했습니다. 매장이 없는 것으로 처리하지 않습니다.');
});
