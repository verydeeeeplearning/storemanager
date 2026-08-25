import path from 'node:path';
import type { NextConfig } from 'next';

// 보안 응답 헤더 최소 세트 — 매직링크 세션 표면(점주/직원)의 clickjacking·MIME sniffing 방어.
// CSP는 Next 인라인 스크립트 요건 조사 후 Report-Only로 단계 도입한다(진단 보고서 #13).
const securityHeaders = [
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  // HTTPS 종단은 플랫폼(프록시)이 담당 — HSTS는 HTTPS 응답에서만 브라우저가 적용한다.
  { key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' },
];

const nextConfig: NextConfig = {
  // Cloud Run 컨테이너용 최소 런타임 번들(PLAN_47 B2). 이게 없으면 이미지에 node_modules
  // 전체를 실어야 하고, pnpm 워크스페이스 심링크까지 따라가야 한다.
  output: 'standalone',
  // standalone 출력의 추적 기준을 레포 루트로 잡는다 — 워크스페이스라 lockfile과
  // node_modules가 `web/` 위에 있다. 지정하지 않으면 Next가 루트를 잘못 추론한다.
  outputFileTracingRoot: path.join(import.meta.dirname, '..'),
  poweredByHeader: false,
  reactStrictMode: true,
  /*
    🔴 **Next 개발 인디케이터가 시연 자료 30장 전부에 찍혀 있었다** (실측 2026-08-25).
       화면 좌하단에 검은 원 하나가 제품의 아바타(`.pos-avatar`) 위에 겹쳐 앉는다.
       DOM 에는 없어서 — Next 가 별도로 그린다 — 어떤 센서도, `elementsFromPoint` 도
       그것을 보지 못했다. 캡처를 **눈으로 보고** 찾았다.
    ⚠️ 개발자에게는 쓸모가 있으므로 **끄는 것은 시연/캡처 서버뿐**이다. 일상 `pnpm dev`
       에서는 그대로 뜬다 — 스위트가 켜는 것을 개발 편의까지 끄는 데 쓰지 않는다.
  */
  devIndicators: process.env.STOREOS_HIDE_DEV_INDICATOR === '1' ? false : undefined,
  async headers() {
    return [{ source: '/(.*)', headers: securityHeaders }];
  },
};

export default nextConfig;
