const { spawnSync } = require('node:child_process');

process.env.E2E_NO_SERVER = '1';

const result = spawnSync('pnpm exec playwright test e2e/selftest', {
  stdio: 'inherit',
  env: process.env,
  shell: true,
});

if (result.error) {
  console.error(result.error.message);
  process.exit(1);
}

process.exit(result.status ?? 1);
