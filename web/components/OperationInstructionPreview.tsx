import type { DeclarationSnapshot } from '@/lib/operation-distributions';
import styles from './InspectionSessionCreate.module.css';
import { ROLE_LABEL } from '@/lib/role-label';

const evidence: Record<string,string> = { photo:'사진', check:'점검 기록', text:'문서 기록', acknowledgment:'확인 기록' };

export function OperationInstructionPreview({ declaration, title }: { declaration: DeclarationSnapshot; title: string }) {
  const version = declaration.declarationRef.split('@')[1];
  return <section className={styles.instructions} aria-label={title}>
    <h3>{title}</h3>
    <p>기준 버전 {version} · {declaration.timezone}</p>
    <ol className={styles.items}>
      {declaration.items.map((item) => <li key={item.itemId}>
        <h4>{item.label}</h4>
        <p className={styles.body}>{item.standardText ?? '추가 기준 설명이 없습니다.'}</p>
        <p>{item.provisional ? '검토 전 임시 기준' : item.standardText ? '작성된 점검 기준' : '기준 미입력'} · 담당 역할 {ROLE_LABEL[item.requiredRole] ?? item.requiredRole}</p>
        <p>시작 {item.dueOffsetMinutes < 0 ? '전' : '후'} {Math.abs(item.dueOffsetMinutes)}분 · 증빙 {item.evidenceRule.allowedKinds.map((kind) => evidence[kind] ?? kind).join(', ')} {item.evidenceRule.minimumCount}개</p>
        <p>미제출 중요도 {({ info:'정보', warning:'주의', critical:'긴급' })[item.severityOnMiss]} · 정보 분류 {({ public:'공개', internal:'내부', personal:'개인정보', restricted:'제한 정보' })[item.privacyClass]}</p>
        {item.evidenceRule.acknowledgmentRequired ? <p>확인 기록도 필요합니다.</p> : null}
        {item.dependsOn.length ? <p>선행 항목: {item.dependsOn.map((id) => declaration.items.find((entry) => entry.itemId === id)?.label ?? id).join(', ')}</p> : null}
        {item.defaultSource ? <p className={styles.body}>기준 출처: {item.defaultSource}</p> : null}
      </li>)}
    </ol>
    <details className={styles.identifiers}><summary>기준의 일정과 식별 정보</summary>
      <p>시작 조건 {({ schedule:'예약 일정', deadline:'기한', manual:'직접 시작', event:'연동 사건' })[declaration.triggerKind]} · {declaration.anchor === 'forward' ? '시작일 기준' : '목표일 기준'}</p>
      <p>일정 규칙 {declaration.calendarRule}</p>
      {declaration.recurrence ? <p>반복 {({ daily:'매일', weekly:'매주', monthly:'매월', quarterly:'매분기', yearly:'매년', cron:'지정 일정식' })[declaration.recurrence]} {declaration.recurrenceExpr ?? ''}</p> : null}
      {declaration.leadDays.length ? <p>기한 전 예고 {declaration.leadDays.join(', ')}일</p> : null}
      <p>기준 참조 {declaration.declarationRef}</p><p>내용 식별값 {declaration.contentSha256}</p>
      {declaration.gates.map((gate) => <p key={gate.gateId}>{gate.condition} · 위반 시 요청 {gate.onViolation === 'block' ? '차단' : '경고'}</p>)}
    </details>
  </section>;
}
