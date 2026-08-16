import { type EmailOtpType } from '@supabase/supabase-js';
import { NextResponse, type NextRequest } from 'next/server';
import { createClient, isServerSupabaseConfigured } from '@/lib/supabase/server';

export async function GET(request: NextRequest) {
  const tokenHash = request.nextUrl.searchParams.get('token_hash');
  const type = request.nextUrl.searchParams.get('type') as EmailOtpType | null;
  if (!isServerSupabaseConfigured() || !tokenHash || !type) return NextResponse.redirect(new URL('/login?reason=invalid_link', request.url));
  const supabase = await createClient();
  const { error } = await supabase.auth.verifyOtp({ token_hash: tokenHash, type });
  // 🔒 목적지는 `/today` 다 — `/owner` 는 폐기 예정인 구 표면 라우트다(PLAN_49 §2.3).
  //    매직링크는 **기존 사용자 전용**(`shouldCreateUser:false`)이라 여기서 프로비저닝을
  //    하지 않는다. 신규 가입은 `/auth/callback` 이 담당한다.
  return NextResponse.redirect(new URL(error ? '/login?reason=expired' : '/today', request.url));
}
