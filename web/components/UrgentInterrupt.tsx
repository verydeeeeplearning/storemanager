import Link from 'next/link';

import { featureLabel } from '@/lib/entitlements';
import type { ManagerBriefingItem } from '@/lib/manager-types';

/**
 * 긴급 인터럽트 배너 (PLAN_49 M4 · `42` §3 · 데모 `W-TODAY`).
 *
 * 🔒 **수신 해제 버튼이 없다.** 안전 관련(F09) 인터럽트는 사용자가 끌 수 없다
 *    (데모 `W-TODAY` states 4항). 닫기 버튼을 다는 순간 그 규칙이 깨진다.
 *
 * 🔒 **우리가 신고를 대신하지 않는다고 명시한다.** 사고 접수 화면이 119·기관 신고처럼
 *    보이면 점주가 신고를 미룬다 — 제품 문구가 사람의 안전 행동을 늦추면 안 된다.
 *
 * 🔒 **탭 이동 없이 1탭 진입** — 각 항목이 자기 결정 카드로 바로 간다.
 */

export function UrgentInterrupt({ items }: { items: ManagerBriefingItem[] }) {
  if (items.length === 0) return null;

  return (
    <div className="urgent-interrupt" role="alert" aria-labelledby="urgent-interrupt-title">
      <span className="urgent-mark" aria-hidden="true">
        🚨
      </span>
      <div className="urgent-body">
        <b id="urgent-interrupt-title">긴급 — 지금 확인이 필요합니다 ({items.length}건)</b>
        <ul>
          {items.map((item) => (
            <li key={item.id}>
              <Link href={`/cases/${item.case_id}`}>{item.title}</Link>
              <span className="reg-hint">
                {item.store?.name ?? '매장 미지정'} · {featureLabel(item.feature_id)}
              </span>
            </li>
          ))}
        </ul>
        <p className="urgent-disclaimer">
          이 서비스는 119 신고나 관계기관 신고를 대신하지 않습니다. 위급한 상황이면 먼저
          신고해 주세요.
        </p>
      </div>
    </div>
  );
}
