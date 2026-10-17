import { displayDateTime } from '@/lib/display-date';
import type { ManagerContactReview } from '@/lib/manager-contact-review';

const purpose = (value: ManagerContactReview['purpose']) => value === 'advertisement' ? '광고' : '거래 안내';
const exactTime = { year: 'always', precision: 'exact' } as const;

function differences(previous: ManagerContactReview, current: ManagerContactReview): string[] {
  const changes: string[] = [];
  if (previous.purpose !== current.purpose) changes.push(`연락 목적: ${purpose(previous.purpose)} → ${purpose(current.purpose)}`);
  if (previous.recipientIds.join(',') !== current.recipientIds.join(',')) changes.push('수신자 범위가 바뀌었습니다.');
  if (previous.message !== current.message) changes.push('연락 문구가 바뀌었습니다.');
  if (previous.startAt !== current.startAt || previous.endAt !== current.endAt) changes.push('연락할 수 있는 기간이 바뀌었습니다.');
  if (previous.initialCount !== current.initialCount || previous.followupCount !== current.followupCount) changes.push('연락 횟수 한도가 바뀌었습니다.');
  if (previous.followupAt !== current.followupAt) changes.push('후속 문의 시각이 바뀌었습니다.');
  if (previous.senderId !== current.senderId || previous.senderKind !== current.senderKind) changes.push('발신 주체가 바뀌었습니다.');
  if (previous.decisionId !== current.decisionId || previous.decisionVersion !== current.decisionVersion
    || previous.headVersion !== current.headVersion || previous.caseVersion !== current.caseVersion
    || previous.policyVersion !== current.policyVersion) changes.push('검토 대상의 업무·판단 버전이 바뀌었습니다.');
  if (previous.native?.runId !== current.native?.runId
    || previous.native?.acceptedSnapshotId !== current.native?.acceptedSnapshotId
    || previous.native?.preparedHash !== current.native?.preparedHash) changes.push('연락 준비본이 바뀌었습니다. 이전 승인은 이 준비본에 쓸 수 없습니다.');
  return changes;
}

/** Display the public fields of the same approval row used by the existing decision endpoint. */
export function DecisionReviewCard({ preview, previous, now }: {
  preview: ManagerContactReview | null;
  previous?: ManagerContactReview | null;
  now: string;
}) {
  if (!preview) return <p role="status">현재 연락 범위를 확인하지 못했습니다. 새 근거를 확인해야 승인할 수 있습니다. 이 요청을 반려할 수 있습니다.</p>;
  const changes = previous ? differences(previous, preview) : [];
  const expired = !Number.isFinite(Date.parse(now)) || Date.parse(now) >= Date.parse(preview.reviewExpiresAt);
  return (
    <section aria-label="연락 승인 범위">
      <h3>이 연락 범위를 검토합니다</h3>
      {changes.length > 0 ? <div role="status">
        <p>바뀐 내용을 읽고 새로 결정해야 합니다. 이전 승인을 그대로 적용하지 않습니다.</p>
        <ul>{changes.map((change) => <li key={change}>{change}</li>)}</ul>
      </div> : null}
      <dl className="approval-basis">
        <div><dt>연락 목적</dt><dd>{purpose(preview.purpose)}</dd></div>
        <div><dt>수신자</dt><dd>{preview.recipientIds.length}명 · 검토된 직원에게만 연락합니다</dd></div>
        <div><dt>채널</dt><dd>앱</dd></div>
        <div><dt>기간</dt><dd>
          <time dateTime={preview.startAt}>{displayDateTime(preview.startAt, exactTime)}</time>
          {' – '}
          <time dateTime={preview.endAt}>{displayDateTime(preview.endAt, exactTime)}</time>
          <span> (시작 포함 · 종료 제외 · 한국 시간)</span>
        </dd></div>
        <div><dt>횟수 한도</dt><dd>수신자별 최초 1회 · 미응답 후속 최대 {preview.followupCount}회</dd></div>
        {preview.followupCount === 1 ? <div><dt>후속 문의 시각</dt><dd>
          {preview.followupAt ? <>
            <time dateTime={preview.followupAt}>{displayDateTime(preview.followupAt, exactTime)}</time>
            <span> (한국 시간 · 응답한 직원에게는 다시 문의하지 않습니다)</span>
          </> : '후속 시각이 정해지지 않았습니다. 실행 조건을 확인해야 합니다.'}
        </dd></div> : null}
        <div><dt>발신 주체</dt><dd>{preview.senderKind === 'human' ? '검토된 담당자' : '매니저 서비스'}</dd></div>
        {preview.native ? <>
          <div><dt>발송 시간</dt><dd>한국 시간 22:00부터 08:00 전까지는 발송하지 않고 08:00 이후에 처리합니다. 연락 기간이 그 전에 끝나면 발송하지 않고 만료됩니다.</dd></div>
          <div><dt>검토 버전</dt><dd>업무 v{preview.caseVersion} · 준비본 {preview.native.preparedHash.slice(0, 12)}</dd></div>
        </> : <div><dt>검토 버전</dt><dd>판단 v{preview.decisionVersion} · 선택 v{preview.headVersion} · 업무 v{preview.caseVersion}</dd></div>}
        <div><dt>검토 기한</dt><dd>
          <time dateTime={preview.reviewExpiresAt}>{displayDateTime(preview.reviewExpiresAt, exactTime)}</time>
          <span> (검토 기한 직전까지 · 한국 시간)</span>
        </dd></div>
      </dl>
      <p style={{ whiteSpace: 'pre-wrap' }}>{preview.message}</p>
      <details>
        <summary>검토된 수신자와 발신 주체 식별자</summary>
        <ul>{preview.recipientIds.map((id) => <li key={id}>{id}</li>)}</ul>
        <p>발신 주체: {preview.senderId}</p>
        {preview.native ? <>
          <p>요청 주체(서비스): {preview.native.requesterActorId}</p>
          <p>접수 근거: {preview.native.acceptedSnapshotId} · 실행: {preview.native.runId}</p>
        </> : null}
      </details>
      <p className="reg-hint">승인이 기록되어도 발송·응답·근무 확정이 완료된 것은 아닙니다. 승인하지 않은 수신자·문구·기간·추가 연락에는 적용되지 않습니다.</p>
      {expired ? <p role="alert">검토 기한이 지났습니다. 요청이 처리된 뜻은 아니며, 새 내용을 확인해야 승인할 수 있습니다.</p> : null}
      <a href={`/cases/${preview.caseId}`}>업무 확인</a>
    </section>
  );
}
