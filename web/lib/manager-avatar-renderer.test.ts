import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { Bone, BufferGeometry, Mesh, MeshStandardMaterial, Quaternion, Vector3, Skeleton, SkinnedMesh, Texture, TextureLoader, type OrthographicCamera, type Scene } from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mountAvatar } from './manager-avatar-renderer';

const { render, dispose, rendererFailure } = vi.hoisted(() => ({ render: vi.fn(), dispose: vi.fn(), rendererFailure: { current: false } }));
vi.mock('three', async original => ({
  ...await original<typeof import('three')>(),
  WebGLRenderer: class {
    constructor() { if (rendererFailure.current) throw new Error('Renderer unavailable'); }
    render = render; dispose = dispose;
    setPixelRatio() {} setSize() {} forceContextLoss() {}
  },
}));
const frames = new Map<number, FrameRequestCallback>();
let sequence = 0;
const step = (time: number) => {
  const callbacks = [...frames.values()]; frames.clear(); callbacks.forEach(callback => callback(time));
};
const object = (name: string) => (render.mock.lastCall![0] as Scene).getObjectByName(name)!;
beforeEach(() => {
  rendererFailure.current = false;
  const bytes = readFileSync('public/manager-avatar/manager-v7.glb');
  vi.stubGlobal('self',globalThis);
  // Node verifies the real rig; actual JPEG decoding and GPU upload run in browser checks.
  vi.spyOn(TextureLoader.prototype,'load').mockImplementation((_url,onLoad)=>{
    const texture=new Texture<HTMLImageElement>();queueMicrotask(()=>onLoad?.(texture));return texture;
  });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) }));
  vi.stubGlobal('window', { devicePixelRatio: 1 });
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { frames.set(++sequence, callback); return sequence; });
  vi.stubGlobal('cancelAnimationFrame', (id: number) => frames.delete(id));
});

