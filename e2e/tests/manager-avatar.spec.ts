import { expect, test } from '../fixtures/seed-state';
import { contrast } from '../../web/lib/contrast';

test('메시지 전송부터 답변과 오류까지 캐릭터가 실제 대화 UI 상태를 따른다',async({page,seedTo},testInfo)=>{
  await seedTo('onboarding:multi-store');
  await page.goto('/store');
  // The multi-store fixture starts with this active store; its second store is not registered yet.
  const storeId='11111111-1111-4111-8111-111111111111';
  const conversation={conversation_id:'dddddddd-dddd-4ddd-8ddd-dddddddddddd',version:1,last_sequence:0,status:'active',
    store_ids:[storeId],created_at:new Date().toISOString(),updated_at:new Date().toISOString(),expires_at:'2099-01-01T00:00:00Z'};
  let phase=0,client='',draft:unknown=null,draftVersion=0;
  let release!:()=>void;
  const delivery=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/api/manager/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path.endsWith('/draft')){
      if(request.method()==='PUT')draft={...request.postDataJSON(),conversation_id:conversation.conversation_id,
        version:++draftVersion,updated_at:new Date().toISOString(),expires_at:'2099-01-01T00:00:00Z'};
      return route.fulfill({json:{draft}});
    }
    if(path.endsWith('/messages') && request.method()==='POST'){
      if(phase===4)return route.fulfill({status:503,json:{error:'unavailable'}});
      client=request.postDataJSON().client_message_id;
      await delivery;phase=1;return route.fulfill({status:202,json:{message_id:'message-1'}});
    }
    if(path.endsWith('/messages')){
      const user={message_id:'message-1',client_message_id:client,sequence:1,role:'user',text:'오늘 상태를 알려줘',created_at:new Date().toISOString(),
        agent_running:phase===2,processing:{status:phase===4?'failed':phase===3?'completed':phase===1.5?'processing':'pending',result_message_id:phase===3?'answer-1':null,error_code:phase===4?'test_failure':null}};
      const answer={message_id:'answer-1',sequence:2,role:'assistant',text:'기록된 내용을 확인했어요.',created_at:new Date().toISOString()};
      return route.fulfill({json:{items:phase===0?[]:phase===3?[user,answer]:[user],next_cursor:null}});
    }
    if(path.endsWith('/conversations'))return route.fulfill({json:{items:[conversation],next_cursor:null}});
    if(path.endsWith(conversation.conversation_id))return route.fulfill({json:conversation});
    if(path.endsWith('/interaction-default'))return route.fulfill({json:{interaction:null}});
    return route.fulfill({json:{items:[],accepted_outcomes:[],next_cursor:null,as_of:new Date().toISOString()}});
  });
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  const avatar=page.locator('.manager-avatar'),input=page.getByLabel('매니저에게 보낼 메시지');
  await expect(avatar).toHaveAttribute('data-renderer','3d');
  await input.fill('오늘 상태를 알려줘');
  await page.getByRole('button',{name:'보내기',exact:true}).click();
  await expect(avatar).toHaveAttribute('data-motion','sending');
  release();
  await expect(avatar).toHaveAttribute('data-motion','waiting');
  await expect(avatar).toHaveAttribute('data-state','acknowledge');
  await expect(avatar).toHaveAttribute('data-large','false');
  await expect(avatar.locator('canvas')).toHaveCSS('transform','none');
  await page.getByRole('button',{name:'매니저의 현재 업무 보기'}).click();
  phase=1.5;await page.getByRole('button',{name:'대화 상태 새로 확인'}).click();
  await expect(page.getByText('답변을 기다리고 있어요',{exact:true})).toBeVisible();
  await expect(avatar).toHaveAttribute('data-motion','waiting');
  await expect(avatar).toHaveAttribute('data-state','acknowledge');
  phase=2;await page.getByRole('button',{name:'대화 상태 새로 확인'}).click();
  await expect(avatar).toHaveAttribute('data-state','working');
  await expect(avatar).toHaveAttribute('data-motion','waiting');
  await page.screenshot({path:testInfo.outputPath('waiting.png')});
  phase=3;await page.getByRole('button',{name:'대화 상태 새로 확인'}).click();
  await expect(avatar).toHaveAttribute('data-motion','reply');
  await expect(avatar).toHaveAttribute('data-state','idle');
  await page.getByRole('button',{name:'대화로 돌아가기'}).click();
  await expect(page.getByText('기록된 내용을 확인했어요.')).toBeVisible();
  await expect(input).toHaveValue('');
  await page.screenshot({path:testInfo.outputPath('answer.png')});
  phase=4;await page.getByRole('button',{name:'매니저의 현재 업무 보기'}).click();
  await page.getByRole('button',{name:'대화 상태 새로 확인'}).click();
  await expect(avatar).toHaveAttribute('data-state','interrupted');
  await expect(avatar).toHaveAttribute('data-motion','rest');
  await page.getByRole('button',{name:'대화로 돌아가기'}).click();
  await input.fill('다시 확인해줘');await page.getByRole('button',{name:'보내기',exact:true}).click();
  await expect(page.getByRole('button',{name:'접수 여부 다시 확인하기'})).toBeVisible();
  await expect(avatar).toHaveAttribute('data-motion','rest');
  await expect(avatar).toHaveAttribute('data-renderer','3d');
  await expect(page).toHaveURL(/\/store$/);
});

