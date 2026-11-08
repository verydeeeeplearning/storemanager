-- P71-F014: 알림/outbox와 함께 커밋하는 발송 시도입니다. 본문은 저장하지 않습니다.
CREATE TABLE notification_reminder_attempts (
  tenant_id uuid NOT NULL REFERENCES tenants(id), store_id uuid NOT NULL,
  attempt_ref text NOT NULL CHECK(attempt_ref ~ '^[0-9a-f]{64}$'),
  topic_ref text NOT NULL CHECK(topic_ref ~ '^[0-9a-f]{64}$'),
  case_ref text NOT NULL CHECK(length(case_ref) BETWEEN 1 AND 200),
  run_id uuid NOT NULL, run_version bigint NOT NULL, lease_owner text NOT NULL,
  recipient_ref text NOT NULL, notification_key text NOT NULL,
  notification_ref uuid REFERENCES notification_deliveries(id),
  outbox_ref uuid REFERENCES outbox(id),
  policy_version text NOT NULL, max_repeats bigint NOT NULL CHECK(max_repeats>=0),
  minimum_interval_seconds bigint NOT NULL CHECK(minimum_interval_seconds>0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(tenant_id,attempt_ref),
  UNIQUE(tenant_id,notification_key),
  FOREIGN KEY(tenant_id,store_id) REFERENCES stores(tenant_id,id),
  FOREIGN KEY(tenant_id,run_id) REFERENCES graph_runs(tenant_id,run_id),
  CHECK((notification_ref IS NOT NULL)::integer+(outbox_ref IS NOT NULL)::integer=1)
);
CREATE INDEX notification_reminder_topic_idx
  ON notification_reminder_attempts(tenant_id,store_id,topic_ref,created_at);
ALTER TABLE notification_reminder_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_reminder_attempts FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON notification_reminder_attempts FOR ALL TO app
  USING(tenant_id=app.current_tenant_id()) WITH CHECK(tenant_id=app.current_tenant_id());
GRANT SELECT,INSERT ON notification_reminder_attempts TO app;
REVOKE UPDATE,DELETE,TRUNCATE ON notification_reminder_attempts FROM app;

CREATE OR REPLACE FUNCTION app.guard_notification_reminder_attempt() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
DECLARE r graph_runs%ROWTYPE;
BEGIN
  SELECT * INTO r FROM graph_runs WHERE tenant_id=NEW.tenant_id AND run_id=NEW.run_id FOR SHARE;
  IF r.run_id IS NULL OR r.store_id IS DISTINCT FROM NEW.store_id
    OR r.runtime_identity->>'actor_id' IS DISTINCT FROM NEW.recipient_ref
    OR r.runtime_identity->>'policy_version' IS DISTINCT FROM NEW.policy_version
    OR r.run_version IS DISTINCT FROM NEW.run_version OR r.lease_owner IS DISTINCT FROM NEW.lease_owner
    OR r.lease_expires_at IS NULL OR r.lease_expires_at<=clock_timestamp()
    OR r.stop_requested_at IS NOT NULL OR r.execution_mode IS DISTINCT FROM 'live' THEN
    RAISE EXCEPTION 'notification reminder requires its current runtime binding' USING ERRCODE='42501';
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
CREATE TRIGGER notification_reminder_binding BEFORE INSERT ON notification_reminder_attempts
  FOR EACH ROW EXECUTE FUNCTION app.guard_notification_reminder_attempt();
CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT ON notification_reminder_attempts
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
REVOKE ALL ON FUNCTION app.guard_notification_reminder_attempt() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.guard_notification_reminder_attempt() TO app;
-- 로컬 삭제 실행기·복원 차단을 함께 구현할 때까지 보존 검토로 보류합니다.

-- 대기하던 트랜잭션의 시작 시각을 새 알림의 게시 시각으로 사용하지 않습니다.
CREATE OR REPLACE FUNCTION app.stamp_agent_signal_publication_clock() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app AS $$
BEGIN
  IF NEW.template_id='agent_signal' AND NEW.status IN ('delivered','app_available')
    AND NEW.channel IN ('app','web','magiclink') THEN
    NEW.created_at:=clock_timestamp();
    NEW.published_at:=NEW.created_at;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER zz_p71_agent_signal_publication_clock BEFORE INSERT ON notification_deliveries
  FOR EACH ROW EXECUTE FUNCTION app.stamp_agent_signal_publication_clock();
REVOKE ALL ON FUNCTION app.stamp_agent_signal_publication_clock() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.stamp_agent_signal_publication_clock() TO app;
