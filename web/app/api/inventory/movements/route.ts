import { proxyFeaturePost } from '@/lib/manager-feature-route';

export async function POST(request: Request) {
  return proxyFeaturePost(request, '/v1/inventory/movements', 'inventory-movement');
}
