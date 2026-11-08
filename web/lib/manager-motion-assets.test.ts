import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {afterAll,beforeAll,expect,it,vi} from 'vitest';
import * as T from 'three';
import {GLTFLoader,type GLTF} from 'three/addons/loaders/GLTFLoader.js';
import catalog from './manager-motion-catalog.json';

let asset:GLTF;
beforeAll(async()=>{
  vi.stubGlobal('self',globalThis);
  vi.spyOn(T.TextureLoader.prototype,'load').mockImplementation((_url,done)=>{const texture=new T.Texture<HTMLImageElement>();queueMicrotask(()=>done?.(texture));return texture;});
  const bytes=readFileSync('public/manager-avatar/manager-v7.glb');
  asset=await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
});
afterAll(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});
const update=()=>{asset.scene.updateMatrixWorld(true);asset.scene.traverse(node=>{if(node instanceof T.SkinnedMesh)node.skeleton.update();});};
it('does not pull the thighs into arm gestures',()=>{
  const body=asset.scene.getObjectByName('CowSurface') as T.SkinnedMesh,positions=body.geometry.attributes.position;
  const lower:number[]=[];
  for(let i=0;i<positions.count;i++)if((positions.getY(i)-.25)/3<-.20&&Math.abs(positions.getX(i))/3<.19)lower.push(i);
  expect(lower.length).toBeGreaterThan(100);
  update();const rest=lower.map(i=>body.getVertexPosition(i,new T.Vector3()).clone());
  const mixer=new T.AnimationMixer(asset.scene);
  for(const id of ['AC03','EX01','CO02','RE01']){
    const clip=asset.animations.find(c=>c.name===id)!;mixer.clipAction(clip).play();mixer.update(clip.duration*.5);update();
    expect(Math.max(...lower.map((i,n)=>body.getVertexPosition(i,new T.Vector3()).distanceTo(rest[n]))),id).toBeLessThan(.005);
    mixer.stopAllAction();update();
  }
  mixer.uncacheRoot(asset.scene);
});

it('ships the 48 authored actions with a complete rig, correct target names and a lightweight bundle',()=>{
  const bytes=readFileSync('public/manager-avatar/manager-v7.glb'),metadata=JSON.parse(readFileSync('public/manager-avatar/manager-v7.json','utf8'));
  expect(bytes.length).toBeLessThan(2_000_000);expect(metadata.triangles).toBeLessThanOrEqual(30000);
  expect(metadata.sha256).toBe(createHash('sha256').update(bytes).digest('hex'));
  expect(asset.scene.userData.rigVersion).toBe(2);
  expect(new Set(catalog.motions.map(m=>m.id)).size).toBe(48);
  for(const motion of catalog.motions){
    const clip=asset.animations.find(c=>c.name===motion.id)!;
    expect(clip, motion.id).toBeTruthy();expect(clip.tracks.length).toBeGreaterThan(0);
    for(const track of clip.tracks){
      expect(asset.scene.getObjectByName(track.name.split('.')[0]),track.name).toBeTruthy();
      expect([...track.values].every(Number.isFinite)).toBe(true);
    }
  }
  const body=asset.scene.getObjectByName('CowSurface') as T.SkinnedMesh;
  expect(body.skeleton.bones.length).toBeLessThanOrEqual(32);
  for(const side of ['Left','Right']){
    expect(asset.scene.getObjectByName(side+'Foot')?.parent?.name).toBe(side+'LowerLeg');
    expect(asset.scene.getObjectByName(side+'Toe')?.parent?.name).toBe(side+'Foot');
  }
});