const base=()=>({scope:'store:chat',state:'idle' as const,event:'',motion:'rest' as const,motionEvent:'',caseKey:'case',expiresAt:Date.now()+30_000});
const canvas=()=>({clientWidth:256,clientHeight:256,dataset:{}} as unknown as HTMLCanvasElement);
it('continues from the visible pose when an authored contact is interrupted',async()=>{
  const avatar=await mountAvatar(canvas(),new AbortController().signal);
  avatar!.observe(base());avatar!.preview('AC03',.5);
  const before=object('RightArm').quaternion.clone();
  expect(before.angleTo(new Quaternion())).toBeGreaterThan(.1);
  avatar!.observe({...base(),state:'attention',event:'question'});step(0);
  expect(object('RightArm').quaternion.angleTo(before)).toBeLessThan(.001);
  step(100);step(240);
  expect(object('RightArm').quaternion.angleTo(before)).toBeGreaterThan(.01);
  avatar!.dispose();expect(frames.size).toBe(0);
});
it('connects receipt, waiting, reply and verified completion without replaying history',async()=>{
  vi.spyOn(Math,'random').mockReturnValue(.5);
  const target=canvas(),avatar=await mountAvatar(target,new AbortController().signal);
  avatar!.observe({...base(),state:'completed',event:'old',motion:'reply',motionEvent:'old'});step(0);
  expect(target.dataset.gesture).toBe('completed');
  avatar!.observe({...base(),state:'acknowledge',event:'new',receiptKey:'receipt'});step(40);
  expect(target.dataset.gesture).toMatch(/^AC/);
  avatar!.observe({...base(),state:'working',motion:'waiting',motionEvent:'new'});step(80);
  expect(target.dataset.gesture).toBe('PR02');
  avatar!.observe({...base(),state:'working',motion:'reply',motionEvent:'answer'});step(120);
  expect(target.dataset.gesture).toBe('EX02');
  avatar!.observe({...base(),state:'completed',event:'case:2'});step(160);
  expect(target.dataset.gesture).toMatch(/^CO/);
  for(let t=200;t<=3000;t+=40)step(t);
  expect(target.dataset.gesture).toBe('completed');
  avatar!.observe({...base(),state:'completed',event:'case:2'});step(3040);
  expect(target.dataset.gesture).toBe('completed');avatar!.dispose();
});
it('varies explicit greetings and returns skin, face and props to their base pose',async()=>{
  vi.spyOn(Math,'random').mockReturnValue(.5);
  const target=canvas(),avatar=await mountAvatar(target,new AbortController().signal);
  avatar!.observe(base());step(0);
  const kinds:string[]=[];let time=0;
  for(let tap=0;tap<6;tap++){
    avatar!.greet();step(time+=40);kinds.push(target.dataset.gesture!);
    for(let i=0;i<65;i++)step(time+=40);
    expect(object('RightArm').quaternion.angleTo(new Quaternion())).toBeLessThan(.001);
    expect((object('CowFace') as Mesh).morphTargetInfluences!.every(v=>v<.001)).toBe(true);
    expect(object('Notebook').visible).toBe(false);expect(frames.size).toBe(1);
  }
  expect(new Set(kinds.slice(0,4)).size).toBe(4);
  expect(kinds.every((kind,i)=>kind!==kinds[i-1])).toBe(true);avatar!.dispose();
});
it('uses one paced loop for breathing, blinking, gait and hiding',async()=>{
  vi.spyOn(Math,'random').mockReturnValue(.5);
  const target=canvas(),avatar=await mountAvatar(target,new AbortController().signal);
  avatar!.observe(base());step(0);
  let maxLid=0,minBreath=1,maxBreath=1;
  const initial=render.mock.calls.length;
  for(let frame=1;frame<=1200;frame++){
    step(frame*1000/120);expect(frames.size).toBe(1);
    maxLid=Math.max(maxLid,(object('LeftUpperLid') as Mesh).morphTargetInfluences![0]);
    minBreath=Math.min(minBreath,object('Manager').parent!.scale.y);maxBreath=Math.max(maxBreath,object('Manager').parent!.scale.y);
  }
  expect(maxLid).toBeGreaterThan(.85);expect(maxBreath-minBreath).toBeGreaterThan(.007);
  expect(render.mock.calls.length-initial).toBeLessThanOrEqual(302);
  avatar!.walk(1);let swing=0;const footStart=object('LeftFoot').getWorldPosition(new Vector3());
  for(let t=10_040;t<=13_000;t+=40){step(t);swing=Math.max(swing,object('LeftFoot').getWorldPosition(new Vector3()).distanceTo(footStart));}
  expect(target.dataset.gesture).toBe('MV03');expect(swing).toBeGreaterThan(.1);
  avatar!.walk(0);for(let t=13_040;t<=14_000;t+=40)step(t);
  expect(Math.abs(object('LeftUpperLeg').rotation.x)).toBeLessThan(.001);
  avatar!.context({visible:false});expect(frames.size).toBe(0);avatar!.dispose();
});
it('drops held props on a scope switch and exports a static poster without a render loop',async()=>{
  const avatar=await mountAvatar(canvas(),new AbortController().signal);
  avatar!.observe(base());avatar!.preview('RV03',.5);
  expect(object('Notebook').visible).toBe(true);
  avatar!.observe({...base(),scope:'other:chat'});
  expect(object('Notebook').visible).toBe(false);
  avatar!.pose('idle',false,false);for(let t=0;t<=2000;t+=40)step(t);
  expect(frames.size).toBe(0);avatar!.dispose();
});
it('keeps the feet gathered only while dragging and releases them after landing',async()=>{
  const avatar=await mountAvatar(canvas(),new AbortController().signal);avatar!.observe(base());step(0);
  avatar!.context({dragging:true});for(let t=40;t<=2000;t+=40)step(t);
  const tucked=object('LeftUpperLeg').quaternion.clone();
  expect(tucked.angleTo(new Quaternion())).toBeGreaterThan(.01);
  for(let t=2040;t<=4000;t+=40)step(t);
  expect(object('LeftUpperLeg').quaternion.angleTo(tucked)).toBeLessThan(.001);
  avatar!.context({dragging:false});for(let t=4040;t<=5500;t+=40)step(t);
  expect(object('LeftUpperLeg').quaternion.angleTo(new Quaternion())).toBeLessThan(.001);avatar!.dispose();
});
afterEach(() => { frames.clear(); vi.unstubAllGlobals(); vi.clearAllMocks(); vi.restoreAllMocks(); });

it('frames the face in the same renderer without magnifying a low-resolution full-body canvas',async()=>{
  const avatar=await mountAvatar({clientWidth:80,clientHeight:80} as HTMLCanvasElement,new AbortController().signal);
  const scene=render.mock.lastCall![0];avatar!.frame(false);
  const camera=render.mock.lastCall![1] as OrthographicCamera;
  expect(camera.top).toBe(.66);expect(camera.position.y).toBe(1.34);
  avatar!.frame(true);expect(camera.top).toBe(1.65);expect(camera.position.y).toBe(.35);
  expect(render.mock.lastCall![0]).toBe(scene);expect(frames.size).toBe(0);avatar!.dispose();
});
it('updates the portrait camera while the portal is temporarily hidden',async()=>{
  const target={clientWidth:80,clientHeight:80} as HTMLCanvasElement;
  const avatar=await mountAvatar(target,new AbortController().signal);
  const camera=render.mock.lastCall![1] as OrthographicCamera;
  Object.assign(target,{clientWidth:0,clientHeight:0});avatar!.frame(false);
  expect(camera.top).toBe(.66);expect(camera.position.y).toBe(1.34);
  avatar!.dispose();
});

