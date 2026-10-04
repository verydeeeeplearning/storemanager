-- PLAN68 K04: the message worker discovers due receipts without reading private content.
-- Returns metadata only: which message, whose conversation, and the owner's current
-- canonical role. The worker then re-enters the app role with that identity, where RLS
-- and current membership are checked again before any claim. No business authority.
CREATE OR REPLACE FUNCTION app.due_manager_messages(p_tenant uuid, p_limit integer)
RETURNS TABLE(message_id uuid, owner_actor_id uuid, owner_role text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,app AS $$
  SELECT p.message_id, c.owner_actor_id, r.role
  FROM public.agent_message_processing p
  JOIN public.agent_conversations c
    ON c.tenant_id=p.tenant_id AND c.conversation_id=p.conversation_id
  CROSS JOIN LATERAL (
    SELECT m.role FROM public.tenant_memberships m
    WHERE m.tenant_id=p_tenant AND m.user_id=c.owner_actor_id::text AND m.status='active'
      AND m.role IN ('owner','hq_admin','store_manager')
    ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'hq_admin' THEN 1 ELSE 2 END
    LIMIT 1
  ) r
  WHERE p.tenant_id=p_tenant
    AND p.status IN ('pending','processing')
    -- processing rows are resumable regardless of lease expiry; the claim path fences.
    AND (p.status='processing' OR p.available_at<=statement_timestamp())
    AND c.status='active' AND c.expires_at>statement_timestamp()
  ORDER BY p.available_at, p.message_id
  LIMIT least(greatest(p_limit,1),100)
$$;
REVOKE ALL ON FUNCTION app.due_manager_messages(uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.due_manager_messages(uuid,integer) TO manager_message_maintenance;
COMMENT ON FUNCTION app.due_manager_messages(uuid,integer) IS
  'Trusted worker discovery of due message receipts. Metadata only; the worker must '
  'claim through the app role so RLS and current membership are checked again.';
