'use client';
import { useEffect, useRef, useState } from 'react';
import type { AvatarState, ConversationMotion } from '@/lib/manager-avatar-state';
import type { mountAvatar } from '@/lib/manager-avatar-renderer';
import type {MotionObservation,MotionMode,MotionContext} from '@/lib/manager-motion-director';

export type ManagerAvatarProps = {
  state: AvatarState; event: string; visible: boolean; reduced: boolean; large?: boolean;
  scope?: string; storeId?: string; observedAt?: number; expiresAt?: number; caseKey?: string; receiptKey?:string; stage?:MotionObservation['stage'];
  mode?:MotionMode; location?:'edge'|'panel'; dragging?:boolean; docking?:boolean; grounded?:boolean; room?:boolean; canRest?:boolean;
  motion?: ConversationMotion; motionEvent?: string;
  travel?: number; travelY?: number; label?: string;
  onMove?:(id:string,durationMs:number)=>number;
};
export function ManagerAvatar({ state, event, visible, reduced, large = false, motion = 'rest', motionEvent = '', travel = 0, travelY = 0, label = '매니저에게 인사하기',
  scope='local',expiresAt,caseKey,receiptKey,stage,mode='lively',location='panel',dragging=false,docking=false,grounded=true,room=true,canRest=false,onMove }: ManagerAvatarProps) {
  const button = useRef<HTMLButtonElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const controller = useRef<Awaited<ReturnType<typeof mountAvatar>>>(null);
  const mover=useRef(onMove);
  useEffect(()=>{mover.current=onMove;},[onMove]);
  const current=useRef<MotionObservation>({scope,state,event,motion,motionEvent,expiresAt:expiresAt??0,caseKey,receiptKey,stage,canRest});
  const context=useRef<Partial<MotionContext>>({view:location==='edge'?'edge':large?'panel_full':'panel_face',mode,visible,dragging,docking,grounded,room});
  const travelRef=useRef({travel,travelY}),framing=useRef(large),hoverTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(()=>{travelRef.current={travel,travelY};controller.current?.walk(travel,travelY);},[travel,travelY]);
  useEffect(()=>{framing.current=large;controller.current?.frame(large);},[large]);
  useEffect(()=>{
    current.current={scope,state,event,motion,motionEvent,expiresAt:expiresAt??Date.now()+30_000,caseKey,receiptKey,stage,canRest};
    controller.current?.observe(current.current);
  },[scope,state,event,motion,motionEvent,expiresAt,caseKey,receiptKey,stage,canRest]);
  useEffect(()=>{
    context.current={view:location==='edge'?'edge':large?'panel_full':'panel_face',mode,visible,dragging,docking,grounded,room};
    const target=[...document.querySelectorAll<HTMLElement>('.mgr-message[data-role="assistant"],.mgr-question')].findLast(element=>element.checkVisibility?.());
    const rect=target?.getBoundingClientRect();
    context.current.hasTarget=Boolean(rect?.width&&rect.height&&rect.bottom>0&&rect.top<window.innerHeight&&target?.checkVisibility?.());
    controller.current?.context(context.current);
  },[location,large,mode,visible,dragging,docking,grounded,room,motionEvent]);
  useEffect(()=>()=>clearTimeout(hoverTimer.current),[]);
  useEffect(()=>{
    const activity=()=>controller.current?.context({editing:Boolean(document.activeElement?.matches('input,textarea,select,[contenteditable="true"]')),idleForMs:0});
    const pointer=()=>{button.current?.setAttribute('data-pointer-focus','true');activity();};
    const keyboard=()=>{button.current?.removeAttribute('data-pointer-focus');activity();};
    document.addEventListener('focusin',activity);document.addEventListener('focusout',activity);document.addEventListener('pointerdown',pointer);document.addEventListener('keydown',keyboard);document.addEventListener('scroll',activity,true);
    return()=>{document.removeEventListener('focusin',activity);document.removeEventListener('focusout',activity);document.removeEventListener('pointerdown',pointer);document.removeEventListener('keydown',keyboard);document.removeEventListener('scroll',activity,true);};
  },[]);
  useEffect(() => {
    const element=canvas.current;
    if (!element || !visible || reduced || failed || typeof window.WebGL2RenderingContext === 'undefined') return;
    const abort=new AbortController();
    const lost=(e: Event) => { e.preventDefault(); if (attempt === 0) setAttempt(1); else setFailed(true); };
    element.addEventListener('webglcontextlost',lost);
    void import('@/lib/manager-avatar-renderer').then(module=>module.mountAvatar(element,abort.signal,(id,duration)=>mover.current?.(id,duration)??0)).then(value=>{
      if(abort.signal.aborted){value?.dispose();return;}
      controller.current=value; value?.frame(framing.current); value?.context(context.current); value?.observe(current.current); value?.walk(travelRef.current.travel,travelRef.current.travelY); setReady(Boolean(value));
    }).catch(()=>{if(!abort.signal.aborted)setFailed(true);});
    return ()=>{abort.abort(); element.removeEventListener('webglcontextlost',lost); controller.current?.dispose(); controller.current=null; setReady(false);};
  },[visible,reduced,failed,attempt]);
  return <button ref={button} type="button" className="manager-avatar" aria-label={label} title={label==='매니저에게 인사하기'?'눌러서 인사하기':'눌러서 대화 · 끌거나 방향키로 위치 이동'}
    data-state={state} data-motion={motion} data-large={large} data-renderer={ready && !reduced && !failed ? '3d' : 'poster'}
    onPointerEnter={()=>{controller.current?.context({hovered:true});clearTimeout(hoverTimer.current);if(visible&&!reduced)hoverTimer.current=setTimeout(()=>controller.current?.attention(),600);}}
    onPointerLeave={()=>{clearTimeout(hoverTimer.current);controller.current?.context({hovered:false});}}
    onClick={()=>{if(visible&&!reduced&&location!=='edge')controller.current?.greet();}}>
    {/* Local authored asset: same camera and character as the GLB, no remote image service. */}
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img src={`/manager-avatar/${state === 'idle' ? 'poster' : state}-v7.png`} alt="" width={120} height={120} />
    {visible && !reduced && !failed && <canvas key={attempt} ref={canvas} hidden={!ready} aria-hidden="true" />}
  </button>;
}
