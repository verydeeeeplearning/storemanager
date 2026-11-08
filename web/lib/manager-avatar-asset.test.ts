import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { AnimationMixer, Mesh, Raycaster, SkinnedMesh, Texture, TextureLoader, Triangle, Vector3 } from 'three';
beforeEach(()=>{
  vi.stubGlobal('self',globalThis);
  vi.spyOn(TextureLoader.prototype,'load').mockImplementation((_url,onLoad)=>{
    const texture=new Texture<HTMLImageElement>();queueMicrotask(()=>onLoad?.(texture));return texture;
  });
});
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});
it('loads the authored binary model and drives all six clips within the delivery budget',async()=>{
  const bytes=readFileSync('public/manager-avatar/manager-v7.glb');
  const gltf=await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
  expect(bytes.length).toBeLessThan(2_000_000);
  const metadata=JSON.parse(readFileSync('public/manager-avatar/manager-v7.json','utf8'));
  expect(metadata.sha256).toBe(createHash('sha256').update(bytes).digest('hex'));
  expect(metadata.triangles).toBeLessThanOrEqual(30000);
  expect(metadata.texture).toEqual({width:1024,height:1024,format:'JPEG'});
  const document=JSON.parse(bytes.subarray(20,20+bytes.readUInt32LE(12)).toString('utf8'));
  expect(document.images[0].mimeType).toBe('image/jpeg');
  expect(document.skins).toHaveLength(2);
  expect(gltf.animations.slice(0,6).map(clip=>clip.name)).toEqual(['idle','acknowledge','working','attention','completed','interrupted']);
  expect(gltf.scene.getObjectByName('RightArm')).toBeTruthy();
  expect(gltf.scene.getObjectByName('Smile')).toBeTruthy();
  for(const name of ['LeftEar','RightEar','LeftBrow','RightBrow','Tail'])expect(gltf.scene.getObjectByName(name)).toBeTruthy();
  const mixer=new AnimationMixer(gltf.scene);
  const body=gltf.scene.getObjectByName('CowSurface') as SkinnedMesh;
  expect(body.isSkinnedMesh).toBe(true);
  for(const name of ['LeftEye','RightEye']){
    const eye=body.skeleton.bones.find(bone=>bone.name===name);
    expect(eye,`${name} must animate the face instead of an overlaid eyeball`).toBeTruthy();
  }
  const weights=body.geometry.getAttribute('skinWeight'),joints=body.geometry.getAttribute('skinIndex');
  const arm=body.skeleton.bones.findIndex(bone=>bone.name==='RightArm');
  let moving=-1;
  for(let i=0;i<weights.count;i++){
    expect(weights.getX(i)+weights.getY(i)+weights.getZ(i)+weights.getW(i)).toBeCloseTo(1,4);
    if(joints.getX(i)===arm && weights.getX(i)>.5)moving=i;
  }
  expect(moving).toBeGreaterThan(-1);
  for(const clip of gltf.animations)for(const track of clip.tracks)expect(gltf.scene.getObjectByName(track.name.split('.')[0])).toBeTruthy();
  gltf.scene.updateMatrixWorld(true);body.skeleton.update();
  const ray=new Raycaster(),vertex=new Vector3();
  // The bind pose uses the same vertices; avoid reskinning the whole cow for every ray.
  const faceMesh=gltf.scene.getObjectByName('CowFace') as SkinnedMesh;
  const surface=new Mesh(faceMesh.geometry,faceMesh.material);surface.matrixWorld.copy(faceMesh.matrixWorld);
  const triangle=new Triangle(),closest=new Vector3(),facePoints=faceMesh.geometry.getAttribute('position'),faceIndices=faceMesh.geometry.index!;
  let checked=0;
  for(const name of ['LeftGlassesRim','RightGlassesRim','GlassesBridge']){
    const frame=gltf.scene.getObjectByName(name) as Mesh;
    expect(frame,`${name} must be inspectable`).toBeTruthy();
    expect(frame.parent?.name).toBe('Head');
    const points=frame.geometry.getAttribute('position');
    for(let i=0;i<points.count;i+=6){
      vertex.fromBufferAttribute(points,i).applyMatrix4(frame.matrixWorld);
      ray.set(new Vector3(vertex.x,vertex.y,6),new Vector3(0,0,-1));
      const face=ray.intersectObject(surface,false)[0];
      if(face){
        expect(vertex.z-face.point.z,`${name} intersects the face`).toBeGreaterThan(.002);
        checked++;
      }
      if(i%48===0){
        let distance=Infinity;
        for(let j=0;j<faceIndices.count;j+=3){
          triangle.a.fromBufferAttribute(facePoints,faceIndices.getX(j)).applyMatrix4(surface.matrixWorld);
          triangle.b.fromBufferAttribute(facePoints,faceIndices.getX(j+1)).applyMatrix4(surface.matrixWorld);
          triangle.c.fromBufferAttribute(facePoints,faceIndices.getX(j+2)).applyMatrix4(surface.matrixWorld);
          triangle.closestPointToPoint(vertex,closest);distance=Math.min(distance,closest.distanceTo(vertex));
        }
        expect(distance,`${name} floats away from the face`).toBeLessThan(.045);
      }
    }
  }
  expect(checked).toBeGreaterThan(50);
  const eye=body.skeleton.bones.find(bone=>bone.name==='LeftEye')!;
  const eyeIndex=body.skeleton.bones.indexOf(eye);
  const eyePosition=eye.getWorldPosition(new Vector3());
  let eyeVertex=-1,eyeDistance=0;
  const eyeWeights=faceMesh.geometry.getAttribute('skinWeight'),eyeJoints=faceMesh.geometry.getAttribute('skinIndex');
  for(let i=0;i<eyeWeights.count;i++){
    if(eyeJoints.getX(i)!==eyeIndex || eyeWeights.getX(i)<.95)continue;
    const distance=Math.abs(faceMesh.getVertexPosition(i,new Vector3()).y-eyePosition.y);
    if(distance>eyeDistance){eyeDistance=distance;eyeVertex=i;}
  }
  expect(eyeVertex).toBeGreaterThan(-1);
  expect(eyeDistance).toBeGreaterThan(.015);
  const eyeRest=faceMesh.getVertexPosition(eyeVertex,new Vector3());
  eye.rotation.y=.025;gltf.scene.updateMatrixWorld(true);body.skeleton.update();
  expect(faceMesh.getVertexPosition(eyeVertex,new Vector3()).distanceTo(eyeRest)).toBeGreaterThan(.0001);
  eye.rotation.y=0;gltf.scene.updateMatrixWorld(true);body.skeleton.update();
  for(const side of ['Left','Right'])for(const kind of ['Upper','Lower']){
    const lid=gltf.scene.getObjectByName(`${side}${kind}Lid`) as Mesh;
    expect(lid.parent?.name).toBe(`${side}Eye`);
    expect(lid.morphTargetInfluences).toHaveLength(1);
    const open=lid.getVertexPosition(115,new Vector3());
    lid.morphTargetInfluences![0]=1;
    const closed=lid.getVertexPosition(115,new Vector3());
    expect((closed.y-open.y)*(kind==='Upper'?-1:1)).toBeGreaterThan(.04);
    lid.morphTargetInfluences![0]=0;
    expect(lid.getVertexPosition(115,new Vector3()).distanceTo(open)).toBeLessThan(.0001);
  }
  const rest=body.getVertexPosition(moving,new Vector3());
  mixer.clipAction(gltf.animations.find(clip=>clip.name==='attention')!).play();mixer.update(.35);
  gltf.scene.updateMatrixWorld(true);body.skeleton.update();
  expect(body.getVertexPosition(moving,new Vector3()).distanceTo(rest)).toBeGreaterThan(.02);
  mixer.stopAllAction();gltf.scene.updateMatrixWorld(true);body.skeleton.update();
  expect(body.getVertexPosition(moving,new Vector3()).distanceTo(rest)).toBeLessThan(.0001);
  const head=gltf.scene.getObjectByName('Head')!;
  const before=head.quaternion.clone();
  mixer.clipAction(gltf.animations[1]).play();mixer.update(.22);
  expect(head.quaternion.equals(before)).toBe(false);
  mixer.stopAllAction();mixer.uncacheRoot(gltf.scene);
});
