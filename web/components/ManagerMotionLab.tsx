'use client';
import {useEffect,useRef,useState} from 'react';
import {motions} from '@/lib/manager-motion-director';
import type {mountAvatar} from '@/lib/manager-avatar-renderer';

/** Local authoring surface, with no conversation or business API calls. */
export function ManagerMotionLab(){
  const canvas=useRef<HTMLCanvasElement>(null),controller=useRef<Awaited<ReturnType<typeof mountAvatar>>>(null);
  const [selected,setSelected]=useState('ID01'),[ready,setReady]=useState(false),[error,setError]=useState(false);
  useEffect(()=>{
    const abort=new AbortController();
    void import('@/lib/manager-avatar-renderer').then(m=>m.mountAvatar(canvas.current!,abort.signal)).then(value=>{
      if(abort.signal.aborted){value?.dispose();return;}
      controller.current=value;value?.frame(true);value?.preview('ID01',.5);setReady(Boolean(value));
    }).catch(()=>{if(!abort.signal.aborted)setError(true);});
    return()=>{abort.abort();controller.current?.dispose();};
  },[]);
  return <main style={{maxWidth:960,margin:'32px auto',padding:24}}>
    <h1>매니저 동작 확인</h1><p>개발용 재생 화면입니다. 실제 업무를 실행하거나 진행 상태를 바꾸지 않습니다.</p>
    {error&&<p role="alert">3D 재생기를 열지 못했습니다.</p>}
    <canvas ref={canvas} aria-label="선택한 소 매니저 동작" style={{width:'min(100%, 420px)',height:420,background:'#f3f5f7',borderRadius:16}}/>
    <div style={{display:'flex',gap:12,flexWrap:'wrap',alignItems:'center',margin:'16px 0'}}>
      <label>동작 <select aria-label="동작" value={selected} disabled={!ready} onChange={e=>{setSelected(e.target.value);controller.current?.preview(e.target.value,.5);}}>
        {motions.map(m=><option key={m.id} value={m.id}>{m.id} · {m.title}</option>)}
      </select></label>
      <button className="button" disabled={!ready} onClick={()=>controller.current?.preview(selected)}>재생</button>
      <label>시점 <select aria-label="시점" disabled={!ready} onChange={e=>controller.current?.angle(Number(e.target.value))}>
        <option value="0">정면</option><option value="0.6">오른쪽 사선</option><option value="-0.6">왼쪽 사선</option><option value="3.14159">뒷면</option>
      </select></label>
      <label>동작 위치 <input aria-label="동작 위치" type="range" min="0" max="100" defaultValue="50" disabled={!ready} onChange={e=>controller.current?.preview(selected,Number(e.target.value)/100)}/></label>
    </div>
    <p>수첩·영수증 동작도 여기서 확인할 수 있습니다. 제품 화면에서는 확인된 단계와 공간 조건을 충족할 때만 재생합니다.</p>
  </main>;
}
