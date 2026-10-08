# Security Incident Runbook

## Scope
Use this for suspected PII exposure, prompt injection bypass, trace redaction failure, or cross-tenant leakage.

## Triage
1. Freeze the affected tenant or capability kill switch. To stop a tenant's approved-but-unsent sends,
   follow `docs/operations/EMERGENCY_STOP_RUNBOOK.md` (`scripts/ops/emergency_stop.py`, dry run by default).
2. Preserve audit logs, trace refs, run IDs, and policy snapshot refs.
3. Classify the event: PII, prompt injection, trace redaction, credential, or tenant isolation.

## Containment
1. Disable affected connector, model, or tool route.
2. Rotate exposed credentials if any secret may have reached a trace or eval payload.
3. Block export for affected traces until redaction is verified.

## Recovery
1. Re-run security and readiness tests for the affected path.
2. Restore only after redaction and tenant isolation checks pass.
3. Record escalation owner, timeline, customer impact, and follow-up patch.
