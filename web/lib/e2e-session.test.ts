import { describe, expect, it } from 'vitest';
import { signE2ESession, verifyE2ESession } from './e2e-session';

const payload = { actorId: 'owner@example.test', tenantId: '11111111-1111-1111-1111-111111111111', role: 'owner' };

describe('e2e-session HMAC', () => {
  it('서명·검증 왕복이 성립한다', () => {
    const value = signE2ESession(payload, 'secret-a');
    expect(verifyE2ESession(value, 'secret-a')).toEqual(payload);
  });

  it('무서명(구식 base64 JSON) 쿠키는 거부한다', () => {
    const legacy = Buffer.from(JSON.stringify(payload)).toString('base64url');
    expect(verifyE2ESession(legacy, 'secret-a')).toBeNull();
  });

  it('본문 변조(role 상승)를 거부한다', () => {
    const value = signE2ESession(payload, 'secret-a');
    const [, sig] = value.split('.');
    const forged = Buffer.from(JSON.stringify({ ...payload, role: 'hq_admin' })).toString('base64url');
    expect(verifyE2ESession(`${forged}.${sig}`, 'secret-a')).toBeNull();
  });

  it('다른 시크릿으로 만든 서명을 거부한다', () => {
    const value = signE2ESession(payload, 'attacker-secret');
    expect(verifyE2ESession(value, 'secret-a')).toBeNull();
  });

  it('시크릿 미구성이면 어떤 쿠키도 신뢰하지 않는다 (fail-closed)', () => {
    const value = signE2ESession(payload, 'secret-a');
    expect(verifyE2ESession(value, undefined)).toBeNull();
  });
});
