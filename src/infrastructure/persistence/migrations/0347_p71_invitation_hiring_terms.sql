-- F023: hiring terms are confirmed by the owner at invitation time.
--
-- Until now the invited person typed their own hire date at acceptance, and `staff.hourly_wage_krw`
-- had no writer at all. Both feed payroll and eligibility (continuous service, wage), so the owner
-- confirms them on the invitation and acceptance only fills the personal data.
ALTER TABLE staff_invitations
  ADD COLUMN confirmed_hire_date date NULL,
  ADD COLUMN confirmed_hourly_wage_krw integer NULL
    CHECK (confirmed_hourly_wage_krw IS NULL OR confirmed_hourly_wage_krw > 0);

COMMENT ON COLUMN staff_invitations.confirmed_hire_date IS
  'Hire date confirmed by the owner. When set, acceptance uses it and refuses a different value.';
COMMENT ON COLUMN staff_invitations.confirmed_hourly_wage_krw IS
  'Hourly wage confirmed by the owner. Copied to staff.hourly_wage_krw at acceptance.';
