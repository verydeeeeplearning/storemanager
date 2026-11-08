/** Render the shipped model and renderer, in an isolated authoring browser. */
import {chromium} from '@playwright/test';
import ts from 'typescript';
import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname,join} from 'node:path';
const require=createRequire(import.meta.url),three=dirname(dirname(require.resolve('three')));
const web=fileURLToPath(new URL('../',import.meta.url));
const output=join(web,'../docs/release/plan71/runs/manager-motion-implementation-20261024/gallery');
await mkdir(output,{recursive:true});
const catalog=JSON.parse(await readFile(join(web,'lib/manager-motion-catalog.json'),'utf8'));
const compile=source=>ts.transpile(source,{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022});
const browser=await chromium.launch({headless:true});
try{
  const page=await browser.newPage({viewport:{width:256,height:256},deviceScaleFactor:1});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.route('http://motion-review.local/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/renderer.js')return route.fulfill({contentType:'text/javascript',body:compile(await readFile(join(web,'lib/manager-avatar-renderer.ts'),'utf8'))});
    if(path==='/manager-motion-director')return route.fulfill({contentType:'text/javascript',body:compile((await readFile(join(web,'lib/manager-motion-director.ts'),'utf8')).replace("import catalog from './manager-motion-catalog.json';",`const catalog=${JSON.stringify(catalog)};`))});
    if(path.startsWith('/three/'))return route.fulfill({contentType:'text/javascript',body:await readFile(join(three,path.slice(7)))});
    if(path==='/manager-avatar/manager-v7.glb')return route.fulfill({body:await readFile(join(web,'public',path))});
    return route.fulfill({contentType:'text/html',body:`<!doctype html><style>body{margin:0;background:#f4f6f7}canvas{width:256px;height:256px;display:block}</style><canvas></canvas><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module">import{mountAvatar}from'/renderer.js';window.avatar=await mountAvatar(document.querySelector('canvas'),new AbortController().signal);window.avatar.frame(true);document.body.dataset.ready='true';</script>`});
  });
  await page.goto('http://motion-review.local/');await page.locator('body[data-ready="true"]').waitFor();
  const entries=[];
  for(const motion of catalog.motions){
    const images=[];
    for(const angle of [0,.6]){
      const result=await page.evaluate(({id,angle})=>{
        window.avatar.preview(id,.5);window.avatar.angle(angle);
        const canvas=document.querySelector('canvas'),gl=canvas.getContext('webgl2');
        const pixels=new Uint8Array(gl.drawingBufferWidth*gl.drawingBufferHeight*4);
        gl.readPixels(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
        let painted=0;for(let i=3;i<pixels.length;i+=4)if(pixels[i])painted++;
        return {image:canvas.toDataURL(),painted,lost:gl.isContextLost()};
      },{id:motion.id,angle});
      if(result.lost||result.painted<3000)throw new Error(`Motion invisible: ${motion.id}`);
      images.push(result.image);
    }
    entries.push({id:motion.id,title:motion.title,images});
  }
  if(errors.length)throw new Error(errors.join('\n'));
  await page.evaluate(()=>window.avatar.dispose());
  const style='<style>body{font:14px sans-serif;margin:24px;background:#eef1f3}main{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}article{background:white;border-radius:12px;padding:12px}img{width:48%}h2{font-size:14px;margin:0 0 6px}</style>';
  const cards=items=>items.map(m=>`<article><h2>${m.id} · ${m.title}</h2>${m.images.map(image=>`<img src="${image}" alt="${m.title}">`).join('')}</article>`).join('');
  await writeFile(join(output,'index.html'),`<!doctype html><meta charset="utf-8">${style}<h1>소 매니저 48개 동작</h1><p>실제 v7 모델의 정면·사선 중간 자세입니다. 동작 연결과 실제 업무 인수를 대신하지 않습니다.</p><main>${cards(entries)}</main>`);
  await page.setViewportSize({width:1200,height:1200});
  for(let i=0;i<4;i++){
    await page.setContent(`<!doctype html>${style}<main>${cards(entries.slice(i*12,i*12+12))}</main>`);
    await page.screenshot({path:join(output,`sheet-${i+1}.png`),fullPage:true});
  }
  await writeFile(join(output,'render-check.json'),JSON.stringify({motions:entries.length,views:2,errors,renderer:'manager-avatar-renderer.ts',model:'manager-v7.glb'},null,2));
  console.log('48 motions × 2 views rendered without WebGL loss or page errors.');
}finally{await browser.close();}
