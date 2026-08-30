import { proxyFeaturePost } from '@/lib/manager-feature-route';

/**
 * 메뉴별 **변동비** 직접 입력 (PLAN_56 Phase 3 · 피드백 P3).
 *
 * 🔴 마진 화면은 오래 **재료비 하나만** 뺐다. 커피 한 잔에 같이 나가는 컵·뚜껑·홀더는
 *    어디에도 없어서, 마진이 실제보다 높게 보였다 — 그 숫자로 가격을 정하면 손해를 본다.
 *
 * 🔒 `source` 를 받지 않는다. 서버가 `user_input` 으로 못박는다 — `menu-costs` 와 같은
 *    규칙이다. 브라우저가 고를 수 있으면 수기 입력이 POS 인 척할 수 있다.
 */
export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/finance/menu-variable-costs', 'menu-variable-cost-entry');
}
