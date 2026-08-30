import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { coverage, readsField, schemaFields, stripComments } from '@/lib/contract-coverage';

/**
 * 🔴 **미표시 필드 상한 래칫** (PLAN_56 Phase 1).
 *
 * 이 숫자는 목표가 아니라 **현재 부채**다 — 2026-08-25 실측값 그대로다. Phase 2·4·5·6 이
 * 화면을 두껍게 만들며 **내린다.**
 *
 * 🔒 **올릴 수 없다.** 상한을 현재값보다 높게 잡으면 그 차이가 조용히 쓸 수 있는 예산이
 *    되고, 예산은 반드시 쓰인다(`design-tokens.test.ts` 의 래칫과 같은 규칙).
 *
 * ⚠️ **이 센서는 "소스에 접근 모양이 있는가" 만 본다.** 정책 화면이 `thresholds` 를
 *    *새 정책 payload 를 만들 때* 읽으면 여기서는 "읽음" 이고, **화면에 안 보여도**
 *    통과한다. 즉 이 센서는 **얇아지는 것을 막지, 두꺼움을 증명하지 않는다.**
 *    표시 쪽은 `e2e/demo/tests/04-policies.spec.ts` 같은 실 데이터 E2E 가 지킨다.
 */
const UNREAD_BUDGET = {
  /*
    §RED§ **26 → 5** (PLAN_56 Phase 6). 알림함이 여덟 필드를 더 그린다 — 중요도 ·
       자료 출처 · 상태 근거 · 권한 범위 · 재시도 · 취소 · 다음 확인 · 최근 수신.
       (`due_at` 은 타입에서까지 빠져 있어 별도로 되살렸다.)

    남은 다섯은 **의도된 미표시**다. 상한을 이 다섯에 맞춰 못박아 두면 새로 생기는
    미표시는 반드시 빨개진다.

    · `approval_id`                  — 승인 검토함에 **항목별 경로가 없다.** 목록이
                                       목적지라 이 id 를 놓을 자리가 없다. 경로가
                                       생기면 그때 읽는다.
    · `case_version`                 — 낙관적 잠금용 내부 번호. 점주에게 뜻이 없다.
    · `primary_capability_id`        — 어느 기능이 만들었는지는 `feature_id` 라벨이
    · `contributing_capability_refs`   이미 **사람 말로** 말한다. 원시 id 를 함께
                                       그리면 같은 사실이 두 벌이 되고 한쪽만 은어다.
    · `delivery_evidence_level`      — `CONTRACT_ONLY … PRODUCTION_ACTIVE` 는 **우리
                                       내부 성숙도 등급**이지 매장의 사실이 아니다.
                                       출시 게이트가 읽는 값이고 점주 화면의 값이 아니다.
  */
  BriefingItemDTO: 5,
  MarginLineDTO: 8,
  /*
    남은 셋은 **의도된 미표시**다 (PLAN_56 Phase 4). 상한을 이 셋에 맞춰 못박아 두면
    새로 생기는 미표시는 반드시 빨개진다.

    · `policy_id`              — 정책 묶음의 내부 id. 화면은 `v번호`로 세대를 가리키고,
                                 감사에 필요한 지목값은 `canonical_hash` 가 이미 한다.
    · `delegation_policy_ref`  — `policy_refs` 가 같은 값을 **사람 말로** 이미 그린다.
    · `delegation_policy_hash` — `compiled_authorization_digest` 와 같은 자리를 두 번
                                 말하는 값이다. 지문을 두 개 그리면 둘 다 안 읽힌다.
  */
  DelegationPolicyVersionDTO: 1,
  DelegationPolicyEffectiveDTO: 2,
} as const;

/**
 * 화면 쪽 소비자 — **렌더에 관여하는 파일만** 넣는다.
 *
 * 🔴 처음엔 `manager-types.ts`(타입 선언)를 넣었더니 알림함의 미표시가 26 → 19 로
 *    보였다. 타입 선언은 필드 이름을 전부 적으므로 **아무것도 안 그려도 전부 읽음**이
 *    된다 — 센서가 자기 대상을 자기가 만족시키는 모양이다.
 */
const CONSUMERS: Record<keyof typeof UNREAD_BUDGET, string[]> = {
  // 🔴 렌더가 `lib/inbox-item.ts` · `components/InboxItemCard.tsx` 로 내려갔다
  //    (PLAN_56 Phase 6). 이 두 줄이 없으면 센서는 **화면이 얇아진 것처럼** 본다.
  BriefingItemDTO: [
    'app/notifications/page.tsx',
    'lib/notification-inbox.ts',
    'lib/inbox-item.ts',
    'components/InboxItemCard.tsx',
  ],
  MarginLineDTO: ['lib/feature-views.ts'],
  // 🔴 **로직이 파일을 옮기면 이 목록이 낡는다** (PLAN_56 Phase 4 실측).
  //    이력 렌더가 `lib/delegation-policy-view.ts` 로 내려가자 센서가 갑자기
  //    미표시 5 → 7 로 **늘었다** — 화면이 얇아진 것이 아니라 센서가 눈을 감은 것이다
  //    (`[[refactor-blinds-the-sensor]]` 의 거울상).
  DelegationPolicyVersionDTO: [
    'components/DelegationPolicySurface.tsx',
    'lib/delegation-policy-view.ts',
  ],
  DelegationPolicyEffectiveDTO: [
    'components/DelegationPolicySurface.tsx',
    'lib/delegation-policy-view.ts',
  ],
};

