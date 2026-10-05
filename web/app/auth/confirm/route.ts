import { type EmailOtpType } from '@supabase/supabase-js';
import { NextResponse, type NextRequest } from 'next/server';
import { getVerifiedIdentity } from '@/lib/auth';
import { INVITE_COOKIE, planCallback } from '@/lib/invite-flow';
import { staffRequestAuthPath, staffRequestReturnTarget } from '@/lib/staff-vacancy';
import { createClient, isServerSupabaseConfigured } from '@/lib/supabase/server';

export async function GET(request: NextRequest) {
  const tokenHash = request.nextUrl.searchParams.get('token_hash');
  const type = request.nextUrl.searchParams.get('type') as EmailOtpType | null;
  const values = request.nextUrl.searchParams.getAll('next');
  const returnTarget = staffRequestReturnTarget(values.length === 0 ? undefined : values.length === 1 ? values[0] : values);
  const login = (reason: string) => NextResponse.redirect(new URL(staffRequestAuthPath('/login', returnTarget, reason), request.url));
  if (!isServerSupabaseConfigured() || !tokenHash || !type) return login('invalid_link');
  const supabase = await createClient();
  const { error } = await supabase.auth.verifyOtp({ token_hash: tokenHash, type });
  if (error) return login('expired');
  // Existing-user OTP never provisions a workspace. The no-target landing remains unchanged.
  if (returnTarget.kind === 'absent') return NextResponse.redirect(new URL('/today', request.url));
  const plan = planCallback(request.cookies.get(INVITE_COOKIE)?.value);
  if (plan.kind === 'join') return NextResponse.redirect(new URL(plan.landing, request.url));
  if (returnTarget.kind === 'invalid') return login('invalid_link');
  const identity = await getVerifiedIdentity();
  if (!identity || !identity.accessToken) return login('unauthorized');
  return NextResponse.redirect(new URL(returnTarget.path, request.url));
}
