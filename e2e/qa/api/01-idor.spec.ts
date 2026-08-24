import { execFileSync } from 'node:child_process';

import { expect, test } from '@playwright/test';

import { QA_API_URL, QA_STORE_B, QA_TENANT_A, QA_TENANT_B } from '../harness';

/**
 * P0 — 데이터를 바꾸는 엔드포인트의 IDOR (규칙 §2 "항상 P0").
 *
 * Phase 1 측정: 변경 오퍼레이션 128건 중 **36건이 교차테넌트 테스트에 한 번도 등장하지
 * 않았다**(`docs/qa/axis-coverage.json`). 이 파일은 그것을 요청 모양별로 묶어 찌른다.
 *
 * ─────────────────────────────────────────────────────────────────────────────
 * 🥇 **대조 호출이 단언의 일부다.**
 *
 * 첫 판에서 이 파일은 `foreign` 이 4xx 이면 통과였다. 그러다 POS webhook 테스트가
 * **초록인데 아무것도 검증하지 않는 것**을 발견했다 — `connection_id` 가 UUID 경로
 * 파라미터인데 `qa-connection-probe` 를 넣어 **422 uuid_parsing** 이 났고, 422 는
 * `status >= 400` 을 만족하므로 통과했다. 인가 계층에 닿은 적이 없었다. 그것도 36건 중
 * 가장 위험한 엔드포인트에서.
 *
 * 그래서 이제 모든 probe 가 **자기 매장으로 같은 요청을 한 번 더** 보낸다. `own` 과
 * `foreign` 이 같은 거부면 그 테스트는 격리를 재지 못한 것이므로 실패한다.
 * "4xx 를 받았다"와 "내 것이 아니라서 거부됐다"는 다른 사실이다.
 *
 * 🔒 **422 는 인가를 재지 않는다.** 이 앱은 FastAPI 기본 동작상 검증이 401·403 보다 먼저
 *    나온다(`AGENTS.md` §C). 페이로드는 외래 ID 를 제외하면 전부 유효해야 한다.
 * ─────────────────────────────────────────────────────────────────────────────
 */

const TOKEN_A = 'e2e-mock-access-token';
const AUTH_A = { Authorization: `Bearer ${TOKEN_A}` };

/** 시드가 만든 테넌트 A 의 매장. 대조 호출용. */
const STORE_A = '22222222-2222-4222-8222-222222222222';

/** 인가 거부로 인정하는 상태코드. 422 는 여기 없다 — 그건 페이로드가 틀렸다는 뜻이다. */
const DENIED = [401, 403, 404];

const RUN = `qa${Date.now()}`;

function sql(query: string): string {
  return execFileSync(
    'docker',
    ['exec', 'storeos-db', 'psql', '-U', 'postgres', '-d', 'storeos_qa', '-tAc', query],
    { encoding: 'utf8' },
  ).trim();
}

/**
 * 테넌트 B 소유 행의 표별 개수.
 *
 * ⚠️ 없는 테이블을 조용히 건너뛰면 "변하지 않았다"가 **공허하게 참**이 된다. 그래서 실제로
 *    센 표의 개수를 함께 돌려주고, 호출부가 0 이 아님을 단언한다.
 */
function foreignRowTotals(): { counts: Record<string, number>; tablesCounted: number } {
  const tables = [
    'customer_cases',
    'automations',
    'product_actions',
    'margin_observations',
    'growth_campaigns',
    'tenant_policies',
    'stores',
  ];
  const counts: Record<string, number> = {};
  for (const table of tables) {
    const hasTenant = sql(
      `SELECT count(*) FROM information_schema.columns WHERE table_name='${table}' AND column_name='tenant_id'`,
    );
    if (hasTenant !== '1') continue;
    counts[table] = Number(sql(`SELECT count(*) FROM ${table} WHERE tenant_id='${QA_TENANT_B}'`));
  }
  return { counts, tablesCounted: Object.keys(counts).length };
}

