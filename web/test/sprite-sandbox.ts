import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';

const WEB = process.cwd();
const REPO = resolve(WEB, '..');

// 현재 Windows Node의 cpSync가 한글 디렉터리 복사에서 종료돼 파일 단위 복사를 사용합니다.
function copyDirectory(source: string, target: string): void {
  mkdirSync(target, { recursive: true });
  for (const entry of readdirSync(source, { withFileTypes: true })) {
    const from = join(source, entry.name), to = join(target, entry.name);
    if (entry.isDirectory()) copyDirectory(from, to);
    else if (entry.isFile()) copyFileSync(from, to);
    else throw new Error('Sprite design copy requires ordinary files and directories');
  }
}

/** 생성기와 설계 원본의 사본에서 변이합니다. 다른 시험이 읽는 실제 산출물은 쓰지 않습니다. */
export function withSpriteCopy(kind: 'icon' | 'brand', inspect: (sprite: string, webRoot: string) => void): void {
  const parent = resolve(tmpdir());
  const folder = mkdtempSync(join(parent, 'storeos-sprite-'));
  const web = join(folder, 'web');
  const name = kind === 'icon' ? 'IconSprite.tsx' : 'BrandSprite.tsx';
  const design = kind === 'icon' ? join('archive', 'prototypes', '데모웹앱', '아이콘')
    : join('archive', 'design', '캐릭터', 'svg');
  try {
    for (const part of ['scripts', 'components', 'lib']) mkdirSync(join(web, part), { recursive: true });
    const script = `build-${kind}-sprite.mjs`;
    copyFileSync(join(WEB, 'scripts', script), join(web, 'scripts', script));
    copyFileSync(join(WEB, 'components', name), join(web, 'components', name));
    if (kind === 'icon') copyFileSync(join(WEB, 'lib', 'icons.ts'), join(web, 'lib', 'icons.ts'));
    copyDirectory(join(REPO, design), join(folder, design));
    inspect(join(web, 'components', name), web);
  } finally {
    if (dirname(resolve(folder)) !== parent || !basename(folder).startsWith('storeos-sprite-')) {
      throw new Error('Sprite test cleanup is outside its owned temporary directory');
    }
    rmSync(folder, { recursive: true, force: true });
  }
}
