-- P71-F019 + PLAN_70 7.7: an exact staff reply to a native contact wakes the contacting Case.
--
-- 0187 matched a `schedule.vacancy_replies` receipt to a Case only through the PLAN68 table
-- `manager_vacancy_contact_preparations`. The native contact (0196) writes
-- `manager_staff_contact_preparations`, so its replies ended as `no_run`. 0188 copied the 0187
-- matcher into `app.manager_agent_receipt_matches_case_without_confirmation` and wraps it, so that
-- copy is the single place to change. The installed definition is rewritten in place: every other
-- branch (finance, grant deadline) and every grant stays byte-for-byte as installed.
--
-- A native reply is bound to its contact by four facts that exist in the database today:
--   * the Case and vacancy of an approved preparation (`manager_staff_contact_grants`);
--   * an actually delivered APP contact for that very staff member (`manager_staff_contact_receipts`,
--     result `app_available`; a skipped or held contact is no contact);
--   * the reply artifact comes from that staff member and was created after the contact was
--     published (`created_at` is the reply transaction start);
--   * a staff member has at most one delivered contact per vacancy (unique index of 0197), so the
--     pair (vacancy, staff member) names one contact.
-- The PLAN68 branch keeps its meaning until Phase 8 removes that table.
DO $$
DECLARE
  installed_definition text;
  old_join text := $old$        JOIN manager_vacancy_contact_preparations prep ON prep.tenant_id=a.tenant_id
          AND prep.store_id=a.store_id AND prep.vacancy_id=a.vacancy_id AND prep.case_id=c.case_id
          AND (prep.manager_contact_preview->'contact'->'recipient_ids') ? a.subject_staff_id
$old$;
  new_join text := $new$        JOIN (
          SELECT p.tenant_id,p.store_id,p.vacancy_id,p.case_id,p.cycle_id,p.manager_contact_preview,
            NULL::text AS contact_recipient,NULL::timestamptz AS contact_published_at
          FROM manager_vacancy_contact_preparations p
          UNION ALL
          SELECT n.tenant_id,n.store_id,n.vacancy_id,n.case_id,n.cycle_id,n.manager_contact_preview,
            r.recipient_id,r.published_at
          FROM manager_staff_contact_preparations n
          JOIN manager_staff_contact_grants g ON g.tenant_id=n.tenant_id AND g.preparation_id=n.id
          JOIN manager_staff_contact_receipts r ON r.tenant_id=n.tenant_id AND r.preparation_id=n.id
            AND r.store_id=n.store_id AND r.case_id=n.case_id AND r.vacancy_id=n.vacancy_id
            AND r.result='app_available' AND r.published_at IS NOT NULL
        ) prep ON prep.tenant_id=a.tenant_id
          AND prep.store_id=a.store_id AND prep.vacancy_id=a.vacancy_id AND prep.case_id=c.case_id
          AND (prep.manager_contact_preview->'contact'->'recipient_ids') ? a.subject_staff_id
          AND (prep.contact_recipient IS NULL OR (prep.contact_recipient=a.subject_staff_id
            AND prep.contact_published_at<=a.created_at))
$new$;
BEGIN
  SELECT pg_get_functiondef(
    'app.manager_agent_receipt_matches_case_without_confirmation(uuid,uuid,uuid)'::regprocedure)
    INTO installed_definition;
  IF position('manager_staff_contact_receipts' IN installed_definition) > 0 THEN
    RETURN;  -- already rewritten by an earlier pass of this migration
  END IF;
  IF (length(installed_definition) - length(replace(installed_definition,old_join,'')))
      / length(old_join) <> 1 THEN
    RAISE EXCEPTION 'vacancy reply matcher does not match the expected prior definition';
  END IF;
  EXECUTE replace(installed_definition,old_join,new_join);
END $$;
