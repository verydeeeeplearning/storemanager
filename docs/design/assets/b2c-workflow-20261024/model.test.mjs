import test from 'node:test';
import assert from 'node:assert/strict';
import {blank,example,add,connect,remove,semantic,issues,clone} from './model.mjs';
test('GUI만으로 유효한 흐름을 만들 수 있다',()=>{
  let d=blank(); for(const kind of ['read','verify','notify'])d=add(d,kind);
  for(const [from,to] of [['n1','n2'],['n2','n3'],['n3','n4']])d=connect(d,from,to);
  assert.deepEqual(issues(d),[]);
});
test('순환 연결과 결과 확인 우회를 차단한다',()=>{
  const d=example(); assert.throws(()=>connect(d,'n4','n2'),/반복/);
  assert.ok(issues(connect(d,'n3','n5')).some(t=>t.includes('결과 확인')));
});
test('배치 이동은 의미 변경이 아니며 시간만 수정하면 다른 블록을 보존한다',()=>{
  const d=example(),m=clone(d); m.nodes[1].x=100; assert.deepEqual(semantic(d),semantic(m));
  m.friday='19:00'; assert.notDeepEqual(semantic(d),semantic(m)); assert.deepEqual(m.edges,d.edges);
});
test('조건의 두 갈래가 필요하고 삭제 뒤 끊긴 경로를 알린다',()=>{
  const d=add(example(),'condition'); assert.ok(issues(d).some(t=>t.includes('두 조건')));
  assert.ok(issues(remove(example(),'n4')).some(t=>t.includes('결과 확인')));
});
test('빈 시각과 잘못된 시각은 적용 전 보완 대상이다',()=>{
  const d=example(); d.time=''; d.friday='25:10'; assert.ok(issues(d).some(t=>t.includes('시작 시간')));
});
test('추가한 블록은 기존 블록과 겹치지 않는 빈 곳에 놓인다',()=>{
  const d=example(),next=add(d,'condition',{x:464,y:260}),node=next.nodes.at(-1);
  assert.ok(d.nodes.every(n=>node.x>=n.x+190||node.x+190<=n.x||node.y>=n.y+176||node.y+176<=n.y));
});
test('금액 조건은 유효한 기준값 없이는 통과하지 않는다',()=>{
  const d=add(example(),'condition'),node=d.nodes.at(-1);node.condition='금액이 기준보다 작으면';
  assert.ok(issues(d).some(t=>t.includes('기준 금액')));node.threshold=-1;assert.ok(issues(d).some(t=>t.includes('기준 금액')));
  node.threshold=50000;assert.ok(!issues(d).some(t=>t.includes('기준 금액')));
});
