-- F022/F018: the manager can read who acknowledged the CURRENT published schedule.
--
-- Receipts were written by staff and readable only by the same staff member, so a published
-- schedule could never be confirmed as shared from the manager side. This adds read access for
-- the roles that publish schedules. Store scope is checked by the API; the table stays
-- append-only and the staff write policy is unchanged.
CREATE POLICY schedule_acknowledgement_manager_read ON schedule_participant_acknowledgements
  FOR SELECT TO app USING (
    tenant_id=app.current_tenant_id()
    AND app.current_actor_role() IN ('owner','hq_admin','store_manager')
  );
