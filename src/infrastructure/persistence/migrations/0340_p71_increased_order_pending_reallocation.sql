-- An increased actual order has pending supply outside its original demand seat.
-- Move that supply once, while releasing only the original seat's pending part.
ALTER TABLE inventory_pending_reallocations
  ADD COLUMN source_unallocated_before numeric NOT NULL DEFAULT 0
  CHECK(source_unallocated_before>=0 AND source_unallocated_before<=canonical_quantity
    AND scale(source_unallocated_before)<=21);

DO $$
DECLARE installed text; anchor text; replacement text;
BEGIN
  SELECT pg_get_functiondef('app.guard_inventory_pending_reallocation()'::regprocedure) INTO installed;
  anchor:='OR actual IS DISTINCT FROM original.quantity-NEW.source_released_before';
  replacement:='OR NEW.source_unallocated_before IS DISTINCT FROM greatest(0,actual-original.quantity)
    OR actual IS DISTINCT FROM original.quantity-NEW.source_released_before+NEW.source_unallocated_before';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending actual order conservation differs';
  END IF;
  installed:=replace(installed,anchor,replacement);
  anchor:='original.released<>NEW.canonical_quantity+NEW.source_released_before';
  replacement:='original.released<>NEW.canonical_quantity-NEW.source_unallocated_before+NEW.source_released_before';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending source release conservation differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);

  SELECT pg_get_functiondef('app.require_inventory_reallocation_evidence()'::regprocedure) INTO installed;
  anchor:='original.released<>x.canonical_quantity+x.source_released_before';
  replacement:='original.released<>x.canonical_quantity-x.source_unallocated_before+x.source_released_before';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending target evidence differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);

  SELECT pg_get_functiondef('app.require_inventory_allocation_evidence()'::regprocedure) INTO installed;
  anchor:='sum(x.canonical_quantity) FROM inventory_pending_reallocations';
  replacement:='sum(x.canonical_quantity-x.source_unallocated_before) FROM inventory_pending_reallocations';
  IF (length(installed)-length(replace(installed,anchor,'')))/length(anchor)<>1 THEN
    RAISE EXCEPTION 'pending source evidence differs';
  END IF;
  EXECUTE replace(installed,anchor,replacement);
END $$;
