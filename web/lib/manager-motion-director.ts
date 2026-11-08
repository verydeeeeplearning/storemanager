import catalog from './manager-motion-catalog.json';
import type {AvatarState,ConversationMotion} from './manager-avatar-state';

export const motions=catalog.motions;
export type MotionMode='lively'|'calm'|'reduced';
export type MotionObservation={scope:string;state:AvatarState;event:string;motion:ConversationMotion;motionEvent:string;
  caseKey?:string;receiptKey?:string;expiresAt:number;origin?:'snapshot'|'live_transition';
  stage?:{kind:'reading'|'receipt_read';key:string;expiresAt:number};canRest?:boolean};
export type MotionContext={view:'edge'|'panel_full'|'panel_face';mode:MotionMode;visible:boolean;editing:boolean;hovered:boolean;
  dragging:boolean;docking:boolean;moving:boolean;grounded:boolean;room:boolean;hasTarget:boolean;idleForMs:number;propsReady?:boolean};
export type MotionDecision={id?:string;durationMs:number;key:string;priority:number};
type Pending={trigger:string;key:string;priority:number;expiresAt:number;local:boolean};
const byId=new Map(motions.map(m=>[m.id,m]));

/** Local presentation only. All business truth is supplied by the existing state projector. */
export class MotionDirector {
  private observation?:MotionObservation;
  private seen=new Map<string,number>();
  private cooldown=new Map<string,number>();
  private recent:string[]=[];
  private pending?:Pending;
  private current?:MotionDecision&{until:number};
  private nextIdle=Infinity;
  private greetingAt=-Infinity;
  private greetingBag:string[]=[];
  private dragPhase=0;
  private view?:MotionContext['view'];
  private wasMoving=false;
  private waitingSince=0;
  private notebook=false;
  private stopped=false;
  constructor(private random= Math.random,private available=new Set(motions.map(m=>m.id))){}
  get seenCount(){return this.seen.size;}
  get currentMotion(){return this.current?.id;}
  get notebookOpen(){return this.notebook;}
  setNotebookOpen(open:boolean){this.notebook=open;}
  private remember(key:string,now:number){
    for(const [id,at] of this.seen)if(now-at>600_000)this.seen.delete(id);
    if(this.seen.has(key))return false;
    this.seen.set(key,now);
    while(this.seen.size>256)this.seen.delete(this.seen.keys().next().value!);
    return true;
  }
  observe(next:MotionObservation,now:number){
    const previous=this.observation;
    this.observation=next;
    if(!previous||previous.scope!==next.scope){
      this.pending=undefined;this.current=undefined;this.seen.clear();this.recent=[];this.cooldown.clear();this.notebook=false;
      this.nextIdle=now+40_000+this.random()*50_000;this.stopped=Boolean(previous);this.waitingSince=next.motion==='waiting'?now:0;
      this.remember(`${next.scope}:state:${next.event}`,now);this.remember(`${next.scope}:reply:${next.motionEvent}`,now);
      return;
    }
    if(previous.caseKey!==next.caseKey){this.pending=undefined;this.current=undefined;this.notebook=false;this.stopped=true;if(!next.receiptKey||next.receiptKey===previous.receiptKey){this.remember(`${next.scope}:state:${next.event}`,now);return;}}
    if(next.motion==='waiting'&&previous.motion!=='waiting')this.waitingSince=now;
    if(next.motion!=='waiting')this.waitingSince=0;
    if(next.origin==='snapshot'||next.expiresAt<=now)return;
    if(['attention','interrupted'].includes(next.state)&&(previous.state!==next.state||previous.event!==next.event)){
      this.request(next.state==='attention'?'user_input_needed':'attention_or_interrupted',`state:${next.event}`,2,now);return;
    }
    if(next.state==='completed'&&previous.state!=='completed'&&Boolean(next.caseKey)&&previous.caseKey===next.caseKey){
      this.request('business_completed',`state:${next.event}`,3,now);return;
    }
    if(next.motion==='reply'&&(previous.motion!=='reply'||previous.motionEvent!==next.motionEvent)){
      this.request('reply_visible',`reply:${next.motionEvent}`,3,now);return;
    }
    if(next.receiptKey&&previous.receiptKey!==next.receiptKey){this.request('task_receipt',`receipt:${next.receiptKey}`,3,now);return;}
    if(next.stage&&next.stage.expiresAt>now&&next.stage.key!==previous.stage?.key){
      this.request(next.stage.kind==='receipt_read'?'verified_receipt_read':'verified_read_stage',`stage:${next.stage.key}`,3,now);return;
    }
    if(next.motion==='sending'&&previous.motionEvent!==next.motionEvent)this.request('user_attention',`sending:${next.motionEvent}`,3,now);
    else if(next.motion==='waiting'&&(previous.motion!=='waiting'||previous.motionEvent!==next.motionEvent))this.request('answer_wait',`wait:${next.motionEvent}`,3,now);
  }
  request(trigger:string,key:string,priority:number,now:number,local=false){
    const scoped=`${this.observation?.scope??''}:${key}`;
    if(!this.remember(scoped,now))return;
    if(!this.pending||priority<=this.pending.priority||this.pending.expiresAt<=now)this.pending={trigger,key:scoped,priority,expiresAt:now+3000,local};
  }
  greet(now:number){
    if(now-this.greetingAt<2000)return;
    this.greetingAt=now;this.request('explicit_greeting',`greet:${now}`,4,now,true);
  }
  private candidates(trigger:string,context:MotionContext,now:number){
    const stage=this.observation?.stage;
    return motions.filter(m=>m.trigger===trigger&&this.available.has(m.id)&&m.surfaces.includes(context.view)
      &&(this.cooldown.get(m.id)??0)<=now
      &&(!m.requirements.includes('visible_target')||context.hasTarget)
      &&(!m.requirements.includes('safe_corridor')||context.room)
      &&(!m.requirements.includes('safe_ground')||context.grounded)
      &&(!m.requirements.includes('verified_stage')||Boolean(stage&&stage.expiresAt>now))
      &&(!m.requirements.includes('verified_question')||this.observation?.state==='attention')
      &&(!m.requirements.includes('notebook_already_open')||this.notebook)
      &&(!m.requirements.some(r=>['notebook','pen','receipt'].includes(r))||context.propsReady)
      &&(context.mode!=='calm'||m.surfaces.includes('panel_face')));
  }
  private start(id:string,key:string,priority:number,now:number):MotionDecision{
    const entry=byId.get(id),range=entry?.duration_ms??[800,1200];
    const durationMs=Math.min(range[1],Math.max(range[0],(range[0]+range[1])/2*(.94+this.random()*.12)));
    const result={id,durationMs,key,priority};
    this.current={...result,until:now+durationMs};this.stopped=false;
    this.cooldown.set(id,now+(entry?.cooldown_ms??2000));this.recent=[...this.recent.slice(-2),id];
    return result;
  }
  private stop():MotionDecision|null{
    const active=this.current||this.stopped;this.current=undefined;this.stopped=false;this.notebook=false;
    return active?{durationMs:180,key:'stop',priority:0}:null;
  }
  tick(context:MotionContext,now:number):MotionDecision|null{
    if(!context.visible||context.mode==='reduced'){
      this.pending=undefined;this.dragPhase=0;this.nextIdle=now+40_000;return this.stop();
    }
    if(context.dragging){
      if(this.dragPhase===0){this.dragPhase=1;return this.start('DR01',`drag:${now}`,1,now);}
      if(this.dragPhase===1&&this.current&&this.current.until<=now){this.dragPhase=2;return this.start('DR02',`drag-hold:${now}`,1,now);}
      return null;
    }
    if(this.dragPhase){this.dragPhase=0;this.pending=undefined;return this.start(context.grounded?'DR03':'DR04',`drop:${now}`,1,now);}
    if(this.view&&this.view!==context.view){
      this.view=context.view;this.pending=undefined;return this.start(context.view==='edge'?'PN03':context.view==='panel_full'?'PN01':'PN04',`dock:${now}`,1,now);
    }
    this.view=context.view;
    if(context.docking)return null;
    if(context.editing&&this.current&&(this.current.priority>=5||this.current.id==='PR04')){this.pending=undefined;return this.stop();}
    if(this.current&&context.mode==='calm'&&!byId.get(this.current.id??'')?.surfaces.includes('panel_face')&&!['greet_nod','greet_smile'].includes(this.current.id??''))return this.stop();
    if(context.moving&&!this.wasMoving){this.wasMoving=true;return this.start('MV01',`walk:${now}`,5,now);}
    if(!context.moving&&this.wasMoving){this.wasMoving=false;return this.start('MV04',`stop-walk:${now}`,1,now);}
    const observation=this.observation;
    const fresh=Boolean(observation&&observation.expiresAt>now);
    if(!fresh&&!context.moving&&!this.pending?.local&&!(this.current&&(this.current.priority<=1||this.current.priority===4))){this.pending=undefined;return this.stop();}
    if(this.pending?.expiresAt && this.pending.expiresAt<=now)this.pending=undefined;
    const ended=this.current,finished=ended&&ended.until<=now;
    if(finished&&ended.id==='PN01')return this.start((this.cooldown.get('PN02')??0)<=now?'PN02':'PN04',`dock-greet:${now}`,1,now);
    if(finished&&ended.id==='PN02')return this.start('PN04',`dock-settle:${now}`,1,now);
    if(finished&&ended.id==='DR03')return this.start('DR04',`drop-settle:${now}`,1,now);
    if(finished&&context.moving&&ended.id==='MV01')return this.start('MV02',`turn:${now}`,5,now);
    if(finished&&ended.id&&byId.get(ended.id)?.finish==='hold_prop'&&!this.pending){
      this.notebook=true;
      const holding=this.start('notebook_hold',`hold:${now}`,ended.priority,now);this.current!.until=Infinity;return holding;
    }
    if(finished){this.current=undefined;this.stopped=true;}
    if(this.pending&&(!this.current||this.pending.priority<=this.current.priority)){
      const pending=this.pending;this.pending=undefined;
      if(pending.trigger==='explicit_greeting'){
        if(!this.greetingBag.length)this.greetingBag=['greet_nod','greet_wave','greet_smile','IN04'].filter(id=>this.available.has(id));
        let choices=this.greetingBag.filter(id=>id!==this.recent.at(-1)&&(context.view!=='panel_face'&&context.mode!=='calm'||id!=='greet_wave'));
        if(!choices.length){choices=['greet_nod','greet_smile','IN04'].filter(id=>this.available.has(id)&&id!==this.recent.at(-1));this.greetingBag=[...choices];}
        const id=choices[Math.floor(this.random()*choices.length)];
        if(id){this.greetingBag=this.greetingBag.filter(item=>item!==id);return this.start(id,pending.key,pending.priority,now);}
      }else{
        let eligible=this.candidates(pending.trigger,context,now);
        if(!eligible.length&&pending.trigger==='user_input_needed')eligible=this.candidates('attention_or_interrupted',context,now);
        const varied=eligible.filter(m=>!this.recent.includes(m.id));
        const candidates=varied.length?varied:eligible.filter(m=>m.id!==this.recent.at(-1));
        const selected=candidates[Math.floor(this.random()*candidates.length)];
        if(selected)return this.start(selected.id,pending.key,pending.priority,now);
      }
    }
    if(!this.current&&context.moving)return this.start('MV03',`stride:${now}`,5,now);
    if(!this.current&&!context.editing&&!context.hovered&&context.room&&context.mode==='lively'){
      if(observation?.motion==='waiting'&&this.waitingSince&&now-this.waitingSince>12_000){
        this.request('stable_answer_wait',`pace:${observation.motionEvent}`,3,now);
      }else if(['idle','completed'].includes(observation?.state??'')&&observation?.motion==='rest'&&context.idleForMs>=20_000&&now>=this.nextIdle){
        this.nextIdle=now+40_000+this.random()*50_000;
        this.request(observation?.canRest&&context.idleForMs>=120_000?'confirmed_idle_rest':'ambient_idle',`idle:${now}`,6,now);
      }
    }
    if(finished||this.stopped)return this.stop();
    return null;
  }
}
