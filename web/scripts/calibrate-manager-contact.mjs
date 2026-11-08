/** Geometry-only authoring check. Texture decoding is not used for contact measurements. */
import {readFile,writeFile} from 'node:fs/promises';
import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {CCDIKSolver} from 'three/addons/animation/CCDIKSolver.js';
globalThis.self=globalThis;
T.TextureLoader.prototype.load=function(_url,done){const texture=new T.Texture();queueMicrotask(()=>done(texture));return texture;};
const bytes=await readFile(new URL('../public/manager-avatar/manager-v7.glb',import.meta.url));
const asset=await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
const scene=asset.scene,body=scene.getObjectByName('CowSurface'),face=scene.getObjectByName('CowFace');
const original=body.skeleton,bones=original.bones,rest=bones.map(b=>({p:b.position.clone(),q:b.quaternion.clone()}));
const helper=new T.Bone();scene.getObjectByName('Manager').add(helper);body.skeleton=new T.Skeleton([...bones,helper],[...original.boneInverses,new T.Matrix4()]);
const index=name=>bones.findIndex(b=>b.name===name),wrist=bones[index('RightWrist')],arm=bones[index('RightArm')],elbow=bones[index('RightElbow')];
scene.getObjectByName('Head').rotation.x=.025;scene.updateMatrixWorld(true);face.skeleton.update();
const geometry=face.geometry.clone(),positions=geometry.attributes.position;
for(let i=0;i<positions.count;i++){const p=face.getVertexPosition(i,new T.Vector3());positions.setXYZ(i,p.x,p.y,p.z);}
geometry.computeBoundingBox();geometry.computeBoundingSphere();const surface=new T.Mesh(geometry,face.material),ray=new T.Raycaster();
const glasses=['RightGlassesRim','RightGlassesTemple','GlassesBridge'].flatMap(name=>{const mesh=scene.getObjectByName(name),p=mesh.geometry.attributes.position;return Array.from({length:p.count},(_,i)=>new T.Vector3().fromBufferAttribute(p,i).applyMatrix4(mesh.matrixWorld));});
const weights=body.geometry.attributes.skinWeight,joints=body.geometry.attributes.skinIndex,hand=[];
for(let i=0;i<weights.count;i++)if(joints.getX(i)===index('RightWrist')&&weights.getX(i)>.8)hand.push(i);
const solver=new CCDIKSolver(body,[]);let best,attempts=0;
for(const x of [.105,.125,.145])for(const y of [.28,.31,.34])for(const z of [.11,.13,.15])for(const rx of [-.7,0,.7])for(const rz of [-.6,0,.6]){
  bones.forEach((bone,i)=>{bone.position.copy(rest[i].p);bone.quaternion.copy(rest[i].q);});
  scene.getObjectByName('Head').rotation.x=.025;elbow.rotation.x=-.35;
  helper.position.set(x*3,y*3+.25,z*3);scene.updateMatrixWorld(true);
  solver.updateOne({target:bones.length,effector:index('RightWrist'),links:[{index:index('RightElbow'),rotationMin:new T.Vector3(-2.7,-.4,-2.5),rotationMax:new T.Vector3(.2,.4,2.5)},{index:index('RightArm')}],iteration:64,maxAngle:.18});
  wrist.rotation.set(rx,0,rz);scene.updateMatrixWorld(true);body.skeleton.update();
  let clearance=Infinity,distance=Infinity,overlap=0;
  for(const i of hand){
    const p=body.getVertexPosition(i,new T.Vector3());
    for(const g of glasses)distance=Math.min(distance,p.distanceTo(g));
    ray.set(new T.Vector3(p.x,p.y,3),new T.Vector3(0,0,-1));const hit=ray.intersectObject(surface,false)[0];
    if(hit){clearance=Math.min(clearance,p.z-hit.point.z);overlap++;}
  }
  attempts++;
  const score=distance+.01*(Math.abs(rx)+Math.abs(rz));
  if(clearance>.002&&distance<.045&&(!best||score<best.score))best={xyz:[x,y,z],rotation:[rx,0,rz],clearance,distance,score};
}
if(!best)throw new Error('No collision-free glasses contact pose found');
await writeFile(new URL('../../tmp/motion-contact-calibration.json',import.meta.url),JSON.stringify({attempts,best},null,2));
console.log(JSON.stringify({attempts,best}));
