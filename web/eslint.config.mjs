// 웹 표면의 범용 정적 규칙 계층 (2026-09-04).
//
// 🔴 **왜 지금 생겼나.** 이 레포에는 TypeScript·JavaScript 린터가 한 겹도 없었다.
//    `eslint` 가 `package.json`·`pnpm-lock.yaml`·설정 파일 어디에도 0건이었고, 대상은
//    검사 범위는 `web/` 의 `.ts`/`.tsx` 540개다(`e2e/` 85개는 이 설정의 범위 밖이다).
//    `tsc --noEmit` 는 타입만 보므로 미사용 변수, 잘못된 훅
//    의존성 배열, `await` 누락, 접근성 규칙 위반이 전부 통과했다. Next 16 부터는 빌드가
//    린터를 실행하지 않으므로 `next build` 도 대체 장치가 되지 못한다.
//
// 🔒 **권장 프리셋 그대로 쓰고 규칙을 늘리지 않는다.** 규칙 세트를 직접 조립하는 순간
//    유지보수 대상이 하나 더 생긴다. 프로젝트 고유 규칙은 이미 `test/harness/` 의 센서가
//    소스를 직접 읽어 강제한다(웹 env 키 parity·BFF 경로 parity·화면 도달성 등). 여기서
//    맡는 것은 그 센서가 보지 않는 **범용 층**뿐이다.
//
// ⚠️ **설치본은 ESLint 9 다.** 처음에 10.9.1 이 깔렸는데 `eslint-plugin-react@7.37.5` 가
//    ESLint 10 을 지원하지 않아 첫 실행이 `contextOrFilename.getFilename is not a function`
//    으로 죽었다(2026-09-04 실측). pnpm 이 낸 unmet peer 경고가 실제 고장이었다.
//    `eslint-config-next` 의 전이 플러그인들이 10 을 선언하기 전까지 9 에 머문다.
import { defineConfig, globalIgnores } from 'eslint/config'
import nextVitals from 'eslint-config-next/core-web-vitals'

export default defineConfig([
  ...nextVitals,

  globalIgnores([
    // eslint-config-next 의 기본 무시 목록. flat config 에서는 직접 적어야 한다.
    '.next/**',
    'out/**',
    'build/**',
    'next-env.d.ts',
    // 🔒 생성물은 린트 대상이 아니다. 고치면 생성기와 어긋나고, 다음 재생성이 그 수정을
    //    지운다. `generated.ts` 는 byte-exact 게이트까지 걸려 있다
    //    (`test/unit/api/test_openapi_types_generation.py`).
    'lib/api/generated.ts',
    'components/BrandSprite.tsx', // scripts/build-brand-sprite.mjs
    'components/IconSprite.tsx', // scripts/build-icon-sprite.mjs
  ]),

  // 🔴 **현재값 고정 회귀 가드** (2026-09-04). 아래 다섯 규칙은 프리셋에서 error 인데,
  //    도입 시점에 이미 위반이 29건 있었다. 그대로 켜면 웹 게이트가 첫날부터 빨갛고,
  //    이 레포는 *"빨간 게이트가 다른 결함을 가린다"* 를 등재된 실패로 갖고 있다.
  //
  //    그래서 규칙을 끄지 않고 **warn 으로 내린 뒤 총량에 상한을 건다.** 상한은
  //    `web/package.json` 의 `lint` 스크립트에 있는 `--max-warnings` 다. 새 위반은 총량을
  //    상한 위로 올리므로 **새 코드는 여전히 막힌다.** 고친 만큼 상한을 내린다.
  //
  //    도입 시점 실측 (ESLint 9.39.5):
  //      react-hooks/set-state-in-effect          22
  //      @next/next/no-html-link-for-pages         3
  //      react-hooks/immutability                  2
  //      react-hooks/refs                          1
  //      react-hooks/purity                        1
  //    여기에 프리셋의 기존 warn 6건을 더해 총 35 가 상한이다.
  //
  // ⚠️ 이 블록은 **한 방향으로만 바뀐다.** 규칙을 더 넣지 않는다. 위반을 고쳐서 어느
  //    규칙이 0 이 되면 그 줄을 지우고 `--max-warnings` 를 함께 내린다. 0 이 되면 블록
  //    전체를 지운다.
  {
    name: 'storeos/ratchet-2026-09-04',
    rules: {
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/immutability': 'warn',
      'react-hooks/refs': 'warn',
      'react-hooks/purity': 'warn',
      '@next/next/no-html-link-for-pages': 'warn',
    },
  },
])
