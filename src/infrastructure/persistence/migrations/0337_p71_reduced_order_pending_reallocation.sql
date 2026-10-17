-- Preserve the proposal reduction separately from the later whole pending move.
-- Existing rows had no earlier release under the original insertion guard.
ALTER TABLE inventory_pending_reallocations
  ADD COLUMN source_released_before numeric NOT NULL DEFAULT 0
  CHECK(source_released_before>=0 AND source_released_before<=1000000
    AND scale(source_released_before)<=21);

DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT pg_get_functiondef('app.guard_inventory_pending_reallocation()'::regprocedure) INTO installed;
  anchor:='actual numeric; eta timestamptz;';
  replacement:='actual numeric; reconciled_release numeric; eta timestamptz;';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending source declaration differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='SELECT canonical_quantity INTO actual FROM inventory_order_reconciliations';
  replacement:='SELECT canonical_quantity,released_quantity INTO actual,reconciled_release FROM inventory_order_reconciliations';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending actual order basis differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='OR actual IS DISTINCT FROM original.quantity OR original.quantity<>NEW.source_received_before+NEW.canonical_quantity';
  replacement:='OR NEW.source_released_before IS DISTINCT FROM reconciled_release
    OR actual IS DISTINCT FROM original.quantity-NEW.source_released_before
    OR actual<>NEW.source_received_before+NEW.canonical_quantity';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending actual quantity conservation differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='original.released<>NEW.canonical_quantity';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending source release guard differs';
  END IF;
  EXECUTE replace(installed,anchor,'original.released<>NEW.canonical_quantity+NEW.source_released_before');

  SELECT pg_get_functiondef('app.require_inventory_reallocation_evidence()'::regprocedure) INTO installed;
  anchor:='original.released<>x.canonical_quantity';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending source evidence differs';
  END IF;
  EXECUTE replace(installed,anchor,'original.released<>x.canonical_quantity+x.source_released_before');
END $$;
