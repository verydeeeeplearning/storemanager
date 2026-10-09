/** Manager fixtures only operate on the named synthetic loopback database. */
export function managerTestDsn(value: string): string {
  const parsed = new URL(value);
  if (!['postgres:', 'postgresql:'].includes(parsed.protocol)
    || parsed.hostname !== '127.0.0.1'
    || !['/storeos_dev_plan68_e2e', '/storeos_dev_plan70_e2e'].includes(parsed.pathname)
    || parsed.search || parsed.hash) {
    throw new Error('Manager E2E requires the synthetic loopback database without DSN overrides');
  }
  return value;
}

/** Override connection profiles only inside synthetic test children. */
export function managerTestConnectionEnv(appDsn: string, adminDsn: string): Record<string, string> {
  const app = managerTestDsn(appDsn);
  const admin = managerTestDsn(adminDsn);
  const appTarget = new URL(app);
  const adminTarget = new URL(admin);
  if (appTarget.hostname !== adminTarget.hostname
    || (appTarget.port || '5432') !== (adminTarget.port || '5432')
    || appTarget.pathname !== adminTarget.pathname) {
    throw new Error('Manager app and maintenance must target the same synthetic database');
  }
  return {
    DATABASE_URL: app,
    STOREOS_APP_DSN: app,
    STOREOS_SERVICE_DSN: admin,
    MANAGER_MESSAGE_MAINTENANCE_DSN: admin,
    PGHOSTADDR: '127.0.0.1',
  };
}

export function managerTestChildEnv(
  parent: Record<string, string | undefined>, appDsn: string, adminDsn: string,
): Record<string, string | undefined> {
  const child = { ...parent, ...managerTestConnectionEnv(appDsn, adminDsn) };
  for (const name of ['PGSERVICE', 'PGSERVICEFILE', 'PGOPTIONS', 'PGSYSCONFDIR']) {
    delete child[name];
  }
  return child;
}
