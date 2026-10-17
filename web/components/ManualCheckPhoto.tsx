'use client';

import { useState } from 'react';

/**
 * 점검 사진 원본 열람 (P71-F016).
 *
 * 점주가 판정하기 전에 사진을 볼 수 있어야 한다. 판정 API는 있었지만 사진을 읽는 경로가
 * 없어서 점주는 사진을 보지 못한 채 판정하고 있었다.
 *
 * ## 🔒 누를 때만 불러온다
 *
 * 목록의 모든 행이 한 번에 원본을 내려받으면 느리고 대역폭을 쓴다. 또 열람이 사용자의
 * 명시적인 행동일 때 열람의 의미가 분명하다.
 *
 * ## 🔒 경로를 조립하지 않는다
 *
 * 저장소 경로나 서명 URL을 받지 않는다. 같은 출처의 BFF 경로(`/api/manual-checks/{id}/photo`)
 * 하나만 쓰고, 권한(역할·매장·본인 제출)은 백엔드가 판단한다. 거부되면 이미지가 로드되지
 * 않으므로 깨진 이미지 대신 안내 문장을 보인다.
 */
export function ManualCheckPhoto({
  checkId,
  label,
  hasPhoto = true,
}: {
  checkId: string;
  label: string;
  hasPhoto?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);

  if (!hasPhoto) return <small className="tbl-sub">사진이 없습니다.</small>;

  return (
    <span className="chk-photo">
      {failed ? (
        <small className="shell-warn" role="status">
          사진을 불러오지 못했습니다. 권한이 없거나 저장된 파일을 찾을 수 없습니다.
        </small>
      ) : null}
      <button
        className="button secondary"
        onClick={() => {
          setFailed(false);
          setOpen((current) => !current);
        }}
        type="button"
      >
        {open ? '사진 닫기' : '사진 보기'}
      </button>
      {open && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element -- 인증이 필요한 BFF 경로라 next/image 최적화를 쓰지 않는다.
        <img
          alt={`${label} 점검 사진`}
          className="chk-photo-img"
          loading="lazy"
          onError={() => setFailed(true)}
          src={`/api/manual-checks/${checkId}/photo`}
        />
      ) : null}
    </span>
  );
}
