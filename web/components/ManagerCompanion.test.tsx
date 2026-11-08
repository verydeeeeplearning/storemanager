import { createRef } from 'react';
import Link from 'next/link';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ManagerCompanion, ManagerAvatarSlot } from './ManagerCompanion';

vi.mock('./ManagerAvatar',()=>({ManagerAvatar:({label='매니저에게 인사하기',state}:{label?:string;state:string})=><button className="manager-avatar" aria-label={label} data-state={state}><canvas/></button>}));
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals();});
it.each(['summary','card'])('keeps the full %s interaction region clear',async(kind)=>{
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    if(this.tagName==='SUMMARY'||this.classList.contains('hub-card'))return new DOMRect(900,650,124,118);
    if(this.tagName==='A')return new DOMRect(905,655,40,20);
    const point=this.style.transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3]),80*Number(point[3])):new DOMRect();
  });
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    {kind==='summary'?<details><summary>업무 이력</summary></details>:<ul><li className="hub-card"><Link href="/store/inventory">재고</Link></li></ul>}
  </ManagerCompanion>);
  await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const rect=document.querySelector('.manager-companion')!.getBoundingClientRect();
  expect(rect.right<=894||rect.bottom<=644||rect.left>=1030||rect.top>=774).toBe(true);
});
it('keeps explicitly protected reading content clear without treating all ordinary text as an obstacle',async()=>{
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    if(this.hasAttribute('data-companion-obstacle'))return new DOMRect(900,650,124,118);
    const point=this.style.transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3]),80*Number(point[3])):new DOMRect();
  });
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    <p data-companion-obstacle>읽어야 하는 업무 결과</p>
  </ManagerCompanion>);
  await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const host=document.querySelector<HTMLElement>('.manager-companion')!;
  expect(host.hidden).toBe(false);
  const rect=host.getBoundingClientRect();expect(rect.right<=894||rect.bottom<=644||rect.left>=1030||rect.top>=774).toBe(true);
});
it('allows a screen covered in ordinary text while retaining the interactive control boundary',async()=>{
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    if(this.dataset.testid==='body-text')return new DOMRect(0,0,window.innerWidth,window.innerHeight);
    if(this.dataset.testid==='action')return new DOMRect(100,100,150,50);
    const point=this.style.transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3]),80*Number(point[3])):new DOMRect();
  });
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    <p data-testid="body-text">Text can fill the workspace.</p><button data-testid="action">Save</button>
  </ManagerCompanion>);
  await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const host=document.querySelector<HTMLElement>('.manager-companion')!;
  expect(host.hidden).toBe(false);
  const rect=host.getBoundingClientRect();expect(rect.left>=250||rect.top>=150||rect.right<=100||rect.bottom<=100).toBe(true);
});
it('does not hide the character during a click at a fractional browser zoom',async()=>{
  vi.stubGlobal('PointerEvent',MouseEvent);
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    const point=this.style.transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3])*.9999,80*Number(point[3])*.9999):new DOMRect();
  });
  const show=vi.fn();
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={show} onClose={vi.fn()}><span/></ManagerCompanion>);
  const avatar=await screen.findByRole('button',{name:'매니저와 대화 열기'}),content=avatar.parentElement!,host=content.parentElement!;
  content.setPointerCapture=vi.fn();content.hasPointerCapture=()=>false;
  fireEvent.pointerDown(content,{button:0,clientX:960,clientY:700});
  await act(async()=>{fireEvent.resize(window);await new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()));});
  expect(host.hidden).toBe(false);
  fireEvent.pointerUp(content);fireEvent.click(avatar);expect(show).toHaveBeenCalledTimes(1);
});
it('moves the same canvas into and out of the dialog without duplicating the avatar',async()=>{
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    return this.classList.contains('manager-avatar-slot')?{x:850,y:100,left:850,top:100,right:914,bottom:164,width:64,height:64,toJSON(){}}:new DOMRect();
  });
  const dialog=createRef<HTMLDialogElement>(),show=vi.fn(),close=vi.fn();
  const tree=(open:boolean)=><ManagerCompanion enabled open={open} reduced={false} dialog={dialog} onOpen={show} onClose={close}>
    <dialog id="manager-conversation-panel" ref={dialog} open={open}><ManagerAvatarSlot state="working" event="m" visible={open} reduced={false}/></dialog>
  </ManagerCompanion>;
  const view=render(tree(false));
  await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const canvas=document.querySelector('canvas');
  fireEvent.click(screen.getByRole('button',{name:'매니저와 대화 열기'}));expect(show).toHaveBeenCalledTimes(1);
  view.rerender(tree(true));
  await waitFor(()=>expect(dialog.current!.querySelector('canvas')).toBe(canvas));
  expect(document.querySelectorAll('canvas')).toHaveLength(1);
  fireEvent.keyDown(screen.getByRole('button',{name:'매니저에게 인사하기'}),{key:'Escape'});
  expect(close).toHaveBeenCalledTimes(1);
  view.rerender(tree(false));
  await waitFor(()=>expect(dialog.current!.querySelector('canvas')).toBeNull());
  expect(document.querySelector('canvas')).toBe(canvas);
  view.unmount();expect(document.querySelector('.manager-companion')).toBeNull();
});
it('retains the ordinary in-panel avatar when there is no workspace companion',()=>{
  render(<ManagerAvatarSlot state="idle" event="" visible reduced/>);
  expect(screen.getByRole('button',{name:'매니저에게 인사하기'})).toBeTruthy();
});
it('keeps a matching current store state outside the panel and rejects a previous store',async()=>{
  const tree=(storeId:string)=><ManagerCompanion enabled open={false} storeId={storeId} scopeKey={storeId} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    <ManagerAvatarSlot state="working" event="c:2" scope="a:conversation" storeId="a" visible reduced={false}/>
  </ManagerCompanion>;
  const view=render(tree('a'));
  await waitFor(()=>expect(screen.getByRole('button',{name:'매니저와 대화 열기'}).getAttribute('data-state')).toBe('working'));
  view.rerender(tree('b'));
  await waitFor(()=>expect(screen.getByRole('button',{name:'매니저와 대화 열기'}).getAttribute('data-state')).toBe('idle'));
});