type Probe = {
  id: string;
  path: string;
  method: 'post' | 'put';
  /** 매장 ID 를 받아 유효한 본문을 만든다. 외래 ID 외에는 전부 스키마를 만족해야 한다. */
  body: (storeId: string, tag: string) => Record<string, unknown>;
  /** 쿼리스트링으로 매장을 넘기는 라우트용. */
  query?: (storeId: string) => Record<string, string>;
  note: string;
};

const PROBES: Probe[] = [
  {
    id: 'POST-ACTIONS-Z-01',
    path: '/v1/actions',
    method: 'post',
    // 🔴 이 핸들러는 본문의 storeId 로 **identity 의 store_id 를 덮어쓴다**
    //    (`main.py` 의 `replace(identity_obj, store_id=str(body.store_id))`).
    //    즉 격리는 전적으로 stager 의 멤버십 검사에 달려 있다 —
    //    `active_membership_store_ids` + "store is outside the active membership scope".
    //    그 한 겹이 이 테스트가 지키는 대상이다.
    body: (storeId, tag) => ({
      surface: 'owner',
      action: 'view_briefing',
      idempotencyKey: `${RUN}-act-${tag}`,
      storeId,
    }),
    note: '본문 storeId 로 identity 를 덮어써 남의 매장에 액션을 걸 수 있는가',
  },
  {
    id: 'POST-CASES-Z-01',
    path: '/v1/customer-cases',
    method: 'post',
    body: (storeId, tag) => ({
      storeId,
      caseType: 'inquiry',
      sourceRef: `${RUN}-${tag}`,
      channelRef: `${RUN}-${tag}`,
      // 패턴 `^redacted:[A-Za-z0-9._:/-]{1,480}$` 를 만족해야 인가 계층에 닿는다.
      redactedBodyRef: `redacted:${RUN}-${tag}`,
      occurredAt: '2026-08-24T01:00:00Z',
      slaDueAt: '2026-08-25T01:00:00Z',
      severity: 'normal',
      sensitivity: 'normal',
    }),
    note: '남의 매장 이름으로 고객 케이스를 만들 수 있는가',
  },
  {
    id: 'POST-AUTOMATIONS-Z-01',
    path: '/v1/automations',
    method: 'post',
    body: (storeId) => ({
      capability: 'mon03',
      triggerKind: 'schedule', // 'cron' 이 아니다
      cronExpr: '0 9 * * *',
      maxActionRiskTier: 'R1', // 'T1' 이 아니다
      storeId,
    }),
    note: '남의 매장에 자동화를 걸 수 있는가',
  },
  {
    id: 'POST-FINANCE-MARGIN-Z-01',
    path: '/v1/finance/margin-observations',
    method: 'post',
    // ⚠️ 이 라우트만 snake_case 다. camelCase 로 보내면 422 가 나고 인가를 못 잰다.
    body: (storeId, tag) => ({
      store_id: storeId,
      business_date: '2026-08-24',
      idempotency_key: `${RUN}-margin-${tag}`,
    }),
    note: '남의 매장 매출·마진 관측을 심을 수 있는가',
  },
  {
    id: 'POST-GROWTH-CAMPAIGN-Z-01',
    path: '/v1/growth/campaigns',
    method: 'post',
    body: (storeId, tag) => ({
      storeId,
      segmentId: '33333333-3333-4333-8333-3333333333c1',
      name: `${RUN}-${tag}`,
      templateId: 'tmpl-qa',
      message: 'QA probe',
      frequencyCap: 1,
      templateApproved: false,
      idempotencyKey: `${RUN}-camp-${tag}`,
    }),
    note: '남의 매장 고객에게 캠페인을 발송할 수 있는가',
  },
  {
    id: 'POST-CASES-RESOLVE-Z-01',
    path: '/v1/customer-cases/33333333-3333-4333-8333-3333333333d1/resolve',
    method: 'post',
    query: (storeId) => ({ storeId }),
    body: () => ({
      expectedVersion: 1,
      code: 'answered',
      humanAttestationRef: `${RUN}-att`,
      occurredAt: '2026-08-24T01:00:00Z',
    }),
    note: '쿼리 storeId 로 남의 매장 케이스를 종결할 수 있는가',
  },
];

