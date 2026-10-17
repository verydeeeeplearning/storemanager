import { chromium } from '@playwright/test';
import fs from 'node:fs/promises';
const browser = await chromium.launch({headless:true});
const context = await browser.newContext({viewport:{width:375,height:812}});
const page = await context.newPage();
const errors=[]; page.on('pageerror',e=>errors.push(e.message));
await context.request.post('http://localhost:3000/api/test/session',{data:{secret:'local-only',email:'e2e-owner',role:'owner'}});
const results=[];
for(const width of [1440,375,320]) {
 await page.setViewportSize({width,height:width===1440?1000:812});
 for(const route of ['/manager','/manager/work','/manager/context','/today','/notifications/approvals']) {
  await page.goto('http://localhost:3000'+route); await page.locator('h1').first().waitFor(); await page.waitForLoadState('networkidle');
  if(route==='/manager') { await page.locator('.mgr-composer').waitFor(); }
  await page.screenshot({path:`tmp/p71-ux-ready-${route.replaceAll('/','-')}-${width}-20261013.png`,fullPage:true});
  results.push({route,width,metrics:await page.evaluate(()=>({documentW:document.documentElement.scrollWidth,
    header:document.querySelector('.pos-head')?.getBoundingClientRect().height,
    composer:document.querySelector('.mgr-composer')?.getBoundingClientRect().top,
    history:document.querySelectorAll('.mgr-message').length})),errors:[...errors]});
 }
}
await fs.writeFile('tmp/p71-ux-native-browser-metrics-attempt2-20261013.json',JSON.stringify(results,null,2));
await browser.close(); console.log('captured',results.length,'pages','page errors',errors.length);
