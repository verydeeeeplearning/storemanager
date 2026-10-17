import { describe, expect, it } from 'vitest';
import { attachmentDownloadCommand, parseDossierAttachments } from './dossier-attachments';

const ref='document:approved:source';
const checks=['facts_checked','privacy_checked','attachments_checked','manual_submission_understood'];

describe('첨부 원본 계약',()=>{
  it('미확인 항목·중복 참조·추가 권한 필드를 업스트림에 보내지 않는다',()=>{
    const body={expected_version:3,document_refs:[ref],acknowledgements:checks};
    expect(attachmentDownloadCommand(body)).toEqual(body);
    expect(attachmentDownloadCommand({...body,actor_id:'pretend-owner'})).toBeNull();
    expect(attachmentDownloadCommand({...body,acknowledgements:checks.slice(1)})).toBeNull();
    expect(attachmentDownloadCommand({...body,document_refs:[ref,ref]})).toBeNull();
  });
  it('용량을 모르는 원본을 준비됐다고 읽거나 공식 서식 완성으로 바꾸지 않는다',()=>{
    const body={case_id:'11111111-1111-4111-8111-111111111111',case_version:3,artifact_version:1,
      files:[{document_refs:[ref],fields:['employee_count'],content_type:null,size_bytes:null,available:false}],
      download_available:false,message:'원문을 확인해 주세요',automatic_submission:false,official_form_completed:false};
    expect(parseDossierAttachments(body)?.files[0].available).toBe(false);
    expect(parseDossierAttachments({...body,official_form_completed:true})).toBeNull();
    expect(parseDossierAttachments({...body,files:[{...body.files[0],available:true}]})).toBeNull();
  });
});
