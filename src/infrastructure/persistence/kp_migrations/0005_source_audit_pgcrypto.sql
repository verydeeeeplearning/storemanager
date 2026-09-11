-- PLAN_66 DEP-01: a fresh Knowledge Plane must support encrypted source writes
-- immediately after migration, without a previous runtime/test DDL helper.
-- Keep existing extension installations and source-audit permissions unchanged.
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;