test('3D 매니저를 표시하고 정지 모드와 요약 Escape를 유지한다',async({page,seedTo})=>{
  test.setTimeout(60_000);
  await seedTo('onboarding:multi-store');
  await page.route('**/api/manager/conversations', route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.goto('/store');
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  const avatar=page.locator('.manager-avatar');
  await expect(avatar).toHaveAttribute('data-renderer','3d',{timeout:20_000});
  const canvas=avatar.locator('canvas');
  const restingFrame=await canvas.evaluate(node=>(node as HTMLCanvasElement).toDataURL());
  await expect.poll(()=>canvas.evaluate(node=>(node as HTMLCanvasElement).toDataURL()),{timeout:5_000}).not.toBe(restingFrame);
  await page.getByRole('button',{name:'매니저에게 인사하기'}).click();
  await expect(page.getByRole('region',{name:'매니저 업무 요약'})).toHaveCount(0);
  await page.getByRole('button',{name:'매니저에게 인사하기'}).press('Space');
  await expect(page.getByRole('region',{name:'매니저 업무 요약'})).toHaveCount(0);
  await expect(page).toHaveURL(/\/store$/);
  await page.getByRole('button',{name:'매니저의 현재 업무 보기'}).click();
  const returnButton=page.getByRole('button',{name:'대화로 돌아가기'});
  await returnButton.hover();
  const colors=await returnButton.evaluate(element=>{
    const style=getComputedStyle(element);
    const hex=(color:string)=>'#'+color.match(/\d+/g)!.slice(0,3).map(value=>Number(value).toString(16).padStart(2,'0')).join('');
    return {text:hex(style.color),background:hex(style.backgroundColor)};
  });
  expect(contrast(colors.text,colors.background)).toBeGreaterThanOrEqual(4.5);
  for(let i=0;i<3;i++){
    await page.getByLabel('캐릭터 움직임').selectOption('reduced');await expect(canvas).toHaveCount(0);
    await page.getByLabel('캐릭터 움직임').selectOption('lively');await expect(avatar).toHaveAttribute('data-renderer','3d');await expect(canvas).toHaveCount(1);
  }
  await page.getByLabel('캐릭터 움직임').selectOption('reduced');
  await expect(avatar).toHaveAttribute('data-renderer','poster');
  await expect(canvas).toHaveCount(0);
  await page.getByRole('button',{name:'매니저에게 인사하기'}).click();
  await expect(page.getByRole('region',{name:'매니저 업무 요약'})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region',{name:'매니저 업무 요약'})).toHaveCount(0);
  await expect(page.locator('dialog[open]')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  await page.getByRole('button',{name:'매니저의 현재 업무 보기'}).click();
  await page.getByLabel('캐릭터 움직임').selectOption('lively');
  await page.keyboard.press('Escape');
  for(let i=0;i<30;i++){
    await expect(avatar).toHaveAttribute('data-renderer','3d');
    await expect(page.locator('.manager-avatar canvas')).toHaveCount(1);
    await page.getByRole('button',{name:'대화 패널 닫기'}).click();
    await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  }
});

test('3D 파일이 실패해도 대화 시작과 작은 화면을 사용할 수 있다',async({page,seedTo})=>{
  await seedTo('onboarding:multi-store');
  await page.setViewportSize({width:375,height:812});
  await page.route('**/api/manager/conversations', route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route('**/manager-avatar/manager-v7.glb',route=>route.abort());
  await page.goto('/store');
  await page.locator('.workspace-navigation > .pos-nav a[href="/manager"]').click();
  await expect(page.locator('.manager-avatar')).toHaveAttribute('data-renderer','poster');
  await expect(page.getByRole('button',{name:'대화 시작',exact:false})).toBeEnabled();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
});
