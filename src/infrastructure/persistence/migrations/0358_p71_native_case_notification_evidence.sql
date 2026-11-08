-- Native 질문·인계의 수신자는 서비스 계정이 아니라 해당 도구 영수증의 실제 점주입니다.
ALTER TABLE notification_reminder_attempts
  ADD COLUMN native_receipt_id uuid,
  ADD COLUMN disposition text NOT NULL DEFAULT 'admitted',
  ADD COLUMN suppression_reason text,
  ADD COLUMN retry_at timestamptz;
ALTER TABLE notification_reminder_attempts
  ADD CONSTRAINT notification_reminder_native_source
  FOREIGN KEY(tenant_id,native_receipt_id)
    REFERENCES agent_manager_case_tool_receipts(tenant_id,receipt_id) ON DELETE CASCADE;
-- Native 부속의 수명은 기존 도구 영수증의 보존·파기 경로를 따릅니다.
ALTER TABLE notification_reminder_attempts DROP CONSTRAINT notification_reminder_attempts_check;
ALTER TABLE notification_reminder_attempts ADD CONSTRAINT notification_reminder_outcome CHECK (
  (disposition='admitted' AND suppression_reason IS NULL AND retry_at IS NULL
    AND (notification_ref IS NOT NULL)::integer+(outbox_ref IS NOT NULL)::integer=1)
  OR (disposition='suppressed' AND native_receipt_id IS NOT NULL
    AND notification_ref IS NULL AND outbox_ref IS NULL
    AND suppression_reason IN ('cooldown','repeat_limit','pending_outcome','legacy_outcome',
                              'publication_failed'))
);

CREATE OR REPLACE FUNCTION app.guard_notification_reminder_attempt() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE r graph_runs%ROWTYPE;
BEGIN
  SELECT * INTO r FROM graph_runs WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id FOR SHARE;
  IF r.run_id IS NULL OR r.store_id IS DISTINCT FROM NEW.store_id
    OR r.runtime_identity->>'policy_version' IS DISTINCT FROM NEW.policy_version
    OR r.run_version IS DISTINCT FROM NEW.run_version OR r.lease_owner IS DISTINCT FROM NEW.lease_owner
    OR r.lease_expires_at IS NULL OR r.lease_expires_at<=clock_timestamp()
    OR r.stop_requested_at IS NOT NULL OR r.execution_mode IS DISTINCT FROM 'live' THEN
    RAISE EXCEPTION 'notification reminder requires its current runtime binding' USING ERRCODE='42501';
  END IF;
  IF NEW.native_receipt_id IS NULL THEN
    IF r.runtime_identity->>'actor_id' IS DISTINCT FROM NEW.recipient_ref THEN
      RAISE EXCEPTION 'notification recipient differs from runtime' USING ERRCODE='42501';
    END IF;
  ELSIF NOT EXISTS (
    SELECT 1 FROM agent_manager_case_tool_receipts t
    JOIN agent_manager_case_run_bindings b ON b.tenant_id=t.tenant_id AND b.run_id=t.run_id
      AND b.case_id=t.case_id AND b.store_id=t.store_id
    JOIN agent_manager_wakeups w ON w.tenant_id=b.tenant_id AND w.run_id=b.run_id
      AND w.subject_id=b.case_id AND w.store_id=b.store_id
    JOIN manager_cases c ON c.tenant_id=t.tenant_id AND c.case_id=t.case_id AND c.store_id=t.store_id
    JOIN proactive_service_principals p ON p.tenant_id=t.tenant_id
      AND p.principal_id::text=r.runtime_identity->>'actor_id'
    WHERE t.tenant_id=NEW.tenant_id AND t.receipt_id=NEW.native_receipt_id
      AND t.run_id=NEW.run_id AND t.case_id::text=NEW.case_ref AND t.store_id=NEW.store_id
      AND r.capability='mgr01' AND r.runtime_identity->'authority_context'->>'manager_case_id'=NEW.case_ref
      AND t.acting_for_actor_id::text=NEW.recipient_ref
      AND w.acting_for_actor_id=t.acting_for_actor_id AND w.acting_for_role=t.acting_for_role
      AND t.acting_for_actor_id::text=app.current_actor_id()
      AND t.acting_for_role=app.current_actor_role()
      AND t.terminal AND t.action IN ('ask_owner','handover') AND t.before_version=c.version
      AND t.producer_run_version=NEW.run_version AND t.producer_lease_owner=NEW.lease_owner
      AND t.expires_at>clock_timestamp() AND w.expires_at>clock_timestamp()
      AND (r.runtime_identity->'authority_context'->>'manager_input_expires_at')::timestamptz
        >clock_timestamp()
      AND p.active
      AND r.runtime_identity->'authority_context'->>'service_credential_version'=p.credential_version
      AND r.runtime_identity->'authority_context'->>'service_revocation_epoch'=p.revocation_epoch::text
  ) THEN
    RAISE EXCEPTION 'native notification requires its current actual recipient and source'
      USING ERRCODE='42501';
  END IF;
  IF NEW.notification_ref IS NOT NULL AND NOT EXISTS(
    SELECT 1 FROM notification_deliveries n WHERE n.tenant_id=NEW.tenant_id AND n.id=NEW.notification_ref
      AND n.run_id=NEW.run_id AND n.target_ref=NEW.recipient_ref AND n.idempotency_key=NEW.notification_key
  ) THEN
    RAISE EXCEPTION 'reminder differs from its notification' USING ERRCODE='check_violation';
  END IF;
  IF NEW.outbox_ref IS NOT NULL AND NOT EXISTS(
    SELECT 1 FROM outbox o WHERE o.tenant_id=NEW.tenant_id AND o.id=NEW.outbox_ref
      AND o.run_id=NEW.run_id AND o.job_type='agent_notify' AND o.idempotency_key=NEW.notification_key
  ) THEN
    RAISE EXCEPTION 'reminder differs from its outbox' USING ERRCODE='check_violation';
  END IF;
  NEW.created_at:=clock_timestamp();
  RETURN NEW;
END $$;
