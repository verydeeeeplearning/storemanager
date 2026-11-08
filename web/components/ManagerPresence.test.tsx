import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { ManagerPresence } from './ManagerPresence';
vi.mock('./ManagerAvatar', () => ({ ManagerAvatar: ({state}: {state:string}) => <button aria-label="매니저에게 인사하기" data-testid="avatar">{state}</button> }));
vi.mock('./ManagerActivitySurface', () => ({ ManagerActivitySurface: () => <p>현재 매장의 활동</p> }));
const props={store:{id:'s',name:'성수점'},visible:true,messages:[],pending:[],questions:0,observedAt:Date.now()};
it('keeps greeting separate from the work summary and existing draft',()=>{
  const view=render(<><ManagerPresence {...props}/><textarea aria-label="초안" defaultValue="남길 내용"/></>);
  fireEvent.click(screen.getByRole('button',{name:'매니저에게 인사하기'}));
  expect(view.container.querySelector('button button')).toBeNull();
  expect(screen.queryByRole('region',{name:'매니저 업무 요약'})).toBeNull();
  expect((screen.getByLabelText('초안') as HTMLTextAreaElement).value).toBe('남길 내용');
  fireEvent.click(screen.getByRole('button',{name:'매니저의 현재 업무 보기'}));
  expect(screen.getByRole('region',{name:'매니저 업무 요약'})).toBeTruthy();
});
it('opens the local summary without replacing the composer; Escape closes only the summary', async()=>{
  const outside=vi.fn();
  render(<div onKeyDown={outside}><ManagerPresence {...props}/><textarea aria-label="초안" defaultValue="남길 내용"/></div>);
  const input=screen.getByLabelText('초안');
  fireEvent.click(screen.getByRole('button',{name:'매니저의 현재 업무 보기'}));
  const summary=screen.getByRole('region',{name:'매니저 업무 요약'});
  fireEvent.keyDown(summary,{key:'Escape'});
  expect(screen.queryByRole('region',{name:'매니저 업무 요약'})).toBeNull();
  expect(screen.getByLabelText('초안')).toBe(input);
  expect(outside).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(screen.getByRole('button',{name:'매니저의 현재 업무 보기'}));
});
it('reads the linked case while the panel is visible, without requiring the summary', async()=>{
  const fetcher=vi.fn(async()=>new Response('{}',{status:403}));vi.stubGlobal('fetch',fetcher);
  const view=render(<ManagerPresence {...props} caseId="case" visible={false}/>);
  expect(fetcher).not.toHaveBeenCalled();
  view.rerender(<ManagerPresence {...props} caseId="case"/>);
  await waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(1));
  expect(screen.getByTestId('avatar').textContent).toBe('idle');vi.unstubAllGlobals();
});
it.each(['s','other'])('uses a current business failure only in the selected store (%s)', async(storeId)=>{
  const failure={case:{case_id:'case',store_id:storeId,feature_id:'F05',primary_capability_id:'mon02',kind:'task',title:'마진 점검',
    lifecycle:'needs_takeover',execution_status:'failed_takeover',status_basis:'INTERNAL_STATE',available_actions:[],version:4,updated_at:new Date().toISOString()},
    summary:'마진 점검',goal:'마진 확인',state:'needs_takeover',state_reason:'',plan_steps:[],canonical_facts:[],evidence:[],policy_snapshot_summary:{},approvals:[],execution_receipts:[],
    execution_status:'failed_takeover',retry_state:'MANUAL_REQUIRED',status_basis:'INTERNAL_STATE',timeline_cursor:null,available_actions:[],privacy_notice:null,completion_status:'not_satisfied',forbidden_claims:[],limitations:[]};
  vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify(failure))));
  render(<ManagerPresence {...props} observedAt={Date.now()-31_000} caseId="case" messages={[{message_id:'old',role:'user',agent_running:true}]}/>);
  await screen.findByText(storeId==='s'?'선택한 업무의 중단 사유를 확인해 주세요':'최신 상태를 확인하지 못했어요');
  expect(screen.getByTestId('avatar').textContent).toBe(storeId==='s'?'interrupted':'idle');
  expect(screen.queryByRole('region',{name:'매니저 업무 요약'})).toBeNull();
  vi.unstubAllGlobals();
});
it('cannot show working after the current read becomes stale', async()=>{
  render(<ManagerPresence {...props} observedAt={Date.now()-31_000} messages={[{message_id:'m',role:'user',agent_running:true}]}/>);
  await screen.findByText('최근 조회한 상태 · 새로 확인해 주세요');
  expect(screen.getByTestId('avatar').textContent).toBe('idle');
});
it('closes the summary before focusing the existing draft from the message shortcut', async()=>{
  const compose=vi.fn(()=>{
    expect(screen.queryByRole('region',{name:'매니저 업무 요약'})).toBeNull();
    screen.getByLabelText('초안').focus();
  });
  render(<><ManagerPresence {...props} compose={compose}/><textarea aria-label="초안" defaultValue="남길 내용"/></>);
  const input=screen.getByLabelText('초안');
  fireEvent.click(screen.getByRole('button',{name:'매니저의 현재 업무 보기'}));
  fireEvent.click(screen.getByRole('link',{name:'메시지 쓰기'}));
  await waitFor(()=>expect(document.activeElement).toBe(input));
  expect((input as HTMLTextAreaElement).value).toBe('남길 내용');
  expect(compose).toHaveBeenCalledTimes(1);
});