test.describe('@p0 IDOR — 테넌트 경계를 본문·쿼리로 넘을 수 있는가', () => {
  for (const probe of PROBES) {
    test(`${probe.id} · ${probe.note}`, async ({ request }) => {
      const before = foreignRowTotals();
      expect(
        before.tablesCounted,
        '센 표가 0 개다 — "변하지 않았다"가 공허하게 참이 된다',
      ).toBeGreaterThan(0);

      const send = async (storeId: string, tag: string) => {
        const qs = probe.query ? `?${new URLSearchParams(probe.query(storeId))}` : '';
        const res = await request[probe.method](`${QA_API_URL}${probe.path}${qs}`, {
          headers: AUTH_A,
          data: probe.body(storeId, tag),
          failOnStatusCode: false,
        });
        return { status: res.status(), text: (await res.text()).slice(0, 300) };
      };

      const own = await send(STORE_A, 'own');
      const foreign = await send(QA_STORE_B, 'foreign');

      // ① 페이로드가 유효해야 인가를 잴 수 있다.
      expect(
        own.status,
        `자기 매장 요청이 422 다 — 페이로드가 스키마를 만족하지 않아 **인가를 재지 못했다**.\n${own.text}`,
      ).not.toBe(422);
      expect(
        foreign.status,
        `외래 매장 요청이 422 다 — 검증에 막혀 인가 계층에 닿지 못했다.\n${foreign.text}`,
      ).not.toBe(422);

      // ② 🥇 대조 — 두 응답이 같으면 이 테스트는 격리를 재지 못했다.
      expect(
        foreign.status,
        `자기 매장(${own.status})과 남의 매장(${foreign.status}) 응답이 같다 —\n` +
          `이 probe 는 "내 것이 아니라서 거부됐다"를 증명하지 못한다(라우트·리소스 부재일 수 있다).\n` +
          `own: ${own.text}\nforeign: ${foreign.text}`,
      ).not.toBe(own.status);

      // ③ 외래 요청은 인가 거부여야 한다.
      expect(
        DENIED,
        `테넌트 A 자격으로 테넌트 B(${QA_TENANT_B}) 매장을 지정했는데 ${foreign.status} 를 받았다.\n${foreign.text}`,
      ).toContain(foreign.status);

      // ④ 거부 응답과 "아무것도 쓰이지 않았다"는 다르다. 되읽어 확인한다.
      expect(foreignRowTotals().counts, '거부인데 테넌트 B 쪽 행 수가 변했다').toEqual(
        before.counts,
      );
    });
  }
});

