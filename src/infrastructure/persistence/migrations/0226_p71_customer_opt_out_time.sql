-- P71-F038: a customer's opt-out carries the time it was recorded.
--
-- `customer_profiles.opted_out` was a bare boolean that every profile save overwrote, so a routine
-- sync that left `optedOut` at its default silently reversed a customer's refusal. The time makes
-- the refusal comparable with a later consent: a refusal is cleared only by a currently granted
-- marketing consent recorded after it (`PostgresGrowthService.save_customer`).
--
-- Rows that were opted out before this migration have no recorded refusal time; their last
-- update is the earliest time the refusal can be dated to, so it is used as a conservative
-- stand-in. The new column is nullable for profiles that never opted out.
ALTER TABLE customer_profiles ADD COLUMN opted_out_at timestamptz NULL;

UPDATE customer_profiles SET opted_out_at = updated_at WHERE opted_out AND opted_out_at IS NULL;

ALTER TABLE customer_profiles
  ADD CONSTRAINT customer_profiles_opt_out_time_matches_flag
  CHECK (opted_out OR opted_out_at IS NULL);
