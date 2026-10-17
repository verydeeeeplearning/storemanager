import { forwardSettlement } from '@/lib/settlement-bff';
export const GET = (request: Request) => forwardSettlement(request, { method: 'GET', path: '/v1/finance/settlement-reconciliation', query: ['store_id', 'date_from', 'date_to'] });
