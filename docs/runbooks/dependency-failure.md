# Dependency Failure Runbook

## Scope
Use this for model, tool, provider, storage, approval queue, quota, or outbox dependency failures.

## Triage
1. Identify the failing dependency and affected capability.
2. Check queue depth, retry count, quota status, and degraded-mode rate.
3. Confirm whether pending approval queue items are blocked or duplicated.

## Containment
1. Route to fallback or degraded mode when available.
2. Pause non-critical jobs if quota or provider limits are exhausted.
3. Keep idempotency keys and outbox rows intact.

## Recovery
1. Drain or replay queued work after the dependency is healthy.
2. Run rollback if a release introduced the failure.
3. Re-enable traffic gradually and record the incident in the ops log.
