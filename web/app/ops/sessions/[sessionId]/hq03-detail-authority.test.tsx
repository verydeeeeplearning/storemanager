// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import Page from './page';
import { getVerifiedIdentity } from '@/lib/auth';

vi.mock('@/lib/auth',()=>({getVerifiedIdentity:vi.fn()}));
vi.mock('@/lib/shell-identity',()=>({loadShellIdentity:async()=>({initial:'A',role:'점주'})}));
vi.mock('@/lib/store-context-server',()=>({loadStoreContext:async()=>({status:{},selected:{id:'store-one',name:'1호점'}})}));
vi.mock('@/components/AppShell',()=>({AppShell:({children}:React.PropsWithChildren)=><main>{children}</main>}));
vi.mock('@/components/BackLink',()=>({BackLink:()=>null}));
vi.mock('@/components/GraceBanner',()=>({GraceBanner:()=>null}));
vi.mock('@/components/InspectionSession',()=>({InspectionSession:({canManage,canSubmitEvidence}:{canManage?:boolean;canSubmitEvidence?:boolean})=><div data-testid="authority" data-manage={canManage===true} data-evidence={canSubmitEvidence===true} />}));
afterEach(cleanup);

it.each(['owner','hq_admin','store_manager','staff','auditor','unknown',null])('passes separate verified evidence authority for %s',async(role)=>{
  vi.mocked(getVerifiedIdentity).mockResolvedValue(role===null?null:{role} as Awaited<ReturnType<typeof getVerifiedIdentity>>);
  render(await Page({params:Promise.resolve({sessionId:'session-one'})}));
  const surface=screen.getByTestId('authority');
  expect(surface.getAttribute('data-manage')).toBe(String(['owner','hq_admin','store_manager'].includes(role??'')));
  expect(surface.getAttribute('data-evidence')).toBe(String(['owner','hq_admin','store_manager','staff'].includes(role??'')));
});
