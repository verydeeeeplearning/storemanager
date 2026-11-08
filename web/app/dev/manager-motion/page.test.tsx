import {afterEach,expect,it,vi} from 'vitest';
import Page from './page';
vi.mock('next/navigation',()=>({notFound:()=>{throw new Error('NEXT_NOT_FOUND');}}));
vi.mock('@/components/ManagerMotionLab',()=>({ManagerMotionLab:()=>null}));
afterEach(()=>vi.unstubAllEnvs());
it('does not expose the authoring screen in production',()=>{
  vi.stubEnv('NODE_ENV','production');
  expect(()=>Page()).toThrow('NEXT_NOT_FOUND');
});
