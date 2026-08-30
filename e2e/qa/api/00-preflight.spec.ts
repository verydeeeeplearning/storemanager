import { execFileSync } from 'node:child_process';

import { expect, test } from '@playwright/test';

import { dbContainer } from '../../fixtures/db';

import { QA_API_URL, QA_LLM_STUB_URL, stubControl } from '../harness';

/**
 * 안전 계약 preflight — **이 스위트가 무엇을 향하고 있는지** 를 먼저 증명한다.
 *
 * Phase 0 에서 루트 `.env` 가 hosted Supabase 를 가리키고 정부·결제 API 키가 전부 살아 있는
 * 것을 확인했다. 그래서 "우리는 로컬만 쓴다"는 **주장이 아니라 측정이어야** 한다.
 *
 * 🔒 이 파일이 빨간 채로 뒤 단계를 돌리지 않는다. 실패 중인 단계 **뒤**는 "통과 못 함"이
 *    아니라 **"실행된 적 없음"** 이다(`red-gate-hides-defects`).
 */

test.describe('@p0 QA 환경 안전 계약', () => {
  test('백엔드는 storeos_qa 만 본다 — hosted 도 pytest 공유 DB 도 아니다', async () => {
    const raw = execFileSync(
      'docker',
      [
        'exec',
        dbContainer(),
        'psql',
        '-U',
        'postgres',
        '-d',
        'storeos_qa',
        '-tAc',
        "SELECT current_database() || '|' || count(*) FROM pg_stat_activity WHERE datname='storeos_qa'",
      ],
      { encoding: 'utf8' },
    ).trim();

    const [database, connections] = raw.split('|');
    expect(database, 'QA DB 이름이 다르다').toBe('storeos_qa');
    // 백엔드가 실제로 이 DB 에 붙어 있어야 한다. 0 이면 다른 DB 를 보고 있다는 뜻이다.
    expect(
      Number(connections),
      '백엔드가 storeos_qa 에 붙어 있지 않다 — webServer.env 의 DSN 을 확인하라',
    ).toBeGreaterThan(0);
  });

  test('hosted Supabase 로 나가는 연결이 없다', async () => {
    // 🔒 열거가 아니라 **부재의 증명**이다. 백엔드 프로세스가 보는 env 를 직접 못 읽으므로,
    //    운영 자원에 닿아야만 가능한 동작이 실패하는 것으로 확인한다.
    const res = await fetch(`${QA_API_URL}/readyz`).catch(() => null);
    expect(res, '/readyz 도달 실패').not.toBeNull();
    const body = await res!.text();
    expect(body, '운영 Supabase 호스트가 응답에 나타난다').not.toMatch(/supabase\.(co|com)/i);
    expect(body, '운영 풀러 호스트가 응답에 나타난다').not.toMatch(/pooler\.supabase\.com/i);
  });

  test('LLM 배선이 스텁을 지난다 — 실 프로바이더로 새지 않는다', async ({ request }) => {
    const before = await stubControl.state(request);
    expect(before.mode, 'RECORD 는 승인 대상이다').not.toBe('record');
    expect(
      before.realCalls,
      `실호출 ${before.realCalls}회 — 배선이 스텁을 지나치고 있다`,
    ).toBe(0);
    expect(before.maxRealCalls, '상한이 코드로 걸려 있어야 한다').toBeGreaterThan(0);
    expect(before.maxRealUsd).toBeGreaterThan(0);
  });

  test('스텁 제어 표면으로는 RECORD 를 켤 수 없다', async ({ request }) => {
    // 녹화는 실호출이고 실호출은 사전 승인 대상이다. 테스트 코드 한 줄로 켜지면 안 된다.
    const res = await request.post(`${QA_LLM_STUB_URL}/__control/mode`, {
      data: { mode: 'record' },
      failOnStatusCode: false,
    });
    expect(res.status(), 'record 모드가 제어 표면으로 켜졌다').toBe(400);
  });

  test('카세트 미스는 조용히 실호출로 넘어가지 않는다', async ({ request }) => {
    await stubControl.setMode(request, 'replay');
    try {
      const res = await request.post(`${QA_LLM_STUB_URL}/chat/completions`, {
        data: {
          model: 'deepseek-v4-flash',
          messages: [{ role: 'user', content: `preflight-${Date.now()}-no-such-cassette` }],
        },
        failOnStatusCode: false,
      });
      expect(res.status(), '미스가 실패로 처리되지 않았다').toBe(599);
      expect((await res.json()).error).toBe('cassette_miss');

      // 그리고 그 미스가 실호출을 유발하지 않았어야 한다.
      const after = await stubControl.state(request);
      expect(after.realCalls, '미스가 실호출로 새어 나갔다').toBe(0);
    } finally {
      await stubControl.setMode(request, 'mock');
    }
  });
});
