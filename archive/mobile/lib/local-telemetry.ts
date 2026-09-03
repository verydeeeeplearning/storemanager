export type MobileEventName =
  | 'vacancy_status'
  | 'vacancy_response'
  | 'vacancy_withdrawal'
  | 'vacancy_objection'
  | 'attendance_correction_request'
  | 'attendance_correction_status'
  | 'attendance_correction_dispute'
  | 'attendance_correction_withdrawal';

export type MobileEventOutcome = 'attempted' | 'succeeded' | 'queued' | 'failed';

export type LocalTelemetryEvent = Readonly<{
  name: MobileEventName;
  outcome: MobileEventOutcome;
  occurredAt: string;
}>;

export class LocalTelemetry {
  private readonly events: LocalTelemetryEvent[] = [];
  private readonly limit: number;

  constructor(limit = 50) {
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) {
      throw new Error('invalid_local_telemetry_limit');
    }
    this.limit = limit;
  }

  record(name: MobileEventName, outcome: MobileEventOutcome, now = new Date()): void {
    if (Number.isNaN(now.getTime())) throw new Error('invalid_local_telemetry_time');
    this.events.push(Object.freeze({ name, outcome, occurredAt: now.toISOString() }));
    if (this.events.length > this.limit) this.events.shift();
  }

  snapshot(): readonly LocalTelemetryEvent[] {
    return this.events.map((event) => ({ ...event }));
  }

  clear(): void {
    this.events.length = 0;
  }
}
