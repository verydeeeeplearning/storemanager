# Manager event storage — independent review

2026-10-03 · local increment only

Workflow: [oh-my-codex:code-review](C:/Users/aquap/.codex/plugins/cache/oh-my-codex-local/oh-my-codex/0.18.6/skills/code-review/SKILL.md). Two fresh-context native reviewers inspected the candidate independently, without writes or DB tests during the author's live test session.

| Lane | Initial result | Follow-up result | Evidence scope |
|---|---|---|---|
| `/root/manager_event_security_review` | APPROVE; 0 findings across 11 reviewed files | APPROVE; 0 findings for source-key factory/test delta | Current actor, RLS, replay, credential/epoch, retention, immutable metadata, source identity |
| `/root/manager_event_architecture_review` | WATCH: source identity depended on an unconstrained natural key | CLEAR for this local increment | Canonical key factory and same-natural-row/two-store regression close the identity concern |

The author added `manager_source_event_id`, binding tenant/store/source/business-date/row/version/event-type, with domain identity tests and a real two-store PG regression. The final selected integration/regression bundle passed **195 tests, 0 skips** in [manager-events-final.xml](manager-events-final.xml).

Deterministic synthesis: reviewer APPROVE + architect CLEAR → **APPROVE for the local storage/key-factory increment**. This is not repository merge-readiness, production activation or complete-goal acceptance. Full verification still stops on existing generator lint errors, and two persistence ports remain absent.

Required follow-up before live consumers:

- First K07 source producers must call the canonical key factory and prove source-write/event atomicity or recovery; hand-built natural IDs are insufficient.
- Resolve event expiry/tombstone/minimum-audit semantics before long-lived responsibility/decision links depend on event visibility.
- Source producer/consumer admission must have a separate explicit lifecycle from message intake. Current factory construction starts no consumer.
- Actual model/intent processing, workflow completion and UI/rollout remain unverified.
