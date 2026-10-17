-- PLAN_70 Phase 7.8 (A2): the shared run-authority guards admit the morning check as a source.
-- Their installed bodies are kept; only the wake-kind list and one exact source clause are added.
-- Each rewrite requires its anchors exactly once and the guard not to know the kind yet, so a
-- different earlier definition fails loudly instead of silently dropping a condition.

DO $$
DECLARE installed text;
BEGIN
  SELECT pg_get_functiondef('app.require_manager_agent_case_tool_receipt()'::regprocedure)
    INTO installed;
  IF installed LIKE '%morning_check%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1 THEN
    RAISE EXCEPTION 'tool receipt guard does not match the expected prior definition';
  END IF;
  EXECUTE regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''morning_check'')');
END $$;

DO $$
DECLARE installed text;
  nr_join text := 'LEFT JOIN agent_manager_native_rounds nr ON nr.tenant_id=b.tenant_id AND nr.round_id=b.round_id';
  expiry text := 'COALESCE(s.expires_at,d.expires_at,nr.expires_at)';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_operational_output()'::regprocedure) INTO installed;
  IF installed LIKE '%morning_check%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1
    OR (length(installed)-length(replace(installed,nr_join,'')))/length(nr_join)<>1
    OR (length(installed)-length(replace(installed,expiry,'')))/length(expiry)<>1 THEN
    RAISE EXCEPTION 'operational output guard does not match the expected prior definition';
  END IF;
  installed:=regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''morning_check'')');
  installed:=replace(installed,nr_join,nr_join||'
    LEFT JOIN agent_manager_morning_days md ON md.tenant_id=b.tenant_id AND md.day_id=b.morning_day_id');
  installed:=replace(installed,expiry,'COALESCE(s.expires_at,d.expires_at,nr.expires_at,md.expires_at)');
  EXECUTE installed;
END $$;

DO $$
DECLARE installed text;
  tail text := '||'':r''||nr.ordinal::text))';
  morning text := '||'':r''||nr.ordinal::text)
          OR EXISTS(SELECT 1 FROM agent_manager_morning_days md
            JOIN agent_manager_morning_settings ms ON ms.tenant_id=md.tenant_id
              AND ms.setting_id=md.setting_id
            WHERE md.tenant_id=b.tenant_id AND md.day_id=b.morning_day_id
              AND md.child_case_id=NEW.case_id AND md.store_id=NEW.store_id
              AND md.expires_at=NEW.expires_at AND md.retention_policy_ref=NEW.retention_policy_ref
              AND md.acting_for_actor_id=NEW.acting_for_actor_id
              AND md.acting_for_role=NEW.acting_for_role
              AND ms.state=''on'' AND ms.epoch=md.epoch
              AND current_case.source_type=''manager_morning_check''
              AND current_case.source_ref=''morning-check:''||md.setting_id::text||'':''
                ||md.business_date::text))';
BEGIN
  SELECT pg_get_functiondef('app.require_manager_action_choice()'::regprocedure) INTO installed;
  IF installed LIKE '%morning_check%'
    OR (SELECT count(*) FROM regexp_matches(installed,'w\.kind IN \(([^)]*)\)','g'))<>1
    OR (length(installed)-length(replace(installed,tail,'')))/length(tail)<>1 THEN
    RAISE EXCEPTION 'action choice guard does not match the expected prior definition';
  END IF;
  installed:=regexp_replace(installed,'(w\.kind IN \([^)]*)\)','\1,''morning_check'')');
  EXECUTE replace(installed,tail,morning);
END $$;