/*
  ⚠️ **이 센서가 못 보는 것 둘** (뮤테이션 실측 2026-08-25):

  1. **읽었는데 안 그렸다.** 센서는 `item.data_source_mode` 접근을 세지 그 값이 화면에
     오르는지는 모른다. 카드에서 `<dd>{view.dataSource}</dd>` 를 지워도 **초록이었다.**
  2. **표시 모델의 이름이 계약 필드와 같으면 헛맞는다.** `readsField('severity')` 는
     `.severity` 접근을 찾는데, 뷰모델도 `view.severity` 라 **계약 쪽을 안 읽어도**
     읽음으로 세어진다(`item.severity` 를 지워 봐도 초록이었다). 이름이 다른
     `data_source_mode` → `dataSource` 에서는 정상적으로 빨개졌다.

  🔒 그 둘의 몫은 **실 데이터 데모 E2E** 다(`e2e/demo/tests/`). 화면을 열어
     글자를 본다 — 여기서 초록인 것을 "화면에 떴다" 로 읽지 마라.
*/
const generated = readFileSync(join(process.cwd(), 'lib/api/generated.ts'), 'utf8');
const read = (relative: string) => readFileSync(join(process.cwd(), relative), 'utf8');

describe('계약 필드 소비 — 백엔드가 보낸 것을 화면이 버리지 않는가', () => {
  for (const schema of Object.keys(UNREAD_BUDGET) as (keyof typeof UNREAD_BUDGET)[]) {
    it(`${schema} 의 미표시 필드가 예산을 넘지 않는다`, () => {
      const result = coverage(schema, generated, CONSUMERS[schema].map(read));
      // 🔒 양성 대조 — 필드를 한 개도 못 뽑았으면 아래 단언은 공허하다.
      expect(result.total, `${schema} 필드를 못 뽑았다 — generated.ts 형식이 바뀌었나`).toBeGreaterThan(5);
      expect(
        result.unread.length,
        `${schema} 미표시 ${result.unread.length}개: ${result.unread.join(' ')}\n` +
          `상한을 올리지 마라 — 화면이 읽게 만들거나, 안 읽는 이유를 여기 주석으로 적어라`,
      ).toBeLessThanOrEqual(UNREAD_BUDGET[schema]);
    });
  }
});

describe('🔒 센서 자체 (양성 대조)', () => {
  it('generated.ts 에서 필드 이름을 뽑는다', () => {
    const fields = schemaFields(generated, 'MarginLineDTO');
    expect(fields).toContain('units_sold');
    expect(fields).toContain('zone');
    // 이 스키마에 없는 이름은 안 나온다.
    expect(fields).not.toContain('hourly_wage_krw');
  });

  it('없는 스키마는 조용히 빈 목록이 아니라 오류다', () => {
    // 🔒 이름이 바뀌었는데 0개가 돌아오면 그 뒤 단언이 **전부 공허하게 통과**한다.
    expect(() => schemaFields(generated, 'NoSuchDTO')).toThrow();
  });

  it('접근 모양만 읽음으로 센다', () => {
    expect(readsField(['const x = row.units_sold;'], 'units_sold')).toBe(true);
    expect(readsField(["row['units_sold']"], 'units_sold')).toBe(true);
    // 🔴 맨 문자열 포함으로 세면 이런 것에 얻어걸린다.
    expect(readsField(['const label = "units_sold_total";'], 'units_sold')).toBe(false);
    expect(readsField(['const other = row.units;'], 'units_sold')).toBe(false);
  });

  it('🔴 주석 안의 필드 이름은 읽음이 아니다', () => {
    // 설명은 대상 안에 산다 — 주석 밀도가 높은 이 레포에서 특히 위험하다.
    const source = stripComments(`
      /* units_sold 는 나중에 그린다 */
      // sell_price_krw 도 마찬가지
      const x = row.zone;
    `);
    expect(readsField([source], 'units_sold')).toBe(false);
    expect(readsField([source], 'sell_price_krw')).toBe(false);
    expect(readsField([source], 'zone')).toBe(true);
  });

  it('🔒 URL 의 `//` 를 주석으로 오해하지 않는다', () => {
    const source = stripComments("const url = 'https://api.example/v1';\nconst x = row.zone;");
    expect(source).toContain('https://api.example/v1');
    expect(readsField([source], 'zone')).toBe(true);
  });
});
