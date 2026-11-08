"""Checksum-pinned execution variants for managed PG16; original history stays immutable."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

# Historical names live with migration history, never in product query code.
_MANIFEST_PATH = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/managed-pg-v1.json"
)
_MANIFEST_BYTES = _MANIFEST_PATH.read_bytes()
_MANIFEST_SHA256 = "160acf7122396947d9e30ca4969cebcc7f436ddb57ffd4776b23bf7e643b1fc3"
if hashlib.sha256(_MANIFEST_BYTES).hexdigest() != _MANIFEST_SHA256:
    raise RuntimeError("managed migration compatibility manifest checksum changed")
_MANIFEST = json.loads(_MANIFEST_BYTES)
FUNCTION_OWNERS: tuple[str, ...] = tuple(_MANIFEST["function_owners"])
_VARIANTS = _MANIFEST["variants"]


def execution_sql(filename: str, source: bytes) -> str:
    """Return auditable effective SQL, never guessing or rewriting unknown migrations."""
    body = source.decode("utf-8")
    variant = _VARIANTS.get(filename)
    if variant is None:
        return body
    checksum, tables = variant
    if hashlib.sha256(source).hexdigest() != checksum:
        raise RuntimeError(f"managed migration source checksum changed: {filename}")
    if not tables:
        return body.replace(
            "ALTER ROLE app NOBYPASSRLS;",
            """IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='app'
                AND NOT rolsuper AND NOT rolbypassrls) THEN
              RAISE EXCEPTION 'runtime app role must not bypass RLS'
                USING ERRCODE='insufficient_privilege';
            END IF;""",
        )
    # A fresh transaction-only identity avoids inherited app restrictive policies.
    # RLS stays forced; the role has SELECT on these retiring tables only.
    targets = ",".join("'" + name + "'" for name in tables)
    prelude = f"""-- Store OS managed-PG compatibility v1: complete retirement row guard.
SET LOCAL lock_timeout = '5s';
DO $storeos_compat$
DECLARE target text; relation regclass;
BEGIN
  IF current_user = 'app' THEN RAISE EXCEPTION 'migration role required'; END IF;
  CREATE ROLE storeos_migration_retirement_reader NOLOGIN NOSUPERUSER NOBYPASSRLS
    NOCREATEDB NOCREATEROLE NOREPLICATION;
  GRANT storeos_migration_retirement_reader TO CURRENT_USER WITH INHERIT FALSE;
  GRANT storeos_migration_retirement_reader TO CURRENT_USER WITH SET TRUE;
  GRANT USAGE ON SCHEMA public TO storeos_migration_retirement_reader;
  FOREACH target IN ARRAY ARRAY[{targets}] LOOP
    relation := format('public.%I', target)::regclass;
    EXECUTE format('LOCK TABLE %s IN ACCESS EXCLUSIVE MODE', relation);
    IF EXISTS (SELECT 1 FROM pg_policy WHERE polrelid=relation
        AND (polname='storeos_migration_retirement_read'
          OR (NOT polpermissive AND polcmd IN ('r','*')
            AND 0=ANY(polroles)))) THEN
      RAISE EXCEPTION 'unexpected retirement policy on %', relation;
    END IF;
    EXECUTE format('GRANT SELECT ON %s TO storeos_migration_retirement_reader',relation);
    EXECUTE format('CREATE POLICY storeos_migration_retirement_read ON %s '
        'FOR SELECT TO storeos_migration_retirement_reader USING (true)', relation);
  END LOOP;
END $storeos_compat$;
"""
    suffix = f"""
DO $storeos_compat$
DECLARE target text; relation regclass;
BEGIN
  FOREACH target IN ARRAY ARRAY[{targets}] LOOP
    relation := to_regclass(format('public.%I',target));
    IF relation IS NOT NULL THEN
      EXECUTE format('DROP POLICY storeos_migration_retirement_read ON %s',relation);
      EXECUTE format('REVOKE SELECT ON %s FROM storeos_migration_retirement_reader',relation);
    END IF;
  END LOOP;
END $storeos_compat$;
REVOKE USAGE ON SCHEMA public FROM storeos_migration_retirement_reader;
DROP ROLE storeos_migration_retirement_reader;
"""
    marker = "PERFORM set_config('row_security', 'off', true);"
    # Exact source bytes are pinned above. Only the single historical row-guard
    # block changes identity; all DDL still executes as the migration owner.
    guard_end = body.index("$$;", body.index(marker)) + 3
    body = body[:guard_end] + "\nRESET ROLE;\n" + body[guard_end:]
    return (
        prelude
        + body.replace(
            marker,
            "SET LOCAL ROLE storeos_migration_retirement_reader;\n"
            "  PERFORM set_config('row_security', 'on', true);",
        )
        + suffix
    )
