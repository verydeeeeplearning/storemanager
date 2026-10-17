/**
 * 답글과 게시물을 외부에 올리는 채널의 안내 (P71-F037 Google 리뷰 답글, F039 Meta 게시).
 *
 * 🔒 **이 표는 사실 표시가 아니라 제품 상태 선언이다.** 구글 사업 프로필 접근 승인과 Meta 앱 심사가
 *    끝나기 전이므로 세 채널 모두 `pending` 이다. 서버가 증명하는 값이 아니고, 승인 뒤에 실제 게시
 *    경로가 생기면 이 표를 서버가 내려주는 값으로 바꾼다. 그때까지 화면은 게시가 된다고 약속하지 않는다.
 *
 * 🔒 키는 백엔드 `PublicationChannel`(`src/domain/interfaces/ports/channel_publishing.py`)과 같아야
 *    한다. 대체 경로는 하나다. 이 서비스는 초안까지만 만들고, 확인한 초안을 점주가 직접 게시한다.
 *
 * 🔒 리뷰를 받는 연결(위 연결 목록)과 답글 게시는 서로 다른 권한이다. 수신 연결이 '사용 중'이어도
 *    답글을 올릴 수 있다는 뜻이 아니므로 그 사실을 문구로 밝힌다.
 */

export const PUBLISHING_CHANNEL_KEYS = [
  'google_review_reply',
  'instagram_post',
  'facebook_post',
] as const;

export type PublishingChannelKey = (typeof PUBLISHING_CHANNEL_KEYS)[number];

/** 공급자 승인 상태. 지금은 `pending` 하나뿐이다. */
export type ProviderApproval = 'pending';

export type PublishingChannel = {
  readonly key: PublishingChannelKey;
  readonly label: string;
  readonly approval: ProviderApproval;
  /** 무엇을 기다리는지, 그동안 이 서비스가 하지 않는 일. */
  readonly waiting: string;
  /** 점주가 지금 할 수 있는 대체 경로. */
  readonly alternative: string;
};

export const PUBLISHING_CHANNELS: readonly PublishingChannel[] = [
  {
    key: 'google_review_reply',
    label: '구글 리뷰 답글',
    approval: 'pending',
    waiting:
      '구글 사업 프로필 접근 승인을 기다리고 있습니다. 승인 전에는 이 서비스가 답글을 대신 올리지 않습니다.',
    alternative: '답글 초안을 확인한 뒤 구글 비즈니스 프로필에서 직접 게시해 주세요.',
  },
  {
    key: 'instagram_post',
    label: '인스타그램 게시물',
    approval: 'pending',
    waiting:
      'Meta 앱 심사를 기다리고 있습니다. 심사 전에는 이 서비스가 게시물을 대신 올리지 않습니다.',
    alternative: '게시물 초안을 확인한 뒤 인스타그램에서 직접 게시해 주세요.',
  },
  {
    key: 'facebook_post',
    label: '페이스북 게시물',
    approval: 'pending',
    waiting:
      'Meta 앱 심사를 기다리고 있습니다. 심사 전에는 이 서비스가 게시물을 대신 올리지 않습니다.',
    alternative: '게시물 초안을 확인한 뒤 페이스북에서 직접 게시해 주세요.',
  },
];

export const PUBLISHING_REVIEW_NOTE =
  "리뷰를 받는 연결이 '사용 중'이어도 답글 게시는 별도 승인이 필요합니다. 두 권한은 서로 다릅니다.";

const APPROVAL_LABEL: Record<ProviderApproval, string> = {
  pending: '승인 대기 중',
};

export function approvalStatusLabel(approval: ProviderApproval): string {
  return APPROVAL_LABEL[approval] ?? `상태 확인 불가 (${String(approval)})`;
}
