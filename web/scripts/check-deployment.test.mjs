import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkDeployment, checkRepository } from './check-deployment.mjs';

const targets = {
  projectId: 'prj_synthetic',
  preview: { apiOrigin: 'https://preview-api.synthetic.invalid', supabaseOrigin: 'https://preview-auth.synthetic.invalid' },
  production: { apiOrigin: 'https://api.synthetic.invalid', supabaseOrigin: 'https://auth.synthetic.invalid' },
};

function environment(target = 'preview') {
  return {
    VERCEL: '1', VERCEL_ENV: target, VERCEL_PROJECT_ID: targets.projectId,
    STOREOS_API_URL: targets[target].apiOrigin,
    NEXT_PUBLIC_SUPABASE_URL: targets[target].supabaseOrigin,
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_synthetic',
    NEXT_PUBLIC_OAUTH_PROVIDERS: 'kakao,google',
    NEXT_PUBLIC_TOSS_CLIENT_KEY: `${target === 'production' ? 'live' : 'test'}_ck_synthetic`,
  };
}

test('separate preview and production builds accept their pinned public configuration', () => {
  for (const target of ['preview', 'production']) {
    assert.deepEqual(checkDeployment(environment(target), targets), { target, region: 'icn1' });
  }
});

test('documented Vercel public metadata is allowed without a wildcard exemption', () => {
  checkDeployment({ ...environment(), NEXT_PUBLIC_VERCEL_ENV: 'preview', NEXT_PUBLIC_VERCEL_URL: 'preview.synthetic.invalid', NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA: 'abc123' }, targets);
  assert.throws(() => checkDeployment({ ...environment(), NEXT_PUBLIC_VERCEL_SECRET: 'private-value' }, targets));
  assert.throws(() => checkDeployment({ ...environment(), NEXT_PUBLIC_VERCEL_ENV: 'production' }, targets));
});

test('an unconfigured project and missing or unknown platform target cannot build', () => {
  for (const env of [{}, { ...environment(), VERCEL_ENV: 'development' }, { ...environment(), VERCEL: '' }]) {
    assert.throws(() => checkDeployment(env, targets));
  }
  assert.throws(() => checkDeployment(environment(), { ...targets, projectId: null }));
  assert.throws(() => checkDeployment({ ...environment(), VERCEL_PROJECT_ID: 'another-project' }, targets));
});

test('a preview cannot reach production API or auth, including URL spelling variants', () => {
  for (const [key, value] of [
    ['STOREOS_API_URL', targets.production.apiOrigin],
    ['NEXT_PUBLIC_SUPABASE_URL', targets.production.supabaseOrigin],
    ['STOREOS_API_URL', `${targets.preview.apiOrigin}/private`],
    ['STOREOS_API_URL', `${targets.preview.apiOrigin}?token=private-value`],
    ['STOREOS_API_URL', 'http://127.0.0.1:8000'],
    ['STOREOS_API_URL', 'https://user:private-value@preview-api.synthetic.invalid'],
  ]) {
    assert.throws(() => checkDeployment({ ...environment(), [key]: value }, targets), error => {
      assert.equal(error.message.includes(value), false);
      assert.equal(error.message.includes('private-value'), false);
      return true;
    });
  }
  const sameBackend = structuredClone(targets);
  sameBackend.production.apiOrigin = `${targets.preview.apiOrigin}/`;
  assert.throws(() => checkDeployment(environment(), sameBackend));
  const crossService = structuredClone(targets);
  crossService.preview.apiOrigin = targets.production.supabaseOrigin;
  assert.throws(() => checkDeployment(environment(), crossService));
});

test('browser secrets, unsafe test switches and wrong payment environments are rejected', () => {
  for (const [key, value] of [
    ['NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', 'sb_secret_private-value'],
    ['NEXT_PUBLIC_UNREVIEWED_KEY', 'private-value'],
    ['SUPABASE_SERVICE_ROLE_KEY', 'private-value'],
    ['LANGSMITH_API_KEY', 'private-value'],
    ['E2E_TEST_SECRET', 'private-value'],
    ['E2E_MOCK', '1'], ['NEXT_PUBLIC_MOCK_BILLING', '1'],
    ['NEXT_PUBLIC_TOSS_CLIENT_KEY', 'live_ck_private-value'],
    ['NEXT_PUBLIC_OAUTH_PROVIDERS', 'naver'],
  ]) {
    assert.throws(() => checkDeployment({ ...environment(), [key]: value }, targets), error => {
      assert.equal(error.message.includes('private-value'), false);
      return true;
    });
  }
  assert.throws(() => checkDeployment({ ...environment('production'), NEXT_PUBLIC_TOSS_CLIENT_KEY: 'test_ck_synthetic' }, targets));
});

test('legacy public anon keys are allowed, service-role JWTs and malformed keys are not', () => {
  const jwt = role => `eyJhbGciOiJIUzI1NiJ9.${Buffer.from(JSON.stringify({ role })).toString('base64url')}.synthetic`;
  checkDeployment({ ...environment(), NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: jwt('anon') }, targets);
  for (const value of [jwt('service_role'), 'unrecognised', 'a.invalid.c']) {
    assert.throws(() => checkDeployment({ ...environment(), NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: value }, targets));
  }
});

test('repository check reports absent targets separately from valid local settings', () => {
  const config = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'));
  const unconfigured = JSON.parse(readFileSync(new URL('../deployment-targets.json', import.meta.url), 'utf8'));
  assert.deepEqual(checkRepository(config, unconfigured), { repositoryConfigurationValid: true, targetsConfigured: false });
  assert.deepEqual(checkRepository(config, targets), { repositoryConfigurationValid: true, targetsConfigured: true });
  for (const altered of [
    { ...config, regions: ['iad1'] },
    { ...config, git: { deploymentEnabled: true } },
    { ...config, functions: { 'app/api/**': { regions: ['iad1'] } } },
    { ...config, buildCommand: 'pnpm build' },
  ]) assert.throws(() => checkRepository(altered, targets));
});

test('CLI failure does not echo environment credentials or raw parser errors', () => {
  const result = spawnSync(process.execPath, [fileURLToPath(new URL('./check-deployment.mjs', import.meta.url))], {
    env: { ...process.env, ...environment(), NEXT_PUBLIC_UNREVIEWED_KEY: 'private-value' }, encoding: 'utf8',
  });
  assert.notEqual(result.status, 0);
  assert.equal((result.stdout + result.stderr).includes('private-value'), false);
});
