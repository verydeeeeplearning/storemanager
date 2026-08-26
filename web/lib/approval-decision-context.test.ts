/**
 * 승인 검토함의 **결정 근거** 규칙 (PLAN_56 Phase 5).
 *
 * ## 🔴 무엇이 없었나
 *
 * 검토함은 항목마다 **7가지**만 그렸다 — 내용·매장·대상·종류·등급·버튼·잠금 사유.
 * 그런데 백엔드는 줄마다 **14가지**를 보낸다. 버려진 것 중에는 대표가 *지금 결정할 때*
 * 쓰는 사실이 있었다:
 *
 * | 버려지던 것 | 대표가 묻는 것 |
 * |---|---|
 * | `created_at` | *"이거 언제부터 기다린 거지?"* |
 * | `required_role` | *"내가 결정할 일이 맞나?"* |
 * | `source` | *"사람이 올린 건가, 에이전트가 올린 건가?"* |
 * | `preview_ref` | *"근거 원문을 볼 수 있나?"* |
 *
 * 그리고 계약에 아예 없는 질문이 하나 더 있다 — ***"결정 안 하면 어떻게 되나?"***
 * 그 답은 `kind` 에서 나온다(제안은 아무 일도 안 일어나고, 실행 승인은 대기로 남는다).
 *
 * ## 🔒 이 모듈은 **판단만** 한다
 *
 * 시각 포맷은 화면이 한다. 여기서 정하는 것은 *"무엇을 말할 것인가"* 와
 * *"말하지 않을 것은 무엇인가"* 다.
 */
import { ROLE_LABEL } from './role-label';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  AGING_HOURS,
  STALE_HOURS,
  consequenceOfWaiting,
  decisionRoleLabel,
  raisedByLabel,
  splitPreview,
  waitedFor,
} from '@/lib/approval-decision-context';

/** 서울 자정 직후. 🔒 UTC 로는 전날이다 — 경계 검사의 기준점. */
const KST_MIDNIGHT = '2026-08-24T15:00:00.000Z';

describe('waitedFor — 얼마나 기다렸나', () => {
  it('경과 시간을 사람 말로 낸다', () => {
    expect(waitedFor('2026-08-25T04:00:00Z', '2026-08-25T04:30:00Z')?.label).toBe('30분째 대기');
    expect(waitedFor('2026-08-25T01:00:00Z', '2026-08-25T04:00:00Z')?.label).toBe('3시간째 대기');
    expect(waitedFor('2026-08-23T04:00:00Z', '2026-08-25T04:00:00Z')?.label).toBe('2일째 대기');
  });

  it('🔴 시간대 경계에서 값이 흔들리지 않는다 — 경과 시간은 달력이 아니다', () => {
    /*
      이 레포는 KST 경계 결함을 여덟 번 겪었고, 전부 **달력 날짜를 다뤘기 때문**이다
      (`[[timezone-boundary-defects]]`). 경과 시간은 두 순간의 차이라 달력을 지나지
      않는다 — 그 사실을 단언으로 못박는다. 나중에 누가 "N일 전" 을 날짜 차이로
      다시 짜면 여기가 빨개진다.
    */
    const before = waitedFor('2026-08-24T12:00:00.000Z', '2026-08-24T14:59:59.999Z');
    const at = waitedFor('2026-08-24T12:00:00.000Z', KST_MIDNIGHT);
    const after = waitedFor('2026-08-24T12:00:00.000Z', '2026-08-24T15:00:00.001Z');

    expect(before?.label).toBe('2시간째 대기');
    expect(at?.label).toBe('3시간째 대기');
    expect(after?.label).toBe('3시간째 대기');
    // 🔒 양성 대조 — 세 값이 전부 같으면 위 단언이 아무것도 재지 않는다.
    expect(before?.label).not.toBe(at?.label);
  });

  it('🔒 오래 기다린 것만 눈에 띈다 — 전부 강조하면 순위가 없다', () => {
    const now = '2026-08-25T12:00:00Z';
    const hoursAgo = (hours: number) =>
      new Date(Date.parse(now) - hours * 3_600_000).toISOString();

    expect(waitedFor(hoursAgo(AGING_HOURS - 0.1), now)?.state).toBe('fresh');
    expect(waitedFor(hoursAgo(AGING_HOURS), now)?.state).toBe('aging');
    expect(waitedFor(hoursAgo(STALE_HOURS), now)?.state).toBe('stale');
  });

  it('⚠️ 읽을 수 없는 시각은 없는 것으로 친다', () => {
    // `new Date('언제')` 는 예외를 던지지 않고 `Invalid Date` 를 돌려준다 — 그대로
    // 그리면 화면에 `NaN분째 대기` 가 뜬다.
    expect(waitedFor('언제', '2026-08-25T04:00:00Z')).toBeNull();
    expect(waitedFor('2026-08-25T04:00:00Z', '언제')).toBeNull();
    expect(waitedFor('', '2026-08-25T04:00:00Z')).toBeNull();
  });

  it('🔒 미래 시각은 음수가 아니라 0 이다', () => {
    // 서버 시계가 앞서 있으면 `-3시간째 대기` 가 뜬다. 그것은 사실이 아니라 잡음이다.
    expect(waitedFor('2026-08-25T05:00:00Z', '2026-08-25T04:00:00Z')?.label).toBe('0분째 대기');
  });
});