it('moves actual skin, eyelids or props for every action and restores the bind pose',()=>{
  const meshes:T.Mesh[]=[];asset.scene.traverse(node=>{if(node instanceof T.Mesh)meshes.push(node);});
  const samples=meshes.flatMap(mesh=>{
    const count=mesh.geometry.attributes.position.count;
    return Array.from({length:Math.min(80,count)},(_,i)=>({mesh,index:Math.floor(i*count/Math.min(80,count))}));
  });
  update();
  const rest=samples.map(({mesh,index})=>mesh.getVertexPosition(index,new T.Vector3()).applyMatrix4(mesh.matrixWorld));
  const mixer=new T.AnimationMixer(asset.scene);
  for(const motion of catalog.motions){
    const clip=asset.animations.find(c=>c.name===motion.id)!;mixer.clipAction(clip).play();mixer.update(clip.duration*.45);update();
    const displacement=samples.map(({mesh,index},i)=>mesh.getVertexPosition(index,new T.Vector3()).applyMatrix4(mesh.matrixWorld).distanceTo(rest[i]));
    expect(Math.max(...displacement),motion.id).toBeGreaterThan(.0005);
    expect(Math.max(...displacement),motion.id).toBeLessThan(4);
    mixer.stopAllAction();update();
    expect(Math.max(...samples.map(({mesh,index},i)=>mesh.getVertexPosition(index,new T.Vector3()).applyMatrix4(mesh.matrixWorld).distanceTo(rest[i]))),motion.id).toBeLessThan(.0001);
  }
});

it('plants the stance foot rather than letting it sink or float while walking',()=>{
  const clip=asset.animations.find(c=>c.name==='MV03')!,mixer=new T.AnimationMixer(asset.scene);
  for(const fraction of [.08,.18,.32,.42,.58,.68,.82,.92]){
    mixer.stopAllAction();mixer.clipAction(clip).play();mixer.update(clip.duration*fraction);update();
    const side=fraction<.5?'Left':'Right',foot=asset.scene.getObjectByName(side+'Foot')!;
    expect(Math.abs(foot.getWorldPosition(new T.Vector3()).y-(-.455*3+.25)),side).toBeLessThan(.015);
  }
  mixer.stopAllAction();update();
});

it('keeps the glasses-adjusting hand in front of the face and close to its frame',()=>{
  const clip=asset.animations.find(c=>c.name==='AC03')!,mixer=new T.AnimationMixer(asset.scene);mixer.clipAction(clip).play();mixer.update(clip.duration*.5);update();
  const body=asset.scene.getObjectByName('CowSurface') as T.SkinnedMesh,face=asset.scene.getObjectByName('CowFace') as T.SkinnedMesh;
  const geometry=face.geometry.clone(),points=geometry.getAttribute('position');
  for(let i=0;i<points.count;i++){const p=face.getVertexPosition(i,new T.Vector3());points.setXYZ(i,p.x,p.y,p.z);}
  geometry.computeBoundingBox();geometry.computeBoundingSphere();
  const surface=new T.Mesh(geometry,face.material),ray=new T.Raycaster();
  const wrist=body.skeleton.bones.findIndex(b=>b.name==='RightWrist'),weights=body.geometry.attributes.skinWeight,joints=body.geometry.attributes.skinIndex;
  const frames= ['RightGlassesRim','RightGlassesTemple','GlassesBridge'].flatMap(name=>{
    const mesh=asset.scene.getObjectByName(name) as T.Mesh,p=mesh.geometry.attributes.position;
    return Array.from({length:p.count},(_,i)=>new T.Vector3().fromBufferAttribute(p,i).applyMatrix4(mesh.matrixWorld));
  });
  let closest=Infinity,overlap=0,clearance=Infinity;
  for(let i=0;i<weights.count;i++)if(joints.getX(i)===wrist&&weights.getX(i)>.8){
    const p=body.getVertexPosition(i,new T.Vector3());
    closest=Math.min(closest,...frames.map(frame=>frame.distanceTo(p)));
    ray.set(new T.Vector3(p.x,p.y,3),new T.Vector3(0,0,-1));const hit=ray.intersectObject(surface,false)[0];
    if(hit){clearance=Math.min(clearance,p.z-hit.point.z);overlap++;}
  }
  expect(clearance,'hand penetrates the face').toBeGreaterThan(-.003);
  expect(overlap).toBeGreaterThan(0);expect(closest).toBeLessThan(.045);
  geometry.dispose();mixer.stopAllAction();update();
});
