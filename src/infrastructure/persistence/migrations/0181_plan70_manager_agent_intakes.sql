-- PLAN_70 Phase 5: the selected store is part of the immutable message intake.
-- Existing messages remain valid; a single-store conversation needs no selection.
ALTER TABLE agent_conversation_messages
  ADD COLUMN selected_store_id uuid,
  ADD CONSTRAINT manager_message_selected_store
    FOREIGN KEY (tenant_id,conversation_id,selected_store_id)
    REFERENCES agent_conversation_stores(tenant_id,conversation_id,store_id);
