import {expect,it} from 'vitest';
import {COMPANION_OBSTACLE_SELECTOR,nearestSpot,clearPosition,clearSegment,findJourney,journeyOffsets,type CompanionArea} from './manager-companion-path';
it('keeps journey offsets valid at fractional endpoints and degenerate paths',()=>{
  for(const [points,duration,lead] of [
    [[{x:0,y:0},{x:20.06,y:0}],720+20.06/.024,720],
    [[{x:0,y:0},{x:112.6,y:0}],720+112.6/.024,720],
    [[{x:0,y:0},{x:0,y:0},{x:0,y:0}],320,0],
    [[{x:0,y:0},{x:0,y:0},{x:.001,y:.002}],720.1,720],
    [[{x:0,y:0},{x:1,y:1}],320,320],
  ] as const){
    const offsets=journeyOffsets(points,duration,lead);
    expect(offsets.every((value,i)=>Number.isFinite(value)&&value>=0&&value<=1&&(!i||value>=offsets[i-1]))).toBe(true);
    expect(offsets.at(-1)).toBe(1);
  }
});
const area:CompanionArea={left:8,right:1100,top:8,bottom:620,size:80};
it('keeps free positions anywhere in the viewport instead of snapping to an edge',()=>{
  for(const point of [{x:260,y:180},{x:750,y:440},{x:580,y:300}])expect(nearestSpot(area,[],point)).toEqual(point);
  expect(nearestSpot(area,[],{x:-100,y:900})).toEqual({x:8,y:620});
});
it('moves a blocked drop to nearby free space and rejects a full screen of controls',()=>{
  const obstacle={left:400,top:200,right:620,bottom:360};
  const point=nearestSpot(area,[obstacle],{x:430,y:240})!;
  expect(clearPosition(area,[obstacle],point)).toBe(true);
  expect(nearestSpot(area,[{left:0,top:0,right:1280,bottom:900}],point)).toBeNull();
});
it('checks the actual diagonal sweep rather than its whole bounding rectangle',()=>{
  expect(clearSegment(area,[{left:100,top:400,right:160,bottom:470}],{x:100,y:100},{x:700,y:500})).toBe(true);
  expect(clearSegment(area,[{left:400,top:240,right:460,bottom:300}],{x:100,y:100},{x:700,y:500})).toBe(false);
});
it('finds a route around controls to the opposite side of the workspace',()=>{
  const obstacles=[{left:450,top:100,right:550,bottom:450}];
  const route=findJourney(area,obstacles,{x:800,y:240},{x:200,y:240})!;
  expect(route.length).toBeGreaterThan(2);expect(route.at(-1)).toEqual({x:200,y:240});
  for(let i=1;i<route.length;i++)expect(clearSegment(area,obstacles,route[i-1],route[i])).toBe(true);
});
it('does not jump through a wall of controls',()=>{
  expect(findJourney(area,[{left:450,top:0,right:550,bottom:900}],{x:800,y:240},{x:200,y:240})).toBeNull();
});
it('treats status badges as obstacles so the companion never covers a store state (webapp-upgrade F11)',()=>{
  // 390px 등록 진행에서 캐릭터가 '위치 확인 필요' 배지를 덮어 '위치 확인 필'까지만 읽혔다(R21).
  const parts=COMPANION_OBSTACLE_SELECTOR.split(',');
  expect(parts).toContain('.state-badge');
  // 기존 회피 대상(조작 요소와 표시한 글자)은 그대로 남는다.
  for(const kept of ['button','a','input','[data-companion-obstacle]'])expect(parts).toContain(kept);
});
