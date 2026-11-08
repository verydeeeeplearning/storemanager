// PLAN76 H9. This is a local configuration check, not deployment authorization.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const buildCommand = 'node scripts/check-deployment.mjs && pnpm build';
const publicKeys = new Set([
  'NEXT_PUBLIC_SUPABASE_URL', 'NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY',
  'NEXT_PUBLIC_OAUTH_PROVIDERS', 'NEXT_PUBLIC_TOSS_CLIENT_KEY', 'NEXT_PUBLIC_MOCK_BILLING',
]);
// Vercel automatically provides these documented Next.js framework variables.
// Keep a finite list: NEXT_PUBLIC_VERCEL_* is not a credential exemption.
const platformPublicKeys = new Set([
  'ENV', 'TARGET_ENV', 'URL', 'BRANCH_URL', 'PROJECT_PRODUCTION_URL', 'HASH_SALT',
  'GIT_PROVIDER', 'GIT_REPO_SLUG', 'GIT_REPO_OWNER', 'GIT_REPO_ID', 'GIT_COMMIT_REF',
  'GIT_COMMIT_SHA', 'GIT_COMMIT_MESSAGE', 'GIT_COMMIT_AUTHOR_LOGIN',
  'GIT_COMMIT_AUTHOR_NAME', 'GIT_PULL_REQUEST_ID',
].map(key => `NEXT_PUBLIC_VERCEL_${key}`));
const serverCredentials = [
  'SUPABASE_SERVICE_ROLE_KEY', 'SUPABASE_SECRET_KEY', 'DATABASE_URL', 'STOREOS_DATABASE_URL',
  'LANGSMITH_API_KEY', 'LANGCHAIN_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY',
  'DEEPSEEK_API_KEY', 'STOREOS_AGENT_INTERNAL_TOKEN',
];

function requireCondition(condition, label) {
  if (!condition) throw new Error(label);
}

function origin(value, label) {
  requireCondition(typeof value === 'string' && value.length > 0, label);
  let url;
  try { url = new URL(value); } catch { throw new Error(label); }
  requireCondition(
    url.protocol === 'https:' && !url.username && !url.password && !url.search && !url.hash
    && url.pathname === '/' && url.hostname.includes('.')
    && !/^[\d.]+$/.test(url.hostname) && !url.hostname.endsWith('.localhost'),
    label,
  );
  return url.origin;
}

function configuredTargets(targets) {
  requireCondition(targets && typeof targets === 'object', 'deployment targets are invalid');
  const projectReady = typeof targets.projectId === 'string' && /^prj_[A-Za-z0-9]+$/.test(targets.projectId);
  requireCondition(targets.projectId === null || projectReady, 'deployment project pin is invalid');
  let complete = projectReady;
  for (const target of ['preview', 'production']) {
    requireCondition(targets[target] && typeof targets[target] === 'object', 'deployment target is missing');
    for (const key of ['apiOrigin', 'supabaseOrigin']) {
      const value = targets[target][key];
      if (value === null) complete = false;
      else origin(value, `deployment ${target} ${key} pin is invalid`);
    }
  }
  const hosts = target => ['apiOrigin', 'supabaseOrigin']
    .map(key => targets[target][key]).filter(value => value !== null)
    .map(value => new URL(value).hostname);
  const productionHosts = new Set(hosts('production'));
  requireCondition(hosts('preview').every(host => !productionHosts.has(host)), 'preview and production must use separate API and auth hosts');
  return complete;
}

export function checkRepository(config, targets) {
  requireCondition(config?.framework === 'nextjs', 'Vercel must build the web Next.js app');
  requireCondition(JSON.stringify(config.regions) === '["icn1"]', 'Vercel functions must stay in icn1');
  requireCondition(config.git?.deploymentEnabled === false, 'automatic Git deployment is not enabled for PLAN76');
  requireCondition(config.buildCommand === buildCommand, 'Vercel must check the environment before building');
  // Avoid a function override or a second environment/route surface bypassing H9.
  const supported = new Set(['$schema', 'framework', 'regions', 'git', 'buildCommand']);
  requireCondition(Object.keys(config).every(key => supported.has(key)), 'unreviewed Vercel configuration');
  return { repositoryConfigurationValid: true, targetsConfigured: configuredTargets(targets) };
}

