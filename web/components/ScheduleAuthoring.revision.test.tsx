import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ScheduleAuthoring } from '@/components/ScheduleAuthoring';
import type { ScheduleCycleView } from '@/lib/ops-deep';

const storeId = '00000000-0000-4000-8000-000000000001';
const id = '00000000-0000-4000-8000-000000000002';
const cycle: ScheduleCycleView = { id, weekStart:'2026-10-05',status:'confirmed',currentDraftVersion:1,inputDeadline:null };
const members = {status:'ok',items:[{assignee_id:'staff-a',role:'staff',is_self:false,name:'직원 A'},
  {assignee_id:'staff-b',role:'staff',is_self:false,name:'직원 B'}]};
function detail(current: ScheduleCycleView = cycle) {
  const start = new Date(`${current.weekStart}T08:00:00Z`);
  const next = new Date(start.valueOf() + 86400000);
  const end = new Date(start.valueOf() + 4 * 3600000);
  const nextEnd = new Date(next.valueOf() + 4 * 3600000);
  return {data:{cycle:{id:current.id,store_id:storeId,current_draft_version:current.currentDraftVersion,
    confirmed_version:current.currentDraftVersion},versions:[{version:current.currentDraftVersion,uncovered_slots:[],assignments:[
      {assignment_id:`${current.id}:a`,staff_id:'staff-a',start_at:start.toISOString(),end_at:end.toISOString(),break_minutes:30,role:'front'},
      {assignment_id:`${current.id}:b`,staff_id:'staff-b',start_at:next.toISOString(),end_at:nextEnd.toISOString(),break_minutes:30,role:null},
    ]}]}};
}
function response(payload: unknown, status=200) { return new Response(JSON.stringify(payload),{status,headers:{'content-type':'application/json'}}); }
beforeEach(() => Object.defineProperty(window,'location',{configurable:true,value:{...window.location,reload:vi.fn()}}));
afterEach(() => vi.unstubAllGlobals());

describe('U08 revise published schedule without replacing it by an empty editor', () => {
  it('loads the exact published assignments and retains unchanged rows/roles in a new proposal', async () => {
    const sent: {url:string;body:any}[]=[];
    vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
      const url=String(input);
      if(url.startsWith('/api/assignable-members'))return response(members);
      if(init?.method==='POST'){sent.push({url,body:JSON.parse(String(init.body))});return response({},201);}
      return response(detail());
    }));
    const {container}=render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]}/>);
    await waitFor(()=>expect(container.querySelectorAll('.sched-assign-row')).toHaveLength(2));
    expect(screen.getByText(/새 승인이 집행될 때까지 기존 확정 근무는 유지됩니다/)).toBeTruthy();
    fireEvent.change(container.querySelectorAll('input[type=time]')[0],{target:{value:'18:00'}});
    fireEvent.click(screen.getByRole('button',{name:'초안 만들기'}));
    await waitFor(()=>expect(sent).toHaveLength(1));
    expect(sent[0].url).toBe(`/api/schedules/cycles/${id}/drafts`);
    expect(sent[0].body.expected_version).toBe(1);
    expect(sent[0].body.assignments).toHaveLength(2);
    expect(sent[0].body.assignments[0]).toMatchObject({assignment_id:`${id}:a`,role:'front',start_at:'2026-10-05T18:00:00+09:00'});
    expect(sent[0].body.assignments[1]).toMatchObject({assignment_id:`${id}:b`,staff_id:'staff-b',role:null,start_at:'2026-10-06T17:00:00+09:00'});
  });
  it('cannot submit an empty revision after the existing assignment read fails, and offers an explicit retry',async()=>{
    let attempts=0;
    vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>{
      const url=String(input);
      if(url.startsWith('/api/assignable-members'))return response(members);
      // 확인 현황과 이견 목록은 이 시험의 대상이 아니므로 시도 횟수에 세지 않는다.
      if(url.endsWith('/acknowledgements')||url.endsWith('/objections'))return response({items:[]});
      if(url.startsWith('/api/schedules/staffing-demand'))return response({store_id:storeId,version:0,slots:[]});
      return ++attempts===1?response({},502):response(detail());
    }));
    const {container}=render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]}/>);
    await screen.findByText(/기존 배정을 불러오지 못했습니다/);
    expect((screen.getByRole('button',{name:'초안 만들기'}) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole('button',{name:'배정 한 줄 추가'}) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'기존 배정 다시 불러오기'}));
    await waitFor(()=>expect(container.querySelectorAll('.sched-assign-row')).toHaveLength(2));
  });
  it('rejects a partial malformed source rather than silently dropping a published assignment',async()=>{
    const payload=detail();(payload.data.versions[0].assignments[1] as any).start_at='bad-time';
    vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>response(String(input).startsWith('/api/assignable-members')?members:payload)));
    const {container}=render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]}/>);
    await screen.findByText(/기존 배정을 불러오지 못했습니다/);
    expect(container.querySelectorAll('.sched-assign-row')).toHaveLength(0);
    expect((screen.getByRole('button',{name:'초안 만들기'}) as HTMLButtonElement).disabled).toBe(true);
  });
  it('does not replace another cycle by the old delayed response',async()=>{
    let oldResolve!:(response:Response)=>void;
    const other={...cycle,id:'00000000-0000-4000-8000-000000000003',weekStart:'2026-10-12'};
    vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL)=>{
      const url=String(input);if(url.startsWith('/api/assignable-members'))return response(members);
      return url.endsWith(id)?new Promise<Response>(resolve=>{oldResolve=resolve;}):response(detail(other));
    }));
    const {container}=render(<ScheduleAuthoring storeId={storeId} cycles={[cycle,other]}/>);
    await screen.findByText('기존 배정을 불러오는 중입니다.');
    fireEvent.change(screen.getByLabelText('어느 주기의 초안인가요'),{target:{value:other.id}});
    await waitFor(()=>expect(container.querySelectorAll('.sched-assign-row')).toHaveLength(2));
    oldResolve(response(detail()));
    await waitFor(()=>expect(container.querySelectorAll('input[type=date]')[0].getAttribute('value')).toBe('2026-10-12'));
    expect(container.querySelectorAll('li.sched-assign-row')[0].textContent).toContain(`${other.id}:a`);
    expect(container.querySelectorAll('li.sched-assign-row')[0].textContent).not.toContain(`${id}:a`);
  });
  it('reuses the exact draft key and body after response loss until the user changes the proposal',async()=>{
    const sent:any[]=[];
    vi.stubGlobal('fetch',vi.fn(async(input:RequestInfo|URL,init?:RequestInit)=>{
      if(String(input).startsWith('/api/assignable-members'))return response(members);
      if(init?.method==='POST'){sent.push(JSON.parse(String(init.body)));if(sent.length===1)throw new TypeError('synthetic response loss');return response({},201);}
      return response(detail());
    }));
    const {container}=render(<ScheduleAuthoring storeId={storeId} cycles={[cycle]}/>);
    await waitFor(()=>expect(container.querySelectorAll('.sched-assign-row')).toHaveLength(2));
    fireEvent.click(screen.getByRole('button',{name:'초안 만들기'}));
    await waitFor(()=>expect(sent).toHaveLength(1));
    await waitFor(()=>expect((screen.getByRole('button',{name:'초안 만들기'}) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button',{name:'초안 만들기'}));
    await waitFor(()=>expect(sent).toHaveLength(2));expect(sent[1]).toEqual(sent[0]);
  });
});
