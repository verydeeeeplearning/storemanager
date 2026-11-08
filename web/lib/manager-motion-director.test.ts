import {expect,it} from 'vitest';
import {MotionDirector, motions, type MotionObservation, type MotionContext} from './manager-motion-director';

const initial:MotionObservation={scope:'a:chat',state:'idle',event:'',motion:'rest',motionEvent:'',expiresAt:100_000,caseKey:'case'};
const context:MotionContext={view:'edge',mode:'lively',visible:true,editing:false,hovered:false,dragging:false,docking:false,moving:false,grounded:true,room:true,hasTarget:true,idleForMs:30_000};
const make=()=>new MotionDirector(()=>.5,new Set([...motions.map(m=>m.id),'greet_nod','greet_wave','greet_smile']));
it('allows local roaming without treating an expired business observation as new work',()=>{
  const director=make();director.observe({...initial,expiresAt:1000},0);
  expect(director.tick({...context,moving:true},1100)?.id).toBe('MV01');
  expect(director.tick({...context,moving:true},1400)?.id).toBe('MV02');
  expect(director.tick({...context,moving:true},2000)?.id).toBe('MV03');
  expect(director.tick({...context,moving:false},2100)?.id).toBe('MV04');
  expect(director.tick(context,3000)?.id??'').not.toMatch(/^(CO|RV|PR)/);
});
it.each([0,.999])('keeps timing variation within six percent (%s)',random=>{
  const director=new MotionDirector(()=>random,new Set([...motions.map(m=>m.id),'greet_nod','greet_wave','greet_smile']));
  director.observe(initial,1000);director.greet(1100);
  const reaction=director.tick(context,1100)!;
  const range=motions.find(m=>m.id===reaction.id)?.duration_ms??[800,1200],middle=(range[0]+range[1])/2;
  expect(reaction.durationMs).toBeGreaterThanOrEqual(middle*.94);
  expect(reaction.durationMs).toBeLessThanOrEqual(middle*1.06);
});
it('keeps historical completion and restored answers quiet, then distinguishes receipt, reply and completion',()=>{
  const director=make();director.observe({...initial,state:'completed',event:'case:1',motion:'reply',motionEvent:'old'},1000);
  expect(director.tick(context,1000)).toBeNull();
  director.observe({...initial,state:'working',event:'m',motion:'waiting',motionEvent:'m'},1100);
  expect(director.tick(context,1100)?.id).toBe('PR02');
  director.observe({...initial,motion:'reply',motionEvent:'new'},1200);
  expect(director.tick(context,1200)?.id).toMatch(/^EX/);
  director.observe({...initial,state:'completed',event:'case:2'},1300);
  expect(director.tick(context,1300)?.id).toMatch(/^CO/);
  director.observe({...initial,state:'completed',event:'case:2'},1400);
  expect(director.tick(context,1400)).toBeNull();
});
it('drops queued events on store changes, hidden tabs, expiry, and unknown business state',()=>{
  const director=make();director.observe(initial,1000);
  director.observe({...initial,state:'completed',event:'case:2'},1100);
  expect(director.tick({...context,dragging:true},1100)?.id).toBe('DR01');
  expect(director.tick(context,4200)?.id??'').not.toMatch(/^CO/);
  director.observe({...initial,scope:'b:chat',state:'completed',event:'other:2'},4300);
  expect(director.tick(context,4300)?.id??'').not.toMatch(/^CO/);
  director.observe({...initial,scope:'b:chat',motion:'reply',motionEvent:'new'},4400);
  director.tick({...context,visible:false},4400);
  expect(director.tick(context,4500)?.id??'').not.toMatch(/^EX/);
  director.observe({...initial,scope:'b:chat',state:'working',event:'w',expiresAt:4550},4500);
  expect(director.tick(context,4600)?.id??'').not.toMatch(/^(PR|RV)/);
});
it('requires real stage evidence and a visible target instead of inventing progress with time',()=>{
  const director=make();director.observe(initial,1000);
  director.observe({...initial,state:'working',event:'w'},1100);
  director.request('verified_read_stage','untrusted',3,1100);
  expect(director.tick(context,1100)?.id??'').not.toMatch(/^RV/);
  director.observe({...initial,state:'working',event:'w',stage:{kind:'reading',key:'read:1',expiresAt:10_000}},2000);
  expect(director.tick(context,2000)?.id).toMatch(/^RV/);
  director.observe({...initial,motion:'reply',motionEvent:'answer'},3000);
  expect(director.tick({...context,hasTarget:false},3000)?.id).toBe('EX02');
});
it('uses face-safe motions and keeps reduced motion silent',()=>{
  const director=make();director.observe(initial,1000);
  director.observe({...initial,state:'completed',event:'case:2'},1100);
  expect(director.tick({...context,view:'panel_face'},1100)?.id).toBe('CO01');
  director.greet(2000);expect(director.tick({...context,mode:'reduced'},2000)?.id).toBeUndefined();
  expect(director.tick(context,2100)?.id??'').not.toMatch(/^greet/);
});
it('responds to a new question in the small header and releases rest when typing starts',()=>{
  const director=make();director.observe(initial,1000);
  director.observe({...initial,state:'attention',event:'q:1'},1100);
  expect(director.tick({...context,view:'panel_face'},1100)?.id).toMatch(/^AT/);
  const resting=make();resting.observe({...initial,canRest:true,expiresAt:500_000},1000);
  resting.tick({...context,idleForMs:150_000},150_000);
  expect(resting.tick({...context,idleForMs:150_001},150_001)?.id).toMatch(/^RE/);
  expect(resting.tick({...context,editing:true},150_040)?.id).toBeUndefined();
  expect(resting.currentMotion).toBeUndefined();
});
it('keeps idle and rest from interrupting typing, waiting or unknown reads and bounds deduplication',()=>{
  const director=make();director.observe(initial,1000);
  expect(director.tick({...context,editing:true},90_000)?.id??'').not.toMatch(/^(ID|RE)/);
  director.observe({...initial,state:'working',motion:'waiting',motionEvent:'w',expiresAt:500_000},91_000);
  for(let n=0;n<500;n++)director.observe({...initial,motion:'reply',motionEvent:`a${n}`,expiresAt:500_000},92_000+n);
  expect(director.seenCount).toBeLessThanOrEqual(256);
  expect(director.tick(context,600_000)?.id??'').not.toMatch(/^(ID|RE|EX)/);
});