it.each(['dispose', 'abort', 'invalid rig', 'missing clip', 'missing eyelid', 'missing face', 'missing prop', 'missing ownership', 'renderer failure'] as const)('releases shared model resources once after %s', async outcome => {
  const gltf = await new GLTFLoader().parseAsync(await (await fetch('/avatar-fixture')).arrayBuffer(), '');
  class Bitmap { close = vi.fn(); }
  vi.stubGlobal('ImageBitmap', Bitmap);
  const bitmap = new Bitmap();
  const texture = new Texture(bitmap), secondTexture = new Texture(bitmap);
  const material = new MeshStandardMaterial({ map: texture, normalMap: texture });
  const secondMaterial = new MeshStandardMaterial({ map: secondTexture });
  const geometry = new BufferGeometry(), skeleton = new Skeleton([new Bone()]);
  skeleton.computeBoneTexture();
  const first = new SkinnedMesh(geometry, [material, secondMaterial, material]);
  const second = new SkinnedMesh(geometry, material);
  first.skeleton = skeleton; second.skeleton = skeleton;
  gltf.scene.add(first, second);
  const releases = [geometry, material, secondMaterial, texture, secondTexture, skeleton, skeleton.boneTexture!]
    .map(resource => vi.spyOn(resource, 'dispose'));
  const abort = new AbortController();
  vi.spyOn(GLTFLoader.prototype, 'parseAsync').mockImplementation(async () => {
    if (outcome === 'abort') abort.abort();
    return gltf;
  });
  if (outcome === 'invalid rig') gltf.scene.getObjectByName('Head')!.removeFromParent();
  if (outcome === 'missing clip') gltf.animations.pop();
  if (outcome === 'missing eyelid') gltf.scene.getObjectByName('LeftUpperLid')!.removeFromParent();
  if (outcome === 'missing face') (gltf.scene.getObjectByName('CowFace') as Mesh).morphTargetInfluences=[];
  if (outcome === 'missing prop') gltf.scene.getObjectByName('Pen')!.removeFromParent();
  if (outcome === 'missing ownership') delete gltf.scene.userData.motionMetadata;
  rendererFailure.current = outcome === 'renderer failure';
  const mounting = mountAvatar({ clientWidth: 256, clientHeight: 256 } as HTMLCanvasElement, abort.signal);
  if (outcome === 'dispose') {
    const avatar = await mounting;
    avatar!.dispose(); avatar!.dispose();
  } else if (outcome === 'abort') await expect(mounting).resolves.toBeNull();
  else await expect(mounting).rejects.toThrow(outcome==='renderer failure'?'Renderer unavailable':'Avatar expression rig unavailable');
  for (const release of releases) expect(release).toHaveBeenCalledTimes(1);
  expect(bitmap.close).toHaveBeenCalledTimes(1);
  expect(skeleton.boneTexture).toBeNull();
  expect(dispose).toHaveBeenCalledTimes(outcome === 'dispose' ? 1 : 0);
  expect(frames.size).toBe(0);
});


it('walks upward with turning and distance-driven feet, without floating or marching at rest',async()=>{
  let y=400;const target={...canvas(),getBoundingClientRect:()=>({left:200,top:y,height:80})} as HTMLCanvasElement;
  const avatar=await mountAvatar(target,new AbortController().signal);avatar!.observe(base());step(0);avatar!.walk(0,-1);
  for(let t=40;t<=1200;t+=40)step(t);
  expect(target.dataset.gesture).toBe('MV03');
  expect(Math.abs(object('Manager').parent!.rotation.y)).toBeGreaterThan(2.5);
  const before=object('LeftUpperLeg').quaternion.clone();
  for(let t=1240;t<=1440;t+=40){y-=1;step(t);}
  expect(object('LeftUpperLeg').quaternion.angleTo(before)).toBeGreaterThan(.02);
  const stopped=object('LeftUpperLeg').quaternion.clone();
  for(let t=1480;t<=1840;t+=40)step(t);
  expect(object('LeftUpperLeg').quaternion.angleTo(stopped)).toBeLessThan(.001);
  avatar!.dispose();
});
