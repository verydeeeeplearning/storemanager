import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ManagerAvatar } from './ManagerAvatar';
const { mount, pose, greet, converse, walk, frame, observe, context, attention, dispose }=vi.hoisted(()=>({mount:vi.fn(),pose:vi.fn(),greet:vi.fn(),converse:vi.fn(),walk:vi.fn(),frame:vi.fn(),observe:vi.fn(),context:vi.fn(),attention:vi.fn(),dispose:vi.fn()}));
vi.mock('@/lib/manager-avatar-renderer',()=>({mountAvatar:mount}));
beforeEach(()=>{vi.stubGlobal('WebGL2RenderingContext',function(){});mount.mockResolvedValue({pose,greet,converse,walk,frame,observe,context,attention,dispose});});
afterEach(()=>{vi.unstubAllGlobals();vi.clearAllMocks();});
it('forwards scoped observations to the single director without a second event deduplicator',async()=>{
  const props={state:'idle' as const,event:'m',visible:true,reduced:false,scope:'s:chat',expiresAt:Date.now()+30000};
  const view=render(<ManagerAvatar {...props} motion="reply" motionEvent="old"/>);
  await waitFor(()=>expect(observe).toHaveBeenCalledWith(expect.objectContaining({scope:'s:chat',motion:'reply',motionEvent:'old'})));
  for(const motion of ['sending','waiting','reply'] as const){
    view.rerender(<ManagerAvatar {...props} motion={motion} motionEvent={motion}/>);
    expect(observe).toHaveBeenLastCalledWith(expect.objectContaining({motion,motionEvent:motion}));
  }
  view.rerender(<ManagerAvatar {...props} scope="other:chat"/>);
  expect(observe).toHaveBeenLastCalledWith(expect.objectContaining({scope:'other:chat'}));
});
it('greets on click without changing or replaying the business state',async()=>{
  const view=render(<ManagerAvatar state="completed" event="case:2" visible reduced={false}/>);
  await waitFor(()=>expect(observe).toHaveBeenCalledWith(expect.objectContaining({state:'completed'})));
  pose.mockClear();
  fireEvent.click(screen.getByRole('button',{name:'매니저에게 인사하기'}));
  expect(greet).toHaveBeenCalledTimes(1);
  expect(pose).not.toHaveBeenCalled();
  expect(view.container.querySelector('.manager-avatar')?.getAttribute('data-state')).toBe('completed');
  view.rerender(<ManagerAvatar state="completed" event="case:2" visible reduced/>);
  fireEvent.click(screen.getByRole('button',{name:'매니저에게 인사하기'}));
  expect(greet).toHaveBeenCalledTimes(1);
});
it('disposes the hidden canvas and uses a new node so delayed context-loss cannot poison reopening',async()=>{
  const props={state:'idle' as const,event:'m',visible:true,reduced:false};
  const view=render(<ManagerAvatar {...props}/>);
  await waitFor(()=>expect(view.container.querySelector('[data-renderer="3d"]')).toBeTruthy());
  const first=view.container.querySelector('canvas');
  view.rerender(<ManagerAvatar {...props} visible={false}/>);
  expect(dispose).toHaveBeenCalledTimes(1);expect(first?.isConnected).toBe(false);
  view.rerender(<ManagerAvatar {...props}/>);
  await waitFor(()=>expect(mount).toHaveBeenCalledTimes(2));
  expect(view.container.querySelector('canvas')).not.toBe(first);
});
it('does not celebrate historic completion or load WebGL in reduced-motion mode',async()=>{
  const view=render(<ManagerAvatar state="completed" event="case:2" visible reduced={false}/>);
  await waitFor(()=>expect(observe).toHaveBeenCalledWith(expect.objectContaining({state:'completed'})));
  expect(pose).not.toHaveBeenCalledWith('completed',true);
  view.rerender(<ManagerAvatar state="completed" event="case:2" visible reduced/>);
  expect(view.container.querySelector('canvas')).toBeNull();
  expect(view.container.querySelector('[data-renderer="poster"]')).toBeTruthy();
});
it('recovers once from context loss then retains the static character without a retry loop',async()=>{
  const view=render(<ManagerAvatar state="idle" event="" visible reduced={false}/>);
  await waitFor(()=>expect(mount).toHaveBeenCalledTimes(1));
  view.container.querySelector('canvas')!.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
  await waitFor(()=>expect(mount).toHaveBeenCalledTimes(2));
  view.container.querySelector('canvas')!.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
  await waitFor(()=>expect(view.container.querySelector('canvas')).toBeNull());
  expect(mount).toHaveBeenCalledTimes(2);
});
