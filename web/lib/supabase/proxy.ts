import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

const PUBLIC_PREFIXES = ['/login', '/auth/', '/api/test/', '/_next/', '/manifest.webmanifest'];

export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });
  const path = request.nextUrl.pathname;
  if (PUBLIC_PREFIXES.some((prefix) => path === prefix || path.startsWith(prefix))) return response;
  // API fetch는 redirect 대신 401 JSON — redirect를 따라간 클라이언트가 로그인 HTML(200)을
  // 빈 객체로 삼켜 세션 만료 원인이 사라지는 문제 방지. 실제 identity 검증은 각 route의
  // getVerifiedIdentity가 수행한다(E2E 쿠키는 HMAC 검증 — lib/e2e-session.ts).
  const isApi = path.startsWith('/api/');
  if (isE2EMockEnabled() && request.cookies.has('storeos_e2e_session')) return response;

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) {
    if (isApi) return NextResponse.json({ detail: '인증이 구성되지 않았습니다.' }, { status: 401 });
    return NextResponse.redirect(new URL('/login?reason=auth_not_configured', request.url));
  }
  const supabase = createServerClient(url, key, {
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll: (items) => {
        items.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        items.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
      },
    },
  });
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims) {
    if (isApi) return NextResponse.json({ detail: '로그인이 필요합니다.' }, { status: 401 });
    return NextResponse.redirect(new URL('/login', request.url));
  }
  return response;
}
