import { isUuid } from './bff-input';

export const ATTACHMENT_ACK_LABELS = {
  facts_checked: '자료에 쓰인 매장 정보를 확인했습니다',
  privacy_checked: '원본에 개인정보가 포함될 수 있음을 확인했습니다',
  attachments_checked: '내려받을 원본 자료를 선택했습니다',
  manual_submission_understood: '신청 서식을 확인하고 접수는 직접 하겠습니다',
} as const;
export type AttachmentAcknowledgement = keyof typeof ATTACHMENT_ACK_LABELS;
export function attachmentTypeLabel(type: string | null): string {
  const labels: Record<string,string> = {'application/pdf':'PDF',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document':'Word 문서',
    'text/plain':'텍스트','text/markdown':'텍스트','image/jpeg':'JPEG 이미지','image/png':'PNG 이미지','image/webp':'WebP 이미지'};
  return type===null?'형식 확인 필요':labels[type]??'문서';
}
export type AttachmentView = {
  caseId: string; version: number; files: { refs: string[]; fields: string[];
    contentType: string | null; size: number | null; available: boolean }[];
  downloadAvailable: boolean; message: string;
};
function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value==='object' && !Array.isArray(value) ? value as Record<string,unknown> : null;
}
function documentRefs(value: unknown): value is string[] {
  return Array.isArray(value) && value.length>0 && value.length<=20
    && value.every(ref=>typeof ref==='string'&&ref.length<=500&&/^document:approved:[A-Za-z0-9._:/-]+$/.test(ref))
    && new Set(value).size===value.length;
}
export function attachmentDownloadCommand(value: unknown) {
  const body=record(value);
  if(!body||Object.keys(body).length!==3||!['expected_version','document_refs','acknowledgements'].every(key=>Object.hasOwn(body,key))
    ||!Number.isSafeInteger(body.expected_version)||Number(body.expected_version)<1||!documentRefs(body.document_refs)
    ||!Array.isArray(body.acknowledgements)||body.acknowledgements.length!==4
    ||new Set(body.acknowledgements).size!==4||!body.acknowledgements.every(key=>typeof key==='string'&&Object.hasOwn(ATTACHMENT_ACK_LABELS,key))) return null;
  return {expected_version:Number(body.expected_version),document_refs:body.document_refs,
    acknowledgements:body.acknowledgements as AttachmentAcknowledgement[]};
}
export function parseDossierAttachments(value: unknown): AttachmentView | null {
  const data=record(value);
  if(!data||!isUuid(data.case_id)||!Number.isSafeInteger(data.case_version)||Number(data.case_version)<1
    ||!Array.isArray(data.files)||data.files.length>20||typeof data.download_available!=='boolean'
    ||typeof data.message!=='string'||data.message.length>1000||data.automatic_submission!==false
    ||data.official_form_completed!==false)return null;
  const files: AttachmentView['files']=[];
  for(const item of data.files){
    const file=record(item);
    if(!file||!documentRefs(file.document_refs)||!Array.isArray(file.fields)
      ||!file.fields.every(field=>typeof field==='string'&&field.length<=100)||typeof file.available!=='boolean')return null;
    if(file.available&&(typeof file.content_type!=='string'||!Number.isSafeInteger(file.size_bytes)
      ||Number(file.size_bytes)<1||Number(file.size_bytes)>20*1024*1024))return null;
    files.push({refs:file.document_refs,fields:file.fields as string[],available:file.available,
      contentType:typeof file.content_type==='string'?file.content_type:null,size:Number.isSafeInteger(file.size_bytes)?Number(file.size_bytes):null});
  }
  return {caseId:data.case_id,version:Number(data.case_version),files,downloadAvailable:data.download_available,message:data.message};
}
