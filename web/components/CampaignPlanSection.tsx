import { CampaignPlanForm, type MenuChoice } from '@/components/CampaignPlanForm';
import { featureScreenOf } from '@/lib/feature-screens';
import { loadFeatureView } from '@/lib/feature-server';
import { parseMarginView, type CampaignPlanContext } from '@/lib/feature-views';

/**
 * 발송안 폼에 **메뉴 목록을 실어 주는** 서버 조각 (PLAN_54 C7 Phase 7).
 *
 * 🔴 발송안의 `menu_scope` 는 불투명 메뉴 참조를 요구한다. 그 목록이 어디서 오는가 —
 *    이 제품에서 메뉴를 아는 유일한 읽기 모델은 **마진**(`/v1/finance/margins`)이다.
 *    `MarginLineDTO` 가 `menu_id` 와 `name` 을 함께 싣고, 그것이 곧 후보다.
 *
 * ⚠️ **F05 조회를 빌린다는 사실을 숨기지 않는다.** F05 가 막혀 있으면 목록이 비고,
 *    폼은 *"마진 화면에서 메뉴와 원가를 먼저 입력해 주세요"* 라고 말한다 — 빈 드롭다운을
 *    말없이 두면 고장으로 읽힌다.
 * 🔒 메뉴를 못 읽는 것이 발송안 화면 전체를 막지는 않는다. 곁들이는 목록이지
 *    본문이 아니다(`loadMarginTrend` 가 같은 판단을 한다).
 */
export async function CampaignPlanSection({
  storeId,
  businessDate,
  plan,
}: {
  storeId: string;
  businessDate: string;
  plan: CampaignPlanContext | undefined;
}) {
  const margin = featureScreenOf('F05');
  const load = margin
    ? await loadFeatureView(margin, storeId, businessDate, parseMarginView)
    : null;
  const menus: MenuChoice[] =
    load?.kind === 'ok'
      ? load.data.items.map((item) => ({ id: item.id, name: item.title }))
      : [];

  return (
    <CampaignPlanForm
      storeId={storeId}
      opportunityId={plan?.opportunityId ?? null}
      recommended={plan?.recommended === true}
      mixedUnits={plan?.mixedUnits}
      menus={menus}
    />
  );
}
