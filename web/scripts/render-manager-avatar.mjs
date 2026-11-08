/** Render static alternatives from the exact shipped scene; no external browser or data. */
import { chromium } from '@playwright/test';
import ts from 'typescript';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
const require=createRequire(import.meta.url);
const three=dirname(dirname(require.resolve('three')));
const web=fileURLToPath(new URL('../',import.meta.url));
const browser=await chromium.launch({headless:true});
try {
  const page=await browser.newPage({viewport:{width:256,height:256},deviceScaleFactor:1});
  page.on('console',message=>{if(['warning','error'].includes(message.type()))console.log(message.text());});
  await page.route('http://avatar.local/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/') return route.fulfill({contentType:'text/html',body:`<!doctype html><style>body{margin:0;background:transparent}canvas{width:256px;height:256px;display:block}</style><canvas></canvas><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module">import{mountAvatar}from'/renderer.js';const avatar=await mountAvatar(document.querySelector('canvas'),new AbortController().signal);avatar.pose(new URLSearchParams(location.search).get('state')||'idle',false,false);document.body.dataset.ready='true';</script>`});
    if(path==='/renderer.js')return route.fulfill({contentType:'text/javascript',body:ts.transpile(await readFile(join(web,'lib/manager-avatar-renderer.ts'),'utf8'),{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022})});
    if(path==='/manager-motion-director')return route.fulfill({contentType:'text/javascript',body:ts.transpile((await readFile(join(web,'lib/manager-motion-director.ts'),'utf8')).replace("import catalog from './manager-motion-catalog.json';",'const catalog='+await readFile(join(web,'lib/manager-motion-catalog.json'),'utf8')+';'),{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022})});
    if(path.startsWith('/three/'))return route.fulfill({contentType:'text/javascript',body:await readFile(join(three,path.slice(7)))});
    if(path==='/manager-avatar/manager-v7.glb')return route.fulfill({body:await readFile(join(web,'public',path))});
    return route.abort();
  });
  for(const state of ['idle','acknowledge','working','attention','completed','interrupted']){
    let painted=0;
    for(let attempt=0;attempt<2;attempt++) {
      await page.goto(`http://avatar.local/?state=${state}`);
      await page.locator('body[data-ready="true"]').waitFor();
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))));
      const result=await page.locator('canvas').evaluate(canvas=>{
        const gl=canvas.getContext('webgl2');
        if(gl.isContextLost())return {lost:true,count:0};
        const pixels=new Uint8Array(gl.drawingBufferWidth*gl.drawingBufferHeight*4);
        gl.readPixels(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        let count=0;for(let i=3;i<pixels.length;i+=4)if(pixels[i])count++;
        return {lost:false,count};
      });
      if(result.lost && attempt===0){console.log(`Context lost while exporting ${state}; retrying once`);continue;}
      if(result.lost || result.count<5000)throw new Error(`Avatar is not visible: ${state}`);
      painted=result.count;break;
    }
    const png=await page.locator('canvas').evaluate(canvas=>canvas.toDataURL('image/png'));
    const bytes=Buffer.from(png.split(',')[1],'base64');
    console.log(JSON.stringify({state,painted,bytes:bytes.length}));
    if(bytes.length<2048)throw new Error(`Empty avatar render: ${state}`);
    await writeFile(join(web,`public/manager-avatar/${state==='idle'?'poster':state}-v7.png`),bytes);
  }
  const path=join(web,'public/manager-avatar/manager-v7.json');
  const metadata=JSON.parse(await readFile(path,'utf8'));
  metadata.posters='Rendered from the shipped GLB and renderer with render-manager-avatar.mjs';
  await writeFile(path,JSON.stringify(metadata,null,2));
}finally{await browser.close();}
