'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  ATTACHMENT_ACK_LABELS, attachmentTypeLabel, parseDossierAttachments,
  type AttachmentAcknowledgement, type AttachmentView,
} from '@/lib/dossier-attachments';
import { storeFactLabel } from '@/lib/feature-vocab';

class DownloadUnavailable extends Error {
  constructor(readonly refreshList: boolean) { super('attachment download unavailable'); }
}

export function GrantDossierAttachments({ caseId, version }: { caseId: string; version: number }) {
  const [view, setView] = useState<AttachmentView | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [checks, setChecks] = useState<AttachmentAcknowledgement[]>([]);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [previewCurrent, setPreviewCurrent] = useState(false);
  const path = `/api/grants/dossiers/${encodeURIComponent(caseId)}/attachments`;
  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true); setPreviewCurrent(false); setNotice('');
    try {
      const response = await fetch(path, { cache: 'no-store', signal });
      const data = response.ok ? parseDossierAttachments(await response.json()) : null;
      if (signal?.aborted) return;
      if (!data || data.caseId !== caseId || data.version !== version) {
        if (response.status < 500) { setView(null); setSelected([]); setChecks([]); }
        throw Error('attachment preview unavailable');
      }
      setView(data); setSelected([]); setChecks([]); setPreviewCurrent(true);
    } catch {
      if (!signal?.aborted) setNotice('현재 원본 자료를 확인하지 못했습니다. 목록과 동의를 다시 확인해 주세요.');
    } finally { if (!signal?.aborted) setLoading(false); }
  }, [caseId, path, version]);
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  async function download() {
    if (!view || !previewCurrent || busy || loading || selected.length === 0 || checks.length !== 4) return;
    setBusy(true); setNotice('');
    try {
      const response = await fetch(path + '/download', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ expected_version: view.version, document_refs: selected, acknowledgements: checks }),
      });
      if (!response.ok) throw new DownloadUnavailable(response.status < 500);
      if (response.headers.get('content-type') !== 'application/zip') throw new DownloadUnavailable(false);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = `dossier-attachments-${caseId}.zip`;
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice('원본 파일의 내려받기를 시작했습니다. 기기의 다운로드 목록에서 파일을 확인해 주세요. 신청 서식과 개인정보를 확인하고 접수는 직접 해 주세요.');
    } catch (error) {
      if (error instanceof DownloadUnavailable && error.refreshList) {
        setView(null); setSelected([]); setChecks([]); setPreviewCurrent(false);
        setNotice('현재 원본 자료를 내려받을 수 없습니다. 목록과 동의를 다시 확인해 주세요.');
      } else {
        setNotice('파일을 확인하지 못했습니다. 선택은 유지했습니다. 잠시 뒤 다시 내려받아 주세요.');
      }
    } finally { setBusy(false); }
  }

  const enabled = previewCurrent && !busy && !loading && selected.length > 0 && checks.length === 4;
  const guidance = !previewCurrent ? '원본 목록을 다시 확인해 주세요.'
    : selected.length === 0 ? '원본을 선택하고 확인 항목 4개를 체크해 주세요.'
    : checks.length < 4 ? `확인 항목 ${4 - checks.length}개를 더 체크해 주세요.`
    : '선택한 원본을 내려받을 수 있습니다.';
  return (
    <section className="pending-wiring dossier-attachments" aria-labelledby="dossier-attachments-title">
      <h2 className="pending-wiring-what" id="dossier-attachments-title">첨부 원본 자료</h2>
      <p>이 목록은 초안에 근거로 쓴 자료입니다. 공고의 필수 서류와 신청 서식은 원문에서 확인해야 합니다.</p>
      {loading && <p role="status" aria-busy={loading}>원본 자료를 확인하는 중입니다.</p>}
      {view && <>
        {!view.downloadAvailable && <p>{view.message}</p>}
        {view.files.length === 0 && <p>이 초안에 연결된 내려받기 가능한 원본이 없습니다.</p>}
        {view.files.length > 0 && <fieldset className="dossier-attachment-group">
          <legend>내려받을 자료</legend>
          <div className="dossier-attachment-options">{view.files.map((file, index) => {
            const ref = file.refs[0];
            const fields = file.fields.map(storeFactLabel).join(' · ');
            const name = `원본 자료 ${index + 1}${fields ? ` · ${fields} 근거` : ''}`;
            return <label key={ref}>
              <input type="checkbox" disabled={!file.available || busy || loading || !previewCurrent}
                aria-label={`${name} 내려받기 선택`} checked={selected.includes(ref)}
                onChange={event => setSelected(current => event.target.checked ? [...current, ref] : current.filter(item => item !== ref))} />
              <span>{name}<br /><span>{file.available
                ? `${attachmentTypeLabel(file.contentType)} · ${file.size?.toLocaleString('ko-KR')} 바이트`
                : '현재 원본을 사용할 수 없습니다'}</span></span>
            </label>;
          })}</div>
        </fieldset>}
        {view.downloadAvailable && <fieldset className="dossier-attachment-group">
          <legend>내려받기 전 확인</legend>
          <div className="dossier-attachment-options">{Object.entries(ATTACHMENT_ACK_LABELS).map(([key, label]) =>
            <label key={key}><input type="checkbox" disabled={busy || loading || !previewCurrent}
              checked={checks.includes(key as AttachmentAcknowledgement)}
              onChange={event => setChecks(current => event.target.checked ? [...current, key as AttachmentAcknowledgement] : current.filter(item => item !== key))} />
              <span>{label}</span></label>)}</div>
        </fieldset>}
      </>}
      {notice && <p role="status">{notice}</p>}
      {view?.downloadAvailable && !loading && <div className="dossier-attachment-progress" role="status">
        <p>원본 {selected.length}개 선택 · 확인 {checks.length}/4개</p><p>{guidance}</p>
      </div>}
      <div className="actions">
        {view?.downloadAvailable && <button type="button" className="button primary" disabled={!enabled}
          aria-busy={busy} onClick={() => void download()}>{busy ? '원본 확인 중…' : '선택한 원본 자료 내려받기'}</button>}
        <button type="button" className="button secondary" disabled={busy || loading} onClick={() => void load()}>원본 목록 다시 확인</button>
      </div>
    </section>
  );
}
