import { NextResponse } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';

export async function POST(request: Request) {
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  const identity = await getVerifiedIdentity();
  if (!identity) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  const body = await request.json() as { branch?: string };
  if (!body.branch) return NextResponse.json({ detail: 'branch_required' }, { status: 422 });
  const response = NextResponse.json({ status: 'seeded', branch: body.branch, tenantId: identity.tenantId });
  response.cookies.set('storeos_e2e_branch', body.branch, { httpOnly: true, sameSite: 'lax', path: '/' });
  return response;
}