function publicSupabaseKey(value) {
  if (typeof value !== 'string') return false;
  if (/^sb_publishable_[A-Za-z0-9_-]+$/.test(value)) return true;
  if (!/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value)) return false;
  // Classify legacy public keys only. Authentication remains Supabase's job.
  try { return JSON.parse(Buffer.from(value.split('.')[1], 'base64url').toString('utf8')).role === 'anon'; }
  catch { return false; }
}

export function checkDeployment(env, targets) {
  requireCondition(env.VERCEL === '1' && ['preview', 'production'].includes(env.VERCEL_ENV), 'a Vercel preview or production target is required');
  requireCondition(configuredTargets(targets), 'deployment targets are not configured');
  requireCondition(env.VERCEL_PROJECT_ID === targets.projectId, 'Vercel project differs from the reviewed target');
  const selected = targets[env.VERCEL_ENV];
  for (const [variable, pin] of [['STOREOS_API_URL', 'apiOrigin'], ['NEXT_PUBLIC_SUPABASE_URL', 'supabaseOrigin']]) {
    requireCondition(origin(env[variable], `${variable} requires an HTTPS origin`) === origin(selected[pin], 'invalid deployment pin'), `${variable} differs from its environment pin`);
  }
  requireCondition(!Object.keys(env).some(key => key.startsWith('NEXT_PUBLIC_') && !publicKeys.has(key) && !platformPublicKeys.has(key) && env[key]), 'unreviewed browser environment variable');
  requireCondition(!env.NEXT_PUBLIC_VERCEL_ENV || env.NEXT_PUBLIC_VERCEL_ENV === env.VERCEL_ENV, 'public Vercel environment differs from the build target');
  requireCondition(serverCredentials.every(key => !env[key]), 'backend credentials must not be supplied to the web project');
  requireCondition(!env.E2E_TEST_SECRET, 'E2E test credentials must not be deployed');
  for (const key of ['E2E_MOCK', 'NEXT_PUBLIC_MOCK_BILLING']) {
    requireCondition(!env[key] || ['0', 'false'].includes(env[key]), `${key} must be disabled`);
  }
  requireCondition(publicSupabaseKey(env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY), 'Supabase requires a public publishable or anon key');
  const providers = (env.NEXT_PUBLIC_OAUTH_PROVIDERS ?? '').split(',').map(value => value.trim().toLowerCase()).filter(Boolean);
  requireCondition(providers.length > 0 && providers.every(provider => ['kakao', 'google', 'apple'].includes(provider)), 'at least one supported OAuth provider is required');
  const paymentPrefix = env.VERCEL_ENV === 'production' ? 'live_ck_' : 'test_ck_';
  requireCondition(typeof env.NEXT_PUBLIC_TOSS_CLIENT_KEY === 'string' && env.NEXT_PUBLIC_TOSS_CLIENT_KEY.startsWith(paymentPrefix) && env.NEXT_PUBLIC_TOSS_CLIENT_KEY.length > paymentPrefix.length, 'Toss client key differs from the deployment environment');
  return { target: env.VERCEL_ENV, region: 'icn1' };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  try {
    const config = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'));
    const targets = JSON.parse(readFileSync(new URL('../deployment-targets.json', import.meta.url), 'utf8'));
    const repository = checkRepository(config, targets);
    const args = process.argv.slice(2);
    requireCondition(args.length === 0 || (args.length === 1 && args[0] === '--repository'), 'unsupported deployment check argument');
    console.log(JSON.stringify(args.length ? repository : checkDeployment(process.env, targets)));
  } catch (error) {
    // Do not echo a parser error, environment value or secret-bearing file.
    const message = error instanceof SyntaxError || error?.code ? 'deployment configuration cannot be read' : error.message;
    console.error(`PLAN76 deployment check failed: ${message}`);
    process.exitCode = 2;
  }
}
