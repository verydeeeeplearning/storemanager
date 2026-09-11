// @vitest-environment jsdom
import { cleanup,render,screen } from '@testing-library/react';
import { afterEach,expect,it,vi } from 'vitest';
import Page from './page';
import { getVerifiedIdentity } from '@/lib/auth';
vi.mock('@/lib/auth',()=>({getVerifiedIdentity:vi.fn()}));
vi.mock('@/lib/shell-identity',()=>({loadShellIdentity:async()=>({initial:'S',role:'직원'})}));
vi.mock('@/components/StaffToday',()=>({StaffToday:()=>null}));
vi.mock('@/components/StaffInspections',()=>({StaffInspections:({role,initialStoreId}:{role:string;initialStoreId?:string})=><div data-testid="personal-inspections" data-role={role} data-store={initialStoreId}/>}));
afterEach(cleanup);
it.each(['staff','owner','auditor','unknown',null])('existing /work exposes personal inspections only for verified %s',async(role)=>{
 vi.mocked(getVerifiedIdentity).mockResolvedValue(role===null?null:{role,actorId:'actor',tenantId:'tenant'} as Awaited<ReturnType<typeof getVerifiedIdentity>>);
 render(await Page({searchParams:Promise.resolve({})}));
 expect(screen.queryByTestId('personal-inspections')!==null).toBe(role==='staff');
 expect(screen.getByRole('navigation',{name:'직원 메뉴'})).toBeTruthy();
 expect(screen.queryAllByRole('link').some(link=>/^\/(ops|margin|store)/.test(link.getAttribute('href')??''))).toBe(false);
});
