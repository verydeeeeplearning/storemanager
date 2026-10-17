import { chromium, expect } from '@playwright/test';
import fs from 'node:fs/promises';
const before=JSON.parse(await fs.readFile('tmp/p71-ux-reply-browser-before-20261013.json','utf8'));
const browser=await chromium.launch({headless:true});
try {
 const context=await browser.newContext({viewport:{width:375,height:812}});
 const page=await context.newPage();
 await context.request.post('http://localhost:3000/api/test/session',{data:{secret:'local-only',email:'e2e-owner',role:'owner'}});
 await page.goto('http://localhost:3000/manager');
 const form=page.getByRole('form',{name:'질문에 답하기'});
 await expect(form).toBeVisible();
 const writes=[],responses=[]; let lost=false;
 await page.route(`**/api/manager/questions/${before.note_id}/reply`,async route=>{
  writes.push(route.request().postDataJSON());
  const response=await route.fetch(); responses.push({status:response.status(),body:await response.json()});
  if(!lost) {lost=true;await route.abort('failed');} else await route.fulfill({response});
 });
 await form.getByRole('textbox').fill('기존 기준을 적용해 주세요.');
 await form.getByRole('button',{name:'답변 보내고 다시 확인하기'}).click();
 await expect(form.getByRole('alert')).toContainText('접수 여부를 확인하지 못했습니다');
 await expect(form.getByRole('textbox')).toBeDisabled();
 await page.screenshot({path:'tmp/p71-ux-question-lost-response-375-20261013.png',fullPage:true});
 await form.getByRole('button',{name:'같은 답변으로 다시 확인'}).click();
 await expect(page.getByText('답변을 기록했습니다. 이 업무를 다시 확인하도록 요청했습니다.')).toBeVisible();
 expect(writes).toHaveLength(2);expect(writes[0]).toEqual(writes[1]);
 expect(responses.map(r=>r.status)).toEqual([200,200]);
 expect(responses[0].body).toEqual(responses[1].body);
 expect(responses[0].body.case_id).toBe(before.case_id);
 await expect(page.getByRole('form',{name:'질문에 답하기'})).toHaveCount(0);
 await page.screenshot({path:'tmp/p71-ux-question-recorded-375-20261013.png',fullPage:true});
 await fs.writeFile('tmp/p71-ux-question-browser-20261013.json',JSON.stringify({kind:'native_ui_bff_api_pg',model:'not_called',upstream:'synthetic',writes,responses,expectedCase:before.case_id},null,2));
 console.log('native browser reply and exact lost-response retry passed; HTTP200 x2, one same Case');
} finally { await browser.close(); }
