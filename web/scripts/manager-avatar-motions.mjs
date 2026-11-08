import * as T from 'three';
import { CCDIKSolver } from 'three/addons/animation/CCDIKSolver.js';

/** Fixed contact poses are solved during authoring, never by an extra browser loop. */
export function createManagerMotions(rig,catalog){
  const {scene,body,bones,names,point}=rig;
  const original=body.geometry,indices=original.index.array,position=original.attributes.position;
  const parts=[[],[]];
  for(let i=0;i<indices.length;i+=3){
    const triangle=Array.from(indices.slice(i,i+3));
    const front=triangle.every(v=>(position.getY(v)-.25)/3>.265&&position.getZ(v)>0&&Math.abs(position.getX(v))<.36);
    parts[front?1:0].push(...triangle);
  }
  function extract(index){
    const order=[...new Set(index)],map=new Map(order.map((id,i)=>[id,i])),geometry=new T.BufferGeometry();
    for(const [key,attribute] of Object.entries(original.attributes)){
      const data=new attribute.array.constructor(order.length*attribute.itemSize);
      order.forEach((id,i)=>data.set(attribute.array.subarray(id*attribute.itemSize,(id+1)*attribute.itemSize),i*attribute.itemSize));
      geometry.setAttribute(key,new T.BufferAttribute(data,attribute.itemSize,attribute.normalized));
    }
    geometry.setIndex(index.map(id=>map.get(id)));geometry.computeBoundingBox();geometry.computeBoundingSphere();return geometry;
  }
  body.geometry=extract(parts[0]);
  const faceGeometry=extract(parts[1]),facePosition=faceGeometry.attributes.position;
  faceGeometry.morphAttributes.position=['smile_soft','mouth_relax','brow_attention','cheek_lift'].map((name,which)=>{
    const attribute=facePosition.clone();attribute.name=name;
    for(let i=0;i<attribute.count;i++){
      const x=facePosition.getX(i)/3,y=(facePosition.getY(i)-.25)/3,z=facePosition.getZ(i)/3;
      const mask=T.MathUtils.smoothstep(y,.265,.285)*(1-T.MathUtils.smoothstep(y,.42,.435))*(1-T.MathUtils.smoothstep(Math.abs(x),.09,.12))*T.MathUtils.smoothstep(z,0,.025);
      const bump=(cx,cy,sx,sy)=>Math.exp(-(((Math.abs(x)-cx)/sx)**2+((y-cy)/sy)**2))*mask;
      const delta=[.003*bump(.037,.293,.018,.012),-.002*bump(0,.284,.035,.012),.0026*bump(.045,.397,.025,.014),.0018*bump(.06,.316,.025,.022)][which];
      attribute.setY(i,attribute.getY(i)+delta*3);
    }
    return attribute;
  });
  const face=new T.SkinnedMesh(faceGeometry,body.material);face.name='CowFace';scene.add(face);scene.updateMatrixWorld(true);face.bind(body.skeleton);
  original.dispose();

  const teal=new T.MeshStandardMaterial({color:'#234d4b',roughness:.8});
  const paper=new T.MeshStandardMaterial({color:'#efe4c9',roughness:.9});
  const brass=new T.MeshStandardMaterial({color:'#987044',roughness:.55});
  function box(parent,name,size,xyz,material){const mesh=new T.Mesh(new T.BoxGeometry(...size.map(v=>v*3)),material);mesh.name=name;mesh.position.set(...xyz.map(v=>v*3));parent.add(mesh);return mesh;}
  const notebook=new T.Group();notebook.name='Notebook';notebook.position.set(-.07*3,-.06*3,.035*3);notebook.rotation.z=Math.PI;names.get('LeftWrist').add(notebook);
  box(notebook,'NotebookPages',[.12,.16,.009],[0,0,0],paper);
  box(notebook,'NotebookBack',[.128,.168,.004],[0,0,-.007],teal);
  const cover=new T.Group();cover.name='NotebookCover';cover.position.x=-.064*3;notebook.add(cover);
  box(cover,'NotebookFront',[.128,.168,.004],[.064,0,.008],teal);
  const pen=new T.Group();pen.name='Pen';pen.position.set(0,-.07*3,.03*3);pen.rotation.z=-.25;names.get('RightWrist').add(pen);
  const shaft=new T.Mesh(new T.CylinderGeometry(.004*3,.004*3,.095*3,8),brass);pen.add(shaft);
  const receipt=new T.Group();receipt.name='Receipt';receipt.position.set(-.04*3,-.06*3,.03*3);receipt.rotation.z=Math.PI;names.get('LeftWrist').add(receipt);
  box(receipt,'ReceiptPaper',[.085,.13,.001],[0,0,0],paper);
  for(const prop of [notebook,pen,receipt])prop.scale.setScalar(.0001);

  const rest=new Map();scene.updateMatrixWorld(true);
  for(const node of [...bones,notebook,pen,receipt,cover])rest.set(node.name,{p:node.position.clone(),q:node.quaternion.clone(),s:node.scale.clone()});
  const nodes=[...bones,notebook,pen,receipt,cover];
  const helper=new T.Bone();helper.name='AuthoringTarget';names.get('Manager').add(helper);
  const skeleton=body.skeleton;body.skeleton=new T.Skeleton([...bones,helper]);
  const solver=new CCDIKSolver(body,[]),target=bones.length;
  const index=name=>bones.indexOf(names.get(name));
  const pose=(name,xyz)=>names.get(name).rotation.set(...xyz);
  function reset(){
    for(const node of nodes){const base=rest.get(node.name);node.position.copy(base.p);node.quaternion.copy(base.q);node.scale.copy(base.s);}
    face.morphTargetInfluences.fill(0);
    for(const side of ['Left','Right'])for(const part of ['Upper','Lower'])scene.getObjectByName(side+part+'Lid').morphTargetInfluences[0]=0;
  }
  function reach(side,xyz,foot=false,rotation=[0,0,0]){
    const middle=side+(foot?'LowerLeg':'Elbow'),upper=side+(foot?'UpperLeg':'Arm'),end=side+(foot?'Foot':'Wrist');
    names.get(middle).rotation.x=-.35;
    helper.position.copy(point(xyz));scene.updateMatrixWorld(true);
    solver.updateOne({target,effector:index(end),links:[{index:index(middle),rotationMin:new T.Vector3(-2.7,-.4,-2.5),rotationMax:new T.Vector3(.2,.4,2.5)},{index:index(upper)}],iteration:64,maxAngle:.18});
    const parent=names.get(end).parent.getWorldQuaternion(new T.Quaternion());
    if(foot)names.get(end).quaternion.copy(parent.invert().multiply(new T.Quaternion().setFromEuler(new T.Euler(...rotation))));
    else names.get(end).rotation.set(...rotation);
    scene.updateMatrixWorld(true);
    return names.get(end).getWorldPosition(new T.Vector3()).distanceTo(helper.getWorldPosition(new T.Vector3()));
  }
  function attach(prop,xyz,rotation=[0,0,0]){scene.updateMatrixWorld(true);const parent=prop.parent;prop.position.copy(parent.worldToLocal(point(xyz)));prop.quaternion.copy(parent.getWorldQuaternion(new T.Quaternion()).invert().multiply(new T.Quaternion().setFromEuler(new T.Euler(...rotation))));prop.scale.setScalar(1);}
  function book(){reach('Left',[-.10,-.04,.12]);attach(notebook,[0,.025,.165],[-.1,0,0]);cover.rotation.y=-1.9;}
  const targets={
    ID01:()=>{pose('Pelvis',[0,.04,.06]);pose('Chest',[0,-.02,-.035]);},
    ID02:()=>{reach('Left',[-.085,-.08,.115]);reach('Right',[.085,-.08,.115]);pose('Head',[.08,0,0]);},
    ID03:()=>{reach('Left',[-.08,-.05,-.12]);reach('Right',[.08,-.05,-.12]);pose('Chest',[-.035,0,0]);},
    ID04:()=>{pose('LeftEar',[.02,0,.12]);pose('RightEar',[0,0,-.035]);},
    IN01:()=>{pose('Head',[.02,-.04,.12]);pose('LeftEar',[0,0,-.09]);},
    IN02:()=>{pose('Spine',[.055,0,0]);pose('Neck',[-.025,0,0]);},
    IN03:()=>{pose('Head',[.075,0,0]);pose('Neck',[-.025,0,0]);},
    IN04:()=>{for(const part of ['Upper','Lower'])scene.getObjectByName('Left'+part+'Lid').morphTargetInfluences[0]=1;face.morphTargetInfluences[0]=.45;},
    AC01:()=>{pose('Spine',[-.035,0,0]);pose('Head',[.045,0,0]);},
    AC02:()=>{reach('Right',[-.16,-.03,.07]);pose('LeftArm',[.12,0,-.18]);pose('Head',[.10,.08,0]);},
    AC03:()=>{reach('Right',[.105,.31,.11],false,[0,0,.6]);pose('Head',[.025,0,0]);},
    AC04:()=>{book();reach('Right',[.065,-.05,.14],false,[0,0,0]);pose('Head',[.13,0,0]);},
    PR01:()=>{reach('Right',[.04,.205,.145],false,[0,0,0]);pose('Head',[.02,.045,.06]);},
    PR02:()=>{pose('Head',[-.09,.10,.025]);pose('RightBrow',[0,0,-.035]);},
    PR03:()=>{reach('Right',[.105,.31,.11],false,[0,0,.6]);pose('Head',[.025,0,0]);pose('RightBrow',[0,0,-.025]);},
    PR04:()=>{pose('Chest',[.025,.08,0]);pose('Head',[.025,-.16,0]);},
    RV01:()=>{book();pose('Head',[.12,-.07,0]);},
    RV02:()=>{pose('Head',[.035,.13,0]);face.morphTargetInfluences[2]=.35;},
    RV03:()=>{book();reach('Right',[.035,-.055,.16],false,[0,0,0]);attach(pen,[.025,.007,.19],[0,0,.7]);pose('Head',[.15,-.04,0]);},
    RV04:()=>{reach('Left',[-.06,.045,.14],false,[0,0,0]);attach(receipt,[-.015,.125,.18],[0,-.1,0]);pose('Head',[.12,-.07,0]);},
    EX01:()=>{pose('RightArm',[-.35,.15,.85]);pose('RightElbow',[-.45,0,.25]);pose('RightWrist',[.2,-.5,0]);pose('Head',[0,-.08,0]);},
    EX02:()=>{pose('Head',[.025,-.10,.015]);face.morphTargetInfluences[0]=.25;},
    EX03:()=>{pose('Pelvis',[0,-.18,.04]);pose('Chest',[0,.13,-.025]);pose('RightArm',[-.2,0,.6]);},
    EX04:()=>{pose('RightArm',[-.5,-.2,.7]);pose('RightElbow',[-.15,0,.15]);pose('Head',[.035,-.10,0]);},
    CO01:()=>{pose('Chest',[.04,0,0]);pose('Head',[.055,0,-.025]);face.morphTargetInfluences[0]=.6;},
    CO02:()=>{pose('LeftArm',[0,0,-1.1]);pose('RightArm',[0,0,1.1]);pose('LeftElbow',[-.4,0,-.4]);pose('RightElbow',[-.4,0,.4]);face.morphTargetInfluences[0]=.65;},
    CO03:()=>{book();cover.rotation.y=0;pose('Head',[-.035,0,0]);face.morphTargetInfluences[0]=.45;},
    CO04:()=>{pose('Tail',[0,.25,.07]);face.morphTargetInfluences[0]=.4;},
    AT01:()=>{pose('Head',[.015,0,0]);},
    AT02:()=>{pose('RightArm',[-.15,0,1.0]);pose('RightElbow',[-.15,0,.7]);pose('Head',[0,0,-.025]);},
    AT03:()=>{pose('RightArm',[-.35,-.05,.7]);pose('RightElbow',[-.4,0,.2]);pose('Head',[.04,-.08,0]);},
    AT04:()=>{pose('Head',[.025,0,.065]);face.morphTargetInfluences[1]=.25;},
    MV01:()=>{pose('Head',[0,.16,0]);},
    MV02:()=>{pose('Pelvis',[0,.12,0]);pose('Chest',[0,-.07,0]);pose('Head',[0,.12,0]);},
    MV03:()=>{},
    MV04:()=>{pose('Pelvis',[.015,0,0]);pose('Chest',[-.02,0,0]);},
    DR01:()=>{pose('Manager',[0,0,.10]);},
    DR02:()=>{pose('LeftUpperLeg',[.12,0,.08]);pose('RightUpperLeg',[.12,0,-.08]);pose('LeftLowerLeg',[-.3,0,0]);pose('RightLowerLeg',[-.3,0,0]);},
    DR03:()=>{names.get('Pelvis').position.y-=.012*3;reach('Left',[-.085,-.455,.03],true);reach('Right',[.085,-.455,.03],true);pose('Chest',[-.04,0,0]);},
    DR04:()=>{pose('Head',[.055,0,.025]);},
    PN01:()=>{pose('Head',[0,.14,0]);pose('Chest',[0,.07,0]);},
    PN02:()=>{pose('Head',[.10,0,0]);},
    PN03:()=>{pose('Head',[0,-.12,.04]);},
    PN04:()=>{pose('Head',[.035,0,0]);pose('Chest',[-.02,0,0]);},
    RE01:()=>{pose('LeftArm',[-.15,0,-1.9]);pose('RightArm',[-.15,0,1.9]);pose('LeftElbow',[-.4,0,-.3]);pose('RightElbow',[-.4,0,.3]);pose('Chest',[-.06,0,0]);},
    RE02:()=>{pose('Pelvis',[0,0,-.08]);pose('Chest',[0,0,-.06]);pose('RightArm',[0,0,.7]);pose('RightElbow',[-.2,0,1]);},
    RE03:()=>{names.get('Pelvis').position.y-=.075*3;names.get('Pelvis').position.z-=.035*3;reach('Left',[-.085,-.455,.06],true);reach('Right',[.085,-.455,.06],true);pose('Spine',[.12,0,0]);reach('Left',[-.09,-.21,.10]);reach('Right',[.09,-.21,.10]);},
    RE04:()=>{pose('LeftShoulder',[.06,0,.12]);pose('RightShoulder',[-.04,0,-.09]);pose('Neck',[0,0,.035]);},
    greet_nod:()=>{pose('Head',[.14,0,0]);},
    greet_wave:()=>{pose('RightArm',[0,.1,1.1]);pose('RightElbow',[-.15,0,.7]);pose('RightWrist',[0,0,.2]);face.morphTargetInfluences[0]=.35;},
    greet_smile:()=>{pose('Head',[0,0,-.055]);face.morphTargetInfluences[0]=.8;},
    notebook_hold:()=>{book();pose('Head',[.06,0,0]);},
  };
  const morphNodes=[face,...['Left','Right'].flatMap(side=>['Upper','Lower'].map(part=>scene.getObjectByName(side+part+'Lid')))];
  const metadata={};
  for(const entry of [...catalog.motions,...['greet_nod','greet_wave','greet_smile','notebook_hold'].map(id=>({id,duration_ms:[1000,1000],finish:id==='notebook_hold'?'hold_prop':'return_to_base'}))]){
    const duration=(entry.duration_ms[0]+entry.duration_ms[1])/2000,frames=[],times=[],samples=Math.max(16,Math.ceil(duration*20));
    reset();targets[entry.id]();scene.updateMatrixWorld(true);
    const peak=new Map(nodes.map(node=>[node.name,{p:node.position.clone(),q:node.quaternion.clone(),s:node.scale.clone()}]));
    const peakMorph=morphNodes.map(node=>[...node.morphTargetInfluences]);
    for(let frame=0;frame<=samples;frame++){
      const t=frame/samples;
      let amount=T.MathUtils.smoothstep(t,0,.27)*(entry.finish==='hold_prop'?1:1-T.MathUtils.smoothstep(t,.72,1));
      if(entry.id==='notebook_hold')amount=1;
      if(entry.id==='IN04')amount=Math.sin(t*Math.PI)**2;
      reset();
      for(const node of nodes){const base=rest.get(node.name),targetPose=peak.get(node.name);node.position.lerpVectors(base.p,targetPose.p,amount);node.quaternion.slerpQuaternions(base.q,targetPose.q,amount);node.scale.lerpVectors(base.s,targetPose.s,amount);if(['Notebook','Pen','Receipt'].includes(node.name))node.scale.copy(amount>.18?targetPose.s:base.s);}
      morphNodes.forEach((node,i)=>node.morphTargetInfluences=peakMorph[i].map(value=>value*amount));
      if(['RV02','CO04','greet_wave','ID04'].includes(entry.id)){
        const name={RV02:'Head',CO04:'Tail',greet_wave:'RightWrist',ID04:'RightEar'}[entry.id];
        names.get(name).rotation[entry.id==='greet_wave'||entry.id==='ID04'?'z':'y']+=Math.sin(t*Math.PI*4)*amount*.1;
      }
      if(entry.id==='RV03')names.get('RightWrist').rotation.z+=Math.sin(t*Math.PI*6)*amount*.08;
      if(entry.id==='MV03'||entry.id==='PR04'){
        names.get('Pelvis').position.y=rest.get('Pelvis').p.y+(-.013+.003*Math.cos(t*Math.PI*4))*3;
        for(const [side,offset] of [['Left',0],['Right',.5]]){
          const phase=(t+offset)%1,swing=phase>.5,progress=swing?(phase-.5)*2:phase*2;
          const z=swing?-.065+.13*T.MathUtils.smoothstep(progress,0,1):.065-.13*progress;
          reach(side,[side==='Left'?-.085:.085,-.455+(swing?Math.sin(progress*Math.PI)*.035:0),.03+z],true,[swing?-.10:0,0,0]);
        }
        pose('LeftArm',[Math.sin(t*Math.PI*2)*.16,0,-.04]);pose('RightArm',[-Math.sin(t*Math.PI*2)*.16,0,.04]);
      }
      times.push(t*duration);
      frames.push({nodes:nodes.map(node=>({p:node.position.toArray(),q:node.quaternion.toArray(),s:node.scale.toArray()})),morph:morphNodes.map(node=>[...node.morphTargetInfluences])});
    }
    const tracks=[],owned=[];
    nodes.forEach((node,i)=>{
      for(const [property,key,Type] of [['position','p',T.VectorKeyframeTrack],['quaternion','q',T.QuaternionKeyframeTrack],['scale','s',T.VectorKeyframeTrack]]){
        const values=frames.flatMap(frame=>frame.nodes[i][key]),base=rest.get(node.name)[key].toArray();
        if(values.some((value,j)=>Math.abs(value-base[j%base.length])>1e-5)){tracks.push(new Type(node.name+'.'+property,times,values).optimize());owned.push(node.name);}
      }
    });
    morphNodes.forEach((node,i)=>{const values=frames.flatMap(frame=>frame.morph[i]);if(values.some(v=>v>1e-5)){tracks.push(new T.NumberKeyframeTrack(node.name+'.morphTargetInfluences',times,values).optimize());owned.push(node.name);}});
    if(!tracks.length)throw new Error(`Empty authored motion: ${entry.id}`);
    const clip=new T.AnimationClip(entry.id,duration,tracks);rig.clips.push(clip);
    metadata[entry.id]={ownedNodes:[...new Set(owned)],duration,finish:entry.finish??'return_to_base',props:['Notebook','Pen','Receipt'].filter(name=>owned.includes(name)),contact:entry.interrupt==='release_contact'?[.27,.72]:null};
  }
  reset();body.skeleton.dispose();body.skeleton=skeleton;helper.removeFromParent();scene.updateMatrixWorld(true);
  scene.userData.rigVersion=2;scene.userData.motionMetadata=metadata;scene.userData.walkStride=.13*3;
  let triangles=0;scene.traverse(node=>{if(node.isMesh)triangles+=(node.geometry.index?.count??node.geometry.attributes.position.count)/3;});
  if(bones.length>32||triangles>30000)throw new Error('Motion model exceeds its delivery budget');
  rig.triangles=triangles;return rig;
}
