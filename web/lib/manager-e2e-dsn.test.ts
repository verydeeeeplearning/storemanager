import { describe, expect, it } from 'vitest';
import { managerTestChildEnv, managerTestConnectionEnv, managerTestDsn } from '../../e2e/manager/dsn';

describe('manager synthetic database boundary', () => {
  const local = 'postgresql://app:app@127.0.0.1:55468/storeos_dev_plan68_e2e';
  it('accepts the dedicated loopback database', () => {
    expect(managerTestDsn(local)).toBe(local);
    const native = local.replace('plan68', 'plan70');
    expect(managerTestDsn(native)).toBe(native);
  });
  it('requires app and maintenance connections to target the same synthetic database', () => {
    const native = local.replace('plan68', 'plan70');
    expect(() => managerTestConnectionEnv(native, local)).toThrow('same synthetic database');
    expect(() => managerTestConnectionEnv(native, native.replace('55468', '55469')))
      .toThrow('same synthetic database');
    expect(managerTestConnectionEnv(native, native.replace('app:app', 'postgres:postgres')))
      .toMatchObject({ DATABASE_URL: native, PGHOSTADDR: '127.0.0.1' });
  });
  it('removes inherited service and maintenance profiles only from test children', () => {
    const admin = local.replace('app:app', 'postgres:postgres');
    const parent = {
      DATABASE_URL: 'postgresql://example.invalid/another_database',
      MANAGER_MESSAGE_MAINTENANCE_DSN: 'postgresql://example.invalid/another_database',
      PGSERVICE: 'different_project',
      PGSERVICEFILE: '/different-project/service.conf',
      PGOPTIONS: '-c search_path=other',
      PGSYSCONFDIR: '/different-project',
      PGHOSTADDR: '192.0.2.1',
    };
    const child = managerTestChildEnv(parent, local, admin);
    expect(child.DATABASE_URL).toBe(local);
    expect(child.MANAGER_MESSAGE_MAINTENANCE_DSN).toBe(admin);
    expect(child.STOREOS_SERVICE_DSN).toBe(admin);
    expect(child.PGHOSTADDR).toBe('127.0.0.1');
    expect([child.PGSERVICE, child.PGSERVICEFILE, child.PGOPTIONS, child.PGSYSCONFDIR])
      .toEqual([undefined, undefined, undefined, undefined]);
    expect(parent.PGSERVICE).toBe('different_project');
  });
  it.each([
    local.replace('127.0.0.1', 'hosted.example'),
    local.replace('storeos_dev_plan68_e2e', 'storeos_dev'),
    local.replace('storeos_dev_plan68_e2e', 'storeos_k05'),
    `${local}?hostaddr=192.0.2.1`,
    `${local}?dbname=storeos_dev`,
    `${local}#override`,
  ])('rejects another database or connection override: %s', (dsn) => {
    expect(() => managerTestDsn(dsn)).toThrow('synthetic loopback database');
  });
});
