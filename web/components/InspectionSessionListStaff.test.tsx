// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InspectionSessionList } from '@/components/InspectionSessionList';
import { SESSION_ID, STORE } from '@/lib/operation-scheduling.test-data';
vi.mock('next/link',()=>({default:({href,children}:React.PropsWithChildren<{href:string}>)=><a href={href}>{children}</a>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('staff list links into StaffShell detail with its authorized store binding',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({data:{sessions:[{sessionId:SESSION_ID,storeId:STORE,businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',attentionRequired:false,itemCounts:{total:1,missing:1}}]}})));
 render(<InspectionSessionList storeId={STORE} detailBase="/work/inspections"/>);
 const link=await screen.findByRole('link',{name:'2026-09-10 개점 점검'});
 expect(link.getAttribute('href')).toBe(`/work/inspections/${SESSION_ID}?storeId=${STORE}`);
 expect(screen.queryByRole('link',{name:/문의하기/})).toBeNull();
});
it('default manager list preserves its current owner detail destination',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({data:{sessions:[{sessionId:SESSION_ID,storeId:STORE,businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',attentionRequired:false,itemCounts:{total:1}}]}})));
 render(<InspectionSessionList storeId={STORE}/>);
 expect((await screen.findByRole('link',{name:'2026-09-10 개점 점검'})).getAttribute('href')).toBe(`/ops/sessions/${SESSION_ID}`);
});


it('rejects a foreign-store row in the staff projection instead of displaying it',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({data:{sessions:[{sessionId:SESSION_ID,storeId:'foreign',businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',attentionRequired:false,itemCounts:{total:1}}]}})));
 render(<InspectionSessionList storeId={STORE} detailBase="/work/inspections"/>);
 await screen.findByText('점검 목록을 불러오지 못했습니다. 점검이 없는 것이 아니라 확인하지 못한 것입니다.');
 expect(screen.queryByRole('link',{name:'2026-09-10 개점 점검'})).toBeNull();
});


it('an aborted old-store JSON read cannot replace the newly selected store list',async()=>{
 const storeB='eeeeeeee-1111-4111-8111-111111111111';
 let resolveOld!:(value:unknown)=>void;
 const oldJson=new Promise(resolve=>{resolveOld=resolve;});
 let calls=0;
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async()=>{
   if(++calls===1)return {ok:true,status:200,json:()=>oldJson} as Response;
   return Response.json({data:{sessions:[{sessionId:SESSION_ID,storeId:storeB,businessDate:'2026-09-11',operationKind:'open',lifecycle:'open',itemCounts:{total:1}}]}});
 }));
 const view=render(<InspectionSessionList storeId={STORE} detailBase="/work/inspections"/>);
 await waitFor(()=>expect(calls).toBe(1));
 view.rerender(<InspectionSessionList storeId={storeB} detailBase="/work/inspections"/>);
 await screen.findByRole('link',{name:'2026-09-11 개점 점검'});
 await act(async()=>{resolveOld({data:{sessions:[{sessionId:SESSION_ID,storeId:STORE,businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',itemCounts:{total:1}}]}});await oldJson;});
 await waitFor(()=>expect(screen.queryByRole('link',{name:'2026-09-10 개점 점검'})).toBeNull());
 expect(screen.getByRole('link',{name:'2026-09-11 개점 점검'}).getAttribute('href')).toContain(storeB);
});
