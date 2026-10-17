-- Preserve metadata the reviewed listing driver already supplies. A detail page is
-- announcement context; it does not establish the submission portal or full form.
-- Existing rows remain unknown. No public source or institution is invented.
ALTER TABLE grants_catalog
  ADD COLUMN IF NOT EXISTS detail_url text,
  ADD COLUMN IF NOT EXISTS receiving_inst text;

ALTER TABLE grants_catalog
  ADD CONSTRAINT grants_catalog_detail_url_valid CHECK (
    detail_url IS NULL OR (
      char_length(detail_url) BETWEEN 8 AND 2048
      AND detail_url ~* '^https?://[^/@?#]+([/?#]|$)'
    )
  ),
  ADD CONSTRAINT grants_catalog_receiving_inst_valid CHECK (
    receiving_inst IS NULL OR (
      char_length(receiving_inst) BETWEEN 1 AND 500
      AND btrim(receiving_inst) <> ''
    )
  );