describe('raisedByLabel — 누가 올렸나', () => {
  it('🔒 `source` 로 가른다 — actor id 로 짐작하지 않는다', () => {
    /*
      `requester_actor_id` 는 UUID 다. 그것으로 사람/에이전트를 가르려면 **id 모양을
      추측**해야 하는데, 계약이 이미 정확한 답을 싣고 있다.
    */
    expect(raisedByLabel('product_proposal')).toBe('사람이 화면에서 올림');
    expect(raisedByLabel('runtime_approval')).toBe('에이전트가 실행 중 올림');
  });

  it('모르는 출처는 지우지 않고 원문을 남긴다', () => {
    expect(raisedByLabel('mcp_bridge')).toBe('mcp_bridge');
    expect(raisedByLabel('')).toBe('출처 미기재');
  });
});

describe('decisionRoleLabel — 누가 결정해야 하나', () => {
  it('역할 코드를 사람 말로 낸다', () => {
    expect(decisionRoleLabel('proposal_reviewer')).toBe('제안 검토자');
    // 🔒 **글자를 박지 않는다.** 이름은 `ROLE_LABEL` 하나가 정한다 (리뷰 F-04) —
    //    여기 리터럴을 적으면 그것이 곧 두 번째 정본이고, 다음 개명 때 한쪽만 바뀐다.
    expect(decisionRoleLabel('owner')).toBe(ROLE_LABEL.owner);
    expect(decisionRoleLabel('hq_admin')).toBe('본사 관리자');
  });

  it('모르는 역할은 원문을 남긴다 — 조용히 지우면 아무나 결정해도 되는 것처럼 보인다', () => {
    expect(decisionRoleLabel('regional_lead')).toBe('regional_lead');
    expect(decisionRoleLabel('')).toBe('담당자 미지정');
  });
});

describe('consequenceOfWaiting — 결정 안 하면 어떻게 되나', () => {
  it('🔴 제안과 실행 승인은 **결과가 다르다**', () => {
    /*
      이 한 문장이 이 화면의 차별점을 완성한다. 제안은 방치해도 아무 일이 없지만,
      실행 승인은 **실행이 멈춘 채 기다린다** — 둘을 같은 말로 적으면 "승인 안 하면
      알아서 되겠지" 가 된다.
    */
    expect(consequenceOfWaiting('proposal')).toContain('아무 일도 일어나지 않습니다');
    expect(consequenceOfWaiting('run')).toContain('대기 상태로 남습니다');
    expect(consequenceOfWaiting('proposal')).not.toBe(consequenceOfWaiting('run'));
    // 🔒 화면이 `안 하면` 이름표를 붙인다 — 문장이 그 말을 또 하면 겹친다.
    for (const kind of ['proposal', 'run'] as const) {
      expect(consequenceOfWaiting(kind)).not.toContain('결정하지 않으면');
    }
  });
});

