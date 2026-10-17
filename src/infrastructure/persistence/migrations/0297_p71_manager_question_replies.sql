-- A human answer stays private, immutable and within the original question's retention.
CREATE TABLE agent_manager_question_replies (
  tenant_id uuid NOT NULL,
  reply_id uuid NOT NULL,
  note_id uuid NOT NULL,
  case_id uuid NOT NULL,
  store_id uuid NOT NULL,
  owner_actor_id uuid NOT NULL,
  owner_role text NOT NULL CHECK(owner_role IN ('owner','hq_admin','store_manager')),
  idempotency_key text NOT NULL CHECK(length(idempotency_key) BETWEEN 8 AND 200),
  body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 2000 AND btrim(body)<>''),
  content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[0-9a-f]{64}$'),
  case_version integer NOT NULL CHECK(case_version>1),
  next_check_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL CHECK(expires_at>next_check_at AND next_check_at>created_at),
  retention_policy_ref text NOT NULL,
  PRIMARY KEY(tenant_id,reply_id),
  UNIQUE(tenant_id,note_id),
  FOREIGN KEY(tenant_id,note_id) REFERENCES agent_manager_case_notes ON DELETE CASCADE,
  FOREIGN KEY(tenant_id,case_id) REFERENCES manager_cases(tenant_id,case_id),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,owner_actor_id) REFERENCES users(tenant_id,id)
);
ALTER TABLE agent_manager_question_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_manager_question_replies FORCE ROW LEVEL SECURITY;
CREATE POLICY manager_question_reply_read ON agent_manager_question_replies FOR SELECT
  USING(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND owner_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id));
CREATE POLICY manager_question_reply_write ON agent_manager_question_replies FOR INSERT
  WITH CHECK(tenant_id=app.current_tenant_id() AND owner_actor_id::text=app.current_actor_id()
    AND owner_role=app.current_actor_role() AND app.manager_conversation_member(tenant_id,store_id));
GRANT SELECT,INSERT ON agent_manager_question_replies TO app;

CREATE OR REPLACE FUNCTION app.require_manager_question_reply() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.created_at>clock_timestamp() OR NEW.expires_at<=clock_timestamp()
    OR encode(sha256(convert_to(NEW.body,'UTF8')),'hex')<>NEW.content_sha256
    OR NOT EXISTS(SELECT 1 FROM agent_manager_case_notes n
      JOIN agent_manager_case_tool_receipts t ON t.tenant_id=n.tenant_id AND t.receipt_id=n.receipt_id
      JOIN manager_cases c ON c.tenant_id=n.tenant_id AND c.case_id=n.case_id
      JOIN graph_runs r ON r.tenant_id=t.tenant_id AND r.run_id=t.run_id
      WHERE n.tenant_id=NEW.tenant_id AND n.note_id=NEW.note_id AND n.kind='question'
        AND n.case_id=NEW.case_id AND n.store_id=NEW.store_id AND n.owner_actor_id=NEW.owner_actor_id
        AND t.acting_for_actor_id=NEW.owner_actor_id AND t.acting_for_role=NEW.owner_role
        AND t.case_id=n.case_id AND t.store_id=n.store_id AND t.action='ask_owner' AND t.terminal
        AND t.result_ref='manager-agent-case-question:'||n.note_id::text
        AND c.owner_kind='agent' AND c.lifecycle='needs_takeover' AND c.user_attention='decision'
        AND c.next_user_action->>'kind'='PROVIDE_FACTS' AND c.version=t.after_version
        AND NEW.case_version=c.version+1 AND c.evidence_refs @> ARRAY[t.result_ref]
        AND NEW.expires_at<=LEAST(n.expires_at,t.expires_at)
        AND NEW.retention_policy_ref=n.retention_policy_ref
        AND r.status IN ('completed','cancelled','failed','policy_denied','timed_out')) THEN
    RAISE EXCEPTION 'answer requires the current retained private question and finished producer' USING ERRCODE='42501';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER manager_question_reply_binding BEFORE INSERT ON agent_manager_question_replies
  FOR EACH ROW EXECUTE FUNCTION app.require_manager_question_reply();
CREATE TRIGGER manager_question_reply_immutable BEFORE UPDATE ON agent_manager_question_replies
  FOR EACH ROW EXECUTE FUNCTION app.immutable_manager_agent_case_record();

CREATE OR REPLACE FUNCTION app.require_manager_question_reply_commit() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NOT EXISTS(SELECT 1 FROM manager_cases c JOIN agent_wakeup_commitments w
    ON w.tenant_id=c.tenant_id AND w.subject_id=c.case_id AND w.subject_kind='manager_case'
    WHERE c.tenant_id=NEW.tenant_id AND c.case_id=NEW.case_id AND c.version=NEW.case_version
      AND c.lifecycle='monitoring' AND c.owner_kind='agent' AND c.next_user_action IS NULL
      AND c.evidence_refs @> ARRAY['manager-owner-reply:'||NEW.reply_id::text]
      AND w.purpose='case_agent_followup' AND w.status='active' AND w.due_at=NEW.next_check_at
      AND c.next_check_at=NEW.next_check_at AND w.source_ref='manager-owner-reply:'||NEW.reply_id::text) THEN
    RAISE EXCEPTION 'answer has no atomic Case update and native recheck' USING ERRCODE='23514';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER manager_question_reply_atomic AFTER INSERT ON agent_manager_question_replies
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.require_manager_question_reply_commit();
