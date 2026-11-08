import {TYPES,clone,blank,example,add,connect,remove,semantic,issues} from './model.mjs';

const $=id=>document.getElementById(id);
const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={start:'M12 3v3m0 6 3 2M5 5l2 2m10-2-2 2M4 13a8 8 0 1 0 16 0 8 8 0 0 0-16 0',read:'M5 3h10l4 4v14H5V3m9 0v5h5M8 12h8M8 16h6',calculate:'M5 3h14v18H5V3m3 4h8M8 12h2m4 0h2M8 16h2m4 0h2',condition:'M12 3v5m0 0-7 5m7-5 7 5M5 13v7m14-7v7M2 17l3 3 3-3m8 0 3 3 3-3',verify:'m4 12 5 5L20 6',notify:'M5 17V9a7 7 0 0 1 14 0v8H5m4 3h6'};
const icon=kind=>`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[kind]||paths.read}"/></svg>`;
let draft=example(),selected='n1',pending=null,proposal=null,active=false,history=[];
function status(text){$('status').textContent=text;}
function commit(next,text,{layout=false}={}){history.push({draft:clone(draft),active});draft=next;if(!layout){draft.revision++;active=false;}proposal=null;pending=null;render();status(text);}
function visible(){return proposal??draft;}
function select(id){if(pending){try{commit(connect(draft,pending.from,id,pending.branch),'다음 단계 연결을 초안에 반영했습니다.');}catch(e){status(e.message);}return;}selected=id;render();}
function render(){
  const d=visible(); if(!d.nodes.some(n=>n.id===selected))selected=d.nodes[0].id;
  $('title').value=d.title;
  $('title').disabled=Boolean(proposal);
  $('definition-state').textContent=proposal?'변경 제안':active?'사용 중 · 시안':'작성 중';
  $('definition-state').classList.toggle('draft',!active||Boolean(proposal));
  $('undo').disabled=!history.length||Boolean(proposal);
  $('apply').disabled=Boolean(proposal);
  $('apply').textContent=active?'적용 상태 확인':'이 방식으로 맡기기';
  $('canvas').style.height=`${Math.max(420,...d.nodes.map(n=>n.y+160))}px`;
  $('nodes').style.display='contents';
  $('nodes').innerHTML=d.nodes.map(n=>{
    const next=d.edges.filter(e=>e[0]===n.id).map(e=>`${e[2]==='yes'?'맞으면: ':e[2]==='no'?'그 외: ':''}${d.nodes.find(t=>t.id===e[1])?.name}`).join(' · ');
    return `<article class="node ${selected===n.id?'selected':''} ${pending?.from===n.id?'connecting':''}" data-node="${n.id}" data-next="${escape(next?`다음: ${next}`:'')}" style="left:${n.x}px;top:${n.y}px" draggable="${!proposal}" aria-label="${escape(n.name)} 블록"><button class="node-select" data-select="${n.id}"><span class="kind">${icon(n.kind)}${TYPES[n.kind].label}</span><h3>${escape(n.name)}</h3>${n.kind==='start'?`<p class="small muted">매일 ${escape(d.time)}${d.friday!==d.time?` · 금요일 ${escape(d.friday)}`:''}</p>`:n.kind==='condition'?`<p class="small muted">${escape(n.condition==='금액이 기준보다 작으면'?`마진이 ${Number.isSafeInteger(n.threshold)?n.threshold.toLocaleString()+'원':'기준 금액 미입력'}보다 작으면`:n.condition||'조건을 정해 주세요')}</p>`:''}</button><div class="node-foot">${n.kind==='notify'?'':n.kind==='condition'?`<button draggable="${!proposal}" data-link="${n.id}" data-branch="yes" ${proposal?'disabled':''}>맞으면 연결</button><button draggable="${!proposal}" data-link="${n.id}" data-branch="no" ${proposal?'disabled':''}>그 외 연결</button>`:`<button draggable="${!proposal}" data-link="${n.id}" data-branch="next" ${proposal?'disabled':''}>다음 단계 연결</button>`}</div></article>`;
  }).join('')+(d.nodes.length===1?'<div class="empty-help">아직 연결한 업무가 없습니다.<br>위에서 필요한 업무를 끌어 놓거나 눌러 추가하세요.</div>':'');
  const arrow='<defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0 L7 3.5 L0 7" fill="#7d899b"/></marker></defs>';
  $('edges').innerHTML=arrow+d.edges.map(([from,to,branch])=>{
    const a=d.nodes.find(n=>n.id===from),b=d.nodes.find(n=>n.id===to);if(!a||!b)return '';
    const down=b.y>a.y+100,back=b.x<a.x;
    const x1=down?a.x+91:a.x+(back?0:182),y1=down?a.y+152:a.y+76,x2=down?b.x+91:b.x+(back?182:0),y2=down?b.y:b.y+76;
    const path=down?`M${x1} ${y1} C${x1} ${y1+65},${x2} ${y2-65},${x2} ${y2}`:`M${x1} ${y1} C${x1+(back?-45:45)} ${y1},${x2+(back?45:-45)} ${y2},${x2} ${y2}`;
    return `<path d="${path}" fill="none" stroke="#7d899b" stroke-width="1.5" marker-end="url(#arrow)"/>${branch!=='next'?`<text x="${(x1+x2)/2}" y="${(y1+y2)/2-8}" fill="#565e6b" font-size="12">${branch==='yes'?'맞으면':'그 외'}</text>`:''}`;
  }).join('');
  const n=d.nodes.find(n=>n.id===selected); $('inspector-title').textContent=n.name;$('selection-kind').textContent=TYPES[n.kind].label;
  $('settings').innerHTML=`<div class="fields"><label class="field ${n.kind==='start'?'':'wide'}">업무 이름<input id="node-name" value="${escape(n.name)}" ${proposal?'disabled':''}></label>${n.kind==='start'?`<label class="field">매일 시작 시간<input type="time" id="daily-time" value="${escape(d.time)}" ${proposal?'disabled':''}></label><label class="field">금요일 시작 시간<input type="time" id="friday-time" value="${escape(d.friday)}" ${proposal?'disabled':''}></label><div class="field"><span>적용 시점</span><p class="small muted">다음 회차부터 · 진행 중인 업무 유지</p></div>`:n.kind==='condition'?`<label class="field wide">어떤 조건으로 나눌까요?<select id="condition" ${proposal?'disabled':''}><option ${n.condition==='자료가 모두 있으면'?'selected':''}>자료가 모두 있으면</option><option ${n.condition==='금액이 기준보다 작으면'?'selected':''}>금액이 기준보다 작으면</option></select></label>${n.condition==='금액이 기준보다 작으면'?`<label class="field wide">기준 금액 (원)<input id="threshold" type="number" min="0" step="1" value="${Number.isSafeInteger(n.threshold)?n.threshold:''}" placeholder="예: 50000" ${proposal?'disabled':''}><span class="muted">합성 예시의 직접원가 마진과 비교합니다.</span></label>`:''}`:`<div class="field wide"><span>처리 내용</span><p class="small muted">${TYPES[n.kind].detail} · 합성 자료를 사용하는 시안입니다.</p></div>`}</div><div class="inspect-actions">${n.kind!=='start'?`<button class="danger" id="remove" ${proposal?'disabled':''}>이 블록 삭제</button>`:''}${d.edges.filter(e=>e[0]===n.id).map(([a,b,label])=>`<button class="compact" data-unlink="${a}|${b}|${label}" ${proposal?'disabled':''}>${escape(d.nodes.find(t=>t.id===b)?.name)} 연결 해제</button>`).join('')}</div>`;
  $('node-name').onchange=e=>{const next=clone(draft);next.nodes.find(x=>x.id===selected).name=e.target.value.trim()||TYPES[n.kind].label;commit(next,'블록 이름을 초안에 반영했습니다.');};
  if(n.kind==='start')for(const [id,key] of [['daily-time','time'],['friday-time','friday']])$(id).onchange=e=>{const next=clone(draft);next[key]=e.target.value;commit(next,'시작 시간 변경을 초안에 반영했습니다.');};
  if(n.kind==='condition')$('condition').onchange=e=>{const next=clone(draft);next.nodes.find(x=>x.id===selected).condition=e.target.value;commit(next,'조건을 바꿨습니다. 두 경로의 연결도 확인해 주세요.');};
  if($('threshold'))$('threshold').onchange=e=>{const next=clone(draft);next.nodes.find(x=>x.id===selected).threshold=e.target.value===''?null:Number(e.target.value);commit(next,'기준 금액을 반영했습니다. 조건과 두 경로를 확인해 주세요.');};
  if($('remove'))$('remove').onclick=()=>{try{commit(remove(draft,selected),'블록을 지웠습니다. 끊긴 연결을 확인해 주세요.');}catch(e){status(e.message);}};
  document.querySelectorAll('[data-unlink]').forEach(button=>button.onclick=()=>{const next=clone(draft),key=button.dataset.unlink;next.edges=next.edges.filter(e=>e.join('|')!==key);commit(next,'연결을 해제했습니다.');});
  const found=issues(d);$('validation').innerHTML=found.length?`<ul>${found.map(t=>`<li>${escape(t)}</li>`).join('')}</ul>`:'<p>화면의 연결과 필수 설정을 확인했습니다. 실제 자료·모델·외부 효과 검증은 수행하지 않았습니다.</p>';
  document.querySelectorAll('[data-select]').forEach(button=>button.onclick=()=>select(button.dataset.select));
  document.querySelectorAll('[data-link]').forEach(button=>{
    button.onclick=e=>{e.stopPropagation();pending={from:button.dataset.link,branch:button.dataset.branch};render();const next=draft.nodes.find(n=>n.id!==pending.from&&n.kind!=='start');if(next)document.querySelector('[data-select="'+next.id+'"]')?.focus();status('연결할 다음 블록의 이름을 눌러 주세요. Escape로 취소할 수 있습니다.');};
    button.ondragstart=e=>{e.stopPropagation();e.dataTransfer.setData('text/plain',JSON.stringify({op:'connect',from:button.dataset.link,branch:button.dataset.branch}));};
  });
  document.querySelectorAll('[data-node]').forEach(card=>{
    card.ondragstart=e=>{if(e.target!==card)return;e.dataTransfer.setData('text/plain',JSON.stringify({op:'move',id:card.dataset.node}));};
    card.ondragover=e=>e.preventDefault();card.ondrop=e=>{const value=readDrag(e);if(value?.op!=='connect')return;e.preventDefault();e.stopPropagation();try{commit(connect(draft,value.from,card.dataset.node,value.branch),'드래그한 연결을 초안에 반영했습니다.');}catch(error){status(error.message);}};
  });
}
function readDrag(e){try{return JSON.parse(e.dataTransfer.getData('text/plain'));}catch{return null;}}
$('canvas').ondragover=e=>e.preventDefault();
$('canvas').ondrop=e=>{e.preventDefault();if(proposal){status('변경 제안을 먼저 반영하거나 취소해 주세요.');return;}const value=readDrag(e);if(!value)return;const box=$('canvas').getBoundingClientRect();const pos={x:Math.max(12,Math.min(486,e.clientX-box.left-90)),y:Math.max(12,e.clientY-box.top-30)};
  if(value.op==='add'){const next=add(draft,value.kind,pos);selected=next.nodes.at(-1).id;commit(next,'업무를 추가했습니다. 앞뒤 단계를 연결해 주세요.');}
  if(value.op==='move'){const next=clone(draft),node=next.nodes.find(n=>n.id===value.id);if(node){Object.assign(node,pos);commit(next,'배치만 바꿨습니다. 업무 순서와 조건은 그대로입니다.',{layout:true});}}
};
$('palette').innerHTML=Object.entries(TYPES).filter(([kind])=>kind!=='start').map(([kind,item])=>`<button draggable="true" data-add="${kind}">${item.label}</button>`).join('');
document.querySelectorAll('[data-add]').forEach(button=>{button.onclick=()=>{if(proposal){status('변경 제안을 먼저 반영하거나 취소해 주세요.');return;}const next=add(draft,button.dataset.add);selected=next.nodes.at(-1).id;commit(next,'업무를 추가했습니다. 다음 단계 연결로 순서를 정해 주세요.');};button.ondragstart=e=>e.dataTransfer.setData('text/plain',JSON.stringify({op:'add',kind:button.dataset.add}));});
$('title').onchange=e=>{const next=clone(draft);next.title=e.target.value;commit(next,'업무 이름을 초안에 반영했습니다.');};
$('new').onclick=()=>{selected='n1';commit(blank(),'빈 업무 방식입니다. 필요한 업무를 추가해 주세요.');};
$('template').onclick=()=>{selected='n1';commit(example(),'마감 점검 예시를 가져왔습니다. 매장 상황에 맞게 바꿔 보세요.');};
$('undo').onclick=()=>{const previous=history.pop();if(!previous)return;draft=previous.draft;active=previous.active;pending=null;proposal=null;render();status('마지막 변경을 되돌렸습니다. 실제 업무 효과를 되돌리는 기능은 아닙니다.');};
$('trial').onclick=()=>{const d=visible(),list=issues(d);status(list.length?'예시 확인 전에 빠진 설정을 보완해 주세요.':d.nodes.some(n=>n.kind==='calculate')?'예시 경로를 확인했습니다. 합성 매출 100,000원 − 원재료비 30,000원 = 직접원가 마진 70,000원입니다. 실제 실행은 하지 않았습니다.':'연결과 필수 설정을 확인했습니다. 실제 자료 조회·결과 검증·알림은 실행하지 않았습니다.');};
$('apply').onclick=()=>{if(issues(draft).length){status('확인할 설정을 먼저 보완해 주세요.');return;}active=true;render();status('시안에서 다음 회차 적용 상태를 표시했습니다. 실제 업무를 예약하거나 실행하지 않았습니다.');};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&pending){pending=null;render();status('연결 선택을 취소했습니다.');}});
document.querySelectorAll('[data-view]').forEach(button=>{if(button.tagName!=='BUTTON')return;button.onclick=()=>{document.querySelector('.workspace').dataset.view=button.dataset.view;document.querySelectorAll('.view-tabs button').forEach(b=>b.setAttribute('aria-selected',String(b===button)));};});
function message(text,who='assistant'){const el=document.createElement('div');el.className=`message ${who}`;el.textContent=text;$('messages').append(el);$('messages').scrollTop=$('messages').scrollHeight;return el;}
const samples=['매일 마감 후 매출과 원재료비를 확인해 줘.','금요일만 저녁 7시로 바꿔 줘. 나머지는 그대로.','어제 마감 점검이 왜 끝나지 않았어?'];
message('이 업무를 처음부터 만들거나, 필요한 부분만 바꾸거나, 막힌 이유를 함께 확인할 수 있어요. 왼쪽에서는 대화 없이 직접 만들 수도 있습니다.');
const sampleBox=document.createElement('div');sampleBox.className='samples';samples.forEach((text,i)=>{const b=document.createElement('button');b.textContent=['말로 새 업무 만들기','시간만 바꿔 보기','막힌 이유 확인하기'][i];b.onclick=()=>{$('chat-input').value=text;$('chat-input').focus();};sampleBox.append(b);});$('messages').append(sampleBox);
$('chat-form').onsubmit=e=>{e.preventDefault();const text=$('chat-input').value.trim();if(!text)return;if(proposal){$('chat-status').textContent='현재 변경 제안을 반영하거나 취소한 뒤 이어서 보내 주세요.';return;}$('chat-status').textContent='';message(text,'user');$('chat-input').value='';
  if(text.includes('왜')||text.includes('어제')){const m=message('예시 기록에서는 원재료비 자료가 들어오지 않아 마진을 확정하지 못했습니다. 매출 확인은 끝났고, 다음 단계는 원가 자료 확인입니다. 업무 방식 수정과 지난 회차의 복구는 따로 처리합니다.');const b=document.createElement('button');b.className='compact';b.textContent='자료 확인 블록 보기';b.onclick=()=>{selected=draft.nodes.find(n=>n.kind==='read')?.id??draft.nodes[0].id;document.querySelector('.workspace').dataset.view='flow';document.querySelectorAll('.view-tabs button').forEach(t=>t.setAttribute('aria-selected',String(t.dataset.view==='flow')));render();$('inspector-title').scrollIntoView({block:'center'});};m.append(document.createElement('br'),b);return;}
  if(!text.includes('금요일')&&!text.includes('매일 마감')){message('이 화면 시안에서는 위 세 가지 예시 문장을 체험할 수 있습니다. 실제 대화 해석은 연결하지 않았습니다. 왼쪽 GUI에서는 직접 업무를 만들어 보세요.');return;}
  proposal=text.includes('금요일')?clone(draft):example();if(text.includes('금요일'))proposal.friday='19:00';selected='n1';render();
  const m=message(text.includes('금요일')?'금요일 시작만 오후 7시로 바꾸는 내용입니다. 다른 요일, 업무 연결, 결과 기준과 블록 배치는 유지합니다.':'마감 후 자료 확인 → 마진 계산 → 결과 대조 → 앱에서 알림 순서입니다. 실제 자료나 외부 계정은 연결하지 않은 예시입니다.');
  const box=document.createElement('div');box.className='diff';const title=document.createElement('strong');title.textContent=text.includes('금요일')?`금요일 ${draft.friday} → 19:00`:'마감 업무 방식 제안';box.append(title);const row=document.createElement('div');const accept=document.createElement('button');accept.className='primary compact';accept.textContent='변경 반영';const cancel=document.createElement('button');cancel.className='compact';cancel.textContent='제안 취소';
  const candidate=proposal;
  accept.onclick=()=>{if(proposal!==candidate){title.textContent='현재 제안이 아닙니다. 최신 내용을 확인해 주세요.';return;}const next=clone(candidate);commit(next,'대화의 변경을 같은 업무 정의에 반영했습니다.');accept.disabled=true;cancel.disabled=true;title.textContent='초안에 반영했습니다 · 실제 운영 적용 전';};
  cancel.onclick=()=>{if(proposal!==candidate)return;proposal=null;render();accept.disabled=true;cancel.disabled=true;title.textContent='제안을 취소했습니다';status('기존 업무 방식은 유지했습니다.');};row.append(accept,cancel);box.append(row);m.append(box);$('messages').scrollTop=$('messages').scrollHeight;
};
render();status('마감 점검 예시입니다. 직접 만들기를 누르면 빈 화면에서 시작할 수 있습니다.');
