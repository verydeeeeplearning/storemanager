type E2EMockEnvironment = { NODE_ENV?: string; E2E_MOCK?: string };

export function isE2EMockEnabled(env: E2EMockEnvironment = process.env) {
  return env.NODE_ENV !== 'production' && env.E2E_MOCK === '1';
}
