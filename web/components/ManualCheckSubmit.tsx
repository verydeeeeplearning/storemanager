'use client';

import { useRef, useState } from 'react';

import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 직원이 점검 사진을 올린다 (PLAN_57 Phase 3).
 *
 * ## 🔴 이 화면이 없어서 `manual_checks` 는 읽는 쪽만 있었다
 *
 * 업로드 드라이버와 수신 use case 는 완성돼 있었는데 **부르는 곳이 0건**이었다.
 * 그래서 점주 화면의 `체크 판정` 은 영구 공백이었고, 시연은 시드가 채우고 있었다.
 *
 * ## 🔒 브라우저가 정하지 않는 것
 *
 * 제출자는 **세션**이 정하고 촬영 시각은 **서버**가 찍는다. 여기서 보내는 것은
 * *무엇을 점검했는지*와 *사진*뿐이다 — 시각을 브라우저가 정하면 마감 판정이 무의미해진다.
 *
 * ## ⚠️ 크기 상한을 여기 적지 않는다
 *
 * 진짜 상한은 백엔드의 `UPLOAD_MAX_BYTES` 다. 화면에 숫자를 또 적으면 한쪽만 바뀌는 날
 * *"올릴 수 있는데 못 올린다고 말하는"* 또는 그 반대의 화면이 된다([[whose-limit-is-this]]).
 * 거부되면 상류의 사유를 그대로 보여 준다.
 */
export function ManualCheckSubmit({ storeId }: { storeId: string }) {
  const write = useWriteAction({ envelope: 'item', subject: WRITE_SUBJECTS.manualCheck });
  const fileRef = useRef<HTMLInputElement>(null);
  const [manualId, setManualId] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const ready = manualId.trim().length > 0 && file !== null;

  async function submit() {
    if (!file) return;
    setDone(null);
    /*
      🔒 **base64 JSON 이다** — 이 제품의 다른 경로가 전부 JSON 이고 BFF 프록시가 그
         모양을 전제한다. 여기 하나만 multipart 로 열면 프록시 계층이 갈린다.
      ⚠️ `btoa(String.fromCharCode(...bytes))` 는 큰 파일에서 인자 개수 상한에 걸려
         **조용히 죽는다**(RangeError). 청크로 나눠 붙인다.
    */
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = '';
    for (let index = 0; index < bytes.length; index += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000));
    }
    const { outcome } = await write.send({
      url: '/api/manual-checks',
      body: {
        storeId,
        manualId: manualId.trim(),
        filename: file.name,
        contentType: file.type,
        contentBase64: btoa(binary),
      },
      action: 'submit',
    });
    if (outcome.kind !== 'applied') return;
    write.reset();
    setDone(`${manualId.trim()} 사진을 보냈습니다. 점주가 확인하면 판정이 표시됩니다.`);
    setManualId('');
    setFile(null);
    // 🔒 같은 파일을 다시 고를 수 있게 입력을 비운다 — 안 비우면 `change` 가 안 나서
    //    "같은 사진을 다시 올릴 수 없다" 처럼 보인다.
    if (fileRef.current) fileRef.current.value = '';
  }

  return (
    <section className="staff-card" aria-labelledby="mc-submit">
      <h2 className="staff-card-title" id="mc-submit">점검 사진 올리기</h2>
      <p className="reg-hint">
        무엇을 점검했는지 적고 사진을 고르세요. 촬영 시각은 서버가 기록합니다.
      </p>
      {write.notice && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      {done && (
        <p className="reg-hint" role="status">
          {done}
        </p>
      )}
      <div className="support-form">
        <label htmlFor="mc-what">점검 항목</label>
        <input
          id="mc-what"
          maxLength={200}
          onChange={(event) => setManualId(event.target.value)}
          placeholder="예: 마감 냉장고 온도"
          type="text"
          value={manualId}
        />
        <label htmlFor="mc-photo">사진</label>
        <input
          accept="image/jpeg,image/png,image/webp"
          id="mc-photo"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          ref={fileRef}
          type="file"
        />
      </div>
      {/*
        ⚠️ **여기서 `.actions` 를 쓰지 않는다.** 920px 이하에서 `.actions` 는
           `position: fixed` 바닥 바가 된다(globals.css:632). 이 화면에는 출퇴근 버튼이
           이미 그 바를 쓰고 있어서, 하나를 더 얹으면 **둘이 같은 자리에 겹친다** —
           그런데 DOM 에도 있고 크기도 정상이라 센서는 전부 통과한다
           ([[clipped-layout-passes-every-sensor]]).
      */}
      <button
        className="button"
        disabled={!ready || write.sending}
        onClick={() => void submit()}
        type="button"
      >
        {write.sending ? '보내는 중…' : '사진 보내기'}
      </button>
    </section>
  );
}
