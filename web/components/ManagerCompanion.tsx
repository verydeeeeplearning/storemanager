'use client';
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import type {MotionMode} from '@/lib/manager-motion-director';
import { ManagerAvatar, type ManagerAvatarProps } from './ManagerAvatar';
import { COMPANION_OBSTACLE_SELECTOR, nearestSpot, clearPosition, clearSegment, findJourney, journeyOffsets, type CompanionObstacle, type CompanionPoint, type CompanionArea } from '@/lib/manager-companion-path';

type Dock={element:HTMLElement;props:ManagerAvatarProps;scopeKey?:string};
const Companion=createContext<((dock:Dock)=>()=>void)|null>(null);
const CompanionVisible=createContext<boolean|undefined>(undefined);
export function useCompanionVisible(){return useContext(CompanionVisible);}

export function ManagerAvatarSlot(props:ManagerAvatarProps){
  const register=useContext(Companion),element=useRef<HTMLSpanElement>(null);
  const {state,event,motion,motionEvent,visible,reduced,large,scope,storeId,observedAt,expiresAt,caseKey,receiptKey,stage,mode,canRest}=props;
  useLayoutEffect(()=>{
    if(register && element.current)return register({element:element.current,props:{state,event,motion,motionEvent,visible,reduced,large,scope,storeId,observedAt,expiresAt,caseKey,receiptKey,stage,mode,canRest}});
  },[register,state,event,motion,motionEvent,visible,reduced,large,scope,storeId,observedAt,expiresAt,caseKey,receiptKey,stage,mode,canRest]);
  return register?<span ref={element} className="manager-avatar-slot" data-large={Boolean(large)} aria-hidden="true"/>:<ManagerAvatar {...props}/>;
}

