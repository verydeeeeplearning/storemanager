import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import type { AvatarState, ConversationMotion } from './manager-avatar-state';
import {MotionDirector,motions,type MotionObservation,type MotionContext} from './manager-motion-director';

const stillTime: Record<AvatarState, number> = { idle: 0, acknowledge: .3, working: .5, attention: .45, completed: .4, interrupted: .4 };

export async function mountAvatar(canvas: HTMLCanvasElement, signal: AbortSignal, move?: (id:string,durationMs:number)=>number) {
  const response = await fetch('/manager-avatar/manager-v7.glb', { signal });
  if (!response.ok) throw new Error('Avatar asset unavailable');
  const gltf = await new GLTFLoader().parseAsync(await response.arrayBuffer(), '');
  const meshes: T.Mesh[] = [];
  gltf.scene.traverse(object => { if (object instanceof T.Mesh) meshes.push(object); });
  const lids=meshes.filter(mesh=>['LeftUpperLid','LeftLowerLid','RightUpperLid','RightLowerLid'].includes(mesh.name));
  const releaseModel = () => {
    const geometries = new Set(meshes.map(mesh => mesh.geometry));
    const materials = new Set(meshes.flatMap(mesh => Array.isArray(mesh.material) ? mesh.material : [mesh.material]));
    const textures = new Set([...materials].flatMap(material => Object.values(material).filter((value): value is T.Texture => value instanceof T.Texture)));
    const images = new Set([...textures].map(texture => texture.source.data));
    const skeletons = new Set(meshes.flatMap(mesh => mesh instanceof T.SkinnedMesh && mesh.skeleton ? [mesh.skeleton] : []));
    geometries.forEach(item => item.dispose()); materials.forEach(item => item.dispose());
    textures.forEach(item => item.dispose()); skeletons.forEach(item => item.dispose());
    images.forEach(image => { if (typeof ImageBitmap !== 'undefined' && image instanceof ImageBitmap) image.close(); });
  };
  if (signal.aborted) { releaseModel(); return null; }
  if (['Manager','Head','LeftEye','RightEye','LeftArm','RightArm','Pelvis','Spine','Chest','Neck','LeftUpperLeg','RightUpperLeg','LeftLowerLeg','RightLowerLeg','LeftFoot','RightFoot','LeftToe','RightToe','LeftElbow','RightElbow','RightWrist','Smile','LeftBrow','RightBrow','LeftEar','RightEar','Tail'].some(name=>!gltf.scene.getObjectByName(name))
    || gltf.scene.userData.rigVersion!==2
    || [...motions.map(m=>m.id),'greet_nod','greet_wave','greet_smile','notebook_hold'].some(id=>!gltf.animations.some(clip=>clip.name===id))
    || Object.keys(stillTime).some(state=>!gltf.animations.some(clip=>clip.name===state))
    || !meshes.some(mesh=>mesh instanceof T.SkinnedMesh && mesh.geometry.hasAttribute('skinWeight') && mesh.geometry.hasAttribute('skinIndex'))
    || lids.length!==4 || lids.some(lid=>!lid.morphTargetInfluences?.length)
    || (gltf.scene.getObjectByName('CowFace') as T.Mesh|undefined)?.morphTargetInfluences?.length!==4
    || ['Notebook','Pen','Receipt'].some(name=>!gltf.scene.getObjectByName(name))
    || motions.some(m=>!Array.isArray(gltf.scene.userData.motionMetadata?.[m.id]?.ownedNodes)||!Array.isArray(gltf.scene.userData.motionMetadata?.[m.id]?.props))) {
    releaseModel(); throw new Error('Avatar expression rig unavailable');
  }
  let renderer: T.WebGLRenderer;
  try { renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power', preserveDrawingBuffer: true }); }
  catch (error) { releaseModel(); throw error; }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.outputColorSpace = T.SRGBColorSpace;
  renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
  const scene=new T.Scene();scene.add(gltf.scene);
  const face=gltf.scene.getObjectByName('CowFace') as T.SkinnedMesh;
  const metadata=gltf.scene.userData.motionMetadata as Record<string,{ownedNodes:string[];props:string[];finish:string;contact?:number[]|null}>;
  const director=new MotionDirector(Math.random,new Set(gltf.animations.map(clip=>clip.name)));
  const mixer=new T.AnimationMixer(gltf.scene);
  const props=['Notebook','Pen','Receipt'].map(name=>gltf.scene.getObjectByName(name)!);
  const transformNodes=[...new Set(gltf.animations.flatMap(clip=>clip.tracks.filter(track=>!track.name.includes('morphTargetInfluences')).map(track=>track.name.split('.')[0])))].map(name=>gltf.scene.getObjectByName(name)!);
  const morphNodes=[face,...lids];
  const pivot=(name:string)=>{const node=gltf.scene.getObjectByName(name)!;const layer=new T.Group();layer.name=name+'Presence';layer.position.copy(node.position);node.parent!.add(layer);layer.add(node);node.position.set(0,0,0);return layer;};
  const body=pivot('Manager'),head=pivot('Head'),brows=[pivot('LeftBrow'),pivot('RightBrow')],ears=[pivot('LeftEar'),pivot('RightEar')],tail=pivot('Tail');
  let frameId=0,disposed=false,ambient=true,manual=false,portrait=false,elapsed=0,lastFrame:number|undefined;
  let currentState:AvatarState='idle',conversation:ConversationMotion='rest',activeId='',activeAction:T.AnimationAction|undefined;
  let transition:T.AnimationClip|undefined,transitionUntil=0,activeUntil=0,observedExpiry=0;
  let living=0,nextBlink=1.4+Math.random()*1.2,nextGlance=2.6,glanceSide=1,focus=0;
  let travel=0,travelY=0,facing=0,walkHeading=0,stride=0,lastPoint:{x:number;y:number}|undefined,gestureTravel=0;
  let context:MotionContext={view:'panel_full',mode:'lively',visible:true,editing:false,hovered:false,dragging:false,docking:false,moving:false,grounded:true,room:true,hasTarget:false,idleForMs:0,propsReady:true};
  let lastInput=0;
  scene.add(new T.HemisphereLight(0xf0f7ff,0x657383,1.7));
  const key=new T.DirectionalLight(0xfff2e0,2.8);key.position.set(-3,4,5);scene.add(key);
  const fill=new T.DirectionalLight(0xc0e8ff,1.6);fill.position.set(3,1,-2);scene.add(fill);
  const camera=new T.OrthographicCamera(-1.65,1.65,1.65,-1.65,.1,20);
  let frameInterval=1000/30,slowFrames=0;
  const draw=()=>{
    if(disposed)return;
    const start=performance.now();
    renderer.render(scene,camera);
    slowFrames=performance.now()-start>16?slowFrames+1:Math.max(0,slowFrames-1);
    if(slowFrames===60){frameInterval=50;renderer.setPixelRatio(1);}
  };
  const resize=()=>{
    const width=canvas.clientWidth,height=canvas.clientHeight;if(disposed)return;
    const extent=portrait?.66:1.65,aspect=width&&height?width/height:1;
    camera.left=-extent*aspect;camera.right=extent*aspect;camera.top=extent;camera.bottom=-extent;
    camera.position.set(0,portrait?1.34:.35,6);camera.lookAt(0,portrait?1.24:.25,0);camera.updateProjectionMatrix();
    if(width&&height)renderer.setSize(width,height,false);draw();
  };
  const observer=new ResizeObserver(resize);observer.observe(canvas);
  const owned=(name:string)=>metadata[activeId]?.ownedNodes.includes(name)??false;
  const mark=()=>{if(canvas.dataset)canvas.dataset.gesture=activeId;};
  function play(id:string,durationMs?:number,paused=false,time=0,blend=true){
    const clip=gltf.animations.find(c=>c.name===id);if(!clip||disposed)return;
    if(id==='MV03'&&activeId===id)return;
    const blendTime=metadata[activeId]?.contact?.length ? .15 : .22;
    const snapshot=blend&&activeId?new T.AnimationClip('motion-transition',blendTime,[
      ...transformNodes.flatMap(node=>[new T.VectorKeyframeTrack(node.name+'.position',[0],node.position.toArray()),new T.QuaternionKeyframeTrack(node.name+'.quaternion',[0],node.quaternion.toArray()),new T.VectorKeyframeTrack(node.name+'.scale',[0],node.scale.toArray())]),
      ...morphNodes.map(node=>new T.NumberKeyframeTrack(node.name+'.morphTargetInfluences',[0],[...node.morphTargetInfluences!])),
    ]):undefined;
    mixer.stopAllAction();if(transition)mixer.uncacheClip(transition);transition=snapshot;
    activeId=id;activeAction=mixer.clipAction(clip).reset().setLoop(id==='MV03'?T.LoopRepeat:T.LoopOnce,id==='MV03'?Infinity:1);
    activeAction.clampWhenFinished=true;activeAction.play();activeAction.time=time;activeAction.paused=paused;
    activeAction.setEffectiveTimeScale(durationMs?clip.duration/(durationMs/1000):1);
    activeUntil=elapsed+(durationMs??clip.duration*1000);
    if(snapshot){const previous=mixer.clipAction(snapshot).setLoop(T.LoopOnce,1);previous.clampWhenFinished=true;previous.play();activeAction.crossFadeFrom(previous,blendTime,false);transitionUntil=elapsed+blendTime*1000;}
    const visibleProps=new Set(metadata[id]?.props??[]);props.forEach(prop=>{prop.visible=visibleProps.has(prop.name);});
    director.setNotebookOpen(visibleProps.has('Notebook'));
    mixer.update(0);mark();draw();
  }
  const settle=()=>play(observedExpiry>elapsed?currentState:'idle',undefined,true,stillTime[observedExpiry>elapsed?currentState:'idle']);
  function presence(delta:number){
    living+=delta;
    const breath=Math.sin(living*Math.PI*2/4.6);
    body.scale.set(1+breath*.002,1+breath*.004,1);
    body.position.y=breath*.004;
    const rect=typeof canvas.getBoundingClientRect==='function'?canvas.getBoundingClientRect():null;
    const dx=rect&&lastPoint?rect.left-lastPoint.x:0,dy=rect&&lastPoint?rect.top-lastPoint.y:0;
    const moved=Math.hypot(dx,dy),moving=Boolean(travel||travelY||gestureTravel);
    if(moving&&moved>.01)walkHeading=Math.atan2(dx,dy);
    if(rect)lastPoint={x:rect.left,y:rect.top};
    const target=moving||activeId==='MV04'?walkHeading:0;
    facing+=Math.atan2(Math.sin(target-facing),Math.cos(target-facing))*(1-Math.exp(-8*delta));body.rotation.y=facing;
    if(!owned('Manager'))body.rotation.z=T.MathUtils.damp(body.rotation.z,context.dragging?.08:0,12,delta);
    if(living>nextBlink+.24)nextBlink=living+3.2+Math.random()*3.5;
    if(living>nextGlance+3.6){nextGlance=living+4+Math.random()*5;glanceSide*=-1;}
    const age=(living-nextBlink)/.24,triangle=age<1/3?age*3:(1-age)*1.5;
    const blink=age>=0&&age<=1?T.MathUtils.smoothstep(triangle,0,1):0;
    const glanceAge=(living-nextGlance)/3.6,glance=glanceAge>=0&&glanceAge<=1?Math.sin(glanceAge*Math.PI)**2:0;
    focus=T.MathUtils.damp(focus,conversation==='waiting'&&observedExpiry>elapsed?1:0,6,delta);
    const headTarget=owned('Head')?[0,0,0]:[breath*.009+focus*.065,glance*glanceSide*.055,Math.sin(living*.57)*.009];
    head.rotation.set(T.MathUtils.damp(head.rotation.x,headTarget[0],14,delta),T.MathUtils.damp(head.rotation.y,headTarget[1],14,delta),T.MathUtils.damp(head.rotation.z,headTarget[2],14,delta));
    for(let i=0;i<2;i++){
      const prefix=i?'Right':'Left',sign=i?-1:1;
      brows[i].rotation.z=T.MathUtils.damp(brows[i].rotation.z,owned(prefix+'Brow')?0:sign*focus*.10,14,delta);
      ears[i].rotation.z=T.MathUtils.damp(ears[i].rotation.z,owned(prefix+'Ear')?0:sign*(focus*.05+glance*.02),14,delta);
    }
    tail.rotation.y=T.MathUtils.damp(tail.rotation.y,owned('Tail')?0:Math.sin(living*1.6)*.05,14,delta);
    if(!transition){
      for(const lid of lids)if(!owned(lid.name))lid.morphTargetInfluences![0]=Math.max(blink,focus*.04);
      if(!owned('CowFace'))face.morphTargetInfluences!.fill(0);
    }
    if((activeId==='MV03'||activeId==='PR04'&&gestureTravel)&&activeAction){
      const distance=rect?moved:Math.hypot(travel,travelY)*38*delta;
      const pixelsPerUnit=(rect?.height||canvas.clientHeight)/(camera.top-camera.bottom);
      stride=(stride+distance/(2*(gltf.scene.userData.walkStride as number)*pixelsPerUnit))%1;
      activeAction.time=stride*activeAction.getClip().duration;activeAction.paused=true;mixer.update(0);
    }
  }
  function tick(time:number){
    frameId=0;if(disposed||!context.visible||context.mode==='reduced')return;
    if(lastFrame===undefined||time-lastFrame>=frameInterval-.1){
      const raw=lastFrame===undefined?0:Math.max(0,time-lastFrame);elapsed+=raw;lastFrame=time;
      const delta=Math.min(raw/1000,.1);
      if(!manual){
        const decision=director.tick({...context,moving:Boolean(travel||travelY),idleForMs:context.idleForMs||elapsed-lastInput},elapsed);
        if(decision?.id){
          gestureTravel=['PR04','EX03'].includes(decision.id)?move?.(decision.id,decision.durationMs)??0:0;
          const id=['PR04','EX03'].includes(decision.id)&&!gestureTravel?(decision.id==='PR04'?'PR01':'EX02'):decision.id;
          const held=['notebook_hold','DR02'].includes(id);
          play(id,decision.durationMs,held,held?(gltf.animations.find(c=>c.name===id)?.duration??0)*.5:0);
        }else if(decision){gestureTravel=0;settle();}
      }
      mixer.update(delta);
      if(transition&&elapsed>=transitionUntil){mixer.clipAction(transition).stop();mixer.uncacheClip(transition);transition=undefined;}
      if(ambient)presence(delta);
      draw();
    }
    if(ambient||elapsed<activeUntil||transition)frameId=requestAnimationFrame(tick);
  }
  function start(){if(!frameId&&!disposed){lastFrame=undefined;frameId=requestAnimationFrame(tick);}}
  resize();props.forEach(prop=>{prop.visible=false;});
  return {
    frame(large:boolean){portrait=!large;context={...context,view:large?(context.view==='edge'?'edge':'panel_full'):'panel_face'};resize();},
    context(next:Partial<MotionContext>){context={...context,...next};if(next.editing||next.hovered||next.dragging||'idleForMs' in next)lastInput=elapsed;if(!context.visible||context.mode==='reduced'){director.tick(context,elapsed);props.forEach(prop=>{prop.visible=false;});cancelAnimationFrame(frameId);frameId=0;return;}start();},
    observe(next:MotionObservation){
      if(disposed)return;
      manual=false;ambient=true;conversation=next.motion;currentState=next.state;
      const remaining=Math.max(0,Math.min(30_000,next.expiresAt-Date.now()));observedExpiry=elapsed+remaining;
      const observation={...next,expiresAt:observedExpiry,stage:next.stage?{...next.stage,expiresAt:elapsed+Math.max(0,Math.min(30_000,next.stage.expiresAt-Date.now()))}:undefined};
      const changedScope=next.scope!==gltf.scene.userData.activeScope||next.caseKey!==gltf.scene.userData.activeCase;
      gltf.scene.userData.activeCase=next.caseKey;
      gltf.scene.userData.activeScope=next.scope;
      director.observe(observation,elapsed);
      if(!activeId||changedScope)play(remaining?next.state:'idle',undefined,true,stillTime[remaining?next.state:'idle'],false);
      start();
    },
    walk(direction:number,vertical=0){
      travel=Number.isFinite(direction)?Math.max(-1,Math.min(1,direction)):0;
      travelY=Number.isFinite(vertical)?Math.max(-1,Math.min(1,vertical)):0;
      if(travel||travelY)walkHeading=Math.atan2(travel,travelY);
      start();
    },
    greet(){if(disposed)return;manual=false;director.greet(elapsed);lastInput=elapsed;start();},
    attention(){if(disposed)return;director.request('user_attention',`hover:${elapsed}`,4,elapsed,true);lastInput=elapsed;start();},
    preview(id:string,fraction?:number){
      if(!metadata[id]||disposed)return;manual=true;ambient=fraction===undefined;
      play(id,undefined,fraction!==undefined,(fraction??0)*(gltf.animations.find(c=>c.name===id)?.duration??0),false);
      if(fraction!==undefined){cancelAnimationFrame(frameId);frameId=0;draw();}else start();
    },
    angle(radians:number){gltf.scene.rotation.y=Number.isFinite(radians)?Math.max(-Math.PI,Math.min(Math.PI,radians)):0;draw();},
    pose(state:AvatarState,animate:boolean,living=true){
      manual=true;ambient=living;currentState=state;observedExpiry=elapsed+30_000;
      play(state,undefined,!animate,animate?0:stillTime[state]);
      if(!living&&!animate){cancelAnimationFrame(frameId);frameId=requestAnimationFrame(()=>{resize();frameId=requestAnimationFrame(()=>{draw();frameId=0;});});}
      else start();
    },
    converse(motion:ConversationMotion,animate:boolean){
      manual=false;conversation=motion;observedExpiry=elapsed+30_000;
      director.observe({scope:'local-preview',state:currentState,event:'',motion,motionEvent:animate?`${motion}:${elapsed}`:'',expiresAt:observedExpiry,origin:animate?'live_transition':'snapshot'},elapsed);start();
    },
    dispose(){if(disposed)return;disposed=true;cancelAnimationFrame(frameId);observer.disconnect();mixer.stopAllAction();mixer.uncacheRoot(gltf.scene);releaseModel();renderer.dispose();renderer.forceContextLoss();},
  };
}
