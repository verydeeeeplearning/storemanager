-- Replies share reviewed private-note purge scope and must not reappear after restoration.
CREATE OR REPLACE FUNCTION app.reject_purged_question_reply_restore() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM governance_purge_tombstones t
    WHERE t.tenant_id=NEW.tenant_id AND t.resource_kind='manager_case_note'
      AND t.resource_ref='reply:'||NEW.reply_id::text
      AND EXISTS(SELECT 1 FROM governance_purge_items i JOIN governance_purge_effects e ON e.item_id=i.item_id
        WHERE i.tenant_id=t.tenant_id AND i.resource_kind=t.resource_kind AND i.resource_ref=t.resource_ref
          AND i.scope_kind=t.scope_kind AND i.store_id IS NOT DISTINCT FROM t.store_id AND e.outcome='completed')) THEN
    RAISE EXCEPTION 'resource was previously purged; restore is blocked' USING ERRCODE='restrict_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER purged_resource_restore_fence BEFORE INSERT ON agent_manager_question_replies
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_question_reply_restore();
CREATE POLICY verified_purge_read_fence ON agent_manager_question_replies AS RESTRICTIVE FOR SELECT TO app
  USING(NOT EXISTS(SELECT 1 FROM governance_purge_items i JOIN governance_purge_effects e ON e.item_id=i.item_id
    WHERE i.tenant_id=agent_manager_question_replies.tenant_id AND i.resource_kind='manager_case_note'
      AND i.resource_ref='reply:'||agent_manager_question_replies.reply_id::text AND e.outcome='completed'));
REVOKE ALL ON FUNCTION app.reject_purged_question_reply_restore() FROM PUBLIC;