it('lets the return journey finish when focus comes back from the closed panel',async()=>{
  const animations:{cancel:ReturnType<typeof vi.fn>;onfinish:null|(()=>void)}[]=[];
  let displayed:DOMRect|undefined;
  const rectangle=(transform:string)=>{
    const point=transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3]),80*Number(point[3])):new DOMRect();
  };
  vi.stubGlobal('requestAnimationFrame',vi.fn(()=>1));
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    if(this.classList.contains('manager-avatar-slot'))return new DOMRect(850,100,64,64);
    return this.classList.contains('manager-companion')&&displayed?displayed:rectangle(this.style.transform);
  });
  const animate=vi.fn((frames:Keyframe[])=>{
    displayed=rectangle(String(frames[0].transform));
    const animation={cancel:vi.fn(()=>{displayed=undefined;}),onfinish:null};animations.push(animation);return animation;
  });
  const original=HTMLElement.prototype.animate;
  HTMLElement.prototype.animate=animate as unknown as typeof original;
  const dialog=createRef<HTMLDialogElement>();
  const tree=(open:boolean)=><ManagerCompanion enabled open={open} reduced={false} dialog={dialog} onOpen={vi.fn()} onClose={vi.fn()}>
    <dialog id="manager-conversation-panel" ref={dialog} open={open}><ManagerAvatarSlot state="idle" event="" visible={open} reduced={false}/></dialog>
  </ManagerCompanion>;
  const view=render(tree(true));
  try{
    await screen.findByRole('button',{name:'매니저에게 인사하기'});
    view.rerender(tree(false));
    const returning=animations.at(-1)!;
    expect(returning).toBeTruthy();
    expect(returning.cancel).not.toHaveBeenCalled();
    fireEvent.focus(screen.getByRole('button',{name:'매니저와 대화 열기'}));
    expect(returning.cancel).not.toHaveBeenCalled();
  }finally{view.unmount();HTMLElement.prototype.animate=original;}
});

it('keeps pointer ownership through layout changes and hides an obstructed drag until release',async()=>{
  vi.stubGlobal('PointerEvent',MouseEvent);
  let obstructed=false;
  vi.spyOn(HTMLElement.prototype,'getBoundingClientRect').mockImplementation(function(this:HTMLElement){
    if(this.dataset.testid==='obstacle')return obstructed?new DOMRect(900,650,124,118):new DOMRect();
    const point=this.style.transform.match(/translate3d\(([-\d.]+)px,([-\d.]+)px,0\) scale\(([-\d.]+)\)/);
    return point?new DOMRect(Number(point[1]),Number(point[2]),80*Number(point[3]),80*Number(point[3])):new DOMRect();
  });
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    <button data-testid="obstacle">New action</button>
  </ManagerCompanion>);
  const avatar=await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const content=avatar.parentElement!,host=content.parentElement!;
  content.setPointerCapture=vi.fn();content.hasPointerCapture=()=>true;content.releasePointerCapture=vi.fn();
  fireEvent.pointerDown(content,{button:0,clientX:960,clientY:700});
  const before=host.style.transform;
  obstructed=true;fireEvent.resize(window);
  await waitFor(()=>expect(host.hidden).toBe(true));
  expect(host.style.transform).toBe(before);
  fireEvent.pointerUp(content);
  await waitFor(()=>expect(host.hidden).toBe(false));
  expect(host.style.transform).not.toBe(before);
});

it.each(['modal','keyboard'])('ends an active drag when the %s needs the foreground',async(surface)=>{
  vi.stubGlobal('PointerEvent',MouseEvent);
  render(<ManagerCompanion enabled open={false} reduced={false} dialog={createRef()} onOpen={vi.fn()} onClose={vi.fn()}>
    <dialog data-testid="other-dialog" />
  </ManagerCompanion>);
  const avatar=await screen.findByRole('button',{name:'매니저와 대화 열기'});
  const content=avatar.parentElement!,host=content.parentElement!;
  content.setPointerCapture=vi.fn();
  fireEvent.pointerDown(content,{button:0,clientX:960,clientY:700});
  if(surface==='modal')screen.getByTestId('other-dialog').setAttribute('open','');
  else vi.stubGlobal('visualViewport',{height:window.innerHeight-300,addEventListener:vi.fn(),removeEventListener:vi.fn()});
  fireEvent.resize(window);
  await waitFor(()=>expect(host.hidden).toBe(true));
  fireEvent.pointerMove(content,{clientX:900,clientY:700});
  expect(host.hidden).toBe(true);
});
