import type { Metadata } from 'next';
import { CustomerCaseIntake } from '@/components/CustomerCaseIntake';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseListView } from '@/lib/feature-views';

/**
 * 고객 문의 (F08) — 데모 `W-INQ` (PLAN_49 M4 · `_설계브리프` §4.1 E4d).
 *
 * ⚠️ 이 경로의 매장 질의명은 `storeId` 다(`store_id` 아님). 표기는 레지스트리가 소유하고
 *    `test_feature_screen_param_parity.py` 가 OpenAPI 와 대조한다 — 틀리면 422 인데
 *    화면에는 "불러오지 못했습니다"로만 보인다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '고객 문의' };

export default function InquiriesPage() {
  return (
    <FeatureScreenShell
      feature="F08"
      title="고객 문의"
      subtitle="답변 초안 승인"
      parse={(payload) =>
        parseListView(payload, { empty: '접수된 문의가 없습니다.', ready: '문의', detailPath: '/store/inquiries' })
      }
      footer={({ storeId }) => <CustomerCaseIntake storeId={storeId} />}
    />
  );
}
