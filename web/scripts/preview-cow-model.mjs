/** Offline visual inspection of the actual candidate mesh; no product APIs. */
import { chromium } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join, resolve } from 'node:path';
const require=createRequire(import.meta.url),three=dirname(dirname(require.resolve('three')));
const folder=resolve('tmp/cow-local-3d');
const portrait=process.argv[3]==='portrait';
const motion=process.argv[5]??'';
const blink=process.argv[4]==='blink'?1:process.argv[4]==='half-blink'?.5:0;
const browser=await chromium.launch({headless:true});
try{
  const page=await browser.newPage({viewport:{width:640,height:640}});
  await page.route('http://cow.local/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/model.glb')return route.fulfill({body:await readFile(join(folder,process.argv[2]??'cow-textured.glb'))});
    if(path.startsWith('/three/'))return route.fulfill({contentType:'text/javascript',body:await readFile(join(three,path.slice(7)))});
    if(path==='/')return route.fulfill({contentType:'text/html',body:`<!doctype html><style>body{margin:0;background:#f2f1ee}canvas{display:block}</style><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module">
import * as T from 'three';import{GLTFLoader}from'three/addons/loaders/GLTFLoader.js';
const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});renderer.setSize(640,640);renderer.toneMapping=T.ACESFilmicToneMapping;document.body.append(renderer.domElement);
const scene=new T.Scene();scene.add(new T.HemisphereLight(0xffffff,0x78818b,2));const light=new T.DirectionalLight(0xfff2df,2.2);light.position.set(-2,3,4);scene.add(light);
const asset=await new GLTFLoader().loadAsync('/model.glb');const model=asset.scene;const bounds=new T.Box3().setFromObject(model),scale=1/bounds.getSize(new T.Vector3()).y;model.scale.multiplyScalar(scale);model.position.sub(bounds.getCenter(new T.Vector3()).multiplyScalar(scale));const turn=new T.Group();turn.add(model);scene.add(turn);turn.rotation.y=Number(new URLSearchParams(location.search).get('angle')||0);
if(${blink})for(const name of ['LeftUpperLid','LeftLowerLid','RightUpperLid','RightLowerLid']){const lid=model.getObjectByName(name);if(!lid?.morphTargetInfluences)throw new Error('Eyelid morph missing');lid.morphTargetInfluences[0]=${blink};}
const selected=asset.animations.find(clip=>clip.name===${JSON.stringify(motion)});if(${JSON.stringify(motion)}){if(!selected)throw new Error('Motion missing');const mixer=new T.AnimationMixer(model);mixer.clipAction(selected).play();mixer.update(selected.duration*.5);}
const camera=new T.PerspectiveCamera(35,1,.01,10);camera.position.set(0,${portrait?'.36,.72':'.05,1.9'});camera.lookAt(0,${portrait?'.36':'0'},0);requestAnimationFrame(()=>{renderer.render(scene,camera);requestAnimationFrame(()=>{renderer.render(scene,camera);document.body.dataset.ready='true';});});
</script>`});
    return route.abort();
  });
  for(const [name,angle] of [['front',0],['quarter',.6],['left',-.6],...portrait?[]:[['back',Math.PI]]]){
    for(let attempt=0;attempt<2;attempt++){
      await page.goto('http://cow.local/?angle='+angle);await page.locator('body[data-ready="true"]').waitFor();
      if(!await page.locator('canvas').evaluate(canvas=>canvas.getContext('webgl2').isContextLost()))break;
      if(attempt)throw new Error('Preview context unavailable');
    }
    await page.screenshot({path:join(folder,`candidate-${name}.png`)});
  }
}finally{await browser.close();}
