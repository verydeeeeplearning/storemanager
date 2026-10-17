export type InventoryDeliveryPromise = {
  id: string; allocation_id: string; expected_arrival: string | null;
  occurred_at: string; source_ref: string; provider_receipt: false; quantity_acceptance: false;
};

export type InventoryPendingReallocation = {
  id: string; source_allocation_id: string; source_demand_id: string;
  demand_id: string; allocation_id: string; quantity: string;
  source_received_before: string; expected_arrival: string; source_ref: string;
  source_released_before?: string;
  source_unallocated_before?: string;
  previous_allocation_id?: string;
  previous_received_before?: string;
  previous_released_before?: string;
};

export type InventoryDemand = {
  expired?: boolean;
  demand_id: string; sku: string; unit: string; quantity: string; allowed_surplus: string;
  needed_from: string; needed_until: string; received_quantity: string;
  potential_pending_quantity: string; confirmed_pending_quantity: string;
  unallocated_quantity: string; unallocated_supply_quantity: string; effective_room_quantity: string;
  demand_timing?: {
    confirmed_by_deadline_quantity: string; potential_by_deadline_quantity: string;
    after_deadline_quantity: string; arrival_unknown_quantity: string; overdue_quantity: string;
    missing_received_quantity: string; uncovered_by_confirmed_deadline_quantity: string;
  };
  fulfilled: boolean; allocations: { allocation_id: string; quantity: string;
    received: string; released: string; state: string; source_ref: string; pending_quantity?: string;
    confirmed_pending_quantity?: string; potential_pending_quantity?: string; available_at?: string;
    order?: { source_allocation_id?: string; proposal_id: string; proposal_version: number; sku: string; quantity: string; unit: string; supplier_id: string;
      proposal_quantity: string; quantity_basis: 'manual_order' | 'proposal';
      reconciled_released_quantity?: string;
      reallocatable_pending_quantity?: string | null;
      expected_arrival?: string | null; expected_arrival_basis?: 'manual_order' | 'unknown';
      current_delivery_promise?: InventoryDeliveryPromise | null } | null }[];
  delivery_promises?: InventoryDeliveryPromise[];
  delivery_promises_truncated?: boolean;
  pending_reallocations?: InventoryPendingReallocation[];
  reallocations_truncated?: boolean;
  reallocation_settlements?: { id: string; allocation_id: string; received_quantity: string;
    released_quantity: string; occurred_at: string; source_ref: string; reservation_ref?: string | null }[];
  reallocation_settlements_truncated?: boolean;
  supplier_events?: { id: string; allocation_id: string; kind: string; occurred_at: string;
    source_ref: string; accepted_quantity: string | null; cancelled_quantity: string; released_quantity: string }[];
  supplier_events_truncated?: boolean;
  substitutions?: { sku: string; unit: string; equivalent_units: string }[];
  stock_apportionments?: { id: string; source_sku: string; source_ref: string;
    quantity: string; unit: string; canonical_quantity: string; reservation_ref?: string | null }[];
};

/** Demand entries are bounded to 1e6; compare exact scaled integers at the boundary. */
export function demandAmount(raw: string, places = 9, allowZero = false): string | null {
  if (!new RegExp(`^\\d{1,7}(?:\\.\\d{1,${places}})?$`).test(raw)) return null;
  const [whole, fraction = ''] = raw.split('.');
  const scale = 10n ** BigInt(places);
  const value = BigInt(whole) * scale + BigInt(fraction.padEnd(places, '0'));
  return value <= 1_000_000n * scale && (allowZero || value > 0n) ? raw : null;
}
