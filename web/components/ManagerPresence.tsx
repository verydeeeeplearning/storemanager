'use client';
import type {MotionMode} from '@/lib/manager-motion-director';
import { useEffect, useId, useRef, useState } from 'react';
import { ManagerAvatarSlot, useCompanionVisible } from './ManagerCompanion';
import { ManagerActivitySurface } from './ManagerActivitySurface';
import { avatarState, conversationMotion, type AvatarReading } from '@/lib/manager-avatar-state';
import { displayDateTime } from '@/lib/display-date';
import { isManagerCaseDetail, type ManagerCaseDetail } from '@/lib/manager-types';
import Link from 'next/link';
import { workStatus, nextCheckDisplay } from '@/lib/manager-work-state';

export function ManagerPresence({ store, visible, messages, pending, questions, observedAt, unavailable, empty = false, caseId, caseRevision, refresh, compose, accepted, motionPreference, conversationId, questionIds, questionsObservedAt, questionEvents }:
  Omit<AvatarReading, 'now' | 'detail' | 'detailObservedAt'> & { store: { id: string; name: string }; visible: boolean; empty?: boolean; conversationId?: string; caseId?: string; caseRevision?: string; refresh?: () => void; compose?: () => void;
    motionPreference?: { reduced: boolean; change: (value: boolean) => void; mode?:MotionMode; changeMode?:(value:MotionMode)=>void } }) {
  const [expanded,setExpanded]=useState(false);
  const companionVisible=useCompanionVisible();
  const active=visible||companionVisible===true;
  const [localReduced,setLocalReduced]=useState(false);
  const reduced=motionPreference?.reduced ?? localReduced;
  const mode=motionPreference?.mode??(reduced?'reduced':'lively');
  const [osReduced,setOsReduced]=useState(true);
  const [pageVisible,setPageVisible]=useState(true);
  const [now,setNow]=useState(0);
  const [detail,setDetail]=useState<{ id:string; storeId:string; value:ManagerCaseDetail|null; at:number }>();
  const currentRead=detail?.id===caseId && detail?.storeId===store.id ? detail : undefined;
  const latestReadAt=Math.max(observedAt,currentRead?.at ?? 0,questionsObservedAt??0,...(questionEvents?.map(q=>q.observedAt)??[]));
  const button=useRef<HTMLButtonElement>(null);
  const composeAfterClose=useRef(false);
  const id=useId();
  useEffect(()=>{
    if(!expanded && composeAfterClose.current){composeAfterClose.current=false;compose?.();}
  },[expanded,compose]);
  useEffect(()=>{
    const media=window.matchMedia('(prefers-reduced-motion: reduce)');
    const update=()=>setOsReduced(media.matches);
    const visibility=()=>{setPageVisible(document.visibilityState!=='hidden');setNow(Date.now());};
    update();visibility();media.addEventListener('change',update);document.addEventListener('visibilitychange',visibility);
    return ()=>{media.removeEventListener('change',update);document.removeEventListener('visibilitychange',visibility);};
  },[]);
  useEffect(()=>{
    if(!active)return;
    const update=setTimeout(()=>setNow(Date.now()),0);
    return()=>clearTimeout(update);
  },[latestReadAt,active]);
  useEffect(()=>{
    if(!active||!latestReadAt)return;
    const deadlines=[observedAt,currentRead?.at??0,questionsObservedAt??0,...(questionEvents?.map(q=>q.observedAt)??[])].filter(Boolean).map(at=>at+30_000);
    deadlines.push(...(questionEvents?.flatMap(q=>q.expiresAt===undefined?[]:[q.expiresAt])??[]));
    const next=Math.min(...deadlines.filter(at=>at>Date.now()));
    const timer=Number.isFinite(next)?setTimeout(()=>setNow(Date.now()),Math.max(0,next-Date.now())):undefined;
    return ()=>{clearTimeout(timer);};
  },[latestReadAt,active,observedAt,currentRead?.at,questionsObservedAt,questionEvents,now]);
  useEffect(()=>{
    if(!active||!pageVisible||!caseId||unavailable)return;
    const abort=new AbortController();
    void fetch(`/api/manager/cases/${encodeURIComponent(caseId)}`,{cache:'no-store',signal:abort.signal}).then(async response=>{
      const payload:unknown=await response.json();
      if(abort.signal.aborted)return;
      const value=response.ok && isManagerCaseDetail(payload) && payload.case.case_id===caseId && payload.case.store_id===store.id ? payload : null;
      const at=Date.now();setNow(at);setDetail(previous=>previous?.id===caseId&&previous.storeId===store.id&&previous.value&&value&&previous.value.case.version>value.case.version?previous:{id:caseId,storeId:store.id,value,at});
    }).catch(()=>{if(!abort.signal.aborted){const at=Date.now();setNow(at);setDetail({id:caseId,storeId:store.id,value:null,at});}});
    return ()=>abort.abort();
  },[caseId,store.id,observedAt,caseRevision,active,pageVisible,unavailable]);
  const currentDetail=currentRead && now-currentRead.at<30_000 ? currentRead.value : undefined;
  const reading={messages,pending,questions,questionIds,questionsObservedAt,questionEvents,observedAt,now,unavailable,detail:currentDetail,detailObservedAt:currentRead?.at,accepted};
  const status=avatarState({...reading,unavailable:unavailable||currentRead?.value===null});
  const interaction=conversationMotion(reading);
  const sourceAt=status.event===`${caseId}:${currentDetail?.case.version}`?currentRead?.at??0:status.state==='attention'?Math.max(questionsObservedAt??observedAt,...(questionEvents?.map(q=>q.observedAt)??[])):observedAt;
  const close=()=>{setExpanded(false);button.current?.focus();};
  return <div className="manager-presence" data-empty={empty} onKeyDown={event=>{
    if(event.key==='Escape'&&expanded){event.preventDefault();event.stopPropagation();close();}
  }}>
    <div className="manager-presence-head">
      <ManagerAvatarSlot state={status.state} event={status.event} motion={interaction.motion} motionEvent={interaction.event} mode={mode} receiptKey={accepted?.commandReceiptId}
        canRest={Boolean((empty||status.state==='completed')&&sourceAt&&now>=sourceAt&&now-sourceAt<30_000)}
        scope={`${store.id}:${conversationId??''}`} storeId={store.id} caseKey={caseId} observedAt={sourceAt} expiresAt={sourceAt?Math.min(sourceAt+30_000,status.state==='completed'?Date.parse(currentDetail?.case.freshness?.stale_after??'')||Infinity:Infinity):0}
        visible={active&&pageVisible} reduced={reduced||osReduced} large={empty} />
      <button ref={button} className="manager-presence-button" type="button" aria-label="매니저의 현재 업무 보기"
      aria-expanded={expanded} aria-controls={id} onClick={()=>setExpanded(value=>!value)}>
      <span><strong>매니저</strong><span className="manager-presence-store" title={store.name}>{store.name}</span></span>
      <span className="manager-presence-toggle" aria-hidden="true">{expanded?'업무 접기':'업무 보기'}<svg width="12" height="12" viewBox="0 0 16 16" fill="none"><path d={expanded?'m4 10 4-4 4 4':'m4 6 4 4 4-4'} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg></span>
    </button>{compose && <a className="mgr-compose-shortcut" href="#mgr-input" onClick={event=>{
      event.preventDefault();
      if(expanded){composeAfterClose.current=true;setExpanded(false);}else compose();
    }}>메시지 쓰기</a>}</div>
    <p className="manager-presence-status" role="status">{empty?'무엇을 함께 해볼까요?':status.label}</p>
    {expanded && <section id={id} className="manager-presence-summary" aria-label="매니저 업무 요약">
      <p>현재 대화 · {store.name}</p>
      <p className="reg-hint">{observedAt?`대화 조회 · ${displayDateTime(new Date(observedAt).toISOString())}`:'대화를 확인하고 있어요'}</p>
      {refresh && <button type="button" className="button secondary" onClick={refresh}>대화 상태 새로 확인</button>}
      <label className="manager-motion-choice">캐릭터 움직임<select aria-label="캐릭터 움직임" value={osReduced?'reduced':mode} disabled={osReduced}
        onChange={event=>{const value=event.target.value as MotionMode;if(motionPreference?.changeMode)motionPreference.changeMode(value);else (motionPreference?.change??setLocalReduced)(value==='reduced');}}>
        <option value="lively">생동감 있게</option><option value="calm">차분하게</option><option value="reduced">움직임 줄이기</option>
      </select></label>
      {osReduced && <p className="reg-hint">기기의 움직임 줄이기 설정을 적용했습니다.</p>}
      {currentDetail && <section aria-label="확인한 업무의 현재 상태">
        <h3>{currentDetail.case.title}</h3>
        <p>{workStatus(currentDetail).state} · {workStatus(currentDetail).execution}</p>
        {currentDetail.case.freshness?.source_mode === 'FIXTURE' && <p className="reg-hint">화면 검증용 자료입니다.</p>}
        {nextCheckDisplay(currentDetail) === 'scheduled' && currentDetail.execution_next_check_at && <p>다음 확인 · {displayDateTime(currentDetail.execution_next_check_at)}</p>}
        <Link href={`/cases/${encodeURIComponent(currentDetail.case.case_id)}?from=manager`}>업무의 근거와 결과 보기</Link>
      </section>}
      <ManagerActivitySurface key={store.id} store={store} preview />
      <button type="button" className="button secondary" onClick={close}>대화로 돌아가기</button>
    </section>}
  </div>;
}
