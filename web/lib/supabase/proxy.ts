import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';
import { isE2EMockEnabled } from '@/lib/e2e-mock';

const PUBLIC_PREFIXES = ['/login', '/auth/', '/api/test/', '/_next/', '/manifest.webmanifest'];

export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });
  const path = request.nextUrl.pathname;
  if (PUBLIC_PREFIXES.some((prefix) => path === prefix || path.startsWith(prefix))) return response;
  if (isE2EMockEnabled() && request.cookies.has('storeos_e2e_session')) return response;

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return NextResponse.redirect(new URL('/login?reason=auth_not_configured', request.url));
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
  if (error || !data?.claims) return NextResponse.redirect(new URL('/login', request.url));
  return response;
}
