import { spawnSync } from 'node:child_process';

/**
 * 로컬 Postgres 를 **컨테이너 이름이 아니라 포트로** 찾는다.
 *
 * ## 🔴 이름을 박아 두었더니 스위트가 기계 상태에 대한 진술이 됐다 (실측 2026-08-30)
 *
 * `e2e:rehearsal` 이 `docker exec storeos-db …` 로 시작하는데, 이 기계에서 5433 을
 * 서비스하는 것은 `storeos-test-pg` 였다(`storeos-db` 는 35시간 전에 멈춘 다른
 * 컨테이너다). 결과는 **`3 passed · 1 failed · 7 did not run`** 이고, 실패 문구는
 * *"psql 실패 (1): container … is not running"* 이라 원인은 보이지만 **뒤 7건은
 * "통과 못 함" 이 아니라 "실행된 적 없음"** 이다([[red-gate-hides-defects]]).
 *
 * 🥇 **스위트가 신경 쓰는 것은 이름이 아니라 *5433 을 서비스하는 Postgres* 다.**
 *    DSN 은 이미 포트로 적혀 있다(`DEMO_ADMIN_DSN` 등) — 그 포트를 단일 출처로 삼으면
 *    컨테이너를 어떻게 띄웠든(compose · 손으로 `docker run` · 이름 변경) 따라간다.
 *
 * 🔒 `psql` 을 로컬에 요구하지 않는 원래 성질은 유지한다 — 이 레포의 Postgres 는
 *    컨테이너로만 뜬다.
 */

/** 이 레포의 로컬 Postgres 포트 — DSN 상수들과 같은 값이어야 한다. */
export const LOCAL_PG_PORT = 5433;

let cached: string | null = null;

/** 5433 을 발행하는 **실행 중** 컨테이너의 이름. */
export function dbContainer(port: number = LOCAL_PG_PORT): string {
  if (cached !== null) return cached;
  const found = spawnSync(
    'docker',
    ['ps', '--filter', `publish=${port}`, '--format', '{{.Names}}'],
    { encoding: 'utf8' },
  );
  const name = (found.stdout ?? '')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)[0];
  if (!name) {
    throw new Error(
      `${port} 을 서비스하는 Postgres 컨테이너가 없다. ` +
        '`docker compose -f deploy/local/compose.yaml up -d storeos-db` 또는 ' +
        '기존 테스트 컨테이너를 띄워라 — 이 값이 없으면 아래 단언들은 실행조차 되지 않는다.',
    );
  }
  cached = name;
  return name;
}

/**
 * 컨테이너 안에서 `psql` 을 돌려 admin 으로 되읽는다.
 *
 * ⚠️ 구분자는 `|` 다. 값에 `|` 가 들어갈 수 있는 열을 고르지 마라.
 */
export function psql(database: string, query: string): string[][] {
  const result = spawnSync(
    'docker',
    ['exec', dbContainer(), 'psql', '-U', 'postgres', '-d', database, '-tAF', '|', '-c', query],
    { encoding: 'utf8' },
  );
  if (result.status !== 0) {
    throw new Error(`psql 실패 (${result.status}): ${result.stderr || result.stdout}`);
  }
  return result.stdout
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => line.split('|'));
}
