import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { GrantDossierAttachments } from './GrantDossierAttachments';
const id='11111111-1111-4111-8111-111111111111';
const data={case_id:id,case_version:3,artifact_version:1,files:[{document_refs:['document:approved:file'],fields:['employee_count'],content_type:'text/plain',size_bytes:12,available:true}],download_available:true,message:'신청 서식을 원문에서 확인해 주세요.',automatic_submission:false,official_form_completed:false};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('첨부 원본 확인',()=>{
  it('선택과 남은 확인 수를 알리고 내려받기를 주 조작으로 표시한다',async()=>{
    vi.stubGlobal('fetch',vi.fn(async()=>Response.json(data)));
    render(<GrantDossierAttachments caseId={id} version={3}/>);
    const button=await screen.findByRole('button',{name:'선택한 원본 자료 내려받기'});
    expect(button.classList.contains('primary')).toBe(true);
    expect(screen.getByText('원본을 선택하고 확인 항목 4개를 체크해 주세요.')).toBeTruthy();
    fireEvent.click(screen.getAllByRole('checkbox')[0]);
    expect(screen.getByText('원본 1개 선택 · 확인 0/4개')).toBeTruthy();
    expect(screen.getByRole('group',{name:'내려받을 자료'})).toBeTruthy();
    expect(screen.getByRole('group',{name:'내려받기 전 확인'})).toBeTruthy();
  });
  it('현재성이 바뀐 응답 뒤에는 기존 내려받기를 닫고 재확인을 요구한다',async()=>{
    const fetcher=vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(data))
      .mockResolvedValueOnce(Response.json({message:'not current'},{status:403}));
    vi.stubGlobal('fetch',fetcher);
    render(<GrantDossierAttachments caseId={id} version={3}/>);
    const button=await screen.findByRole('button',{name:'선택한 원본 자료 내려받기'});
    for(const box of screen.getAllByRole('checkbox'))fireEvent.click(box);
    fireEvent.click(button);
    await screen.findByText('현재 원본 자료를 내려받을 수 없습니다. 목록과 동의를 다시 확인해 주세요.');
    expect(screen.queryByRole('button',{name:'선택한 원본 자료 내려받기'})).toBeNull();
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0);
  });
  it('일시 장애 때는 선택을 유지하면서 같은 자료의 재시도를 안내한다',async()=>{
    const fetcher=vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json(data))
      .mockResolvedValueOnce(Response.json({message:'temporary'},{status:503}));
    vi.stubGlobal('fetch',fetcher);
    render(<GrantDossierAttachments caseId={id} version={3}/>);
    const button=await screen.findByRole('button',{name:'선택한 원본 자료 내려받기'});
    for(const box of screen.getAllByRole('checkbox'))fireEvent.click(box);
    fireEvent.click(button);
    await screen.findByText('파일을 확인하지 못했습니다. 선택은 유지했습니다. 잠시 뒤 다시 내려받아 주세요.');
    expect((button as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getAllByRole('checkbox').every(box=>(box as HTMLInputElement).checked)).toBe(true);
  });
  it('원본 선택과 네 확인 항목 전에는 다운로드를 열지 않는다',async()=>{
    vi.stubGlobal('fetch',vi.fn(async()=>Response.json(data)));
    render(<GrantDossierAttachments caseId={id} version={3}/>);
    const button=await screen.findByRole('button',{name:'선택한 원본 자료 내려받기'});
    expect((button as HTMLButtonElement).disabled).toBe(true);
    const boxes=screen.getAllByRole('checkbox');
    for(const box of boxes.slice(0,-1))fireEvent.click(box);
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(boxes.at(-1)!);
    expect((button as HTMLButtonElement).disabled).toBe(false);
  });
  it('저장소나 현재 원본을 확인할 수 없으면 사용 가능한 자료로 표시하지 않는다',async()=>{
    vi.stubGlobal('fetch',vi.fn(async()=>Response.json({...data,files:[{...data.files[0],available:false,content_type:null,size_bytes:null}],download_available:false})));
    render(<GrantDossierAttachments caseId={id} version={3}/>);
    await waitFor(()=>expect(screen.getByText('현재 원본을 사용할 수 없습니다')).toBeTruthy());
    expect((screen.getByRole('checkbox') as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByRole('button',{name:'선택한 원본 자료 내려받기'})).toBeNull();
  });
});
