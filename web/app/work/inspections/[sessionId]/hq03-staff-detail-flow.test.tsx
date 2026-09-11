// @vitest-environment jsdom
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import DetailPage from './page';
import WorkPage from '../../page';
import {getVerifiedIdentity} from '@/lib/auth';
import {session,SESSION_ID,STORE} from '@/lib/operation-scheduling.test-data';

const navigation=vi.hoisted(()=>({href:''}));
vi.mock('@/lib/auth',()=>({getVerifiedIdentity:vi.fn()}));
vi.mock('@/lib/shell-identity',()=>({loadShellIdentity:async()=>({initial:'S',role:'직원'})}));
vi.mock('@/components/StaffToday',()=>({StaffToday:()=>null}));
vi.mock('next/link',()=>({default:({href,children}:React.PropsWithChildren<{href:string}>)=><a href={href} onClick={event=>{event.preventDefault();navigation.href=href;}}>{children}</a>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();navigation.href='';});
function identity(role:string|null='staff'){
 vi.mocked(getVerifiedIdentity).mockResolvedValue(role===null?null:{actorId:'staff-1',tenantId:'tenant-1',role} as Awaited<ReturnType<typeof getVerifiedIdentity>>);
}
it('discovers the actual link in /work, performs in StaffShell and returns to its persisted personal list',async()=>{
 identity();let complete=false;const calls:string[]=[];
 vi.stubGlobal('fetch',vi.fn<typeof fetch>(async(url,init)=>{
   calls.push(String(url));
   if(String(url)==='/api/stores')return Response.json({items:[{id:STORE,name:'내 매장'}],default_store_id:STORE});
   if(String(url).startsWith('/api/operations/sessions?'))return Response.json({data:{sessions:[{sessionId:SESSION_ID,storeId:STORE,businessDate:'2026-09-10',operationKind:'open',lifecycle:'open',attentionRequired:false,itemCounts:{total:2,done:complete?2:0,missing:complete?0:2}}]}});
   if(init?.method==='POST')complete=true;
   return Response.json({data:{...session.data,lifecycle:'open',items:session.data.items.map(item=>({...item,status:complete?'done':item.status}))}});
 }));
 const entry=render(await WorkPage({searchParams:Promise.resolve({})}));
 fireEvent.click(await screen.findByRole('link',{name:'2026-09-10 개점 점검'}));
 expect(navigation.href).toBe(`/work/inspections/${SESSION_ID}?storeId=${STORE}`);entry.unmount();
 const link=new URL(navigation.href,'https://local.test');
 const detail=render(await DetailPage({params:Promise.resolve({sessionId:link.pathname.split('/').at(-1)!}),searchParams:Promise.resolve({storeId:link.searchParams.get('storeId')!})}));
 expect(screen.getByRole('heading',{name:'내 점검 상세'})).toBeTruthy();
 expect(screen.getByRole('navigation',{name:'직원 메뉴'})).toBeTruthy();
 fireEvent.click(await screen.findByRole('button',{name:'확인했습니다'}));
 await waitFor(()=>expect(screen.queryByRole('button',{name:'확인했습니다'})).toBeNull());
 expect(screen.queryAllByRole('button',{name:'면제 · 재배정'})).toHaveLength(0);
 expect(screen.queryByRole('button',{name:'점검 종료'})).toBeNull();
 expect(screen.queryAllByRole('link').some(node=>/^\/(ops|margin|store)/.test(node.getAttribute('href')??''))).toBe(false);
 fireEvent.click(screen.getByRole('link',{name:'내 점검 목록으로 돌아가기'}));
 expect(navigation.href).toBe(`/work?storeId=${STORE}`);detail.unmount();
 render(await WorkPage({searchParams:Promise.resolve({storeId:STORE})}));
 await screen.findByText(/2개 모두 처리됨/);
 expect(calls.filter(path=>path.startsWith('/api/operations/sessions?'))).toHaveLength(2);
});
it.each(['owner','hq_admin','store_manager','auditor','unknown',null])('does not mount staff data/actions for detail role %s',async(role)=>{
 identity(role);const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);
 render(await DetailPage({params:Promise.resolve({sessionId:SESSION_ID}),searchParams:Promise.resolve({})}));
 expect(screen.getByText('직원 계정에서 내 점검을 확인할 수 있습니다.')).toBeTruthy();
 expect(fetcher).not.toHaveBeenCalled();
 expect(screen.queryByRole('button',{name:'확인했습니다'})).toBeNull();
});
it.each([{sessionId:'not-a-uuid',query:{}},{sessionId:SESSION_ID,query:{storeId:['a','b']}},{sessionId:SESSION_ID,query:{tenantId:'forged'}}])('rejects malformed staff detail address before data access',async({sessionId,query})=>{
 identity();const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);
 render(await DetailPage({params:Promise.resolve({sessionId}),searchParams:Promise.resolve(query)}));
 expect(screen.getByText('점검 주소와 매장 범위를 확인해 주세요.')).toBeTruthy();expect(fetcher).not.toHaveBeenCalled();
});
