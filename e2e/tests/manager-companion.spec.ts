import { expect, test } from '../fixtures/seed-state';
import type { Page } from '@playwright/test';
test.use({video:{mode:'on',size:{width:1280,height:1000}}});

test('본문 글자 위로 이동하고 포인터 선택에는 박스 없이 키보드 위치 표시를 유지한다',async({page,seedTo})=>{
  await page.setViewportSize({width:1280,height:1000});await seedTo('onboarding:multi-store');
  await page.route('**/api/manager/conversations',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.goto('/store');
  const avatar=page.getByRole('button',{name:'매니저와 대화 열기',exact:true}),host=page.locator('.manager-companion');
  await expect(avatar).toHaveAttribute('data-renderer','3d');
  const target=await page.evaluate(()=>{
    const controls=[...document.querySelectorAll('button,a,input,textarea,select,[role="button"],[contenteditable="true"]')].filter(e=>!e.closest('.manager-companion')).map(e=>e.getBoundingClientRect()).filter(r=>r.width&&r.height);
    for(const element of document.querySelectorAll('#pos-content p,h1,h2,h3')){
      const range=document.createRange();range.selectNodeContents(element);
      for(const r of range.getClientRects()){
        if(!r.width||!r.height)continue;
        const x=Math.max(8,Math.min(innerWidth-88,r.left+r.width/2-40)),y=Math.max(8,Math.min(innerHeight-88,r.top+r.height/2-40));
        if(controls.every(c=>x+80<=c.left-6||x>=c.right+6||y+80<=c.top-6||y>=c.bottom+6))return {x,y,text:{left:r.left,top:r.top,right:r.right,bottom:r.bottom}};
      }
    }
    return null;
  });
  expect(target).not.toBeNull();
  const from=(await avatar.boundingBox())!;
  await page.mouse.move(from.x+40,from.y+40);await page.mouse.down();await page.mouse.move(target!.x+40,target!.y+40,{steps:20});await page.mouse.up();
  await expect.poll(async()=>{const r=(await host.boundingBox())!;return Math.hypot(r.x-target!.x,r.y-target!.y);}).toBeLessThan(2);
  const box=(await host.boundingBox())!,text=target!.text;
  expect(box.x<text.right&&box.x+box.width>text.left&&box.y<text.bottom&&box.y+box.height>text.top).toBe(true);
  await clearControls(page);
  await page.keyboard.press('Tab');await avatar.focus();
  expect(await avatar.evaluate(e=>getComputedStyle(e).outlineStyle)).not.toBe('none');
  await page.mouse.move(box.x+40,box.y+40);await page.mouse.down();
  const style=await avatar.evaluate(e=>{const s=getComputedStyle(e);return {outline:s.outlineStyle,background:s.backgroundColor,shadow:s.boxShadow};});
  expect(style).toEqual({outline:'none',background:'rgba(0, 0, 0, 0)',shadow:'none'});
  await page.mouse.up();
});

async function clearControls(page:Page){
  expect(await page.locator('.manager-companion').evaluate(host=>{
    const a=host.getBoundingClientRect();
    return a.left>=0 && a.top>=0 && a.right<=innerWidth+1 && a.bottom<=innerHeight+1
      && [...document.querySelectorAll('button,a,input,select,textarea,[role="button"],[contenteditable="true"]')].every(element=>{
        if(host.contains(element))return true;
        const b=element.getBoundingClientRect();
        return !b.width||!b.height||a.left>=b.right||a.right<=b.left||a.top>=b.bottom||a.bottom<=b.top;
      });
  })).toBe(true);
}

test('중앙의 빈 공간 두 곳에 자유롭게 놓고 대화 후 원래 자리로 돌아온다',async({page,seedTo})=>{
  await page.setViewportSize({width:1280,height:1000});await seedTo('onboarding:multi-store');
  await page.route('**/api/manager/conversations',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.goto('/store');
  const host=page.locator('.manager-companion'),avatar=page.getByRole('button',{name:'매니저와 대화 열기',exact:true});
  await expect(avatar).toHaveAttribute('data-renderer','3d');
  const spots=await page.evaluate(()=>{
    const controls=[...document.querySelectorAll('button,a,input,textarea,select,[role="button"],[contenteditable="true"]')].filter(e=>!e.closest('.manager-companion')).map(e=>e.getBoundingClientRect()).filter(r=>r.width&&r.height);
    const free:{x:number;y:number}[]=[];
    for(let y=200;y<innerHeight-130;y+=48)for(let x=240;x<innerWidth-240;x+=48){
      if(controls.every(r=>x+80<=r.left-6||x>=r.right+6||y+80<=r.top-6||y>=r.bottom+6))free.push({x,y});
    }
    const first=free[0],second=free.find(p=>first&&Math.abs(p.x-first.x)>200&&Math.abs(p.y-first.y)>100);
    return first&&second?[first,second]:[];
  });
  expect(spots).toHaveLength(2);
  for(const spot of spots){
    const from=(await avatar.boundingBox())!;
    await page.mouse.move(from.x+40,from.y+40);await page.mouse.down();await page.mouse.move(spot.x+40,spot.y+40,{steps:20});await page.mouse.up();
    await expect.poll(async()=>{const box=(await host.boundingBox())!;return Math.hypot(box.x-spot.x,box.y-spot.y);}).toBeLessThan(2);
    await clearControls(page);await expect(page.locator('dialog[open]')).toHaveCount(0);
  }
  await avatar.click();await expect(page.locator('dialog[open]')).toBeVisible();
  await page.getByRole('button',{name:'대화 패널 닫기'}).click();
  await expect.poll(async()=>{const box=(await host.boundingBox())!;return Math.hypot(box.x-spots[1].x,box.y-spots[1].y);}).toBeLessThan(2);
  await clearControls(page);
});

test.describe('자유 산책',()=>{
  test('대기 중에는 화면 안쪽으로 걸으며 경로 전체에서 조작부를 피한다',async({page,seedTo},testInfo)=>{
    test.setTimeout(60_000);
    await page.setViewportSize({width:1280,height:1000});await seedTo('onboarding:multi-store');
    await page.route('**/api/manager/conversations',route=>route.fulfill({json:{items:[],next_cursor:null}}));
    await page.goto('/store');
    const host=page.locator('.manager-companion');await expect(host.locator('.manager-avatar')).toHaveAttribute('data-renderer','3d');
    const initial=(await host.boundingBox())!;
    await expect.poll(async()=>{const box=(await host.boundingBox())!;return initial.x-box.x;},{timeout:45_000}).toBeGreaterThan(100);
    await clearControls(page);
    const frames=[];
    for(let i=0;i<12;i++){
      frames.push(await host.boundingBox());await clearControls(page);await page.waitForTimeout(250);
    }
    await testInfo.attach('positions',{body:JSON.stringify(frames),contentType:'application/json'});
    await page.screenshot({path:testInfo.outputPath('inside-workspace.png')});
  });
});

for(const width of [1280,900,582,375])test(`화면 안에서 드래그·키보드·패널 왕복해도 버튼을 가리지 않는다 (${width}px)`,async({page,seedTo},testInfo)=>{
  test.setTimeout(60_000);
  await page.setViewportSize({width,height:720});
  await seedTo('onboarding:multi-store');
  await page.route('**/api/manager/conversations',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.goto('/store');
  const host=page.locator('.manager-companion'),avatar=page.getByRole('button',{name:'매니저와 대화 열기',exact:true});
  await expect(host).toHaveAttribute('data-location','edge');
  await expect(avatar).toHaveAttribute('data-renderer','3d',{timeout:20_000});
  const canvas=await host.locator('canvas').elementHandle();
  const initial=await host.boundingBox();
  // No immediate roaming while the page settles.
  await page.waitForTimeout(1200);
  expect(await host.boundingBox()).toEqual(initial);
  await avatar.press('ArrowUp');
  await expect.poll(async()=>Math.abs((await host.boundingBox())!.y-initial!.y)).toBeGreaterThan(30);
  await avatar.hover();await clearControls(page);
  const from=(await avatar.boundingBox())!;
  await page.mouse.move(from.x+from.width/2,from.y+from.height/2);await page.mouse.down();
  await page.mouse.move(Math.min(350,width-120),620,{steps:12});await page.mouse.up();
  await expect(host).toHaveAttribute('data-location','edge');await expect(page.locator('dialog[open]')).toHaveCount(0);
  await clearControls(page);
  const beforeKey=(await host.boundingBox())!;
  await avatar.press('ArrowRight');
  await expect.poll(async()=>{const box=(await host.boundingBox())!;return Math.hypot(box.x-beforeKey.x,box.y-beforeKey.y);}).toBeGreaterThan(20);
  await clearControls(page);
  await page.screenshot({path:testInfo.outputPath('edge.png')});
  await avatar.click();
  await expect(page.locator('dialog[open] .manager-avatar')).toBeVisible();
  await expect.poll(()=>page.evaluate(original=>document.querySelector('.manager-avatar canvas')===original,canvas)).toBe(true);
  await expect(page.locator('.manager-avatar')).toHaveCount(1);
  await expect.poll(()=>host.evaluate(element=>element.getAnimations().length)).toBe(0);
  await expect.poll(()=>page.evaluate(()=>{
    const avatar=document.querySelector('.manager-companion')!.getBoundingClientRect();
    const slot=document.querySelector('.manager-avatar-slot')!.getBoundingClientRect();
    return Math.abs(avatar.left-slot.left)+Math.abs(avatar.top-slot.top)+Math.abs(avatar.width-slot.width);
  })).toBeLessThan(1);
  await page.screenshot({path:testInfo.outputPath('docked.png')});
  await page.getByRole('button',{name:'대화 패널 닫기',exact:true}).click();
  await expect(host).toHaveAttribute('data-location','edge');
  await expect(avatar).toBeVisible();
  await expect(avatar).toBeFocused();
  await expect.poll(()=>page.evaluate(original=>document.querySelector('.manager-avatar canvas')===original,canvas)).toBe(true);
  await expect.poll(async()=>host.evaluate(el=>el.getAnimations().length)).toBe(0);
  await clearControls(page);
  if(width<=768){
    await page.getByRole('button',{name:'전체 메뉴',exact:true}).click();
    await page.locator('#workspace-menu a[href="/ops"]').click();
  }else await page.locator('.workspace-navigation > .pos-nav a[href="/ops"]').click();
  await expect(page.getByRole('heading',{name:'운영',level:1})).toBeVisible();
  await expect(avatar).toHaveAttribute('data-renderer','3d');await clearControls(page);
  await expect(page.locator('.manager-avatar')).toHaveCount(1);
  if(width>768)await expect.poll(()=>page.evaluate(original=>document.querySelector('.manager-avatar canvas')===original,canvas)).toBe(true);
});

test('작은 화면에서 하단 메뉴를 비워 두고 모션 줄이기를 유지한다',async({page,seedTo})=>{
  await seedTo('onboarding:multi-store');
  await page.setViewportSize({width:375,height:812});
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.route('**/api/manager/conversations',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.goto('/store');
  const host=page.locator('.manager-companion'),avatar=page.getByRole('button',{name:'매니저와 대화 열기',exact:true});
  await expect(avatar).toBeVisible();await expect(avatar).toHaveAttribute('data-renderer','poster');
  await expect(host.locator('canvas')).toHaveCount(0);await clearControls(page);
  await page.getByRole('button',{name:'전체 메뉴',exact:true}).click();
  await expect(host).toBeHidden();
  await page.getByRole('button',{name:'전체 메뉴',exact:true}).click();
  await expect(avatar).toBeVisible();
  const from=(await avatar.boundingBox())!;
  await page.mouse.move(from.x+from.width/2,from.y+from.height/2);await page.mouse.down();
  await page.mouse.move(40,790,{steps:8});await page.mouse.up();await clearControls(page);
  await avatar.press('Enter');
  await expect(page.locator('dialog[open]')).toHaveAttribute('aria-modal','true');
  await expect(page.getByRole('button',{name:'매니저에게 인사하기'})).toBeVisible();
  await page.getByRole('button',{name:'매니저에게 인사하기'}).press('Escape');
  await expect(avatar).toBeVisible();await clearControls(page);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
});
