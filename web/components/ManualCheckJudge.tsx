'use client';

import { useRouter } from 'next/navigation';

import { CHECK_JUDGMENT_LABEL, judgmentLabel } from '@/lib/ops-deep';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 점검 사진 판정 버튼 (PLAN_57 Phase 4).
 *
 * ## 🔒 그릴 것을 **짐작하지 않는다**
 *
 * 어느 판정을 붙일 수 있는지는 도메인 전이표가 정하고 봉투가 실어 보낸다
 * (`available_judgments`). 화면이 상태를 보고 다시 계산하면 판단이 갈리는 순간
 * **눌렀을 때 409 가 나는 버튼**이 생긴다 — 이 레포는 동의 철회에서 그 모양을 겪었다
 * ([[ui-capability-vs-backend-authority]]).
 *
 * 그래서 목록이 비면 아무것도 그리지 않는다. *"이미 판정이 끝났다"* 는 판정 배지가
 * 이미 말하고 있으므로 여기서 또 말하지 않는다.
 *
 * ## ⚠️ 멱등키는 **행동의 이름**이지 난수가 아니다
 *
 * 🔴 처음엔 `crypto.randomUUID()` 로 만들었다 — 바로 위 문단이 *"두 번 눌러도 로그가
 *    두 줄이 되지 않는다"* 고 적어 놓고, **매 클릭이 새 키**라 그 약속을 지키지 못했다.
 *    난수 키는 재시도와 두 번째 행동을 구별하지 못하므로 **멱등키가 아니다.**
 *
 * 그래서 `judge-<증빙>-<판정>` 으로 못박는다. 이것이 안전한 이유는 도메인 전이표가
 * **한 증빙에 같은 판정을 두 번 붙일 수 없게** 하기 때문이다(`received → INVALID → PASS|FAIL`
 * 가 유일한 다단 경로이고 어디에도 자기 자신으로 가는 변이 없다). 즉 이 키는 한 증빙의
 * 생애에서 **최대 한 번**만 쓰인다.
 *
 * 🔒 그 전제는 파이썬 쪽 센서가 지킨다 —
 *    `test_manual_check_judgment.py::test_no_judgment_can_be_applied_twice_to_one_evidence`.
 *    전이표에 자기 순환이 생기면 그 테스트가 **이 파일을 이름으로 지목하며** 빨개진다
 *    ([[sync-list-cannot-count-itself]]).
 */
export function ManualCheckJudge({
  checkId,
  available,
}: {
  checkId: string;
  available: readonly string[];
}) {
  const router = useRouter();
  const write = useWriteAction({
    envelope: 'item',
    subject: WRITE_SUBJECTS.manualCheck,
  });

  if (available.length === 0) return null;

  async function judge(judgment: string) {
    const { outcome } = await write.send({
      url: `/api/manual-checks/${checkId}/judge`,
      body: { judgment, idempotencyKey: `judge-${checkId}-${judgment}` },
      action: judgment,
    });
    if (outcome.kind !== 'applied') return;
    write.reset();
    // 🔒 판정이 바뀌면 `available_judgments` 도 바뀐다 — 다시 읽지 않으면 화면이
    //    사라져야 할 버튼을 계속 보여 준다.
    router.refresh();
  }

  return (
    <span className="chk-judge">
      {write.notice && (
        <span className="shell-warn" role="status">
          {write.notice}
        </span>
      )}
      {available.map((judgment) => (
        <button
          key={judgment}
          className="button secondary"
          type="button"
          disabled={write.sending}
          onClick={() => void judge(judgment)}
        >
          {/* 🔒 라벨은 한 곳이 소유한다 — 여기서 한글을 다시 적으면 어휘가 갈린다. */}
          {judgment in CHECK_JUDGMENT_LABEL ? judgmentLabel(judgment) : judgment}
        </button>
      ))}
    </span>
  );
}