/** A stable portal host preserves one canvas while moving across the native dialog boundary. */
export function ManagerCompanion({children,enabled,open,reduced,dialog,onOpen,onClose,scopeKey='',storeId,mode='lively'}:{children:ReactNode;enabled:boolean;open:boolean;reduced:boolean;scopeKey?:string;storeId?:string;mode?:MotionMode;
  dialog:RefObject<HTMLDialogElement|null>;onOpen:(element:HTMLElement)=>void;onClose:()=>void}){
  const [portalTarget,setPortalTarget]=useState<HTMLDivElement|null>(null),[dock,setDock]=useState<Dock|null>(null);
  const hostRef=useRef<HTMLDivElement|null>(null);
  const [pageVisible,setPageVisible]=useState(true),[osReduced,setOsReduced]=useState(true),[occluded,setOccluded]=useState(false),[walking,setWalking]=useState(0);
  const [vertical,setVertical]=useState(0);
  const [dragging,setDragging]=useState(false);
  const register=useCallback((next:Dock)=>{setDock({...next,scopeKey});return()=>setDock(current=>current?.element===next.element&&current.scopeKey===scopeKey?null:current);},[scopeKey]);
  const animation=useRef<Animation|null>(null),position=useRef<CompanionPoint&{size:number}|null>(null);
  const route=useRef<{area:CompanionArea;obstacles:CompanionObstacle[]}|null>(null);
  const journey=useRef<CompanionPoint[]>([]),restingSpot=useRef<CompanionPoint|null>(null);
  const reading=useRef<ManagerAvatarProps|undefined>(undefined),stopTravel=useRef<()=>void>(()=>{});
  const dockElement=dock?.element;
  useLayoutEffect(()=>{reading.current=dock?.scopeKey===scopeKey?dock.props:undefined;if(!open&&reading.current&&!['idle','completed'].includes(reading.current.state))stopTravel.current();},[dock,scopeKey,open]);
  const drag=useRef<{id:number;x:number;y:number;origin:CompanionPoint;moved:boolean}|null>(null);
  const pausedUntil=useRef(0),hovered=useRef(false),focused=useRef(false),suppressClick=useRef(false);
  const relocate=useRef<()=>void>(()=>{}),stroll=useRef<()=>void>(()=>{});
  const gestureMove=useRef<(id:string,durationMs:number)=>number>(()=>0);
  const motionReduced=reduced||osReduced;
  useEffect(()=>{
    const media=matchMedia('(prefers-reduced-motion: reduce)');
    const update=()=>setOsReduced(media.matches),visibility=()=>setPageVisible(document.visibilityState!=='hidden');
    update();visibility();media.addEventListener('change',update);document.addEventListener('visibilitychange',visibility);
    return()=>{media.removeEventListener('change',update);document.removeEventListener('visibilitychange',visibility);};
  },[]);
  const mountHost=useCallback((marker:HTMLSpanElement|null)=>{
    if(!marker)return;
    const element=document.createElement('div');element.className='manager-companion';element.hidden=true;
    document.body.append(element);hostRef.current=element;setPortalTarget(element);
    return()=>{animation.current?.cancel();element.remove();hostRef.current=null;};
  },[]);

  useLayoutEffect(()=>{
    const host=hostRef.current;if(!host)return;
    let queued=0,live=true;
    const currentPosition=()=>{
      const rect=host.getBoundingClientRect();
      return rect.width?{x:rect.left,y:rect.top,size:rect.width}:position.current;
    };
    const cancel=()=>{const current=currentPosition();animation.current?.cancel();animation.current=null;journey.current=[];
      if(current){position.current=current;host.style.transform=transform(current);}setWalking(0);setVertical(0);};
    stopTravel.current=cancel;
    const move=(next:CompanionPoint&{size:number},duration=0,points:CompanionPoint[]=[],leadMs=0)=>{
      const current=currentPosition();animation.current?.cancel();animation.current=null;position.current=next;
      host.style.transform=transform(next);host.style.pointerEvents='auto';
      if(!current || !duration || motionReduced || !host.animate || Math.hypot(next.x-current.x,next.y-current.y)<1 && next.size===current.size){setWalking(0);setVertical(0);return;}
      host.style.pointerEvents=host.dataset.location==='edge' && duration>1000?'auto':'none';
      const transfer=duration<1000&&Math.hypot(next.x-current.x,next.y-current.y)>56;
      const keyboard=document.activeElement?.matches(':focus-visible');
      if(keyboard&&duration<1000){setWalking(0);setVertical(0);host.style.pointerEvents='auto';return;}
      const stops=[current,...points,next],offsets=journeyOffsets(stops,duration,leadMs);
      const frames:Keyframe[]=leadMs?[
        {transform:transform(current),offset:0},
        ...stops.map((point,i)=>({transform:transform({...point,size:next.size}),offset:offsets[i],easing:'cubic-bezier(.2,0,.8,1)'})),
      ]:stops.map((point,i)=>({transform:transform(i?{...point,size:next.size}:current)}));
      const moving=host.animate(transfer?[
        {transform:transform(current),opacity:1,offset:0},{transform:transform(current),opacity:0,offset:.42},
        {transform:transform(next),opacity:0,offset:.5},{transform:transform(next),opacity:1,offset:1},
      ]:frames,{duration:transfer?220:duration,easing:duration>1000?'linear':'cubic-bezier(.4,0,.2,1)'});
      animation.current=moving;
      moving.onfinish=()=>{if(live && animation.current===moving){animation.current=null;journey.current=[];host.style.pointerEvents='auto';if(host.dataset.location==='edge')restingSpot.current=next;setWalking(0);setVertical(0);}};
    };
    const measure=()=>{
      queued=0;if(!live)return;
      if(open&&host.dataset.location==='edge')restingSpot.current=currentPosition();
      const parent=open && dialog.current?dialog.current:document.body;
      if(host.parentElement!==parent)parent.append(host);
      host.dataset.location=open?'panel':'edge';
      let covered=Boolean(document.querySelector('dialog[open]:not(#manager-conversation-panel)'));
      try{covered ||= Boolean(document.querySelector('[popover]:popover-open'));}catch{/* Older DOM test environments have no popover selector. */}
      if(!pageVisible || covered){drag.current=null;setDragging(false);cancel();host.hidden=true;setOccluded(true);return;}
      if(open){
        const rect=dockElement?.isConnected?dockElement.getBoundingClientRect():null;
        if(!rect?.width){host.hidden=true;return;}
        host.hidden=false;setOccluded(false);move({x:rect.left,y:rect.top,size:rect.width},320);return;
      }
      const viewport=window.visualViewport;
      if(viewport && viewport.height<window.innerHeight-120){drag.current=null;setDragging(false);cancel();host.hidden=true;setOccluded(true);return;}
      const desktop=window.innerWidth>768,size=desktop?80:64;
      const area:CompanionArea={left:8,right:window.innerWidth-size-8,top:8,bottom:window.innerHeight-size-8,size};
      const obstacles:CompanionObstacle[]=[];
      for(const element of document.querySelectorAll<HTMLElement>(COMPANION_OBSTACLE_SELECTOR)){
        if(host.contains(element) || element.closest('#manager-conversation-panel'))continue;
        // Hub links cover the card through ::after; the text box is only part of the hit region.
        const rect=(element.matches('a')?element.closest('.hub-card')??element:element).getBoundingClientRect();
        if(rect.width&&rect.height&&rect.bottom>0&&rect.top<window.innerHeight&&rect.right>0&&rect.left<window.innerWidth)
          obstacles.push({left:rect.left-6,right:rect.right+6,top:rect.top-6,bottom:rect.bottom+6});
      }
      const current=currentPosition();
      const leavingPanel=Boolean(current&&Math.abs(current.size-size)>1);
      const preferred=leavingPanel&&restingSpot.current?restingSpot.current:current??{x:area.right,y:area.bottom};
      route.current={area,obstacles};
      const point=nearestSpot(area,obstacles,preferred);
      if(!point){cancel();host.hidden=true;setOccluded(true);return;}
      if(drag.current){host.hidden=!clearPosition(area,obstacles,preferred);setOccluded(host.hidden);return;}
      if(animation.current&&journey.current.length&&current){
        const path=journey.current;
        const segment=path.slice(1).findIndex((p,i)=>Math.abs(Math.hypot(current.x-path[i].x,current.y-path[i].y)+Math.hypot(current.x-p.x,current.y-p.y)-Math.hypot(p.x-path[i].x,p.y-path[i].y))<2);
        const remaining=[current,...path.slice(Math.max(0,segment)+1)];
        if(remaining.slice(1).every((p,i)=>clearSegment(area,obstacles,remaining[i],p))){host.hidden=false;setOccluded(false);return;}
        cancel();
      }
      host.hidden=false;setOccluded(false);restingSpot.current=point;
      move({...point,size},leavingPanel?320:0);
    };
    const queue=()=>{if(!queued)queued=requestAnimationFrame(measure);};
    relocate.current=queue;
    stroll.current=()=>{
      const state=reading.current;
      if(open||motionReduced||mode!=='lively'||(state&&(!['idle','completed'].includes(state.state)||state.motion!=='rest'))
        ||!pageVisible||host.hidden||animation.current||drag.current||hovered.current||focused.current||Date.now()<pausedUntil.current
        ||document.activeElement?.matches('input,textarea,select,[contenteditable="true"]'))return;
      measure();const space=route.current,from=currentPosition();if(!space||!from||host.hidden)return;
      const {area,obstacles}=space;
      for(let attempt=0;attempt<12;attempt++){
        const target=nearestSpot(area,obstacles,{x:area.left+Math.random()*(area.right-area.left),y:area.top+Math.random()*(area.bottom-area.top)});
        if(!target||Math.hypot(target.x-from.x,target.y-from.y)<100)continue;
        const path=findJourney(area,obstacles,from,target);if(!path)continue;
        let length=0;for(let i=1;i<path.length;i++)length+=Math.hypot(path[i].x-path[i-1].x,path[i].y-path[i-1].y);
        if(length>700)continue;
        const dx=path[1].x-from.x,dy=path[1].y-from.y,firstLength=Math.hypot(dx,dy);
        setWalking(dx/firstLength);setVertical(dy/firstLength);journey.current=path;
        move({...target,size:area.size},720+length/(window.innerWidth>768?.028:.024),path.slice(1,-1),720);break;
      }
    };
    gestureMove.current=(_id,duration)=>{
      const space=route.current,from=currentPosition();
      if(open||motionReduced||mode!=='lively'||!space||!from||host.hidden||drag.current||focused.current||hovered.current)return 0;
      for(const direction of [1,-1]){
        const to={x:from.x+direction*28,y:from.y};
        if(!clearSegment(space.area,space.obstacles,from,to))continue;
        journey.current=[from,to];move({...to,size:space.area.size},duration);return direction;
      }
      return 0;
    };
    measure();queue();
    const pause=()=>{pausedUntil.current=Date.now()+20_000;if(animation.current&&host.dataset.location==='edge')cancel();};
    document.addEventListener('keydown',pause);document.addEventListener('pointerdown',pause);window.addEventListener('scroll',pause,true);
    const observer=new MutationObserver(records=>{if(records.some(record=>!host.contains(record.target)))queue();});
    observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open','hidden','aria-expanded','class','style']});
    const resize=typeof ResizeObserver==='undefined'?null:new ResizeObserver(queue);
    if(dockElement)resize?.observe(dockElement);
    window.addEventListener('resize',queue);window.addEventListener('scroll',queue,true);window.visualViewport?.addEventListener('resize',queue);
    document.addEventListener('toggle',queue,true);
    return()=>{live=false;cancelAnimationFrame(queued);observer.disconnect();resize?.disconnect();window.removeEventListener('resize',queue);window.removeEventListener('scroll',queue,true);window.visualViewport?.removeEventListener('resize',queue);document.removeEventListener('toggle',queue,true);document.removeEventListener('keydown',pause);document.removeEventListener('pointerdown',pause);window.removeEventListener('scroll',pause,true);cancel();};
  },[portalTarget,dockElement,open,motionReduced,pageVisible,dialog,mode]);
  useEffect(()=>{
    if(!enabled)return;
    let timer:ReturnType<typeof setTimeout>;
    const next=()=>{timer=setTimeout(()=>{stroll.current();next();},12_000+Math.random()*12_000);};next();
    return()=>clearTimeout(timer);
  },[enabled]);
  const stopMoving=()=>{stopTravel.current();};
  const shift=(preferred:CompanionPoint)=>{
    const host=hostRef.current,space=route.current;if(!host||!space)return;
    const point=nearestSpot(space.area,space.obstacles,preferred);if(!point)return;
    position.current={...point,size:space.area.size};restingSpot.current=point;host.style.transform=transform(position.current);
    host.hidden=false;setOccluded(false);
  };
  const props=dock&&dock.scopeKey===scopeKey&&(!storeId||dock.props.storeId===storeId)?dock.props:{state:'idle' as const,event:'',scope:scopeKey};
  return <Companion.Provider value={enabled?register:null}><CompanionVisible.Provider value={enabled&&pageVisible&&!occluded}>{children}{enabled&&<span hidden ref={mountHost}/>}{portalTarget && enabled && createPortal(
    <div className="manager-companion-content" onPointerEnter={()=>{hovered.current=true;if(!open && (walking || vertical))stopMoving();}} onPointerLeave={()=>{hovered.current=false;}}
      onFocus={event=>{focused.current=event.target.matches(':focus-visible');if(!open && (walking || vertical))stopMoving();}} onBlur={()=>{focused.current=false;}}
      onClickCapture={event=>{if(suppressClick.current && event.detail>0){event.preventDefault();event.stopPropagation();}suppressClick.current=false;}}
      onClick={event=>{if(!open)onOpen(event.currentTarget.querySelector<HTMLButtonElement>('.manager-avatar')!);}}
      onPointerDown={event=>{
        if(open || event.button!==0 || !position.current)return;
        suppressClick.current=false;
        stopMoving();drag.current={id:event.pointerId,x:event.clientX,y:event.clientY,origin:position.current,moved:false};
        event.currentTarget.setPointerCapture(event.pointerId);
      }} onPointerMove={event=>{
        const active=drag.current;if(!active || active.id!==event.pointerId)return;
        const dx=event.clientX-active.x,dy=event.clientY-active.y;
        if(!active.moved && Math.hypot(dx,dy)<5)return;
        active.moved=true;setDragging(true);event.preventDefault();shift({x:active.origin.x+dx,y:active.origin.y+dy});
      }} onPointerUp={event=>{
        if(drag.current?.moved){suppressClick.current=true;pausedUntil.current=Date.now()+10000;}
        drag.current=null;setDragging(false);relocate.current();if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);
      }} onPointerCancel={()=>{drag.current=null;setDragging(false);pausedUntil.current=Date.now()+10000;relocate.current();}}
      onLostPointerCapture={()=>{if(drag.current){drag.current=null;setDragging(false);relocate.current();}}}
      onKeyDown={event=>{
        if(open && event.key==='Escape'){
          event.preventDefault();event.stopPropagation();const summary=dialog.current?.querySelector<HTMLButtonElement>('.manager-presence-button[aria-expanded="true"]');
          if(summary)summary.click();else onClose();return;
        }
        if(open || !['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
        event.preventDefault();stopMoving();const path=route.current;if(!path)return;
        const current=position.current;if(!current)return;
        shift({x:current.x+(event.key==='ArrowRight'?48:event.key==='ArrowLeft'?-48:0),y:current.y+(event.key==='ArrowDown'?48:event.key==='ArrowUp'?-48:0)});pausedUntil.current=Date.now()+10000;
      }}>
      <ManagerAvatar {...props} location={open?'panel':'edge'} mode={motionReduced?'reduced':mode} dragging={dragging} grounded={!dragging} room={!occluded} large={open?dock?.props.large:true} visible={pageVisible&&!occluded} reduced={motionReduced}
        onMove={(id,duration)=>gestureMove.current(id,duration)} travel={walking} travelY={vertical} label={open?'매니저에게 인사하기':'매니저와 대화 열기'} />
    </div>,portalTarget)}</CompanionVisible.Provider></Companion.Provider>;
}

function transform(point:CompanionPoint&{size:number}){return `translate3d(${point.x}px,${point.y}px,0) scale(${point.size/80})`;}
