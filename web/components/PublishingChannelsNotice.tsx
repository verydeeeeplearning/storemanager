import {
  PUBLISHING_CHANNELS,
  PUBLISHING_REVIEW_NOTE,
  approvalStatusLabel,
} from '@/lib/publishing-channels';

/**
 * 답글과 게시물 올리기 안내 (P71-F037 Google 리뷰 답글, F039 Meta 게시).
 *
 * 🔒 안내만 한다. 버튼, 입력 칸, 링크가 없다. 세 채널 모두 공급자 승인 대기 중이므로 이 서비스가
 *    외부에 올리는 일은 없고, 점주가 초안을 확인해 직접 게시한다. 연결 목록(수신)의 상태와는 별개다.
 */
export function PublishingChannelsNotice() {
  return (
    <section aria-labelledby="publishing-channels-title">
      <h3 id="publishing-channels-title">답글과 게시물 올리기</h3>
      <p className="reg-hint">{PUBLISHING_REVIEW_NOTE}</p>
      <ul className="reg-list">
        {PUBLISHING_CHANNELS.map((channel) => (
          <li key={channel.key} className="reg-row">
            <div className="reg-row-head">
              <b>{channel.label}</b>
              <span className="state-badge state-badge--wait">
                {approvalStatusLabel(channel.approval)}
              </span>
            </div>
            <p className="reg-hint">{channel.waiting}</p>
            <p className="reg-hint">{channel.alternative}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
