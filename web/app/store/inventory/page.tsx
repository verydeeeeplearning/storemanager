import type { Metadata } from 'next';
import { FeatureScreenShell } from '@/components/FeatureScreenShell';
import { parseInventoryView } from '@/lib/feature-views';

/**
 * 재고 · 발주 (F07) — 데모 `W-INV` (PLAN_49 M4 · `_설계브리프` §4.1 E4b).
 *
 * 🔒 **제안 전용이라는 사실을 화면에 남긴다**(`effect_capability`). 발주가 자동으로
 *    공급사에 전송된다고 오해하면, 점주는 확인하지 않고 넘어간다.
 */

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: '재고 · 발주' };

export default function InventoryPage() {
  return (
    <FeatureScreenShell
      feature="F07"
      title="재고 · 발주"
      subtitle="발주 후보 · 제안 전용"
      parse={parseInventoryView}
    />
  );
}
