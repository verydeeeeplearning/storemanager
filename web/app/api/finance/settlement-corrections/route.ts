import { forwardSettlement } from '@/lib/settlement-bff';
export const POST = (request: Request) => forwardSettlement(request, { method: 'POST', path: '/v1/finance/settlement-corrections' });
