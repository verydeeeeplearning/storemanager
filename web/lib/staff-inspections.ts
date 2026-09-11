import { isDistributionId } from '@/lib/operation-distributions';

export function staffInspectionLocation(
  query: Record<string, string | string[] | undefined>,
): { storeId?: string } | null {
  if (Object.keys(query).some(key => key !== 'storeId')) return null;
  if (query.storeId === undefined) return {};
  return isDistributionId(query.storeId)
    ? { storeId: query.storeId.toLowerCase() }
    : null;
}

export function canReadStaffInspections(role: string | null | undefined): boolean {
  return role === 'staff';
}
