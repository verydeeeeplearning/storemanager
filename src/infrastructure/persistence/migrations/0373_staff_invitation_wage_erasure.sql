-- Personal wage copies follow the tenant/person staff record, which has no store_id.
-- Keep invitation/audit metadata and unaccepted hiring terms.
CREATE OR REPLACE FUNCTION app.erase_deleted_staff_invitation_wage() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,app,pg_temp AS $$
BEGIN
  UPDATE public.staff_invitations
  SET confirmed_hourly_wage_krw=NULL
  WHERE tenant_id=OLD.tenant_id AND accepted_by=OLD.staff_id
    AND status='accepted' AND confirmed_hourly_wage_krw IS NOT NULL;
  RETURN OLD;
END $$;
REVOKE ALL ON FUNCTION app.erase_deleted_staff_invitation_wage() FROM PUBLIC,authenticated;
GRANT EXECUTE ON FUNCTION app.erase_deleted_staff_invitation_wage() TO app;
DROP TRIGGER IF EXISTS erase_deleted_staff_invitation_wage ON public.staff;
CREATE TRIGGER erase_deleted_staff_invitation_wage AFTER DELETE ON public.staff
  FOR EACH ROW EXECUTE FUNCTION app.erase_deleted_staff_invitation_wage();

-- Install the guard first so concurrent deletion cannot slip behind the backfill.
UPDATE public.staff_invitations AS invitation
SET confirmed_hourly_wage_krw=NULL
WHERE invitation.status='accepted'
  AND invitation.confirmed_hourly_wage_krw IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM public.staff AS employee
    WHERE employee.tenant_id=invitation.tenant_id
      AND employee.staff_id=invitation.accepted_by
  );
