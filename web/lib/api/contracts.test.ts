import { describe, expect, it } from 'vitest';

import {
  API_OPERATIONS,
  OPENAPI_PATH_COUNT,
  OPENAPI_SCHEMA_COUNT,
  OPENAPI_SHA256,
} from './contracts';

const normalizePath = (path: string) => path.replace(/\{[^}]+\}/g, '{id}');

describe('generated FastAPI contract', () => {
  it('contains the mounted manager reads and controls', () => {
    expect(API_OPERATIONS['/v1/manager/briefings/today']).toEqual(['get']);
    expect(API_OPERATIONS['/v1/manager/cases']).toEqual(['get']);
    expect(API_OPERATIONS['/v1/manager/cases/{case_id}/takeover']).toEqual(['post']);
    expect(OPENAPI_PATH_COUNT).toBeGreaterThan(100);
    expect(OPENAPI_SCHEMA_COUNT).toBeGreaterThan(200);
    expect(OPENAPI_SHA256).toMatch(/^[0-9a-f]{64}$/);
  });

  it('does not generate generic or forbidden external-effect routes', () => {
    const paths = new Set(Object.keys(API_OPERATIONS).map(normalizePath));
    const forbidden = [
      '/v1/manager/execute',
      '/v1/orders/{id}/auto-submit',
      '/v1/growth/reviews/{id}/auto-publish',
      '/v1/customer-cases/{id}/refund',
      '/v1/growth/campaigns/{id}/auto-dispatch',
      '/v1/grants/{id}/submit',
      '/v1/incidents/{id}/call-emergency-service',
    ];

    expect(forbidden.filter((path) => paths.has(path))).toEqual([]);
  });
});
