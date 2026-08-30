-- PLAN_54 C3 Phase 6: the owner was asked to approve something they could not read.
--
-- `ApprovalBoundExecutor` receives the donor contract's `action` ("발주 확정") and `detail`
-- ("수성점 우유 12L 발주를 확정합니다.") -- human sentences describing what will go out --
-- and folded both into a sha256 payload hash, discarding the text. `approval_requests`
-- had no column to hold it.
--
-- So `product_approvals.list_pending` fell back to `target_kind AS action_preview`, which
-- for this path is the literal string `agent_execute`. The proposal branch of the same
-- UNION carries real content (`diff->>'action'`); the two branches share a field name, so
-- reading the contract does not reveal that one of them says nothing.
--
-- Nullable on purpose: rows staged before this migration cannot have the text, and
-- inventing one would be worse than admitting it is absent. The read path returns NULL and
-- the screen says "내용 미기재" rather than showing a tool name as if it were a description.
--
-- The text is also folded into `preview_hash` by the stager, so what the reviewer reads and
-- what they approve cannot drift apart.

ALTER TABLE approval_requests ADD COLUMN IF NOT EXISTS action_preview text;

ALTER TABLE approval_requests
    DROP CONSTRAINT IF EXISTS approval_requests_action_preview_bounded;
ALTER TABLE approval_requests
    ADD CONSTRAINT approval_requests_action_preview_bounded
    CHECK (action_preview IS NULL OR (length(action_preview) BETWEEN 1 AND 4500));
