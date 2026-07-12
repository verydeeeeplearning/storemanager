import { timingSafeEqual } from 'node:crypto';
import { NextResponse } from 'next/server';

function equal(left: string, right: string) {
  const a = Buffer.from(left); const b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(request: Request) {
  if (process.env.NODE_ENV === 'production' || process.env.E2E_MOCK !== '1') return NextResponse.json({ detail: 'not_found' }, { status: 404 });
  const expected = process.env.E2E_TEST_SECRET;
  const body = await request.json() as { email?: string; secret?: string; role?: string };
  if (!expected || !body.secret || !equal(body.secret, expected)) return NextResponse.json({ detail: 'unauthorized' }, { status: 401 });
  const value = Buffer.from(JSON.stringify({ actorId: body.email ?? 'e2e-user', tenantId: '11111111-1111-1111-1111-111111111111', role: body.role ?? 'owner' })).toString('base64url');
  const response = NextResponse.json({ status: 'ok' });
  response.cookies.set('storeos_e2e_session', value, { httpOnly: true, sameSite: 'lax', secure: false, path: '/', maxAge: 3600 });
  return response;
}
