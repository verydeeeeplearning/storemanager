import { forwardSettlement } from '@/lib/settlement-bff';
export const GET = (request: Request) => forwardSettlement(request, { method: 'GET', path: '/v1/finance/settlement-settings', query: ['store_id'] });
export const PATCH = (request: Request) => forwardSettlement(request, { method: 'PATCH', path: '/v1/finance/settlement-settings' });
