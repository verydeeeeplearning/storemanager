import * as T from 'three';

/** Bind the generated surface to joints; eye motion deforms the face, and the frames fit its surface. */
export function createCowRig(source,armWeights){
  const scene=new T.Scene(),bones=[],absolute=new Map(),names=new Map();
  const point=([x,y,z])=>new T.Vector3(x*3,y*3+.25,z*3);
  function joint(name,parent,xyz){
    const bone=new T.Bone();bone.name=name;
    const position=parent?point(xyz):new T.Vector3();absolute.set(name,position);
    bone.position.copy(position).sub(parent?absolute.get(parent):new T.Vector3());
    if(parent)names.get(parent).add(bone);bones.push(bone);names.set(name,bone);return bone;
  }
  const root=joint('Manager',null,[0,0,0]);
  joint('Pelvis','Manager',[0,-.15,0]);joint('Spine','Pelvis',[0,-.025,0]);joint('Chest','Spine',[0,.11,0]);
  joint('Neck','Chest',[0,.18,0]);joint('Head','Neck',[0,.22,0]);joint('Smile','Head',[0,.294,.13]);
  joint('Tail','Pelvis',[0,-.16,-.08]);
  for(const side of [-1,1]){
    const prefix=side<0?'Left':'Right';
    joint(prefix+'Shoulder','Chest',[side*.11,.12,0]);joint(prefix+'Arm',prefix+'Shoulder',[side*.145,.135,-.01]);
    joint(prefix+'Elbow',prefix+'Arm',[side*.205,.015,0]);
    joint(prefix+'Wrist',prefix+'Elbow',[side*.242,-.105,.066]);
    joint(prefix+'UpperLeg','Pelvis',[side*.08,-.15,0]);joint(prefix+'LowerLeg',prefix+'UpperLeg',[side*.085,-.34,.01]);
    joint(prefix+'Foot',prefix+'LowerLeg',[side*.085,-.455,.03]);joint(prefix+'Toe',prefix+'Foot',[side*.085,-.485,.08]);
    joint(prefix+'Ear','Head',[side*.16,.38,0]);
    joint(prefix+'Brow','Head',[side*.045,.397,.055]);
    joint(prefix+'Eye','Head',[side*.045,.361,.060]);
  }
  source.updateMatrixWorld(true);
  let original;source.traverse(node=>{if(node.isMesh)original=node;});
  if(!original)throw new Error('Generated cow surface missing');
  const geometry=original.geometry.clone();geometry.applyMatrix4(original.matrixWorld);
  const position=geometry.attributes.position,skinIndex=new Uint16Array(position.count*4),skinWeight=new Float32Array(position.count*4);
  const vertexKey=xyz=>xyz.map(v=>Math.round(v*1000000)).join(',');
  const authored=armWeights?new Map(armWeights.positions.map((xyz,i)=>[vertexKey(xyz),armWeights.weights[i]])):null;
  const counts=Object.fromEntries(bones.map(bone=>[bone.name,0]));
  const smooth=(a,b,v)=>T.MathUtils.smoothstep(v,a,b);
  for(let i=0;i<position.count;i++){
    const x=position.getX(i),y=position.getY(i),z=position.getZ(i),side=x<0?'Left':'Right';
    const weights=new Map([['Pelvis',1]]);
    const blend=(name,amount)=>{if(amount<=0)return;for(const [key,value] of weights)weights.set(key,value*(1-amount));weights.set(name,(weights.get(name)||0)+amount);};
    blend('Spine',smooth(-.16,-.04,y));blend('Chest',smooth(-.02,.09,y));blend('Neck',smooth(.12,.20,y));blend('Head',smooth(.20,.25,y));
    if(y>.22){
      blend(side+'Ear',smooth(.145,.19,Math.abs(x))*smooth(.32,.37,y)*.9);
      const mouth=Math.max(0,1-(x/.065)**2-((y-.294)/.020)**2)*smooth(.06,.09,z);
      blend('Smile',mouth*.28);
      const brow=Math.max(0,1-((Math.abs(x)-.045)/.033)**2-((y-.397)/.018)**2)*smooth(.02,.045,z);
      blend(side+'Brow',brow*.4);
      const socket=Math.sqrt(((Math.abs(x)-.045)/.025)**2+((y-.361)/.024)**2);
      blend(side+'Eye',(1-smooth(.90,1.05,socket))*smooth(.015,.045,z));
    }else{
      const arm=smooth(.13+(.12-y)*.16,.18+(.12-y)*.16,Math.abs(x))*(1-smooth(.12,.20,y))*(1-smooth(.25,.30,-y));
      if(arm>0){
        blend(side+'Arm',arm);blend(side+'Elbow',arm*smooth(-.02,.05,-y));blend(side+'Wrist',arm*smooth(.085,.13,-y));
      }
      const leg=smooth(.12,.21,-y)*(1-arm);
      blend(side+'UpperLeg',leg);blend(side+'LowerLeg',leg*smooth(.30,.37,-y));
      blend(side+'Foot',leg*smooth(.42,.46,-y));blend(side+'Toe',leg*smooth(.47,.49,-y)*smooth(.015,.06,z));
      blend('Tail',smooth(.025,.07,-z)*smooth(.16,.23,-y)*(1-smooth(.018,.04,Math.abs(x))));
    }
    if(armWeights&&y<.2){
      const row=authored.get(vertexKey([x,y,z]));if(!row)throw new Error('Arm weight topology mismatch');
      const isArm=name=>/Arm|Elbow|Wrist/.test(name);
      const boundary=Math.max(.105,.11+(.10-y)*.3);
      const mask=smooth(boundary,boundary+.025,Math.abs(x))*(1-smooth(.13,.20,y))*(1-smooth(.22,.28,-y));
      const armRows=row.filter(([name])=>isArm(name));
      const totalArm=armRows.reduce((sum,[,weight])=>sum+weight,0)*mask;
      for(const name of [...weights.keys()])if(isArm(name))weights.delete(name);
      const retained=[...weights.values()].reduce((sum,weight)=>sum+weight,0);
      if(retained>.00001){for(const [name,weight] of weights)weights.set(name,weight/retained*(1-totalArm));}
      else {weights.clear();weights.set(y<-.15?side+'UpperLeg':'Chest',1-totalArm);}
      for(const [name,weight] of armRows)weights.set(name,weight*mask);
    }
    const selected=[...weights].filter(([,w])=>w>0).sort((a,b)=>b[1]-a[1]).slice(0,4),total=selected.reduce((sum,[,w])=>sum+w,0);
    selected.forEach(([name,weight],slot)=>{skinIndex[i*4+slot]=bones.indexOf(names.get(name));skinWeight[i*4+slot]=weight/total;if(weight/total>.1)counts[name]++;});
    position.setXYZ(i,x*3,y*3+.25,z*3);
  }
  geometry.setAttribute('skinIndex',new T.BufferAttribute(skinIndex,4));geometry.setAttribute('skinWeight',new T.BufferAttribute(skinWeight,4));geometry.computeBoundingBox();geometry.computeBoundingSphere();
  const material=original.material;material.metalness=0;material.roughness=.72;material.map.userData.mimeType='image/jpeg';
  const body=new T.SkinnedMesh(geometry,material);body.name='CowSurface';body.add(root);scene.add(body);scene.updateMatrixWorld(true);body.bind(new T.Skeleton(bones));
  const frame=new T.MeshStandardMaterial({color:'#493126',roughness:.3,metalness:.1});
  const surface=new T.Mesh(geometry,material),ray=new T.Raycaster();
  const surfaceAt=(x,y)=>{
    ray.set(point([x,y,1]),new T.Vector3(0,0,-1));
    const hit=ray.intersectObject(surface,false)[0];
    if(!hit)throw new Error(`Glasses fitting missed the face at ${x}, ${y}`);
    return hit;
  };
  const front=(x,y)=>surfaceAt(x,y).point.z/3;
  const local=xyz=>point(xyz).sub(absolute.get('Head'));
  const inner=[];
  for(const side of [-1,1]){
    const outline=Array.from({length:40},(_,i)=>{
      const angle=i/40*Math.PI*2,c=Math.cos(angle),s=Math.sin(angle);
      const x=side*(.045+.025*Math.sign(c)*Math.abs(c)**.85),y=.361+.023*Math.sign(s)*Math.abs(s)**.85;
      return [x,y,front(x,y)];
    });
    // Broad curvature follows the cheek and muzzle without copying surface bumps.
    const mean=outline.reduce((sum,p)=>sum+p[2],0)/outline.length;
    const terms=[1,2].flatMap(n=>[Math.cos,Math.sin].map(wave=>({n,wave,value:2*outline.reduce((sum,p,i)=>sum+p[2]*wave(n*i/outline.length*Math.PI*2),0)/outline.length})));
    const fitted=outline.map((_,i)=>mean+terms.reduce((sum,t)=>sum+t.value*t.wave(t.n*i/outline.length*Math.PI*2),0));
    const clearance=Math.max(...outline.map((p,i)=>p[2]-fitted[i]))+.006;
    outline.forEach((p,i)=>{p[2]=fitted[i]+clearance;});
    inner.push(outline[20]);
    const rim=new T.Mesh(new T.TubeGeometry(new T.CatmullRomCurve3(outline.map(local),true),60,.0018*3,6,true),frame);
    rim.name=(side<0?'Left':'Right')+'GlassesRim';names.get('Head').add(rim);
    const outer=outline[0];
    const temple=new T.CatmullRomCurve3([outer,[side*.085,.374,.018],[side*.095,.383,-.025],[side*.098,.372,-.055]].map(local));
    const arm=new T.Mesh(new T.TubeGeometry(temple,20,.0018*3,5,false),frame);
    arm.name=(side<0?'Left':'Right')+'GlassesTemple';names.get('Head').add(arm);
  }
  const bridge=new T.QuadraticBezierCurve3(local(inner[0]),local([0,.365,Math.max(front(0,.365)+.007,(inner[0][2]+inner[1][2])/2)]),local(inner[1]));
  const connector=new T.Mesh(new T.TubeGeometry(bridge,24,.0018*3,6,false),frame);
  connector.name='GlassesBridge';names.get('Head').add(connector);
  const atlas=document.createElement('canvas');atlas.width=material.map.image.width;atlas.height=material.map.image.height;
  const context=atlas.getContext('2d');context.drawImage(material.map.image,0,0);
  const pixels=context.getImageData(0,0,atlas.width,atlas.height).data;
  const lidMaterial=material.clone();lidMaterial.map=null;lidMaterial.vertexColors=true;lidMaterial.side=T.DoubleSide;
  for(const side of [-1,1])for(const upper of [true,false]){
    const prefix=side<0?'Left':'Right',open=[],closed=[],colors=[],indices=[];
    for(let row=0;row<=5;row++)for(let column=0;column<=20;column++){
      const u=column/20*2-1,t=row/5,x=side*.045+u*.022;
      const edge=.361+(upper?1:-1)*.021*Math.sqrt(Math.max(0,1-u*u));
      const y=edge+(.361-edge)*t;
      const relative=xyz=>point(xyz).sub(absolute.get(prefix+'Eye')).toArray();
      open.push(...relative([x,edge+(upper?-1:1)*t*.0001,front(x,edge)+.0045]));
      closed.push(...relative([x,y,front(x,y)+.0045]));
      // Sample skin colors, not UV paths across unrelated islands of the texture atlas.
      const skin=surfaceAt(x,.405).uv;
      const pixel=(Math.min(atlas.height-1,Math.floor(skin.y*atlas.height))*atlas.width+Math.min(atlas.width-1,Math.floor(skin.x*atlas.width)))*4;
      const color=new T.Color().setRGB(pixels[pixel]/255,pixels[pixel+1]/255,pixels[pixel+2]/255,T.SRGBColorSpace);
      color.multiplyScalar(row===5?.45:1);colors.push(...color.toArray());
      if(row<5 && column<20){const a=row*21+column,b=a+21;indices.push(a,b,a+1,a+1,b,b+1);}
    }
    const lidGeometry=new T.BufferGeometry();lidGeometry.setIndex(indices);
    lidGeometry.setAttribute('position',new T.Float32BufferAttribute(closed,3));lidGeometry.computeVertexNormals();
    lidGeometry.setAttribute('position',new T.Float32BufferAttribute(open,3));lidGeometry.setAttribute('color',new T.Float32BufferAttribute(colors,3));
    lidGeometry.morphAttributes.position=[new T.Float32BufferAttribute(closed,3)];
    const lid=new T.Mesh(lidGeometry,lidMaterial);lid.name=prefix+(upper?'Upper':'Lower')+'Lid';names.get(prefix+'Eye').add(lid);
  }
  const axis={x:new T.Vector3(1,0,0),y:new T.Vector3(0,1,0),z:new T.Vector3(0,0,1)};
  const angles=(node,which,values,times)=>{
    const t=[],v=[];
    for(let i=0;i<times.length-1;i++)for(let j=0,steps=Math.max(2,Math.ceil((times[i+1]-times[i])*30));j<steps;j++){
      const a=j/steps,e=a*a*(3-2*a);t.push(times[i]+(times[i+1]-times[i])*a);v.push(...new T.Quaternion().setFromAxisAngle(axis[which],values[i]+(values[i+1]-values[i])*e).toArray());
    }
    t.push(times.at(-1));v.push(...new T.Quaternion().setFromAxisAngle(axis[which],values.at(-1)).toArray());
    return new T.QuaternionKeyframeTrack(node+'.quaternion',t,v);
  };
  const clips=[
    new T.AnimationClip('idle',1.2,[angles('Head','z',[0,0],[0,1.2])]),
    new T.AnimationClip('acknowledge',.8,[angles('Head','x',[0,.11,-.018,0],[0,.28,.57,.8])]),
    new T.AnimationClip('working',2.4,[angles('Head','y',[0,-.07,.045,0],[0,.6,1.65,2.4])]),
    new T.AnimationClip('attention',1.1,[angles('RightArm','z',[0,.55,.48,0],[0,.35,.65,1.1]),angles('Head','z',[0,-.045,0],[0,.5,1.1])]),
    new T.AnimationClip('completed',1,[angles('Head','x',[0,.11,-.025,0],[0,.27,.6,1]),angles('LeftArm','z',[0,-.24,0],[0,.43,1])]),
    new T.AnimationClip('interrupted',.85,[angles('Head','z',[0,-.065,-.04],[0,.4,.85])]),
  ];
  let triangles=0;scene.traverse(node=>{if(node.isMesh)triangles+=(node.geometry.index?.count??node.geometry.attributes.position.count)/3;});
  if(triangles>30000 || counts.RightArm<30 || counts.Head<100 || counts.LeftLowerLeg<30)throw new Error('Cow rig or delivery budget is incomplete');
  scene.userData.rigVersion=2;
  return {scene,clips,triangles,counts,body,bones,names,absolute,point};
}
