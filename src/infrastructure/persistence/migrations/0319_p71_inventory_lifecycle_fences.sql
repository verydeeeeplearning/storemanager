-- New business evidence follows the same offboarding boundary as its parent count/forecast.
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['forecast_evaluations','inventory_snapshot_coverage',
    'inventory_movements','inventory_reservations','inventory_reservation_events',
    'inventory_stock_heads'] LOOP
    EXECUTE format('CREATE TRIGGER store_offboarding_write_fence BEFORE INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()', t);
  END LOOP;
END $$;
