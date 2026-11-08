// PLAN_72 Phase 7: W web dev server on 33392 whose BFF calls the live local API on 33384 (copy DB 55578).
import { spawn } from 'node:child_process';

const web = 'C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/web';
const env = {
  ...process.env,
  STOREOS_API_URL: 'http://127.0.0.1:33384',
  E2E_MOCK: '1',
  E2E_TEST_SECRET: 'local-only',
  NEXT_TELEMETRY_DISABLED: '1',
};
const child = spawn('pnpm', ['exec', 'next', 'dev', '--port', '33392', '--hostname', '127.0.0.1'], {
  cwd: web,
  stdio: 'inherit',
  shell: true,
  env,
});
child.on('exit', (code) => process.exit(code ?? 0));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
