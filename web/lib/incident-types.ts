const INCIDENT_STATES = new Set([
  'reported',
  'acknowledged',
  'active',
  'needs_takeover',
  'resolved',
  'reopened',
]);

const SEVERITIES = new Set(['S0', 'S1', 'S2', 'S3']);

export type IncidentSummary = {
  incidentId: string;
  storeId: string;
  incidentType: string;
  severity: 'S0' | 'S1' | 'S2' | 'S3';
  confidence: number;
  state: string;
  startedAt: string;
  nextCheckAt: string;
  humanFirstRequired: boolean;
  runbookStatus: 'reviewed_frozen' | 'blocked_unreviewed';
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isIsoDate(value: unknown): value is string {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value));
}

export function parseIncidentList(value: unknown): IncidentSummary[] | null {
  if (!isRecord(value) || !Array.isArray(value.items)) return null;
  const items: IncidentSummary[] = [];
  for (const item of value.items) {
    if (
      !isRecord(item)
      || typeof item.incidentId !== 'string'
      || typeof item.storeId !== 'string'
      || typeof item.incidentType !== 'string'
      || typeof item.severity !== 'string'
      || !SEVERITIES.has(item.severity)
      || typeof item.confidence !== 'number'
      || item.confidence < 0
      || item.confidence > 1
      || typeof item.state !== 'string'
      || !INCIDENT_STATES.has(item.state)
      || !isIsoDate(item.startedAt)
      || !isIsoDate(item.nextCheckAt)
      || typeof item.humanFirstRequired !== 'boolean'
      || !['reviewed_frozen', 'blocked_unreviewed'].includes(String(item.runbookStatus))
    ) {
      return null;
    }
    items.push(item as IncidentSummary);
  }
  return items;
}
