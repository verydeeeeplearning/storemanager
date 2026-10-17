-- P71-F006: a private owner question keeps the agent's `conflicting_instructions` flag.
--
-- `ask_owner(conflicting_instructions=...)` was folded into the tool receipt hash and then
-- dropped, so a question raised because two instructions disagreed was stored exactly like an
-- ordinary question and the owner could not tell them apart. The flag is now part of the note.
--
-- Existing notes were written when the flag was not retained, so they take `false`, which is
-- the same "ordinary question" reading they always had. Notes stay insert-only; only a question
-- can carry the flag, because a result note never asks the owner to settle conflicting orders.
ALTER TABLE agent_manager_case_notes
  ADD COLUMN conflicting_instructions boolean NOT NULL DEFAULT false;

ALTER TABLE agent_manager_case_notes
  ADD CONSTRAINT agent_manager_case_notes_conflict_only_on_question
  CHECK (NOT conflicting_instructions OR kind = 'question');
