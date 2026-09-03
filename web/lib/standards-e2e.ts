import 'server-only';

import { parseStandardsView } from '@/lib/standards';

/**
 * E2E 전용 기준 현황 fixture (SSOT §5 server-side mock 정책 · `PLAN_61` P6.6).
 *
 * `GET /api/standards` 는 BFF Route Handler 의 서버측 fetch 라 브라우저 route 인터셉트가
 * 불가능하다. `E2E_MOCK=1` **이고** 갈래 쿠키가 심긴 경우에만 이 fixture 가 나간다
 * (`shouldServeFixture`).
 *
 * 🔒 **두 줄이 서로의 대조군이다.** 하나는 확인 전(임시), 하나는 확인 후. 임시 표시가
 *    모든 줄에 붙으면 그것은 장식이고 아무도 읽지 않는다 — 6.6 의 두 번째 단언이 그
 *    장식화를 막는데, 대조군이 없으면 그 단언을 쓸 자리가 없다.
 *
 * ⚠️ **서빙 전에 실제 파서를 통과시킨다.** 파서를 못 넘는 fixture 는 모듈 적재에서
 *    시끄럽게 죽는다 — 조용히 통과하면 shape drift 를 화면이 대신 삼킨다.
 */

const TEMPLATE_ID = 'dddddddd-1111-4ddd-8ddd-ddddddddddd1';

const RAW = {
  card: {
    templateId: TEMPLATE_ID,
    templateVersion: 1,
    itemId: 'close_lock',
    label: '마감 후 출입문을 잠갔는지 확인하기',
    severityOnMiss: 'critical',
    defaultSource: 'industry:cafe',
    missCount: 2,
    observation: {
      lo: -12,
      hi: -8,
      samples: 24,
      windowDays: 30,
      metric: 'minutes_from_due',
    },
  },
  standards: [
    {
      templateId: TEMPLATE_ID,
      templateVersion: 1,
      itemId: 'close_lock',
      label: '마감 후 출입문을 잠갔는지 확인하기',
      severityOnMiss: 'critical',
      defaultSource: 'industry:cafe',
      confirmed: false,
      hasObservation: true,
    },
    {
      templateId: TEMPLATE_ID,
      templateVersion: 1,
      itemId: 'fridge_temp',
      label: '냉장고 온도 적기',
      severityOnMiss: 'warning',
      defaultSource: 'industry:cafe',
      confirmed: true,
      hasObservation: true,
    },
  ],
} as const;

if (parseStandardsView(RAW) === null) {
  throw new Error('standards fixture 가 표면 파서를 통과하지 못했다 — 모양이 어긋났다');
}

export const STANDARDS_FIXTURE = RAW;