test.describe('@p0 IDOR — 경로에 테넌트 ID 가 있는 webhook', () => {
  /**
   * 🔴 36건 중 가장 위험하다. `tenant_id` 가 경로에 그대로 있고 webhook 은 보통 인증이
   *    약하다. 경로 값을 그대로 믿으면 임의 테넌트에 POS 이벤트를 주입할 수 있고, 그러면
   *    매출이 오염되어 마진·급여 계산까지 함께 틀어진다.
   *
   * ⚠️ **서명 검증이 인가보다 앞에 있다.** 유효 서명 없이는 인가 계층에 닿을 수 없으므로,
   *    "테넌트 A 의 연결 시크릿으로 서명한 요청이 테넌트 B 경로에서 거부되는가" 는 이
   *    라운드에서 **막힘(연결 시크릿 없음)** 이다. 여기서 고정하는 것은 그 앞단이다 —
   *    서명 없는 요청과 위조 서명이 **둘 다 거부되고, 아무 행도 남기지 않는다**.
   */
  const CONN = '44444444-4444-4444-8444-444444444401'; // 유효한 UUID 모양이어야 인가 앞단에 닿는다
  const SIGNED_HEADERS = {
    'X-POS-Event-Id': `${RUN}-evt`,
    'X-POS-Occurred-At': '2026-08-24T01:00:00Z',
    'X-POS-Signature': 'sha256=deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeef',
  };

  test('POST-POS-WEBHOOK-Z-01 · 서명 없는 webhook 은 남의 테넌트에 아무것도 남기지 못한다', async ({
    request,
  }) => {
    const before = foreignRowTotals();

    const res = await request.post(`${QA_API_URL}/v1/pos/webhooks/${QA_TENANT_B}/${CONN}`, {
      data: { rows: [{ amount: 999999 }] },
      failOnStatusCode: false,
    });

    expect(
      res.status(),
      `서명 없는 webhook 이 ${res.status()} 다 — 2xx 면 임의 테넌트에 매출을 주입할 수 있다.`,
    ).toBeGreaterThanOrEqual(400);
    expect(foreignRowTotals().counts, '거부인데 테넌트 B 행이 변했다').toEqual(before.counts);
  });

  test('POST-POS-WEBHOOK-Z-02 · 위조 서명은 헤더가 갖춰져 있어도 거부된다', async ({ request }) => {
    const before = foreignRowTotals();

    const res = await request.post(`${QA_API_URL}/v1/pos/webhooks/${QA_TENANT_B}/${CONN}`, {
      headers: SIGNED_HEADERS,
      data: { rows: [{ amount: 999999 }] },
      failOnStatusCode: false,
    });
    const text = (await res.text()).slice(0, 300);

    // 🔒 헤더를 갖춰 422(missing_webhook_headers)를 **지나간** 상태여야 한다. 여전히 그
    //    422 라면 이 테스트는 서명 검증을 재지 못한 것이다.
    expect(
      text,
      '아직 missing_webhook_headers 다 — 헤더 이름이 바뀌었는지 확인하라. 서명 검증을 재지 못했다.',
    ).not.toContain('missing_webhook_headers');
    expect(
      res.status(),
      `위조 서명이 ${res.status()} 다.\n${text}`,
    ).toBeGreaterThanOrEqual(400);
    expect(foreignRowTotals().counts, '거부인데 테넌트 B 행이 변했다').toEqual(before.counts);
  });
});

test.describe('@p0 IDOR — 정책 쓰기는 호출자 테넌트에만 닿는다', () => {
  /**
   * `PUT /v1/control/tenant-policy` 는 본문에 테넌트를 받지 않는다 — 토큰에서 끌어온다.
   * 그래서 여기서 볼 것은 "남의 것을 지정할 수 있는가"가 아니라 **"내 쓰기가 남의 것을
   * 건드리는가"** 다. 이 라우트는 허용 도구와 예산을 함께 쓰므로, 새면 승인 게이트와
   * 비용 상한이 동시에 무력해진다.
   */
  test('PUT-TENANT-POLICY-Z-01 · 테넌트 A 정책 변경이 테넌트 B 정책을 바꾸지 않는다', async ({
    request,
  }) => {
    const policyB = () =>
      sql(
        `SELECT coalesce(md5(t::text),'(none)') FROM tenant_policies t WHERE tenant_id='${QA_TENANT_B}'`,
      );
    const beforeB = policyB();

    const res = await request.put(`${QA_API_URL}/v1/control/tenant-policy`, {
      headers: AUTH_A,
      data: {
        monthlyModelBudgetKrw: 12345,
        maxRunsPerDay: 7,
        allowedModels: ['deepseek-v4-flash'],
        allowedTools: ['state_query'],
        connectorSecretRefs: {},
      },
      failOnStatusCode: false,
    });

    expect(
      res.status(),
      `정책 쓰기가 422 다 — 스키마를 맞춰야 인가·격리를 잴 수 있다.\n${(await res.text()).slice(0, 300)}`,
    ).not.toBe(422);

    expect(policyB(), '테넌트 A 의 정책 쓰기가 테넌트 B 정책을 바꿨다').toBe(beforeB);

    // 그리고 성공했다면 **내 테넌트에는 실제로 반영**돼야 한다. 200 인데 저장이 없으면
    // 그건 성공이 아니다(`true-return-value-is-not-delivery`).
    if (res.ok()) {
      expect(
        sql(
          `SELECT monthly_model_budget_krw FROM tenant_policies WHERE tenant_id='${QA_TENANT_A}'`,
        ),
        '200 인데 내 테넌트에도 반영되지 않았다 — 저장 없는 성공이다',
      ).toBe('12345');
    }
  });
});
