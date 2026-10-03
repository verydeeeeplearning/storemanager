# K02 private conversation persistence — partial implementation

2026-10-03. This is only the conversation intake slice of K02. Responsibility,
decision storage, actual message workers and runtime/model wiring are not completed here.

## Files and schema

- `src/infrastructure/persistence/migrations/0139_agent_conversations.sql`
- `src/infrastructure/persistence/conversation_repository.py`
- `test/integration/test_manager_conversations_pg.py`
- `test/security/test_manager_conversation_rls_pg.py`

Six new tables: `agent_conversations`, `agent_conversation_stores`,
`agent_conversation_contents`, `agent_conversation_messages`,
`agent_message_processing`, `agent_conversation_commands`.

All six enable and force RLS. Private access requires the current tenant, exact
owner actor, an allowed authenticated role (owner/hq_admin/store_manager), active
matching-role membership, all conversation stores still accessible, and unexpired
retention. Tenant-wide owner/HQ membership does not require a store-specific row.
Definer helpers use a fixed search_path and revoke public execution; their predicates
always bind current transaction claims. Store links use composite store FKs, owner
uses users(tenant,id), contents bind the exact conversation/owner, and messages bind
the exact prepared content ID/hash. Deferred scope count checks prevent partial
conversation creation. app cannot UPDATE retention/ownership or UPDATE/DELETE
private content/messages/command receipts. Processing metadata is updatable for the
future fenced worker path. No service-principal bypass was added.

## Adapter surface

`PostgresManagerConversationRepository(conn_factory)` implements the existing
create/load/append/messages port and rejects superuser/BYPASSRLS connections.

- `prepare_content(conversation_id, access, body, *, now)` returns
  `PreparedConversationContent`. Existing `normalize_summary_body` privacy rules
  are reused, but the content is stored privately, never in `redacted_summaries`.
- `read_content(body_ref, access, *, now)` rechecks private ownership/current scope
  and retention, then returns the private normalized body. No body logging exists.
- `append_text(conversation_id, access, body, *, client_message_id,
  expected_version, idempotency_key, request_hash, now)` is the preferred service
  entrypoint. Content, message, pending processing receipt, conversation sequence/
  version and command response are committed together.
- `processing_receipt(message_id, access, *, now)` returns the current receipt for
  a user message, None for an accessible assistant message. Unknown/foreign messages
  are denied, not treated as proof of no processing.

Idempotency replay occurs after current authorization and before stale-version
rejection. The adapter separately hashes normalized content and semantic request
fields, so a caller reusing the same request_hash cannot change a message body.
Server-generated message/content IDs and acceptance time are not part of the replay
binding. Stored command responses preserve the original accepted result. Listing
uses sequence/high-watermark and limits pages to 100. Prepared ref/hash/time/retention
must exactly match the stored private row.

Separate `prepare_content` followed by a failed append can leave an unconsumed
prepared row. It inherits the conversation's finite expires_at and is unreadable
after expiry. K15 must physically purge these orphan preparations together with
conversation content; this subtask does not implement physical purge. The atomic
`append_text` path rolls content back on any intake failure and avoids this orphan.

## Evidence and scope

Every DB test used the isolated `storeos_plan68_intake` database on
127.0.0.1:55468 with the matching admin/app/sandbox roles and REQUIRE_PG=1. The
separate full-suite database `storeos_plan68_test` was not used.

- Initial RED: two missing repository import errors (exit 2), recorded in
  `agent-runtime-inventory-k02-red` JSON/log.
- Additional RED: a nonempty error_code on a claimed fresh pending receipt could
  cause returned metadata to differ from stored metadata (1 failed). The adapter
  now requires a clean, zero-attempt initial pending receipt at message creation.
- Final real PostgreSQL/security run: **15 passed, 0 skipped**, exit 0. Includes
  durable reload, stale-CAS replay, false caller hash, revocation before replay,
  exact owner/expiry/role checks, prepared content forgery, privacy rejection,
  high-watermark, rollback after inserts/version update, two-connection CAS race,
  raw RLS, immutable retention/owner columns and bypass-RLS connection rejection.
- Ruff lint/format on three Python files and mypy on the repository passed.
  See `agent-runtime-inventory-k02-green` and `agent-runtime-inventory-k02-static`.

Root owns ports, ConversationAccess.role, conftest reset inventory, TESTING,
main/composition and API integration. They were not edited by this subtask. No
browser, provider, production deployment or full-suite completion is claimed.

## Independent QA: raw SQL state-guard repair

The initial 15-pass run above predates this repair. Eight additional app-role
counter/transition cases reproduced missing DB guards (8 failed). Migration 0139
now also installs database UPDATE guards:

- Conversation versions advance exactly one per changed snapshot, sequence cannot
  decrease or jump, timestamps cannot go backwards, and advancing sequence requires
  an already inserted message in an active conversation.
- Processing identity/counters cannot rewind. Completed and failed rows are
  immutable (an identical no-op is allowed). A completed result cannot be replaced.
- Claims/reclaims increment generation and attempts together, respect due time /
  expired leases and the existing 300-second lease ceiling. A live claim cannot be
  stolen or silently renewed. Complete/fail/retry require an unexpired claim and
  preserve generation/attempts. Retry schedules a future available_at.
- Existing domain metadata retirement increments the generation and uses only the
  existing access_revoked/retention_expired reasons. The future trusted worker must
  still verify the real retirement condition. The configured attempt-limit value
  is not stored in this schema; the guard checks the exhausted-claim transition
  shape, while the future claim adapter must verify the actual configured limit.

The fresh isolated PG run after this change passed **23 tests, 0 skipped**, including
the original atomic intake cases and controlled claim/reclaim/complete/fail/retire
updates. Security-test lint/format passed. Evidence:
`agent-runtime-inventory-k02-dbguard-{red,green,static}` JSON/log. Only migration
0139 and the owned security test were changed; no worker was introduced. The intake
DB test session ended and its lock was released. The root full-suite DB was not used.
