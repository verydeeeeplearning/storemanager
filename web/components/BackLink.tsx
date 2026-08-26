import Link from 'next/link';

/**
 * **상위로 돌아가는 길** (PLAN_59 Phase 6 · 리뷰 A-05).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * `← <상위 이름>` 이 하위 화면 **20장 중 11장**에만 있었다. `/settings` 한 허브 안에서만
 * 봐도 8개 항목 중 4개만 있고 4개는 없다 — 같은 깊이, 같은 진입 경로인데 다르다.
 * 가장 자주 밟는 `/cases/<id>` 에도 없었고, 브라우저 뒤로가기는 **스크롤 위치를 복원하지
 * 않는다**(스크롤 컨테이너가 `main.pos-content` 라 브라우저 기본 복원이 걸리지 않는다).
 *
 * ## 🔒 왜 컴포넌트인가
 *
 * 종전에는 화면마다 `<p className="pending-wiring-owner"><Link>← 설정</Link></p>` 를 손으로
 * 적었다. 그 클래스는 **다른 일**(마진 화면의 *"제외된 비용"* 줄 등)에도 쓰여서, 되돌아가는
 * 링크만 세려고 하면 셀 수가 없었다 — 그래서 *"어느 화면에 없는가"* 를 묻는 검사가
 * 만들어진 적이 없다. 하나로 모으면 그 질문이 **`<BackLink` 를 세는 것**이 된다.
 *
 * ⚠️ 두 허브에서 도달하는 화면(`/ops/schedule` 은 `/ops` 와 `/store` 양쪽)은 온 곳을
 *    따라 적어야 하지만, 서버 컴포넌트는 referrer 를 모른다. 그래서 **주된 허브**를
 *    적고, 온 곳이 다르면 셸 레일이 그대로 남아 있다는 사실에 기댄다.
 */
export function BackLink({ href, label }: { readonly href: string; readonly label: string }) {
  return (
    <p className="back-link">
      <Link href={href}>← {label}</Link>
    </p>
  );
}
