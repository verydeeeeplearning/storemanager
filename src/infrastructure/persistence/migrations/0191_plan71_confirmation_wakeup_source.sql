-- Admit exact current human-confirmation receipts at the operational wake boundary.
-- Retain the installed trigger function and every existing source/run/lease guard.
DO $$
DECLARE
  installed_definition text;
  old_predicate text := 'e.source IN (''finance.menu_costs'',''finance.sales'',''schedule.vacancy_replies'',''grant.deadline_alerts'')';
  new_predicate text := '(e.source IN (''finance.menu_costs'',''finance.sales'',''schedule.vacancy_replies'',''grant.deadline_alerts'') OR (e.source=''manager.completion_confirmations'' AND app.manager_agent_receipt_matches_case(NEW.tenant_id,NEW.source_id,NEW.subject_id)))';
BEGIN
  SELECT pg_get_functiondef('app.require_operational_manager_wakeup()'::regprocedure)
    INTO installed_definition;
  IF (length(installed_definition) - length(replace(installed_definition,old_predicate,'')))
      / length(old_predicate) <> 1 THEN
    RAISE EXCEPTION 'operational wake source guard does not match the expected prior definition';
  END IF;
  EXECUTE replace(installed_definition,old_predicate,new_predicate);
END $$;
