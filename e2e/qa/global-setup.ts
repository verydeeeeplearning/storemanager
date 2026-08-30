import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

/**
 * 실행마다 **실행 id** 를 하나 발급한다.
 *
 * ## 왜 필요한가 — 시간으로는 구별할 수 없다
 *
 * 스위트는 화면마다 자기 관측 파일을 쓴다(워커가 재시작해도 유실되지 않게). 그런데 부분
 * 실행(`-g`)이나 뮤테이션 실행이 **같은 파일 몇 개만** 덮으면, 산출물 디렉터리에는 서로
 * 다른 실행의 기록이 섞인다. 합산기는 그것을 한 번의 측정으로 읽는다.
 *
 * 🔴 실제로 그렇게 됐다(2026-08-24): 뮤테이션으로 `/today` 를 일부러 `loading` 으로
 *    만든 기록이 실측과 합산돼 `loading: 1` 이 나왔고, 그 숫자를 리포트에 적기 직전이었다.
 *
 * 처음엔 **측정 시각**으로 걸러 보려 했다. 안 된다 — 뮤테이션 실행은 실측 직후라
 * 전체 폭이 **5.5분**이었고, 전체 실행 자체가 2분이다. 즉 시간으로는 "다른 실행"과
 * "같은 실행의 앞뒤"가 겹친다. 구별해야 하는 것은 시각이 아니라 **어느 실행인지**다.
 *
 * 그래서 실행 단위로 id 를 발급하고 기록마다 붙인다. 합산기는 id 가 둘 이상이면
 * **거부한다** — 섞인 것을 조용히 평균 내지 않는다.
 */

const ARTIFACTS = path.join(__dirname, '.artifacts');
export const RUN_ID_PATH = path.join(ARTIFACTS, 'run-id.txt');

export default function globalSetup(): void {
  mkdirSync(ARTIFACTS, { recursive: true });
  // 사람이 읽을 수 있는 형태 + 같은 밀리초 충돌 방지용 난수.
  const id = `${new Date().toISOString().replace(/[:.]/g, '-')}-${Math.random()
    .toString(36)
    .slice(2, 8)}`;
  writeFileSync(RUN_ID_PATH, id, 'utf-8');
}
