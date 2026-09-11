-- Bind approvals to identities as well as counts; same-count substitutions must fail.
-- Older requests need a fresh approval with an enumerated selection before export.
ALTER TABLE store_offboarding_manifest_items ADD COLUMN selection_digest text
  CHECK(selection_digest IS NULL OR selection_digest ~ '^[0-9a-f]{64}$');
