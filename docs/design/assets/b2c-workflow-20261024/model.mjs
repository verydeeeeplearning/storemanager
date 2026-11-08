export const TYPES = {
  start: {label:'시작하기', detail:'정해진 시간에 시작합니다'},
  read: {label:'자료 확인', detail:'매출과 원재료비를 확인합니다'},
  calculate: {label:'금액 계산', detail:'같은 영업일의 금액을 계산합니다'},
  condition: {label:'조건 나누기', detail:'자료가 모두 있는지 확인합니다'},
  verify: {label:'결과 확인', detail:'원천과 계산 결과를 대조합니다'},
  notify: {label:'결과 알려 주기', detail:'확인된 결과를 앱에서 알려 줍니다'},
};
export const clone = value => JSON.parse(JSON.stringify(value));
export function blank(){ return {title:'새 업무 방식',time:'18:00',friday:'18:00',nodes:[{id:'n1',kind:'start',name:'마감 후 시작',x:32,y:56}],edges:[],sequence:1,revision:1}; }
export function example(){ const d=blank(); d.title='매일 마감, 남은 금액 확인'; d.nodes.push(
  {id:'n2',kind:'read',name:'매출·원재료비 확인',x:248,y:56},
  {id:'n3',kind:'calculate',name:'직접원가 마진 계산',x:464,y:56},
  {id:'n4',kind:'verify',name:'원천과 결과 대조',x:464,y:260},
  {id:'n5',kind:'notify',name:'확인한 결과 알려 주기',x:248,y:260});
  d.edges=[['n1','n2','next'],['n2','n3','next'],['n3','n4','next'],['n4','n5','next']]; d.sequence=5; return d; }
export function vacantPosition(nodes,preferred){
  const occupied=p=>nodes.some(n=>p.x<n.x+190&&p.x+190>n.x&&p.y<n.y+176&&p.y+176>n.y);
  if(preferred&&!occupied(preferred))return preferred;
  let slot=0,point;do{point={x:32+(slot%3)*216,y:56+Math.floor(slot/3)*204};slot++;}while(occupied(point));return point;
}
export function add(d,kind,position){ if(!TYPES[kind]||kind==='start')throw Error('추가할 수 없는 블록입니다.'); const out=clone(d); const id=`n${++out.sequence}`; out.nodes.push({id,kind,name:TYPES[kind].label,...vacantPosition(out.nodes,position),...(kind==='condition'?{condition:'자료가 모두 있으면'}:{})}); return out; }
export function canReach(d,from,to,seen=new Set()){ if(from===to)return true; if(seen.has(from))return false; seen.add(from); return d.edges.filter(e=>e[0]===from).some(e=>canReach(d,e[1],to,seen)); }
export function connect(d,from,to,branch='next'){
  const source=d.nodes.find(n=>n.id===from), target=d.nodes.find(n=>n.id===to);
  if(!source||!target)throw Error('연결할 블록이 없습니다.');
  if(source.kind==='notify'||target.kind==='start')throw Error('시작 블록으로 돌아가거나 결과 알림 뒤에 연결할 수 없습니다.');
  if(from===to||canReach(d,to,from))throw Error('같은 업무가 끝없이 반복되는 연결은 만들 수 없습니다.');
  if(source.kind==='condition'&&!['yes','no'].includes(branch))throw Error('조건의 어느 경로인지 골라 주세요.');
  const label=source.kind==='condition'?branch:'next'; const out=clone(d);
  out.edges=out.edges.filter(e=>!(e[0]===from&&e[2]===label)); out.edges.push([from,to,label]); return out;
}
export function remove(d,id){ const node=d.nodes.find(n=>n.id===id); if(!node||node.kind==='start')throw Error('시작 블록은 유지해야 합니다.'); const out=clone(d); out.nodes=out.nodes.filter(n=>n.id!==id); out.edges=out.edges.filter(e=>!e.includes(id)); return out; }
export function semantic(d){ return {title:d.title,time:d.time,friday:d.friday,nodes:d.nodes.map(({x,y,...n})=>n).sort((a,b)=>a.id.localeCompare(b.id)),edges:d.edges.map(e=>[...e]).sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)))}; }
export function issues(d){
  const result=[]; const start=d.nodes.find(n=>n.kind==='start');
  if(!d.title.trim())result.push('업무 이름을 적어 주세요.');
  if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(d.time)||!/^([01]\d|2[0-3]):[0-5]\d$/.test(d.friday))result.push('시작 시간을 정해 주세요.');
  if(!d.nodes.some(n=>n.kind==='read'))result.push('확인할 자료를 추가해 주세요.');
  if(!d.nodes.some(n=>n.kind==='verify'))result.push('결과 확인 단계를 추가해 주세요.');
  if(!d.nodes.some(n=>n.kind==='notify'))result.push('결과를 알려 줄 단계를 추가해 주세요.');
  for(const n of d.nodes){
    if(start&&!canReach(d,start.id,n.id))result.push(`${n.name}: 앞 단계와 연결해 주세요.`);
    const outgoing=d.edges.filter(e=>e[0]===n.id);
    if(n.kind==='condition'&&n.condition==='금액이 기준보다 작으면'&&(!Number.isSafeInteger(n.threshold)||n.threshold<0))result.push(`${n.name}: 비교할 기준 금액을 0원 이상의 정수로 적어 주세요.`);
    if(n.kind==='condition'&&(!outgoing.some(e=>e[2]==='yes')||!outgoing.some(e=>e[2]==='no')))result.push(`${n.name}: 두 조건의 경로를 연결해 주세요.`);
    else if(n.kind!=='notify'&&!outgoing.length)result.push(`${n.name}: 다음 단계를 연결해 주세요.`);
  }
  const verifiers=d.nodes.filter(n=>n.kind==='verify').map(n=>n.id);
  const withoutChecks={...d,edges:d.edges.filter(e=>!verifiers.includes(e[0])&&!verifiers.includes(e[1]))};
  for(const n of d.nodes.filter(n=>n.kind==='notify'))if(start&&canReach(withoutChecks,start.id,n.id))result.push(`${n.name}: 결과 확인을 거친 뒤 알려 주세요.`);
  return result;
}