describe('splitPreview — 제목과 근거를 가른다', () => {
  it('구분선이 있으면 뒤를 근거로 읽는다', () => {
    const parsed = splitPreview('우유 발주 단가 조정 제안 — 3개월 평균 대비 12% 올랐습니다');
    expect(parsed.title).toBe('우유 발주 단가 조정 제안');
    expect(parsed.basis).toBe('3개월 평균 대비 12% 올랐습니다');
  });

  it('🔒 구분선이 없으면 통째로 제목이다 — 지어내지 않는다', () => {
    const parsed = splitPreview('다음 주 근무표 확정');
    expect(parsed.title).toBe('다음 주 근무표 확정');
    expect(parsed.basis).toBeNull();
  });

  it('⚠️ 구분선이 여러 개면 **첫 번째**에서만 가른다', () => {
    // 근거 문장 안에 다시 `—` 가 들어와도 근거가 잘리면 안 된다.
    const parsed = splitPreview('제목 — 근거 앞 — 근거 뒤');
    expect(parsed.title).toBe('제목');
    expect(parsed.basis).toBe('근거 앞 — 근거 뒤');
  });
});

describe('🔴 근거 **원문 보기**는 아직 없다 — 그 공백을 여기 등재한다', () => {
  /*
    PLAN_56 5.5 는 *"`preview_ref` 가 있으면 펼치기로 원문 노출"* 을 요구한다. 그런데
    **`preview_ref` 로 원문을 가져오는 엔드포인트가 없다**(실측 2026-08-25:
    `/openapi.json` 176개 중 preview 관련 8개 전부 다른 대상 — 캠페인 발송 미리보기 ·
    초대 미리보기 · 공석 승인 미리보기 …). 즉 이 항목은 백엔드가 먼저 열려야 한다.

    🔒 **미완을 문서 대신 테스트로 적는다.** 그래야 배선이 생기는 날 이 테스트가
       빨개지며 *"이제 화면을 만들어라"* 를 말한다(`[[register-gaps-as-sensors]]`).
       주석으로만 적으면 그날 아무 일도 일어나지 않는다.
  */
  const SOURCE = readFileSync(join(process.cwd(), 'components/ApprovalQueue.tsx'), 'utf8');

  it('화면이 `previewRef` 로 아무것도 부르지 않는다 (아직)', () => {
    // 🥇 양성 대조 먼저 — 파일을 실제로 읽었는지. 0바이트면 아래가 공허하다.
    expect(SOURCE.length).toBeGreaterThan(2_000);
    expect(SOURCE).toContain('/api/approvals');

    expect(
      SOURCE.includes('previewRef'),
      'ApprovalQueue 가 previewRef 를 쓰기 시작했다 — 원문 보기 배선이 생겼다는 뜻이면 '
        + 'PLAN_56 5.5 를 완료로 옮기고 이 테스트를 지워라. 아직 아니라면 '
        + '엔드포인트 없이 참조만 그리고 있는 것이니 되돌려라.',
    ).toBe(false);
  });

  it('🔒 대신 **지문**이 "본 것과 같은 것을 승인한다" 를 만든다', () => {
    // 원문을 못 보여 주더라도, 결정 요청에 같은 해시가 실려 그사이 내용이 바뀌면
    // 서버가 거부한다. 그 사실은 지금도 참이고 화면에 적을 수 있다.
    expect(SOURCE).toContain('근거 지문');
    expect(SOURCE).toContain('expectedPreviewHash');
  });
});
