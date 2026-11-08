/** Package the locally generated, textured cow with the application's animation rig. */
import { chromium } from '@playwright/test';
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
const require=createRequire(import.meta.url),three=dirname(dirname(require.resolve('three')));
const web=fileURLToPath(new URL('../',import.meta.url));
const source=join(web,'../docs/design/assets/manager-cow-20261024/cow-web-surface-v7.glb');
const browser=await chromium.launch({headless:true});
try{
  const page=await browser.newPage();
  await page.route('http://cow-build.local/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/weights.json')return route.fulfill({contentType:'application/json',body:await readFile(join(web,'../docs/design/assets/manager-cow-20261024/cow-arm-weights-v7.json'))});
    if(path==='/source.glb')return route.fulfill({body:await readFile(source)});
    if(path==='/motions.js')return route.fulfill({contentType:'text/javascript',body:await readFile(new URL('./manager-avatar-motions.mjs',import.meta.url))});
    if(path==='/catalog.json')return route.fulfill({contentType:'application/json',body:await readFile(join(web,'lib/manager-motion-catalog.json'))});
    if(path==='/rig.js')return route.fulfill({contentType:'text/javascript',body:await readFile(new URL('./manager-avatar-rig.mjs',import.meta.url))});
    if(path.startsWith('/three/'))return route.fulfill({contentType:'text/javascript',body:await readFile(join(three,path.slice(7)))});
    return route.fulfill({contentType:'text/html',body:`<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module">
import{GLTFLoader}from'three/addons/loaders/GLTFLoader.js';import{GLTFExporter}from'three/addons/exporters/GLTFExporter.js';import{createCowRig}from'/rig.js';import{createManagerMotions}from'/motions.js';
const source=(await new GLTFLoader().loadAsync('/source.glb')).scene;const catalog=await(await fetch('/catalog.json')).json();const rig=createManagerMotions(createCowRig(source,await(await fetch('/weights.json')).json()),catalog);const buffer=await new GLTFExporter().parseAsync(rig.scene,{binary:true,animations:rig.clips,maxTextureSize:1024});
let binary='';for(const byte of new Uint8Array(buffer))binary+=String.fromCharCode(byte);window.result={base64:btoa(binary),triangles:rig.triangles,weights:rig.counts,clips:rig.clips.map(c=>({name:c.name,duration:c.duration,loop:c.name==='MV03'}))};document.body.dataset.ready='true';
</script>`});
  });
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('http://cow-build.local/');
  try{await page.locator('body[data-ready="true"]').waitFor({state:'attached',timeout:120000});}catch(error){throw new Error(errors.join('\n')||error.message);}
  const result=await page.evaluate(()=>window.result),bytes=Buffer.from(result.base64,'base64');
  if(bytes.length>2_000_000)throw new Error('Cow exceeds the 2MB delivery budget');
  await writeFile(join(web,'public/manager-avatar/manager-v7.glb'),bytes);
  const metadata={version:7,rigVersion:2,character:'MyPAISO cow manager',source:'web/scripts/build-manager-avatar.mjs',geometry:'microsoft/TRELLIS-image-large generated locally on RTX 4070 Laptop 8GB; simplified and bound to joints',appearance:'Approved Imagegen design; front/back material painting; face-bound eye deformation and surface-fitted 3D glasses',license:'TRELLIS model/code MIT; project-generated character art and authored rig',source_sha256:createHash('sha256').update(await readFile(source)).digest('hex'),bytes:bytes.length,triangles:result.triangles,sha256:createHash('sha256').update(bytes).digest('hex'),texture:{width:1024,height:1024,format:'JPEG'},weighted_vertices:result.weights,clips:result.clips,camera:{position:[0,.35,6],target:[0,.25,0],orthographicHeight:3.3}};
  await writeFile(join(web,'public/manager-avatar/manager-v7.json'),JSON.stringify(metadata,null,2));
  console.log(JSON.stringify({bytes:bytes.length,triangles:result.triangles,weights:result.weights}));
}finally{await browser.close();}
