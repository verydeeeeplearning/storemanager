-- Keep the readable, exact source bytes and hash once. Historical dual representations
-- still require equality; all producer, membership and declared-term guards remain installed.
DO $$
DECLARE installed text;
  anchor text:='review_projection:=review_arguments->''source_projection'';';
BEGIN
  SELECT pg_get_functiondef('app.require_agent_intent_revision_binding()'::regprocedure) INTO installed;
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'proposal source guard differs from its expected installed contract';
  END IF;
  EXECUTE replace(installed,anchor,
    'review_projection:=coalesce(review_arguments->''source_projection'',
      (review_arguments->>''source_projection_json'')::jsonb);');
END $$;
