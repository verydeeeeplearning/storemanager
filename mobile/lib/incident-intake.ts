export const incidentOptions = [
  { value: 'payment_system_outage', label: '결제 시스템 장애' },
  { value: 'critical_staff_absence', label: '핵심 인력 공백' },
  { value: 'agent_connector_failure', label: 'Agent·연동 장애' },
  { value: 'facility_issue_reported', label: '시설 문제 보고' },
  { value: 'safety_or_medical', label: '안전·의료 상황' },
  { value: 'privacy_or_security', label: '개인정보·보안 상황' },
] as const;

export type IncidentType = (typeof incidentOptions)[number]['value'];

type BuildIncidentInput = {
  storeId: string;
  incidentType: IncidentType;
  reportId: string;
  currentDanger: boolean | null;
  majorOperationalImpact: boolean;
  now: Date;
};

export function buildIncidentIntake(input: BuildIncidentInput) {
  if (!/^[A-Za-z0-9._-]{8,120}$/.test(input.reportId)) {
    throw new Error('incident report id is invalid');
  }
  if (Number.isNaN(input.now.getTime())) throw new Error('incident report time is invalid');
  const nextCheckAt = new Date(input.now.getTime() + 15 * 60 * 1000);
  return {
    storeId: input.storeId,
    incidentType: input.incidentType,
    sourceRef: `mobile-report:${input.reportId}`,
    redactedSummaryRef: `redacted:structured-mobile-report:${input.reportId}`,
    startedAt: input.now.toISOString(),
    nextCheckAt: nextCheckAt.toISOString(),
    currentDanger: input.currentDanger,
    majorOperationalImpact: input.majorOperationalImpact,
    facts: [],
  } as const;
}
