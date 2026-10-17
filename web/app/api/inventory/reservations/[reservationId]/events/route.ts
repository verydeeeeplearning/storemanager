import { managerCaseId, managerError } from '@/lib/manager-bff';
import { proxyFeaturePostAt } from '@/lib/manager-feature-route';

export async function POST(request: Request, context: { params: Promise<{ reservationId: string }> }) {
  const { reservationId } = await context.params;
  if (!managerCaseId(reservationId)) return managerError(400, 'invalid_reservation_id', '예약 기록을 확인해 주세요.', false, '목록을 새로 불러와 주세요.');
  return proxyFeaturePostAt({ request, path: `/v1/inventory/reservations/${reservationId}/events`, kind: 'stock-reservation-event' });
}
